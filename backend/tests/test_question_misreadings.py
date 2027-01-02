"""Tres lecturas equivocadas de la pregunta, con esquemas sintéticos (RF-205)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.agent.column_roles import (
    is_context_column,
    is_measure_column,
    is_year_column,
    temporal_rank,
)
from app.agent.llm_contracts import EnumeratedPlanSelection, IntentExtraction, MetricChoice
from app.agent.plan_completion import build_query_plan, complete_plan, normalize_distinct_count
from app.agent.query_plan import ColumnOption, DatasetOption, EnumeratedPlanningContext
from app.agent.question_reading import QuestionReading
from app.quality.claim_labels import is_year_field_name
from app.quality.claims import format_claim_value
from app.quality.cutoff import infer_data_cutoff


def _context(**columns: str) -> EnumeratedPlanningContext:
    return EnumeratedPlanningContext(
        candidates=(
            DatasetOption(
                index=0,
                dataset_id="abcd-0001",
                title="Fuente sintética",
                publisher="Entidad sintética",
                columns=tuple(
                    ColumnOption(
                        index=index,
                        field_name=name,
                        display_name=name.replace("_", " "),
                        data_type=kind,
                        pii_risk_level="low",
                    )
                    for index, (name, kind) in enumerate(columns.items())
                ),
            ),
        )
    )


CUTS = _context(fecha_de_corte="date", hogares_sin_agua="number", id_empresa="number")


def _build(text: str, context: EnumeratedPlanningContext, *, intent: str, column: int | None):
    question = QuestionReading(text)
    operation = "count" if column is None else "sum"
    proposal = EnumeratedPlanSelection(
        dataset_index=0,
        operation=operation,
        metrics=(MetricChoice(operation=operation, column_index=column),),
    )
    plan, resolved = complete_plan(
        proposal,
        intent=IntentExtraction(topic=text, operation=intent),
        question=question,
        context=context,
    )
    return build_query_plan(plan, intent=resolved, question=question, context=context, explored=())


@pytest.mark.parametrize("intent", ["sum", "lookup"])
def test_counting_events_does_not_sum_who_they_affected(intent: str) -> None:
    with pytest.raises(ValueError, match=r"suma otra cosa \(hogares_sin_agua\): usa count"):
        _build("¿Cuántos cortes hubo?", CUTS, intent=intent, column=1)
    # El plan corregido se acepta aunque la intención inicial fuera sumar.
    repaired = _build("¿Cuántos cortes hubo?", CUTS, intent=intent, column=None)
    assert repaired.operation.value == "count"


@pytest.mark.parametrize(
    ("question", "column"),
    [
        ("¿Cuántos hogares quedaron sin agua?", 1),
        ("¿Cuántos cortes hubo y cuántos hogares afectaron?", 1),
        ("¿Cuántas empresas hay?", 1),
        ("¿Cuántas familias quedaron sin servicio?", 1),
    ],
)
def test_a_sum_that_may_answer_is_kept(question: str, column: int) -> None:
    assert _build(question, CUTS, intent="sum", column=column).operation.value == "sum"


def test_a_generic_quantity_is_still_summed() -> None:
    summary = _context(fecha_de_corte="date", cantidad="number")
    assert _build("¿Cuántos cortes hubo?", summary, intent="sum", column=1).operation.value == "sum"


def test_units_are_never_answered_by_counting_rows() -> None:
    harvest = _context(cultivo="text", produccion="number")
    with pytest.raises(ValueError, match="count != sum"):
        _build("¿Cuántas toneladas se cosecharon?", harvest, intent="sum", column=None)


@pytest.mark.parametrize(
    ("question", "grouped"),
    [
        ("¿Cuántas estaciones distintas aparecen?", True),
        ("¿Cuántas estaciones diferentes aparecen?", True),
        ("¿Cuántas diferentes estaciones aparecen?", True),
        ("¿Cuántas estaciones hay en municipios diferentes a Cali?", False),
    ],
)
def test_different_counts_like_distinct(question: str, grouped: bool) -> None:
    selection = EnumeratedPlanSelection(
        dataset_index=0, operation="count", metrics=(MetricChoice(operation="count"),)
    )
    plan = normalize_distinct_count(
        selection,
        question=QuestionReading(question),
        context=_context(codigo_estacion="text", valor="number"),
    )
    assert plan.dimension_column_indexes == ((0,) if grouped else ())


@pytest.mark.parametrize("name", ["ano", "anio", "anno"])
def test_every_spelling_of_the_year_column_is_a_year(name: str) -> None:
    (column,) = _context(**{name: "number"}).candidates[0].columns
    assert is_year_column(column)
    assert is_context_column(column)
    assert not is_measure_column(column)
    assert temporal_rank(column) == 0
    assert is_year_field_name(name)
    assert infer_data_cutoff([{name: "2025"}], datetime(2026, 1, 1, tzinfo=UTC)) is not None


def test_a_year_called_anno_has_no_thousands_separator() -> None:
    assert (
        format_claim_value(Decimal(2025), 0, None, claim_type="direct", columns=("anno",)) == "2025"
    )


def test_a_day_that_does_not_exist_is_ignored() -> None:
    question = QuestionReading("¿Qué se midió el 31 de febrero de 2022?")
    assert question.asked_moment is None
    cutoff = QuestionReading("¿Cuántos hay en la fuente observada al 31 de febrero de 2022?")
    assert cutoff.source_cutoff is None
    assert QuestionReading("¿Qué se midió el 28 de febrero de 2022?").asked_moment is not None
