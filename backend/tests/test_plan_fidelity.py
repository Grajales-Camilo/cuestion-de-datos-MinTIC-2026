"""El runtime respeta el plan que propone el modelo (T-617).

Las reglas deterministas completan lo que el modelo omite; no borran filtros,
no cambian el orden ni el tope, ni convierten sumas en consultas. Todos los
esquemas y preguntas son sintéticos y ajenos a la suite golden.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from app.agent.deterministic_runtime import (
    DeterministicRuntimeDependencies,
    DeterministicToolInfrastructureError,
    ExploredColumnValues,
    ProfiledCandidate,
    run_deterministic_agent,
)
from app.agent.llm_contracts import (
    EnumeratedPlanSelection,
    FilterChoice,
    IntentExtraction,
    MetricChoice,
    SortChoice,
    materialize_query_plan,
)
from app.agent.multiquery_retrieval import MultiQueryRetrievalResult
from app.agent.observed_filters import write_filters_as_observed
from app.agent.plan_completion import (
    _reject_total_for_a_breakdown,
    normalize_contains_value_type,
    normalize_distinct_count,
    normalize_explicit_date_filter,
    normalize_metric_operation,
    normalize_missing_entity_filter,
    normalize_omitted_sort_direction,
    normalize_temporal_literals,
    resolve_planned_operation,
)
from app.agent.plan_validator import (
    ObservedColumn,
    ObservedDatasetSchema,
    column_satisfies_named_output_system,
)
from app.agent.query_plan import (
    ColumnDataType,
    ColumnOption,
    DatasetOption,
    EnumeratedPlanningContext,
)
from app.agent.question_constraints import unconfirmed_years
from app.agent.question_reading import QuestionReading
from app.quality.claim_labels import build_source_warning
from app.tools.explorar_valores import accent_tolerant_like

COLUMNS = {
    "a_o": "number",
    "barco": "text",
    "cantidad": "number",
    "entidad": "text",
    "mes": "number",
    "puerto": "text",
    "tasa_ocupacion": "number",
    "tipo_carga": "text",
}
INDEX = {name: position for position, name in enumerate(COLUMNS)}


class _Executed(Exception):
    def __init__(self, plan) -> None:
        self.plan = plan


def _profile() -> ProfiledCandidate:
    return ProfiledCandidate(
        option=DatasetOption(
            index=0,
            dataset_id="port-0001",
            title="Movimiento portuario",
            publisher="Entidad sintética",
            columns=tuple(
                ColumnOption(
                    index=INDEX[name],
                    field_name=name,
                    display_name=name,
                    data_type=ColumnDataType(kind),
                    pii_risk_level="low",
                )
                for name, kind in COLUMNS.items()
            ),
        ),
        schema=ObservedDatasetSchema(
            dataset_id="port-0001",
            eligibility_status="eligible",
            pii_risk_level="low",
            columns=tuple(
                ObservedColumn(
                    field_name=name, data_type=ColumnDataType(kind), pii_risk_level="low"
                )
                for name, kind in COLUMNS.items()
            ),
        ),
    )


def _candidate(dataset_id: str = "port-0001"):
    from types import SimpleNamespace

    return SimpleNamespace(item=SimpleNamespace(dataset_id=dataset_id, name="Movimiento"))


def _filter(name: str, operator: str, value: str) -> FilterChoice:
    kind = "text" if COLUMNS[name] == "text" else "number"
    return FilterChoice(
        column_index=INDEX[name], operator=operator, value_type=kind, values=(value,)
    )


async def _executed_plan(question, selection, *, intent_operation=None, explore=None, n=1):
    async def extract(_question):
        return IntentExtraction(topic=question, operation=intent_operation or selection.operation)

    async def retrieve(_intent):
        return MultiQueryRetrievalResult(
            queries=("q",), candidates=tuple(_candidate() for _ in range(n))
        )

    async def profile(_dataset_id):
        return _profile()

    async def plan(_intent, _context, _explored, _error):
        return selection

    async def confirm(_profile, current, explored, _budget):
        done = {item.column_index for item in explored}
        target = next(
            item
            for item in current.filters
            if item.value_type == "text" and item.column_index not in done
        )
        return ExploredColumnValues(target.column_index, target.values[0], target.values)

    async def execute(validated):
        raise _Executed(validated)

    async def synthesize(*_args):
        raise AssertionError("no debe sintetizar")

    dependencies = DeterministicRuntimeDependencies(
        extract, retrieve, profile, plan, explore or confirm, execute, synthesize
    )
    with pytest.raises(_Executed) as captured:
        await run_deterministic_agent(question, dependencies=dependencies)
    return captured.value.plan


def _sum(*, by=(), filters=(), order_by=(), limit=100) -> EnumeratedPlanSelection:
    return EnumeratedPlanSelection(
        dataset_index=0,
        operation="sum",
        dimension_column_indexes=tuple(INDEX[name] for name in by),
        metrics=(MetricChoice(operation="sum", column_index=INDEX["cantidad"]),),
        filters=filters,
        order_by=order_by,
        limit=limit,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("question", "limit"),
    [
        ("¿Cuáles son los tres puertos con más carga?", 3),
        ("¿Cuáles son los 7 puertos con mayor carga?", 7),
        ("¿Qué puerto movió más carga?", 1),
    ],
)
async def test_ranking_keeps_the_requested_size(question: str, limit: int) -> None:
    plan = await _executed_plan(question, _sum(by=("puerto",)))
    assert plan.limit == limit
    assert [(item.target_kind, item.direction) for item in plan.order_by] == [("metric", "desc")]


@pytest.mark.asyncio
async def test_sum_with_threshold_is_not_a_ranking_nor_a_lookup() -> None:
    plan = await _executed_plan(
        "¿Cuánta cantidad movieron los barcos con más de 5 contenedores?",
        _sum(filters=(_filter("cantidad", "gt", "5"),)),
    )
    assert plan.operation == "sum"
    assert [(item.field_name, item.operator) for item in plan.filters] == [("cantidad", "gt")]
    assert plan.order_by == () and plan.limit == 100


@pytest.mark.asyncio
async def test_lookup_keeps_filters_columns_and_sort_proposed_by_the_model() -> None:
    selection = EnumeratedPlanSelection(
        dataset_index=0,
        operation="lookup",
        dimension_column_indexes=(INDEX["barco"], INDEX["tasa_ocupacion"]),
        filters=(_filter("tasa_ocupacion", "lt", "40"), _filter("tipo_carga", "eq", "GRANEL")),
        order_by=(SortChoice(target_kind="dimension", target_index=1, direction="asc"),),
        limit=10,
    )
    plan = await _executed_plan("¿Qué barcos con granel tuvieron baja ocupación?", selection)
    names = [item.field_name for item in plan.dimensions]
    assert {"barco", "tasa_ocupacion"} <= set(names)
    assert {item.field_name for item in plan.filters} == {"tasa_ocupacion", "tipo_carga"}
    assert names[plan.order_by[0].target_index] == "tasa_ocupacion"
    assert plan.limit == 10


@pytest.mark.asyncio
async def test_count_intent_lets_the_planner_sum_a_published_quantity() -> None:
    plan = await _executed_plan(
        "¿Cuánta cantidad movió el puerto?", _sum(), intent_operation="count"
    )
    assert plan.operation == "sum"


@pytest.mark.asyncio
async def test_rates_are_never_summed() -> None:
    selection = EnumeratedPlanSelection(
        dataset_index=0,
        operation="sum",
        metrics=(MetricChoice(operation="sum", column_index=INDEX["tasa_ocupacion"]),),
        filters=(_filter("a_o", "eq", "2020"),),
    )
    plan = await _executed_plan("¿Cuál fue la tasa de ocupación en 2020?", selection)
    assert plan.operation == "lookup"
    assert "tasa_ocupacion" in [item.field_name for item in plan.dimensions]


@pytest.mark.asyncio
async def test_latest_record_orders_by_year_then_month() -> None:
    selection = EnumeratedPlanSelection(
        dataset_index=0,
        operation="lookup",
        dimension_column_indexes=(INDEX["mes"], INDEX["cantidad"], INDEX["a_o"]),
    )
    plan = await _executed_plan("¿Cuál es la cantidad del último mes?", selection)
    names = [item.field_name for item in plan.dimensions]
    assert [names[item.target_index] for item in plan.order_by] == ["a_o", "mes"]
    assert plan.limit == 1


@pytest.mark.asyncio
async def test_unavailable_source_tries_the_next_candidate() -> None:
    calls = 0

    async def explore(_profile, current, _explored, _budget):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise DeterministicToolInfrastructureError("SOCRATA_TIMEOUT", "agotó el tiempo")
        target = current.filters[0]
        return ExploredColumnValues(target.column_index, target.values[0], target.values)

    plan = await _executed_plan(
        "¿Cuánta cantidad movió Tumaco?",
        _sum(filters=(_filter("puerto", "eq", "TUMACO"),)),
        explore=explore,
        n=2,
    )
    assert calls == 2 and plan.operation == "sum"


@pytest.mark.asyncio
async def test_unavailable_only_source_reports_the_infrastructure_error() -> None:
    async def explore(*_args):
        raise DeterministicToolInfrastructureError("SOCRATA_ERROR", "caída")

    async def profile(_dataset_id):
        return _profile()

    async def extract(question):
        return IntentExtraction(topic=question, operation="sum")

    async def retrieve(_intent):
        return MultiQueryRetrievalResult(queries=("q",), candidates=(_candidate(),))

    async def plan(*_args):
        return _sum(filters=(_filter("puerto", "eq", "TUMACO"),))

    async def unused(*_args):
        raise AssertionError("no debe invocarse")

    with pytest.raises(DeterministicToolInfrastructureError):
        await run_deterministic_agent(
            "¿Cuánta cantidad movió Tumaco?",
            dependencies=DeterministicRuntimeDependencies(
                extract, retrieve, profile, plan, explore, unused, unused
            ),
        )


def test_every_observed_spelling_of_a_value_is_kept() -> None:
    normalized = write_filters_as_observed(
        _sum(filters=(_filter("puerto", "eq", "Tumaco"),)),
        (ExploredColumnValues(INDEX["puerto"], "Tumaco", ("TUMACO", "Tumaco", "Tumaco Sur")),),
    )
    assert normalized.filters[0].operator == "in"
    assert normalized.filters[0].values == ("TUMACO", "Tumaco")


def test_omitted_filter_is_not_replaced_by_an_arbitrary_value() -> None:
    explored = (ExploredColumnValues(INDEX["puerto"], "Sur", ("Tumaco Sur", "Cartagena Sur")),)
    assert write_filters_as_observed(_sum(), explored).filters == ()


@pytest.mark.parametrize(
    ("question", "direction"),
    [
        ("¿Qué puerto tuvo la tasa más baja?", "asc"),
        ("¿Qué puerto movió menos carga?", "asc"),
        ("¿Qué puerto concentra la carga?", "desc"),
        ("¿Cuántos viajes con más de 5 pasajeros?", None),
        ("¿Cuántos viajes con al menos 5 pasajeros?", None),
        ("¿Cuántos adultos mayores viajaron?", None),
        ("¿Cuál es el dato más reciente?", None),
        ("Ordena los puertos de mayor a menor", None),
    ],
)
def test_superlative_direction(question: str, direction: str | None) -> None:
    assert QuestionReading(question).direction == direction


def test_top_n_requires_a_ranking() -> None:
    assert QuestionReading("¿Cuáles son los cinco puertos con más carga?").top_n == 5
    assert QuestionReading("¿Qué carga movieron los cinco puertos?").top_n is None


@pytest.mark.parametrize(
    ("question", "unsupported"),
    [
        ("¿Cuántos casos hubo exactamente en 2019?", False),
        ("¿Qué proyectos mencionan el futuro?", False),
        ("¿Cuántos casos habrá exactamente en 2031?", True),
        ("¿Cuál es el pronóstico de casos?", True),
    ],
)
def test_only_predictions_are_unsupported(question: str, unsupported: bool) -> None:
    assert QuestionReading(question).is_answerable is not unsupported


def test_dane_code_is_the_territorial_code() -> None:
    def satisfies(system: str, field_name: str) -> bool:
        return column_satisfies_named_output_system(
            system, field_name=field_name, display_name=None
        )

    assert satisfies("DANE", "cod_mpio")
    assert not satisfies("DANE", "codigo_postal")


@pytest.mark.parametrize(("value", "accepted"), [("puerto de tumaco", True), ("tumaco", False)])
def test_contains_grounds_the_entity_only_when_it_names_it_fully(value, accepted) -> None:
    selection = _sum(filters=(_filter("entidad", "contains", value),))

    def materialize():
        return materialize_query_plan(
            selection,
            intent=IntentExtraction(topic="q", operation="sum", entity="Puerto de Tumaco"),
            context=EnumeratedPlanningContext(candidates=(_profile().option,)),
        )

    if accepted:
        assert materialize().filters
    else:
        with pytest.raises(ValueError, match="entidad"):
            materialize()


EVIDENCE = {
    "evidence_id": "e1",
    "dataset_name": "Homicidios",
    "publisher": "Departamento Administrativo Nacional de Estadística",
}


@pytest.mark.parametrize(
    ("question", "best", "reason", "code"),
    [
        ("¿Cuántos casos hubo?", None, None, None),
        ("¿Cuántos casos hubo según sexo?", None, None, None),
        ("¿Cuántos casos hubo según el DANE?", None, None, None),
        ("¿Cuántos casos hubo según el IDEAM?", None, None, "REQUESTED_SOURCE_NOT_CONFIRMED"),
        ("¿Cuántos casos hubo?", "Otra", "SOCRATA_TIMEOUT", "ALTERNATE_SOURCE"),
        ("¿Cuántos casos hubo?", "Otra", "PII_BLOCKED", "ALTERNATE_SOURCE"),
        ("¿Cuántos casos hubo?", "Otra", "EXPLORATION_NO_VALUES", None),
    ],
)
def test_source_warning(question, best, reason, code) -> None:
    warning = build_source_warning(
        question=question, evidence=EVIDENCE, best_match_name=best, rejection_reason=reason
    )
    assert (warning or {}).get("code") == code
    if warning is not None:
        assert warning["claim_id"] is None and warning["evidence_id"] == "e1"
        assert "Homicidios" in warning["message_user"]
    if reason == "PII_BLOCKED":
        assert "«Otra»" not in warning["message_user"]


def test_a_date_written_with_time_keeps_the_time() -> None:
    selection = _lookup_by_date("2024-03-05 14:20:00")
    literal = normalize_temporal_literals(selection).filters[0]
    assert literal.value_type.value == "datetime" and literal.values == ("2024-03-05 14:20:00",)


@pytest.mark.parametrize(
    ("clock", "operators"), [("a las 14:20", ["gte", "lt"]), ("en la tarde", ["eq"])]
)
def test_explicit_clock_time_narrows_a_whole_day_filter(clock, operators) -> None:
    normalized = normalize_explicit_date_filter(
        _lookup_by_date("2024-03-05"),
        question=QuestionReading(f"¿Qué nivel registró la boya el 5 de marzo de 2024 {clock}?"),
        context=DATED_CONTEXT,
    )
    assert [item.operator.value for item in normalized.filters] == operators
    if len(operators) == 2:
        assert normalized.filters[0].values == ("2024-03-05T14:20:00",)


DATED_CONTEXT = EnumeratedPlanningContext(
    candidates=(
        DatasetOption(
            index=0,
            dataset_id="boya-0001",
            title="Niveles",
            publisher="Entidad sintética",
            columns=(
                ColumnOption(
                    index=0,
                    field_name="fecha",
                    display_name="Fecha",
                    data_type="date",
                    pii_risk_level="low",
                ),
            ),
        ),
    )
)


def _lookup_by_date(value: str) -> EnumeratedPlanSelection:
    return EnumeratedPlanSelection(
        dataset_index=0,
        operation="lookup",
        dimension_column_indexes=(0,),
        filters=(
            FilterChoice(column_index=0, operator="eq", value_type="date", values=(value,)),
        ),
    )


def _materialize(filters, *, topic="q", entity):
    return materialize_query_plan(
        _sum(filters=filters),
        intent=IntentExtraction(topic=topic, operation="sum", entity=entity),
        context=EnumeratedPlanningContext(candidates=(_profile().option,)),
    )


def test_word_already_declared_by_the_column_is_not_required_in_the_value() -> None:
    assert _materialize((_filter("puerto", "contains", "Tumaco"),), entity="puerto Tumaco").filters
    with pytest.raises(ValueError, match="entidad"):
        _materialize((_filter("barco", "contains", "Tumaco"),), entity="puerto Tumaco")


@pytest.mark.parametrize(("code", "accepted"), [("82", True), ("83", False)])
def test_entity_code_written_in_the_question_identifies_it(code, accepted) -> None:
    option = DatasetOption(
        index=0,
        dataset_id="code-0001",
        title="Empresas",
        publisher="Entidad sintética",
        columns=(
            ColumnOption(
                index=0,
                field_name="id_empresa",
                display_name="Id empresa",
                data_type="number",
                pii_risk_level="low",
            ),
        ),
    )
    selection = EnumeratedPlanSelection(
        dataset_index=0,
        operation="lookup",
        dimension_column_indexes=(0,),
        filters=(FilterChoice(column_index=0, operator="eq", value_type="number", values=(code,)),),
    )

    def materialize():
        return materialize_query_plan(
            selection,
            intent=IntentExtraction(
                topic="¿Qué registro tiene la empresa 82, NAVIERA DEL SUR?",
                operation="lookup",
                entity="NAVIERA DEL SUR",
            ),
            context=EnumeratedPlanningContext(candidates=(option,)),
        )

    if accepted:
        assert materialize().filters
    else:
        with pytest.raises(ValueError, match="entidad"):
            materialize()


def test_omitted_entity_filter_is_added_but_never_replaces_another() -> None:
    context = EnumeratedPlanningContext(candidates=(_profile().option,))
    intent = IntentExtraction(topic="q", operation="sum", entity="Naviera del Sur")

    def values(*filters):
        completed = normalize_missing_entity_filter(
            _sum(filters=filters), intent=intent, context=context
        )
        return [(item.column_index, item.values[0]) for item in completed.filters]

    assert values() == [(INDEX["entidad"], "Naviera del Sur")]
    assert values(_filter("entidad", "eq", "Otra")) == [(INDEX["entidad"], "Otra")]
    assert values(_filter("barco", "eq", "Naviera Sur")) == [(INDEX["barco"], "Naviera Sur")]


@pytest.mark.parametrize(
    ("question", "dimensions"),
    [
        ("¿Cuántos barcos distintos atracaron?", (INDEX["barco"],)),
        ("¿Cuántos barcos atracaron?", ()),
    ],
)
def test_distinct_count_groups_by_the_counted_element(question, dimensions) -> None:
    selection = EnumeratedPlanSelection(
        dataset_index=0, operation="count", metrics=(MetricChoice(operation="count"),)
    )
    normalized = normalize_distinct_count(
        selection,
        question=QuestionReading(question),
        context=EnumeratedPlanningContext(candidates=(_profile().option,)),
    )
    assert normalized.dimension_column_indexes == dimensions


def test_like_pattern_finds_names_stored_without_accents() -> None:
    assert accent_tolerant_like("Astillero Marítimo Ltda.") == "Astillero Mar_timo Ltda"
    assert accent_tolerant_like("50%_o'") == "50\\%\\_o''"


@pytest.mark.parametrize(
    ("question", "warned"),
    [
        ("¿Qué código tiene Tumaco en el registro ABC?", True),
        ("¿Qué código tiene Tumaco en las estadísticas portuarias marítimas de 2024?", True),
        ("¿Cuántos casos hay en el registro de homicidios de 2024?", False),
    ],
)
def test_requested_record_is_confirmed_against_the_source(question, warned) -> None:
    warning = build_source_warning(
        question=question, evidence=EVIDENCE, best_match_name=None, rejection_reason=None
    )
    assert (warning is not None) is warned


@pytest.mark.asyncio
async def test_ineligible_source_is_discarded_before_asking_the_model() -> None:
    profiles = iter(
        (
            replace(
                _profile(),
                schema=_profile().schema.model_copy(update={"eligibility_status": "ineligible"}),
            ),
            _profile(),
        )
    )
    planned = 0

    async def extract(question):
        return IntentExtraction(topic=question, operation="sum")

    async def retrieve(_intent):
        return MultiQueryRetrievalResult(queries=("q",), candidates=(_candidate(), _candidate()))

    async def profile(_dataset_id):
        return next(profiles)

    async def plan(*_args):
        nonlocal planned
        planned += 1
        return _sum()

    async def execute(validated):
        raise _Executed(validated)

    async def unused(*_args):
        raise AssertionError("no debe invocarse")

    with pytest.raises(_Executed):
        await run_deterministic_agent(
            "¿Cuánta cantidad se movió?",
            dependencies=DeterministicRuntimeDependencies(
                extract, retrieve, profile, plan, unused, execute, unused
            ),
        )
    assert planned == 1


def test_legal_form_is_not_required_to_name_a_company() -> None:
    assert _materialize((_filter("entidad", "contains", "Naviera"),), entity="NAVIERA S.A. E.S.P.")
    with pytest.raises(ValueError, match="entidad"):
        _materialize((_filter("entidad", "contains", "Sur"),), entity="NAVIERA DEL SUR S.A.S.")


@pytest.mark.parametrize(
    ("question", "operation"),
    [
        ("¿Cuántos atraques hubo en Tumaco?", "count"),
        ("¿Qué atraques hubo en Tumaco?", "lookup"),
    ],
)
def test_planner_may_count_when_the_question_asks_how_many(question, operation) -> None:
    resolved = resolve_planned_operation(
        IntentExtraction(topic=question, operation="lookup"),
        EnumeratedPlanSelection(
            dataset_index=0, operation="count", metrics=(MetricChoice(operation="count"),)
        ),
        question=QuestionReading(question),
        context=DATED_CONTEXT,
    )
    assert resolved.operation == operation


@pytest.mark.parametrize(
    ("question", "allowed"),
    [
        ("¿Cómo se compone la carga por tipo?", False),
        ("¿Cuántos barcos hay?", True),
        ("¿Hay muchos barcos?", True),
    ],
)
def test_a_grand_total_does_not_answer_a_breakdown(question, allowed) -> None:
    selection = EnumeratedPlanSelection(
        dataset_index=0, operation="count", metrics=(MetricChoice(operation="count"),)
    )
    if allowed:
        _reject_total_for_a_breakdown(selection, QuestionReading(question))
    else:
        with pytest.raises(ValueError, match="conteo"):
            _reject_total_for_a_breakdown(selection, QuestionReading(question))


@pytest.mark.parametrize(
    ("question", "proposed", "expected"),
    [
        ("¿Qué puerto tuvo la mayor carga?", {}, "desc"),
        ("¿Qué puerto tuvo la menor carga?", {}, "asc"),
        ("¿Qué puerto tuvo la mayor carga?", {"direction": "asc"}, "asc"),
        ("¿Cuánta carga movió cada puerto?", {}, "asc"),
    ],
)
def test_omitted_sort_direction_follows_the_question(question, proposed, expected) -> None:
    order = SortChoice.model_validate({"target_kind": "metric", "target_index": 0, **proposed})
    selection = normalize_omitted_sort_direction(
        _sum(by=("puerto",), order_by=(order,)), question=QuestionReading(question)
    )
    assert selection.order_by[0].direction.value == expected


def test_a_topic_in_lowercase_is_not_added_as_an_entity() -> None:
    completed = normalize_missing_entity_filter(
        _sum(),
        intent=IntentExtraction(
            topic="¿Qué carga movió el comercio exterior?",
            operation="sum",
            entity="Comercio exterior",
        ),
        context=EnumeratedPlanningContext(candidates=(_profile().option,)),
    )
    assert completed.filters == ()


@pytest.mark.parametrize(("proposed", "expected"), [((1,), (0,)), ((2,), (2,)), ((), (0,))])
def test_distinct_count_prefers_the_code_over_a_repeated_name(proposed, expected) -> None:
    columns = tuple(
        ColumnOption(
            index=index,
            field_name=name,
            display_name=name,
            data_type=ColumnDataType.TEXT,
            pii_risk_level="low",
        )
        for index, name in enumerate(("id_barco", "nombre_barco", "puerto"))
    )
    option = _profile().option.model_copy(update={"columns": columns})
    normalized = normalize_distinct_count(
        EnumeratedPlanSelection(
            dataset_index=0,
            operation="count",
            dimension_column_indexes=proposed,
            metrics=(MetricChoice(operation="count"),),
        ),
        question=QuestionReading("¿Cuántos barcos distintos atracaron?"),
        context=EnumeratedPlanningContext(candidates=(option,)),
    )
    assert normalized.dimension_column_indexes == expected


@pytest.mark.parametrize(("soql", "noted"), [("SELECT x", True), ("WHERE a = 2023", False)])
def test_source_warning_says_when_the_year_is_not_confirmed(soql, noted) -> None:
    warning = build_source_warning(
        question="¿Cuántos homicidios hubo en 2023?",
        evidence={**EVIDENCE, "soql_query": soql, "rows": [{"n": 1}]},
        best_match_name="Otra",
        rejection_reason="CLAIMS_REJECTED",
        unconfirmed_years=unconfirmed_years(
            QuestionReading("¿Cuántos homicidios hubo en 2023?"),
            dataset_name="",
            soql=soql,
            rows=[{"n": 1}],
        ),
    )
    assert ("no permite confirmar" in warning["message_user"]) is noted


@pytest.mark.parametrize("label", ["max", "sum"])
@pytest.mark.parametrize(("grouped", "expected"), [((0,), "sum"), ((), "max")])
def test_the_largest_total_is_a_ranked_sum(label, grouped, expected) -> None:
    """La intención dice `max`; agrupar y sumar es la lectura que propone el plan."""

    selection = normalize_metric_operation(
        EnumeratedPlanSelection(
            dataset_index=0,
            operation=label,
            dimension_column_indexes=grouped,
            metrics=(MetricChoice(operation="sum", column_index=0),),
        )
    )
    question = "¿Qué puerto sumó más toneladas?"
    resolved = resolve_planned_operation(
        IntentExtraction(topic=question, operation="max"),
        selection,
        question=QuestionReading(question),
        context=DATED_CONTEXT,
    )
    assert selection.operation == "sum"
    assert resolved.operation == expected


@pytest.mark.parametrize(("intended", "expected"), [("avg", "lookup"), ("sum", "sum")])
def test_planner_may_read_an_average_the_source_already_publishes(intended, expected) -> None:
    question = "¿Cuál fue el calado promedio del muelle?"
    resolved = resolve_planned_operation(
        IntentExtraction(topic=question, operation=intended),
        EnumeratedPlanSelection(
            dataset_index=0, operation="lookup", dimension_column_indexes=(0,)
        ),
        question=QuestionReading(question),
        context=DATED_CONTEXT,
    )
    assert resolved.operation == expected


def test_contains_always_compares_text() -> None:
    selection = EnumeratedPlanSelection(
        dataset_index=0,
        operation="lookup",
        dimension_column_indexes=(0,),
        filters=(
            FilterChoice(column_index=0, operator="contains", value_type="number", values=("15",)),
            FilterChoice(column_index=0, operator="eq", value_type="number", values=("15",)),
        ),
    )
    types = [item.value_type for item in normalize_contains_value_type(selection).filters]
    assert types == ["text", "number"]
