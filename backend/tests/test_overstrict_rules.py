"""Reglas que bloqueaban respuestas correctas (T-617).

Fuentes, entidades y valores sintéticos, ajenos a las suites de evaluación.
"""

from __future__ import annotations

import httpx
import pytest

from app.agent.column_roles import (
    is_measure_column,
    is_temporal_column,
    is_year_column,
    source_cutoff_part,
)
from app.agent.llm_contracts import (
    EnumeratedPlanSelection,
    FilterChoice,
    IntentExtraction,
    MetricChoice,
)
from app.agent.observed_filters import (
    ExploredColumnValues,
    confirm_partial_filter,
    needs_observed_values,
)
from app.agent.plan_completion import (
    complete_filter_types,
    normalize_temporal_year_filters,
    publishes_requested_measure,
    resolve_planned_operation,
)
from app.agent.plan_validator import column_satisfies_named_output_system
from app.agent.query_plan import (
    ColumnDataType,
    ColumnOption,
    DatasetOption,
    EnumeratedPlanningContext,
    FilterOperator,
    ScalarType,
)
from app.agent.question_constraints import omitted_constraints, unapplied_conditions
from app.agent.question_reading import QuestionReading
from app.quality.claim_labels import (
    build_source_warning,
    classify_column_relevance,
    is_year_field_name,
)
from app.tools import explorar_valores as explorer
from app.tools.catalog_lookup import ColumnCatalogRow
from app.tools.soda_client import SocrataQueryError


def _column(name: str, kind: str = "number", index: int = 0) -> ColumnOption:
    return ColumnOption(
        index=index,
        field_name=name,
        display_name=name.replace("a_o", "año").replace("_", " "),
        data_type=ColumnDataType(kind),
        pii_risk_level="low",
    )


def _dataset(publisher: str, *names: str, **changes: object) -> DatasetOption:
    columns = tuple(_column(name, "text", index) for index, name in enumerate(names))
    values = {"title": "Préstamos", "publisher": publisher, "columns": columns, **changes}
    return DatasetOption(index=0, dataset_id="pres-0001", **values)


def _missing(dataset: DatasetOption, question: str, **intent: str) -> tuple[str, ...]:
    return omitted_constraints(
        EnumeratedPlanSelection(
            dataset_index=0, operation="count", metrics=(MetricChoice(operation="count"),)
        ),
        question=QuestionReading(question),
        intent=IntentExtraction(topic="préstamos", operation="count", **intent),
        dataset=dataset,
    )


# --- La fuente ya es del lugar o la entidad ---------------------------------


@pytest.mark.parametrize(
    ("entity", "publisher"),
    [
        ("BPCM", "Biblioteca Pública de la Ciudad de Mompox"),
        ("Biblioteca Pública de la Ciudad de Mompox", "BPCM"),
    ],
)
def test_publisher_is_recognized_by_its_initials(entity: str, publisher: str) -> None:
    question = f"¿Cuántos préstamos hizo {entity}?"
    assert not _missing(_dataset(publisher, "entidad", "tipo"), question, entity=entity)
    assert _missing(_dataset("Archivo General", "entidad", "tipo"), question, entity=entity)


def test_initials_of_the_title_do_not_name_an_entity() -> None:
    dataset = _dataset("Archivo", "entidad", title="Costos Diarios Anuales")
    assert _missing(dataset, "¿Cuántos préstamos hizo la CDA?", entity="CDA")


def test_description_counts_only_when_no_column_tells_entities_apart() -> None:
    question = "¿Cuántos préstamos hizo Fundalectura?"
    about = {"description": "Préstamos de Fundalectura y sus aliados"}
    assert not _missing(_dataset("Archivo", "tipo", **about), question, entity="Fundalectura")
    assert _missing(_dataset("Archivo", "entidad", **about), question, entity="Fundalectura")
    assert _missing(_dataset("Archivo", "tipo"), question, entity="Fundalectura")


def test_description_must_name_the_whole_entity_and_never_a_place() -> None:
    about = {"description": "Préstamos del Hospital Central en Sucre"}
    dataset = _dataset("Archivo", "tipo", **about)
    assert _missing(dataset, "¿Préstamos del Hospital Mayor?", entity="Hospital Mayor")
    assert _missing(dataset, "¿Cuántos préstamos hubo en Sucre?", territory="Sucre")


def test_place_written_without_spaces_by_the_publisher() -> None:
    question = "¿Cuántos préstamos hubo en {}?"
    dataset = _dataset("datos@valledelcauca.example", "tipo")
    assert not _missing(
        dataset, question.format("Valle del Cauca"), territory="Valle del Cauca"
    )
    # "Cauca" es otro departamento.
    assert _missing(dataset, question.format("Cauca"), territory="Cauca")


# --- Cifras anuales y años --------------------------------------------------


@pytest.mark.parametrize("name", ["recaudado_a_o", "valor_vigencia", "pagados_ano"])
def test_yearly_amount_is_a_figure(name: str) -> None:
    column = _column(name)
    assert classify_column_relevance(name) == "primary"
    assert not is_year_field_name(name)
    assert is_measure_column(column)
    assert not is_year_column(column) and not is_temporal_column(column)
    assert source_cutoff_part(column) is None


@pytest.mark.parametrize("name", ["a_o", "a_o_recaudado", "vigencia", "ano_pagado", "anno"])
def test_year_is_still_a_year(name: str) -> None:
    column = _column(name)
    assert classify_column_relevance(name) == "temporal"
    assert is_year_field_name(name) and is_year_column(column)
    assert not is_measure_column(column)
    assert source_cutoff_part(column) == "year"


# --- Códigos ----------------------------------------------------------------


def test_code_system_joined_to_the_word_code() -> None:
    def supports(field_name: str) -> bool:
        return column_satisfies_named_output_system("ISBN", field_name=field_name, display_name="")

    assert supports("codigoisbn") and supports("codisbn") and supports("isbn")
    assert not supports("codigoissn") and not supports("disbns")


# --- Fechas -----------------------------------------------------------------


@pytest.mark.parametrize("operator", ["eq", "contains"])
def test_year_written_as_text_on_a_date_column_becomes_a_range(operator: str) -> None:
    columns = (_column("fecha", "datetime"), _column("tipo", "text", 1))
    dataset = _dataset("Archivo", columns=columns)
    context = EnumeratedPlanningContext(candidates=(dataset,))
    filters = tuple(
        FilterChoice(column_index=index, operator=operator, value_type="text", values=("2021",))
        for index in range(2)
    )
    plan = EnumeratedPlanSelection(dataset_index=0, operation="count", filters=filters)

    plan = normalize_temporal_year_filters(complete_filter_types(plan, context), context)

    on_date, on_text = plan.filters
    assert on_date.operator is FilterOperator.BETWEEN
    assert on_date.value_type is ScalarType.DATETIME
    assert on_date.values == ("2021-01-01T00:00:00", "2021-12-31T23:59:59")
    assert not needs_observed_values(on_date)
    assert on_text == filters[1]


# --- Tildes -----------------------------------------------------------------


async def _explore(monkeypatch, term: str, answers: dict[bool, object]) -> tuple[dict, list[str]]:
    """Responde según si el patrón admite cualquier vocal; las sondas no hallan nada."""

    patterns: list[str] = []

    async def columns(_engine, _dataset_id):
        return [ColumnCatalogRow("nivel", "text", "low", "eligible")]

    async def query(_self, _dataset_id, *, where, **_kwargs):
        rows: object = []
        if "LIKE" in where:
            patterns.append(where)
            rows = answers[len(patterns) > 1]
        if isinstance(rows, Exception):
            raise rows
        return type("Result", (), {"rows": [{"nivel": value} for value in rows]})()

    monkeypatch.setattr(explorer, "fetch_columns_catalog", columns)
    monkeypatch.setattr(explorer.SodaClient, "query", query)
    async with httpx.AsyncClient() as client:
        output = await explorer.explorar_valores(
            {"dataset_id": "pres-0001", "columna": "nivel", "termino_busqueda": term},
            engine=None,
            http_client=client,
        )
    return output, patterns


async def test_term_without_accents_finds_the_accented_value(monkeypatch) -> None:
    similar = ["NATACIÓN LIBRE", "NOTICIAN LIBRE"]
    output, patterns = await _explore(monkeypatch, "NATACION", {False: [], True: similar})
    assert output == {"ok": True, "values": ["NATACIÓN LIBRE"], "truncated": False}
    assert "%__T_C___%" in patterns[1]


async def test_wider_search_runs_only_when_needed_and_never_hides_the_first(monkeypatch) -> None:
    output, patterns = await _explore(monkeypatch, "NATACION", {False: ["NATACION"]})
    assert output["values"] == ["NATACION"] and len(patterns) == 1
    output, patterns = await _explore(monkeypatch, "ONCE", {False: []})
    assert output["values"] == [] and len(patterns) == 1
    failure = SocrataQueryError("SOCRATA_TIMEOUT", "lento")
    output, _ = await _explore(monkeypatch, "NATACION", {False: [], True: failure})
    assert output == {"ok": True, "values": [], "truncated": False}


def test_partial_filter_takes_the_accents_of_the_source() -> None:
    item = FilterChoice(
        column_index=0, operator="contains", value_type="text", values=("natacion infantil",)
    )
    observed = ExploredColumnValues(
        0, "natacion", ("CLUB NATACION INFANTIL", "Escuela de Natación Infantil")
    )
    confirmed = confirm_partial_filter(item, observed)
    assert confirmed.operator is FilterOperator.CONTAINS
    assert confirmed.values == ("natación infantil",)

    plain = ExploredColumnValues(0, "natacion", ("NATACION INFANTIL",))
    assert confirm_partial_filter(item, plain) == item


# --- Condiciones que no se pueden perder ------------------------------------


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("¿Cuántos socios de la ACPO hay en Sucre?", ("ACPO",)),
        ("¿Cuántos socios hay según el DANE?", ()),
        ("¿Qué código ISBN tiene el libro?", ()),
        ("¿Cuántos usuarios tiene GASES DEL SUR S.A. E.S.P.?", ()),
        ("¿Cuántos colegios (IED) hay?", ()),
        ("¿Cuántas IPS hay en Sucre?", ()),
    ],
)
def test_acronyms_that_restrict_the_question(question: str, expected: tuple[str, ...]) -> None:
    assert QuestionReading(question).acronyms == expected


def test_unknown_acronym_is_not_answered_with_the_total() -> None:
    question = "¿Cuántos préstamos de la ACPO hay?"
    assert _missing(_dataset("Archivo", "departamento"), question)
    # La fuente la desarrolla, la nombra en una columna o es toda de ella.
    spelled = {"title": "Préstamos de la Acción Cultural Popular Obrera"}
    assert not _missing(_dataset("Archivo", "departamento", **spelled), question)
    assert not _missing(_dataset("Archivo", "total_acpo"), question)
    about = {"description": "Préstamos de ACPO y otras redes"}
    assert not _missing(_dataset("Archivo", "departamento", **about), question)
    # Si una columna distingue redes, hay que filtrarla.
    assert _missing(_dataset("Archivo", "nombre_red", **about), question)


def _unapplied(question: str, soql: str, *terms: str, source: str = "Préstamos") -> tuple[str, ...]:
    return unapplied_conditions(
        QuestionReading(question),
        intent=IntentExtraction(
            topic="x", operation="sum", administrative_terms=terms, territory="Sucre"
        ),
        source_text=source,
        soql=soql,
        rows=[{"metric_sum_1": "9"}],
    )


def test_condition_without_a_trace_is_reported_only_for_totals() -> None:
    question = "¿Cuánto costaron los préstamos de la sala infantil en Sucre?"
    total = "select sum(valor) where municipio = 'Sucre'"
    assert _unapplied(question, total, "sala infantil", "Sucre") == ("sala infantil",)
    assert not _unapplied(question, total + " and area = 'INFANTILES'", "sala infantil")
    assert not _unapplied(question, total, "sala infantil", source="Salas infantiles")
    assert not _unapplied(question, "select area, valor", "sala infantil")
    # Lo que el modelo agrega por su cuenta no es una condición de la pregunta.
    assert not _unapplied(question, total, "sala digital")


def test_unapplied_condition_warns_without_replacing_other_warnings() -> None:
    options = {
        "question": "¿Cuánto costó?",
        "evidence": {"dataset_name": "Préstamos", "publisher": "Archivo", "soql_query": "s"},
        "best_match_name": None,
        "rejection_reason": None,
        "unapplied_conditions": ("sala infantil",),
    }
    warning = build_source_warning(**options)
    assert warning["code"] == "CONDITION_NOT_APPLIED"
    assert "«sala infantil»" in warning["message_user"]
    both = build_source_warning(**options, unconfirmed_years=("2021",))
    assert both["code"] == "PERIOD_NOT_CONFIRMED"
    assert "2021" in both["message_user"] and "«sala infantil»" in both["message_user"]


# --- Cantidades publicadas --------------------------------------------------


@pytest.mark.parametrize(
    ("name", "published"),
    [
        ("numerocasos", True),
        ("no_libros_prestados", True),
        ("numero_contrato", False),
        ("numero_libro_prestado", False),
        ("no_salas_visitadas", False),
    ],
)
def test_published_count_is_read_instead_of_counting_rows(name: str, published: bool) -> None:
    dataset = _dataset("Archivo", columns=(_column("sede", "text"), _column(name, index=1)))
    context = EnumeratedPlanningContext(candidates=(dataset,))
    question = QuestionReading("¿Cuántas obras se prestaron en 2021?")
    assert publishes_requested_measure(question, context) is published


@pytest.mark.parametrize(("extra", "operation"), [("text", "count"), ("number", "sum")])
def test_rows_are_counted_when_there_is_nothing_to_sum(extra: str, operation: str) -> None:
    dataset = _dataset("Archivo", columns=(_column("sede", "text"), _column("aforo", extra, 1)))
    intent = resolve_planned_operation(
        IntentExtraction(topic="x", operation="sum"),
        EnumeratedPlanSelection(
            dataset_index=0, operation="count", metrics=(MetricChoice(operation="count"),)
        ),
        question=QuestionReading("¿Cuántas denuncias atendió la red?"),
        context=EnumeratedPlanningContext(candidates=(dataset,)),
    )
    assert intent.operation.value == operation
