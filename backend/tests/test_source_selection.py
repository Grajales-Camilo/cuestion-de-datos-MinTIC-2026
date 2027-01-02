"""Elección de fuentes y formas de salida del modelo. Dobles sintéticos, sin red."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import UUID

import pytest
from langchain_google_genai._function_utils import convert_to_genai_function_declarations

import app.agent.deterministic_dependencies as dependencies_module
from app.agent.deterministic_dependencies import (
    MAX_RUN_COST_USD,
    RuntimeLLMUsage,
    build_real_runtime_dependencies,
)
from app.agent.deterministic_graph import (
    CandidateProgress,
    CandidateStatus,
    StopReason,
    SupervisorSnapshot,
    decide_next_transition,
)
from app.agent.deterministic_runtime import topical_candidate_index
from app.agent.llm_contracts import (
    EnumeratedPlanSelection,
    FilterChoice,
    IntentExtraction,
    SourceChoice,
    SynthesisOutline,
)
from app.agent.multiquery_retrieval import MultiQueryRetrievalResult, RetrievedCandidate
from app.agent.plan_completion import complete_filter_types
from app.agent.query_plan import (
    ColumnDataType,
    ColumnOption,
    DatasetOption,
    EnumeratedPlanningContext,
    FilterOperator,
    PiiRiskLevel,
    QueryOperation,
    ScalarType,
)
from app.agent.source_selection import (
    MAX_PER_SERIES,
    is_administrative_inventory,
    keep_chosen_sources,
    source_cards,
    spread_candidates,
)
from app.catalog.search import CatalogSearchItem, CatalogSearchSummary
from app.llm.factory import LLMProviderError
from app.quality.grounded_facts import GroundedSynthesisClosing, GroundedSynthesisConnector
from app.quality.grounded_synthesis import (
    AllowedGroundedFacts,
    AllowedQuantitativeFact,
    GroundedSynthesisValidationError,
    build_grounded_synthesis_plan,
    validate_grounded_synthesis_plan,
)
from tests.test_llm_factory import settings

RUN_ID = UUID(int=1)


def _item(dataset_id: str, name: str, **changes: object) -> CatalogSearchItem:
    values: dict[str, object] = {
        "dataset_id": dataset_id,
        "name": name,
        "publisher": "Entidad",
        "official_publisher_id": None,
        "publisher_verification_status": "verified",
        "pii_risk_level": "low",
        "eligibility_status": "eligible",
        "eligibility_reasons": [],
        "similarity": 0.7,
        "row_count": None,
        "data_updated_at": None,
        "latest_observed_cutoff_at": None,
        "metadata_synced_at": datetime(2027, 1, 1, tzinfo=UTC),
        "index_stale": False,
        "columns_preview": [],
    }
    return CatalogSearchItem(**{**values, **changes})  # type: ignore[arg-type]


def _candidate(dataset_id: str, name: str = "Fuente", **changes: object) -> RetrievedCandidate:
    return RetrievedCandidate(_item(dataset_id, name, **changes), 1.0, ("q",), 0)


def _ids(candidates) -> list[str]:
    return [candidate.item.dataset_id for candidate in candidates]


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Registro de Activos de Información 2024", True),
        ("Índice de Información Clasificada y Reservada", True),
        ("Esquema de Publicación de Información", True),
        ("Tablas de Retención Documental", True),
        ("Activos de las cooperativas", False),
        ("Datos abiertos de contratación", False),
        ("Información sobre reservas de agua", False),
    ],
)
def test_administrative_inventories_are_recognized_by_name(name: str, expected: bool) -> None:
    assert is_administrative_inventory(name) is expected


def test_inventories_and_repeated_series_go_last_without_being_dropped() -> None:
    columns = {"columns_all": ["clase", "area"]}
    ranked = [
        _candidate("inve-0001", "Registro de activos de información"),
        *(_candidate(f"seri-000{index}", f"Cultivo {index}", **columns) for index in range(5)),
        _candidate("otra-0001", "Precios", columns_all=["precio"]),
    ]

    spread = _ids(spread_candidates(ranked, question="¿Cuánta área es apta?"))

    assert spread[:MAX_PER_SERIES] == ["seri-0000", "seri-0001", "seri-0002"]
    assert spread[MAX_PER_SERIES:] == ["otra-0001", "seri-0003", "seri-0004", "inve-0001"]


def test_an_inventory_keeps_its_place_when_the_question_asks_for_it() -> None:
    ranked = [_candidate("inve-0001", "Registro de activos de información"), _candidate("a-1")]
    spread = spread_candidates(ranked, question="¿Cuántos activos de información publica?")
    assert _ids(spread) == ["inve-0001", "a-1"]


def test_cards_show_scope_and_do_not_repeat_columns() -> None:
    cards = source_cards(
        [
            _candidate("a-1", "Homicidios", description="Casos en Cali", columns_all=["anio"]),
            _candidate("a-2", "Hurtos", description="Hurtos", columns_all=["anio"]),
        ]
    )
    assert cards[0] == {
        "index": 0,
        "title": "Homicidios",
        "publisher": "Entidad",
        "about": "Casos en Cali",
        "columns": ["anio"],
    }
    assert cards[1]["same_columns_as"] == 0
    assert "about" not in cards[1]


def test_choice_keeps_only_listed_sources_in_order() -> None:
    compared = tuple(_candidate(f"a-{index}") for index in range(5))
    retrieval = MultiQueryRetrievalResult(("q",), compared)

    chosen = keep_chosen_sources(
        retrieval, compared, SourceChoice(source_indexes=(3, 99, 1, 3, 0, 2))
    )

    assert _ids(chosen.candidates) == ["a-3", "a-1", "a-0"]
    assert [item.first_choice for item in chosen.candidates] == [True, False, False]


def test_a_better_source_that_cannot_be_queried_stays_visible() -> None:
    blocked = _candidate("bloq-0001", eligibility_status="blocked")
    compared = (_candidate("a-1"),)
    chosen = keep_chosen_sources(
        MultiQueryRetrievalResult(("q",), (blocked, *compared)),
        compared,
        SourceChoice(source_indexes=(0,)),
    )
    assert _ids(chosen.candidates) == ["bloq-0001", "a-1"]
    # La elegida no se juzga como repliegue aunque vaya segunda.
    assert topical_candidate_index(chosen, 1) == 0
    assert topical_candidate_index(chosen, None) is None


def test_choice_without_any_listed_source_is_an_error_and_empty_is_not() -> None:
    compared = (_candidate("a-1"),)
    retrieval = MultiQueryRetrievalResult(("q",), compared)
    with pytest.raises(ValueError, match="no están en la lista"):
        keep_chosen_sources(retrieval, compared, SourceChoice(source_indexes=(7,)))
    assert keep_chosen_sources(retrieval, compared, SourceChoice()).candidates == ()


def _dependencies(monkeypatch, respond, usage: RuntimeLLMUsage | None = None):
    """Fábrica real con el modelo y la búsqueda sustituidos."""

    async def invoke(_model, schema, messages, *, settings, usage):
        del settings, usage
        return respond(schema, json.loads(messages[-1].content))

    async def search(_engine, *, query, k, eligible_only, **_kwargs):
        del k, eligible_only
        results = [_item("aaaa-0001", "Obras"), _item("bbbb-0002", "Homicidios")]
        return CatalogSearchSummary(query=query, results=results)

    monkeypatch.setattr(dependencies_module, "_model", lambda *_args, **_kwargs: object())
    monkeypatch.setattr(dependencies_module, "_invoke", invoke)
    monkeypatch.setattr(dependencies_module, "search_catalog", search)
    return build_real_runtime_dependencies(
        settings=settings(DETERMINISTIC_TEXTUAL_FACTS_ENABLED=True),
        engine=object(),  # type: ignore[arg-type]
        http_client=object(),  # type: ignore[arg-type]
        embedding_client=object(),  # type: ignore[arg-type]
        usage=usage or RuntimeLLMUsage(),
    )


_INTENT = IntentExtraction(topic="¿Cuántos homicidios hubo?", operation=QueryOperation.COUNT)


@pytest.mark.asyncio
async def test_retrieval_reviews_only_the_chosen_sources_and_counts_the_call(monkeypatch) -> None:
    def respond(schema, payload):
        assert schema is SourceChoice
        wanted = [card["index"] for card in payload["sources"] if card["title"] == "Homicidios"]
        return SourceChoice(source_indexes=tuple(wanted))

    result = await _dependencies(monkeypatch, respond).retrieve(_INTENT)

    assert _ids(result.candidates) == ["bbbb-0002"]
    assert result.llm_calls == 1


@pytest.mark.asyncio
async def test_retrieval_keeps_the_search_order_when_the_choice_fails(monkeypatch) -> None:
    def respond(_schema, _payload):
        raise LLMProviderError("sin servicio")

    result = await _dependencies(monkeypatch, respond).retrieve(_INTENT)

    assert set(_ids(result.candidates)) == {"aaaa-0001", "bbbb-0002"}
    assert result.llm_calls == 1


def _fact(index: int, *, evidence: int = 1) -> AllowedQuantitativeFact:
    return AllowedQuantitativeFact(
        id=UUID(int=100 + index),
        run_id=RUN_ID,
        evidence_id=UUID(int=evidence),
        dataset_id="aaaa-0001",
        source_row_indexes=(index,),
        columns=("total",),
        source_hash=f"sha256:{index:064x}",
        quality_classification="alta",
        claim=f"Total {index}",
        display_value=str(index),
        label="Total",
        label_status="verified",
    )


@pytest.mark.asyncio
async def test_synthesis_sees_facts_by_position_without_internal_identifiers(monkeypatch) -> None:
    seen: list[str] = []

    def respond(schema, payload):
        assert schema is SynthesisOutline
        seen.append(json.dumps(payload))
        return SynthesisOutline.model_validate({"points": [{"facts": [1]}]})

    allowed = AllowedGroundedFacts(run_id=RUN_ID, facts=(_fact(0), _fact(1)))
    plan = await _dependencies(monkeypatch, respond).plan_synthesis(_INTENT, allowed)

    assert plan.segments[0].fact_refs[0].id == allowed.facts[1].id
    assert "sha256" not in seen[0]
    assert str(RUN_ID) not in seen[0]


def test_outline_becomes_a_valid_plan_whatever_its_grouping() -> None:
    facts = (_fact(0), _fact(1), _fact(2), _fact(3, evidence=2), _fact(4))
    allowed = AllowedGroundedFacts(run_id=RUN_ID, facts=facts)
    ademas = GroundedSynthesisConnector.ADEMAS

    def templates(*points: tuple[int, ...]) -> list[str]:
        plan = build_grounded_synthesis_plan(
            [(point, ademas) for point in points], GroundedSynthesisClosing.SIN_CIERRE, facts
        )
        validate_grounded_synthesis_plan(plan, allowed)
        return [segment.template.value for segment in plan.segments]

    assert templates((0, 1)) == ["comparison_pair"]
    assert templates((0, 3)) == ["fact_statement"] * 2  # evidencias distintas
    assert templates((0, 1, 2)) == ["fact_statement"] * 3
    assert templates((0,), (0, 1)) == ["fact_statement"] * 2  # sin repetir hechos
    with pytest.raises(GroundedSynthesisValidationError, match="no está en la lista"):
        templates((9,))


@pytest.mark.parametrize(
    ("written", "read"),
    [("STRING", None), ("str", None), ("TEXT", ScalarType.TEXT), ("Number", ScalarType.NUMBER)],
)
def test_filter_type_names_are_read_without_repeating_the_call(written, read) -> None:
    choice = FilterChoice.model_validate(
        {"column_index": 0, "operator": "eq", "value_type": written, "values": ["5"]}
    )
    assert choice.value_type is read


def test_filter_without_type_takes_it_from_its_column() -> None:
    kinds = (ColumnDataType.NUMBER, ColumnDataType.TEXT, ColumnDataType.DATE)
    context = EnumeratedPlanningContext(
        candidates=(
            DatasetOption(
                index=0,
                dataset_id="aaaa-0001",
                title="Fuente",
                publisher="Entidad",
                columns=tuple(
                    ColumnOption(
                        index=index,
                        field_name=f"c{index}",
                        display_name=f"c{index}",
                        data_type=kind,
                        pii_risk_level=PiiRiskLevel.LOW,
                    )
                    for index, kind in enumerate(kinds)
                ),
            ),
        )
    )
    filters = [FilterChoice(column_index=i, operator="eq", values=("1",)) for i in range(3)]
    filters.append(FilterChoice(column_index=0, operator=FilterOperator.IS_NULL))
    plan = EnumeratedPlanSelection(dataset_index=0, operation="count", filters=tuple(filters))

    typed = [item.value_type for item in complete_filter_types(plan, context).filters]

    assert typed == [ScalarType.NUMBER, ScalarType.TEXT, ScalarType.DATE, None]


def test_empty_lookup_metric_is_ignored_but_a_sum_without_column_is_not() -> None:
    base = {"dataset_index": 0, "dimension_column_indexes": [1]}
    plan = EnumeratedPlanSelection.model_validate(
        {**base, "operation": "lookup", "metrics": [{"operation": "lookup", "column_index": None}]}
    )
    assert plan.metrics == ()
    with pytest.raises(ValueError, match="sum requiere column_index"):
        EnumeratedPlanSelection.model_validate(
            {**base, "operation": "sum", "metrics": [{"operation": "sum"}]}
        )


def test_run_stops_planning_when_the_cost_limit_is_reached(monkeypatch) -> None:
    usage = RuntimeLLMUsage()
    dependencies = _dependencies(monkeypatch, lambda *_args: None, usage)
    assert dependencies.cost_exhausted() is False
    usage.estimated_cost_usd = MAX_RUN_COST_USD
    assert dependencies.cost_exhausted() is True

    snapshot = SupervisorSnapshot(
        candidates=(CandidateProgress(dataset_index=0, status=CandidateStatus.PROFILED),),
        current_candidate_index=0,
        schema_available=True,
        cost_exhausted=True,
    )
    assert decide_next_transition(snapshot).stop_reason is StopReason.LLM_BUDGET_EXCEEDED


def test_gemini_receives_plain_integer_lists() -> None:
    choice, outline = convert_to_genai_function_declarations(
        [SourceChoice, SynthesisOutline]
    ).function_declarations
    assert choice.parameters.properties["source_indexes"].items.type_.name == "INTEGER"
    point = outline.parameters.properties["points"].items
    assert point.type_.name == "OBJECT"
    assert point.properties["facts"].items.type_.name == "INTEGER"


MANY_COLUMNS = [f"a{index}" for index in range(12)]


def test_card_shows_first_the_columns_the_question_names() -> None:
    source = _candidate("aaaa-0001", columns_all=[*MANY_COLUMNS, "buses_atendidos", "zona"])
    (card,) = source_cards([source], question="¿Cuántos buses atendieron en cada zona?")
    assert card["columns"][:2] == ["buses_atendidos", "zona"]
    assert len(card["columns"]) == 10
    assert source_cards([source])[0]["columns"] == MANY_COLUMNS[:10]


def test_source_publishing_the_requested_column_goes_first_or_fills_an_empty_choice() -> None:
    compared = (
        _candidate("aaaa-0001", columns_all=["precio_promedio_publicado"]),
        _candidate("bbbb-0002", columns_all=["buses_atendidos", "zona"]),
    )
    retrieval = MultiQueryRetrievalResult(candidates=compared, queries=("q",))

    def chosen(question: str, *indexes: int) -> list[str]:
        choice = SourceChoice(source_indexes=indexes)
        return _ids(keep_chosen_sources(retrieval, compared, choice, question=question).candidates)

    asked = "¿Cuántos buses atendieron?"
    assert chosen(asked, 0, 1) == ["bbbb-0002", "aaaa-0001"]
    assert chosen(asked) == ["bbbb-0002"]
    assert chosen("¿Por qué no atendieron los buses?") == []
    assert chosen("¿Cuántos autos hay con precio promedio?") == []
