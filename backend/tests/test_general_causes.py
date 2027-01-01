"""Causas generales de fallo del agente (T-617): búsqueda, conteos, filtros, periodo y texto.

Esquemas, valores y preguntas sintéticos, ajenos a las suites de evaluación.
"""

from __future__ import annotations

import uuid
from dataclasses import replace

import pytest

from app.agent.deterministic_dependencies import _CachedQueryEmbeddings
from app.agent.deterministic_graph import SupervisorBudgets
from app.agent.deterministic_runtime import (
    DeterministicRuntimeDependencies,
    DeterministicToolInfrastructureError,
    ExploredColumnValues,
    ProfiledCandidate,
    run_deterministic_agent,
    topical_candidate_index,
)
from app.agent.llm_contracts import (
    EnumeratedPlanSelection,
    FilterChoice,
    IntentExtraction,
    MetricChoice,
)
from app.agent.multiquery_retrieval import (
    MultiQueryRetrievalResult,
    RetrievedCandidate,
    retrieve_candidates_multiquery,
)
from app.agent.observed_filters import write_filters_as_observed
from app.agent.plan_completion import (
    _direct_quantity_column,
    resolve_planned_operation,
)
from app.agent.plan_validator import ObservedColumn, ObservedDatasetSchema
from app.agent.query_plan import (
    ColumnDataType,
    ColumnOption,
    DatasetOption,
    EnumeratedPlanningContext,
    QueryOperation,
)
from app.agent.question_constraints import names_a_topic_value, unconfirmed_years
from app.agent.question_reading import QuestionReading
from app.catalog.search import CatalogSearchSummary
from app.quality.claim_labels import (
    build_source_warning,
    humanize_field_name,
    intent_relevance_tokens,
)
from app.quality.grounded_synthesis import (
    AllowedGroundedFacts,
    complete_grounded_synthesis_plan,
    render_grounded_synthesis,
)
from tests.test_grounded_synthesis_renderer import EVIDENCE_ID, RUN_ID, plan, textual_fact
from tests.test_multiquery_retrieval import _intent, _item

# --- Búsqueda ---------------------------------------------------------------


async def test_queryable_sources_keep_a_place_among_blocked_ones() -> None:
    async def searcher(query: str, k: int) -> CatalogSearchSummary:
        blocked = [_item(f"blocked-{i:02d}", 0.9 - i / 1000, eligible=False) for i in range(k)]
        return CatalogSearchSummary(query=query, results=blocked)

    async def eligible_searcher(query: str, k: int) -> CatalogSearchSummary:
        return CatalogSearchSummary(query=query, results=[_item("usable", 0.7)][:k])

    before = await retrieve_candidates_multiquery(_intent(), searcher=searcher)
    assert all(item.item.eligibility_status != "eligible" for item in before.candidates)

    after = await retrieve_candidates_multiquery(
        _intent(), searcher=searcher, eligible_searcher=eligible_searcher
    )
    assert len(after.candidates) == 10
    assert after.candidates[0].item.dataset_id == "usable"
    assert after.candidates[0].reserved
    assert topical_candidate_index(after, 0) == 1


async def test_a_source_found_by_the_general_search_is_not_reserved() -> None:
    async def searcher(query: str, k: int) -> CatalogSearchSummary:
        return CatalogSearchSummary(query=query, results=[_item("usable", 0.7)])

    result = await retrieve_candidates_multiquery(
        _intent(), searcher=searcher, eligible_searcher=searcher
    )
    assert [item.reserved for item in result.candidates] == [False]
    assert topical_candidate_index(result, 0) == 0


async def test_both_searches_share_one_embedding() -> None:
    class Client:
        calls = 0

        async def aembed_query(self, _text, **_options):
            self.calls += 1
            return [1.0]

    client = Client()
    cached = _CachedQueryEmbeddings(client)
    for text in ("a", "a", "b"):
        await cached.aembed_query(text, task_type="RETRIEVAL_QUERY")
    assert client.calls == 2


# --- Contar filas o leer cantidades -----------------------------------------


def _context(*columns: tuple[str, str, tuple[str, ...]]) -> EnumeratedPlanningContext:
    return EnumeratedPlanningContext(
        candidates=(
            DatasetOption(
                index=0,
                dataset_id="sint-0001",
                title="Fuente",
                publisher="Publicador",
                columns=tuple(
                    ColumnOption(
                        index=index,
                        field_name=name,
                        display_name=name,
                        data_type=ColumnDataType(kind),
                        pii_risk_level="low",
                        sample_values=samples,
                    )
                    for index, (name, kind, samples) in enumerate(columns)
                ),
            ),
        )
    )


@pytest.mark.parametrize(
    ("question", "columns", "expected"),
    [
        # Una cifra guardada como texto también es una cifra; un código no.
        (
            "¿Cuántas becas de maestría tiene la universidad?",
            [("no_maestria", "text", ("0", "61")), ("no_maestria_virtual", "text", ("3",))],
            "no_maestria",
        ),
        ("¿Cuántas becas entregó?", [("becas", "text", ("007", "012"))], None),
        ("¿Cuántas becas entregó?", [("becas", "text", ("Sí", "No"))], None),
        ("¿Cuántas becas entregó?", [("becas", "text", ())], None),
        # Un código numérico no es la cantidad de lo que identifica.
        ("¿Cuántas zonas postales tiene Sucre?", [("zona_postal", "number", ())], None),
        # Lo que sigue al lugar o al verbo no nombra lo contado.
        (
            "¿Cuántos parques hubo en Sucre en las jornadas de 2021?",
            [("cantidad_jornadas", "number", ())],
            None,
        ),
        # "de" no es un concepto compartido.
        ("¿Cuántos puntos de agua hay?", [("no_de_fallas", "number", ())], None),
        ("¿Cuántos visitantes hubo?", [("numvisitantes", "number", ())], "numvisitantes"),
    ],
)
def test_the_requested_quantity_is_the_column_that_names_it(question, columns, expected) -> None:
    column = _direct_quantity_column(question=QuestionReading(question), context=_context(*columns))
    assert (column and column.field_name) == expected


@pytest.mark.parametrize(
    ("question", "expected"),
    [("¿Cuánto se invirtió?", "sum"), ("¿Cuántos contratos hubo?", "count")],
)
def test_an_amount_is_never_a_row_count(question, expected) -> None:
    resolved = resolve_planned_operation(
        IntentExtraction(topic="contratos", operation="count"),
        EnumeratedPlanSelection(
            dataset_index=0,
            operation="sum",
            metrics=(MetricChoice(operation="sum", column_index=0),),
        ),
        question=QuestionReading(question),
        context=_context(("monto", "number", ())),
    )
    assert resolved.operation is QueryOperation(expected)


# --- Filtros parciales ------------------------------------------------------


def _contains(value: str) -> EnumeratedPlanSelection:
    return EnumeratedPlanSelection(
        dataset_index=0,
        operation="count",
        metrics=(MetricChoice(operation="count"),),
        filters=(
            FilterChoice(column_index=0, operator="contains", value_type="text", values=(value,)),
        ),
    )


@pytest.mark.parametrize(
    ("needle", "observed", "truncated", "operator", "values"),
    [
        ("COOPSUR", ("COOPSUR - CAJA", "COOPSURESTE - CAJA"), False, "eq", ("COOPSUR - CAJA",)),
        (
            "Coopsur",
            ("COOPSUR A", "COOPSUR B", "COOPSURESTE"),
            False,
            "in",
            ("COOPSUR A", "COOPSUR B"),
        ),
        # Todos lo nombran completo, o ninguno: el texto parcial es deliberado.
        ("COOPSUR", ("COOPSUR A", "COOPSUR B"), False, "contains", ("COOPSUR",)),
        ("bibliotec", ("Biblioteca", "Bibliotecario"), False, "contains", ("bibliotec",)),
        # Con una lista incompleta no se sabe qué quedaría por fuera.
        ("COOPSUR", ("COOPSUR A", "COOPSURESTE"), True, "contains", ("COOPSUR",)),
        # Errata de la fuente en un nombre largo.
        (
            "Instituto Nacional de Bibliotecas",
            ("Instituto Nacioanl de Bibliotecas", "Instituto Nacional de Museos"),
            False,
            "eq",
            ("Instituto Nacioanl de Bibliotecas",),
        ),
        ("Sucre", ("Sucra",), False, "contains", ("Sucre",)),
    ],
)
def test_partial_filters_keep_only_the_named_entity(
    needle, observed, truncated, operator, values
) -> None:
    explored = ExploredColumnValues(0, needle, observed, truncated=truncated)
    found = write_filters_as_observed(_contains(needle), (explored,)).filters[0]
    assert (found.operator.value, found.values) == (operator, values)


async def _run(selection, explore, *, budgets=None, reserved=False, question="¿Cuántas sedes hay?"):
    context = _context(("caja", "text", ()), ("sede", "text", ()))
    option = context.candidates[0]
    profile = ProfiledCandidate(
        option=option,
        schema=ObservedDatasetSchema(
            dataset_id=option.dataset_id,
            eligibility_status="eligible",
            pii_risk_level="low",
            columns=tuple(
                ObservedColumn(
                    field_name=item.field_name, data_type=item.data_type, pii_risk_level="low"
                )
                for item in option.columns
            ),
        ),
    )
    executed, plans = [], []

    class Done(Exception):
        pass

    async def extract(_question):
        return IntentExtraction(topic="sedes", operation="count")

    async def retrieve(_intent):
        item = replace(_item("sint-0001", 0.7), name="Fuente")
        return MultiQueryRetrievalResult(
            queries=("q",), candidates=(RetrievedCandidate(item, 1.0, ("q",), 0, reserved),)
        )

    async def load(_dataset_id):
        return profile

    async def propose(*_args):
        plans.append(1)
        return selection

    async def execute(validated):
        executed.append([(f.operator.value, f.values[0].value) for f in validated.filters])
        raise Done

    async def synthesize(*_args):
        raise AssertionError("no debe redactar")

    try:
        await run_deterministic_agent(
            question,
            dependencies=DeterministicRuntimeDependencies(
                extract, retrieve, load, propose, explore, execute, synthesize
            ),
            budgets=budgets or SupervisorBudgets(),
        )
    except Done:
        pass
    return executed, len(plans)


async def test_a_confirmed_partial_filter_does_not_cost_another_plan() -> None:
    async def explore(*_args):
        return ExploredColumnValues(0, "COOPSUR", ("COOPSUR - CAJA", "COOPSURESTE"))

    assert await _run(_contains("COOPSUR"), explore) == ([[("eq", "COOPSUR - CAJA")]], 1)


async def test_a_partial_filter_survives_when_it_cannot_be_confirmed() -> None:
    async def explore(*_args):
        raise DeterministicToolInfrastructureError("SOCRATA_TIMEOUT", "tardó")

    assert await _run(_contains("COOPSUR"), explore) == ([[("contains", "COOPSUR")]], 1)


async def test_partial_filters_do_not_need_exploration_budget() -> None:
    async def explore(*_args):
        raise AssertionError("no queda saldo")

    budgets = SupervisorBudgets(max_explorations=0)
    executed, _ = await _run(_contains("COOPSUR"), explore, budgets=budgets)
    assert executed == [[("contains", "COOPSUR")]]


# --- Tema de una fuente que entró por el cupo --------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [("Ballena Jorobada", True), ("Valle Alto", False), ("Ballena", False), ("Oso Polar", False)],
)
def test_only_a_specific_value_proves_the_topic(value, expected) -> None:
    question = "¿Cuántos avistamientos de ballena jorobada hubo en Valle Alto?"
    intent = IntentExtraction(topic=question, operation="count", territory="Valle Alto")
    columns = _context(("especie", "text", ())).candidates[0].columns
    found = names_a_topic_value(
        QuestionReading(question), intent=intent, columns=columns, observed=[(0, (value,))]
    )
    assert found is expected


# --- Periodo ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("question", "title", "soql", "rows", "expected"),
    [
        ("¿Cuántas sedes hubo en 2021?", "Sedes", "SELECT count(*)", [], ("2021",)),
        ("¿Cuántas sedes hubo en 2021?", "Sedes 2021", "SELECT count(*)", [], ()),
        ("¿Cuántas sedes hubo en 2021?", "Sedes", "WHERE anio = 2021", [], ()),
        ("¿Cuántas sedes hubo en 2021?", "Sedes", "SELECT x", [{"corte": "2021-05"}], ()),
        ("¿Cuántas sedes hay en la fuente observada al 3 de mayo de 2021?", "Sedes", "S", [], ()),
    ],
)
def test_years_the_source_cannot_confirm(question, title, soql, rows, expected) -> None:
    reading = QuestionReading(question)
    assert unconfirmed_years(reading, dataset_name=title, soql=soql, rows=rows) == expected


def test_an_unconfirmed_period_is_told_even_if_the_source_is_the_best_match() -> None:
    options = {
        "question": "¿Cuántas sedes hubo en 2021?",
        "evidence": {
            "dataset_name": "Sedes",
            "publisher": "P",
            "soql_query": "S",
            "evidence_id": "e",
        },
        "best_match_name": None,
        "rejection_reason": None,
    }
    assert build_source_warning(**options) is None
    warning = build_source_warning(**options, unconfirmed_years=("2021",))
    assert warning["code"] == "PERIOD_NOT_CONFIRMED"
    assert warning["claim_id"] is None
    assert "2021" in warning["message_user"]


# --- Texto de la respuesta ---------------------------------------------------


@pytest.mark.parametrize(
    ("field", "label"),
    [
        ("tasa_de_reprobaci_n", "Tasa de reprobación"),
        ("a_o", "Año"),
        ("c_digo_municipio", "Código municipio"),
        # Sin lectura única, el nombre queda como lo publica la fuente.
        ("t_rmino", "T rmino"),
        ("plan_n", "Plan n"),
    ],
)
def test_labels_recover_the_letter_socrata_dropped(field, label) -> None:
    assert humanize_field_name(field) == label


def _fact(label: str, value: str, *, row: int = 0):
    fact = textual_fact(fact_id=uuid.uuid4(), source_row_indexes=(row,))
    return fact.model_copy(
        update={"label": label, "label_status": "verified", "display_value": value}
    )


def _complete(question: str, cited, *others) -> str:
    allowed = AllowedGroundedFacts(run_id=RUN_ID, facts=(cited, *others))
    assert cited.evidence_id == EVIDENCE_ID
    proposed = plan(
        template="fact_statement", refs=[{"fact_kind": "textual", "id": str(cited.id)}]
    )
    completed = complete_grounded_synthesis_plan(
        proposed, allowed, requested_tokens=intent_relevance_tokens(question, ())
    )
    return render_grounded_synthesis(completed, allowed)


def test_the_answer_includes_every_requested_field_that_was_read() -> None:
    question = "¿Qué director y qué estado tiene el museo Aurora?"
    answer = _complete(
        question,
        _fact("Estado", "Abierto"),
        _fact("Director museo", "Dirección colegiada"),
        _fact("Horario", "Diurno"),
        _fact("Museo", "AURORA"),
    )
    assert answer == "Estado: Abierto. Además, Director museo: Dirección colegiada."


def test_the_answer_does_not_mix_in_another_record() -> None:
    answer = _complete(
        "¿Qué director y qué estado tiene el museo?",
        _fact("Estado", "Abierto"),
        _fact("Director", "Otra persona jurídica", row=1),
    )
    assert answer == "Estado: Abierto."
