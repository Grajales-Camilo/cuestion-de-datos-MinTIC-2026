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
)
from app.agent.query_plan import ColumnDataType, FilterOperator, QueryOperation, ScalarType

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
