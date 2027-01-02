from __future__ import annotations

from decimal import Decimal

import pytest

from app.agent.deterministic_pipeline import ExecutionMetadata, execute_validated_plan
from app.agent.plan_validator import (
    ValidatedDimension,
    ValidatedFilter,
    ValidatedMetric,
    ValidatedQueryPlan,
    ValidatedScalar,
    ValidatedSort,
)
from app.agent.query_plan import (
    ColumnDataType,
    FilterOperator,
    QueryOperation,
    ScalarType,
    SortDirection,
    SortTargetKind,
)

# Descripción publicada por el MEN para `desercion` en `ji8i-4anb`.
DESCRIPTION = "Tasa de deserción intra - anual del sector oficial"


def _filter(name: str, operator: FilterOperator, *values: str) -> ValidatedFilter:
    return ValidatedFilter(
        field_name=name,
        data_type=ColumnDataType.TEXT,
        operator=operator,
        values=tuple(ValidatedScalar(type=ScalarType.TEXT, value=value) for value in values),
    )


def _year(operator: FilterOperator, *values: str) -> ValidatedFilter:
    return ValidatedFilter(
        field_name="ano",
        data_type=ColumnDataType.INTEGER,
        operator=operator,
        values=tuple(ValidatedScalar(type=ScalarType.INTEGER, value=value) for value in values),
    )


async def _claims(
    *filters: ValidatedFilter,
    rows: list[dict],
    operation: QueryOperation = QueryOperation.AVG,
    dimensions: tuple[str, ...] = (),
    texts: dict | None = None,
):
    lookup = operation is QueryOperation.LOOKUP
    plan = ValidatedQueryPlan(
        source_plan_hash="h",
        dataset_id="ji8i-4anb",
        operation=operation,
        dimensions=tuple(
            ValidatedDimension(field_name=name, data_type=ColumnDataType.NUMBER)
            for name in dimensions
        ),
        metrics=(
            ()
            if lookup
            else (
                ValidatedMetric(
                    operation=operation,
                    field_name=None if operation is QueryOperation.COUNT else "desercion",
                    data_type=ColumnDataType.NUMBER,
                ),
            )
        ),
        filters=filters,
        order_by=(),
        limit=100,
        include_group_count=False,
        purpose="avg: deserción",
    )

    async def executor(payload: dict) -> dict:
        return {
            "ok": True,
            "canonical_soql": payload["soql"],
            "rows": rows,
            "source_url": "https://example.test/resource/ji8i-4anb.json",
        }

    result = await execute_validated_plan(
        plan,
        executor=executor,
        metadata=ExecutionMetadata(
            dataset_name="Educación",
            publisher="MEN",
            dataset_pii_risk_level="low",
            dataset_eligibility_status="eligible",
            column_texts=texts if texts is not None else {"desercion": (DESCRIPTION, "DESERCIÓN")},
        ),
    )
    return result.claims.claims


ANTIOQUIA = _filter("departamento", FilterOperator.EQ, "Antioquia")
AVERAGE = [{"metric_avg_1": "3.9660000000000000"}]


async def test_average_reads_as_a_sentence_with_a_rounded_figure() -> None:
    (claim,) = await _claims(ANTIOQUIA, _year(FilterOperator.BETWEEN, "2018", "2022"), rows=AVERAGE)
    assert claim.display_value == "3,97"
    assert claim.raw_value == Decimal("3.966")
    assert claim.presentation is not None
    assert claim.presentation.lead == (
        f"Entre 2018 y 2022, el promedio de «{DESCRIPTION}» en Antioquia fue de "
    )
    assert claim.presentation.as_dict() == {
        "lead": claim.presentation.lead,
        "indicator": f"{DESCRIPTION} (promedio)",
        "conditions": [
            {"label": "Departamento", "value": "Antioquia"},
            {"label": "Periodo", "value": "2018 a 2022"},
        ],
    }


async def test_two_bounds_say_the_same_period_as_between() -> None:
    (claim,) = await _claims(
        _year(FilterOperator.GTE, "2018"), _year(FilterOperator.LTE, "2022"), rows=AVERAGE
    )
    assert claim.presentation.lead.startswith("Entre 2018 y 2022, ")


@pytest.mark.parametrize(
    "condition",
    [
        _filter("sector", FilterOperator.NE, "Oficial"),
        _filter("sector", FilterOperator.CONTAINS, "Ofi"),
        _year(FilterOperator.GT, "2018"),
        _year(FilterOperator.GTE, "2018"),
    ],
)
async def test_a_condition_it_cannot_write_leaves_no_sentence(condition) -> None:
    (claim,) = await _claims(ANTIOQUIA, condition, rows=AVERAGE)
    assert claim.presentation is None
    assert claim.display_value == "3,97"


async def test_each_group_gets_its_own_territory() -> None:
    claims = await _claims(
        _year(FilterOperator.EQ, "2022"),
        dimensions=("departamento",),
        rows=[
            {"dim_1": "Antioquia", "metric_avg_1": "4.1"},
            {"dim_1": "Caldas", "metric_avg_1": "3"},
        ],
    )
    assert [c.presentation.lead.split("» ")[1] for c in claims] == [
        "en Antioquia fue de ",
        "en Caldas fue de ",
    ]
    assert [c.display_value for c in claims] == ["4,1", "3"]


async def test_count_and_place_order() -> None:
    (claim,) = await _claims(
        ANTIOQUIA,
        _filter("municipio", FilterOperator.EQ, "Medellín"),
        _filter("sector", FilterOperator.EQ, "Oficial"),
        operation=QueryOperation.COUNT,
        rows=[{"metric_count_1": "12"}],
    )
    assert claim.presentation.lead == (
        "El número de registros en Medellín, Antioquia con sector «Oficial» fue de "
    )


async def test_lookup_needs_one_record_and_something_that_identifies_it() -> None:
    row = {"dim_1": "18.42"}
    lookup = {"operation": QueryOperation.LOOKUP, "dimensions": ("desercion",)}
    (one,) = await _claims(ANTIOQUIA, rows=[row], **lookup)
    assert one.presentation.lead == f"El valor de «{DESCRIPTION}» en Antioquia fue de "
    (unfiltered,) = await _claims(rows=[row], **lookup)
    assert unfiltered.presentation is None
    several = await _claims(ANTIOQUIA, rows=[row, {"dim_1": "7.5"}], **lookup)
    assert [c.presentation for c in several] == [None, None]


async def test_published_text_with_figures_is_not_used_as_the_name() -> None:
    (claim,) = await _claims(
        ANTIOQUIA,
        rows=AVERAGE,
        texts={"desercion": ("Tasa para niños de 5 a 16 años", "Deserción")},
    )
    assert claim.presentation.indicator == "Deserción (promedio)"


async def test_lookup_of_a_year_and_a_rate_describes_only_the_rate() -> None:
    """Forma de la consulta real de Salamina (2019), con la columna `municipios`."""

    year, rate = await _claims(
        _filter("municipios", FilterOperator.EQ, "Salamina"),
        _year(FilterOperator.EQ, "2019"),
        operation=QueryOperation.LOOKUP,
        dimensions=("ano", "desercion"),
        rows=[{"dim_1": "2019", "dim_2": "4.22"}],
    )
    # El cliente reconoce el año repetido por esta igualdad (api-rest.md §4d).
    assert (year.display_value, year.presentation) == ("2019", None)
    assert rate.display_value == "4,22"
    assert rate.presentation.lead == f"En 2019, el valor de «{DESCRIPTION}» en Salamina fue de "
    assert rate.presentation.conditions == (("Municipios", "Salamina"), ("Periodo", "2019"))


@pytest.mark.parametrize(
    ("name", "value", "expected"),
    [
        ("nombre_del_departamento", "Magdalena", "en Magdalena"),
        ("municipio_residencia", "Salamina", "con municipio residencia «Salamina»"),
        ("municipio", "47675", "con municipio «47675»"),
    ],
)
async def test_only_a_plain_place_name_reads_as_a_place(name, value, expected) -> None:
    (claim,) = await _claims(_filter(name, FilterOperator.EQ, value), rows=AVERAGE)
    assert claim.presentation.lead == f"El promedio de «{DESCRIPTION}» {expected} fue de "


async def _latest_claims(probe, *, direction: SortDirection = SortDirection.DESC):
    first = {"dim_1": "2024", "dim_2": "2.17"}
    plan = ValidatedQueryPlan(
        source_plan_hash="h",
        dataset_id="aaaa-0001",
        operation=QueryOperation.LOOKUP,
        dimensions=(
            ValidatedDimension(field_name="ano", data_type=ColumnDataType.NUMBER),
            ValidatedDimension(field_name="desercion", data_type=ColumnDataType.NUMBER),
        ),
        metrics=(),
        filters=(_filter("municipio", FilterOperator.EQ, "Salamina"),),
        order_by=(
            ValidatedSort(
                target_kind=SortTargetKind.DIMENSION, target_index=0, direction=direction
            ),
        ),
        limit=1,
        include_group_count=False,
        purpose="lookup: deserción",
    )
    queries: list[str] = []

    async def executor(payload: dict) -> dict:
        queries.append(payload["soql"])
        if payload["soql"].endswith("limit 2"):
            if isinstance(probe, Exception):
                raise probe
            return {"ok": True, "rows": [first, *probe]}
        return {"ok": True, "canonical_soql": payload["soql"], "rows": [first]}

    result = await execute_validated_plan(
        plan,
        executor=executor,
        metadata=ExecutionMetadata(
            dataset_name="Educación",
            publisher="Entidad",
            dataset_pii_risk_level="low",
            dataset_eligibility_status="eligible",
            column_texts={"desercion": (None, "Tasa de deserción")},
        ),
    )
    assert result.evidence_draft.canonical_soql.endswith("limit 1")
    assert result.evidence_draft.row_count == 1
    return {claim.display_value: claim.presentation for claim in result.claims.claims}, queries


@pytest.mark.parametrize("probe", [[], [{"dim_1": "2023", "dim_2": "3.1"}]])
async def test_sole_latest_record_names_its_year(probe: list[dict]) -> None:
    claims, _queries = await _latest_claims(probe)
    (sentence,) = [item for item in claims.values() if item is not None]
    assert sentence.lead == "En 2024, el valor de «Tasa de deserción» en Salamina fue de "


@pytest.mark.parametrize(
    "probe", [[{"dim_1": "2024", "dim_2": "5.3"}], RuntimeError("sin respuesta")]
)
async def test_latest_record_without_proven_uniqueness_has_no_sentence(probe) -> None:
    claims, _queries = await _latest_claims(probe)
    assert len(claims) == 2
    assert set(claims.values()) == {None}


async def test_oldest_record_is_not_probed() -> None:
    claims, queries = await _latest_claims([], direction=SortDirection.ASC)
    assert set(claims.values()) == {None}
    assert len(queries) == 1


@pytest.mark.parametrize(
    ("description", "indicator"),
    [
        # Con la descripción completa se pasa del largo permitido.
        ("Tasa de deserción en media. " + "Proporción de grupos " * 8, "Tasa de deserción en media"),
        ("Es la deserción en media. " + "Proporción de alumnos " * 9, "DESERCIÓN_MEDIA"),
        ("Proporción de alumnos. " + "Se mide cada año " * 9, "DESERCIÓN_MEDIA"),
    ],
)
async def test_first_sentence_names_a_column_with_a_long_description(
    description: str, indicator: str
) -> None:
    (claim,) = await _claims(
        ANTIOQUIA, rows=AVERAGE, texts={"desercion": (description, "DESERCIÓN_MEDIA")}
    )
    assert claim.presentation is not None
    assert claim.presentation.indicator == f"{indicator} (promedio)"
