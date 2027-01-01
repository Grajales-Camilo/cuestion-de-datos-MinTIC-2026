"""La consulta conserva el lugar, el periodo y la entidad de la pregunta (T-617).

Esquemas y preguntas sintéticos, ajenos a las suites de evaluación.
"""

from __future__ import annotations

import pytest

from app.agent.deterministic_graph import SupervisorBudgets
from app.agent.deterministic_runtime import (
    DeterministicRuntimeDependencies,
    ExploredColumnValues,
    ProfiledCandidate,
    run_deterministic_agent,
)
from app.agent.llm_contracts import (
    EnumeratedPlanSelection,
    FilterChoice,
    IntentExtraction,
    MetricChoice,
)
from app.agent.multiquery_retrieval import MultiQueryRetrievalResult
from app.agent.plan_validator import ObservedColumn, ObservedDatasetSchema
from app.agent.query_plan import ColumnDataType, ColumnOption, DatasetOption
from app.agent.question_constraints import omitted_constraints, restore_dropped_filters
from app.agent.question_reading import QuestionReading

COLUMNS = {
    "a_o": "number",
    "departamento": "text",
    "entidad": "text",
    "mes": "text",
    "municipio": "text",
    "tipo": "text",
}
INDEX = {name: position for position, name in enumerate(COLUMNS)}


def _dataset(title: str = "Bibliotecas", columns: dict[str, str] = COLUMNS) -> DatasetOption:
    return DatasetOption(
        index=0,
        dataset_id="bibl-0001",
        title=title,
        publisher="Publicador",
        columns=tuple(
            ColumnOption(
                index=position,
                field_name=name,
                display_name=name,
                data_type=ColumnDataType(kind),
                pii_risk_level="low",
            )
            for position, (name, kind) in enumerate(columns.items())
        ),
    )


def _filter(name: str, value: str) -> FilterChoice:
    kind = "number" if COLUMNS[name] == "number" else "text"
    return FilterChoice(column_index=INDEX[name], operator="eq", value_type=kind, values=(value,))


def _count(*filters: FilterChoice) -> EnumeratedPlanSelection:
    return EnumeratedPlanSelection(
        dataset_index=0,
        operation="count",
        metrics=(MetricChoice(operation="count"),),
        filters=filters,
        limit=100,
    )


QUESTION = "¿Cuántas bibliotecas rurales abrieron en Sucre, Santander, en mayo de 2021?"
INTENT = IntentExtraction(
    topic="bibliotecas",
    operation="count",
    territory="Sucre, Santander",
    period="mayo de 2021",
)


@pytest.mark.parametrize(
    ("filters", "missing"),
    [
        ((), ("lugar", "periodo")),
        ((("municipio", "SUCRE"), ("a_o", "2021"), ("mes", "Mayo")), ()),
        # El departamento no responde por el municipio.
        ((("departamento", "SANTANDER"), ("a_o", "2021"), ("mes", "Mayo")), ("lugar",)),
        ((("municipio", "SUCRE"), ("mes", "Mayo")), ("periodo",)),
        ((("municipio", "SUCRE"), ("a_o", "2021")), ("mes",)),
        # Un valor de otra columna no nombra el lugar.
        ((("tipo", "Comunitaria"), ("a_o", "2021"), ("mes", "Mayo")), ("lugar",)),
    ],
)
def test_place_and_period_must_be_filtered(filters, missing) -> None:
    found = omitted_constraints(
        _count(*(_filter(*item) for item in filters)),
        question=QuestionReading(QUESTION),
        intent=INTENT,
        dataset=_dataset(),
    )
    assert len(found) == len(missing)
    assert all(kind in text for kind, text in zip(missing, found, strict=True))


@pytest.mark.parametrize(
    ("question", "territory", "period", "title"),
    [
        ("¿Cuántas bibliotecas hay en Sucre?", "Sucre", None, "Bibliotecas de Sucre"),
        ("¿Cuántas bibliotecas hay en Colombia?", "Colombia", None, "Bibliotecas"),
        ("¿Cuántas bibliotecas hubo en 2021?", None, "2021", "Bibliotecas 2021"),
        # El corte de la fuente no es un periodo pedido.
        (
            "¿Cuántas bibliotecas hay en la fuente observada al 3 de mayo de 2021?",
            None,
            "3 de mayo de 2021",
            "Bibliotecas",
        ),
        # Lo que el modelo supone sin que la pregunta lo diga no obliga a nada.
        ("¿Cuántas bibliotecas hay?", "Sucre", "2021", "Bibliotecas"),
    ],
)
def test_nothing_is_missing_when_the_source_already_covers_it(
    question, territory, period, title
) -> None:
    intent = IntentExtraction(
        topic="bibliotecas", operation="count", territory=territory, period=period
    )
    assert not omitted_constraints(
        _count(), question=QuestionReading(question), intent=intent, dataset=_dataset(title)
    )


def test_coverage_range_in_the_title_is_not_the_requested_year() -> None:
    intent = IntentExtraction(topic="bibliotecas", operation="count", period="2021")
    assert omitted_constraints(
        _count(),
        question=QuestionReading("¿Cuántas bibliotecas hubo en 2021?"),
        intent=intent,
        dataset=_dataset("Bibliotecas 2018 - 2021"),
    )


def test_an_entity_stored_under_another_name_is_accepted() -> None:
    question = "¿Cuántas bibliotecas tiene el SENA?"
    intent = IntentExtraction(topic="bibliotecas", operation="count", entity="SENA")
    options = {"question": QuestionReading(question), "intent": intent, "dataset": _dataset()}
    full_name = _filter("entidad", "Servicio Nacional de Aprendizaje")
    assert not omitted_constraints(_count(full_name), **options)
    assert omitted_constraints(_count(), **options)


def test_filters_proposed_before_exploring_are_kept() -> None:
    place, year = _filter("municipio", "SUCRE"), _filter("a_o", "2021")
    invented = _filter("tipo", "Comunitaria")
    restored = restore_dropped_filters(
        _count(place),
        (place, year, invented),
        question=QuestionReading(QUESTION),
        dataset=_dataset(),
    )
    assert restored.filters == (place, year)


async def _run(plans: list[EnumeratedPlanSelection]):
    """Corre el agente con dobles; ``plans`` son las respuestas del modelo."""

    dataset = _dataset()
    profile = ProfiledCandidate(
        option=dataset,
        schema=ObservedDatasetSchema(
            dataset_id=dataset.dataset_id,
            eligibility_status="eligible",
            pii_risk_level="low",
            columns=tuple(
                ObservedColumn(
                    field_name=column.field_name,
                    data_type=column.data_type,
                    pii_risk_level="low",
                )
                for column in dataset.columns
            ),
        ),
    )
    executed, errors, calls = [], [], iter(plans)

    class Done(Exception):
        pass

    class Item:
        dataset_id = dataset.dataset_id

    class Candidate:
        item = Item()

    async def extract(_question):
        return INTENT

    async def retrieve(_intent):
        return MultiQueryRetrievalResult(queries=("q",), candidates=(Candidate(),))

    async def load(_dataset_id):
        return profile

    async def plan(_intent, _context, _explored, error):
        errors.append(error)
        return next(calls, plans[-1])

    async def explore(_profile, selection, explored, _budget):
        done = {item.column_index for item in explored}
        pending = next(
            item
            for item in selection.filters
            if item.value_type.value == "text" and item.column_index not in done
        )
        return ExploredColumnValues(
            column_index=pending.column_index,
            search_term=pending.values[0],
            values=pending.values,
            tool_calls=1,
        )

    async def execute(validated):
        executed.append({item.field_name for item in validated.filters})
        raise Done

    async def synthesize(*_args):
        raise AssertionError("no debe redactar")

    dependencies = DeterministicRuntimeDependencies(
        extract, retrieve, load, plan, explore, execute, synthesize
    )
    result = None
    try:
        result = await run_deterministic_agent(
            QUESTION, dependencies=dependencies, budgets=SupervisorBudgets(max_llm_calls=10)
        )
    except Done:
        pass
    return result, executed, errors


async def test_runtime_keeps_every_filter_after_exploring() -> None:
    place = _filter("municipio", "SUCRE")
    complete = _count(place, _filter("a_o", "2021"), _filter("mes", "Mayo"))
    _, executed, _ = await _run([complete, _count(place)])
    assert executed == [{"municipio", "a_o", "mes"}]


async def test_runtime_repairs_a_plan_without_the_requested_filters() -> None:
    complete = _count(_filter("municipio", "SUCRE"), _filter("a_o", "2021"), _filter("mes", "Mayo"))
    _, executed, errors = await _run([_count(), complete])
    assert executed == [{"municipio", "a_o", "mes"}]
    assert "Sucre" in str(errors[1])


async def test_runtime_abstains_instead_of_answering_for_the_whole_table() -> None:
    result, executed, _ = await _run([_count()])
    assert result.status == "abstained"
    assert not executed
