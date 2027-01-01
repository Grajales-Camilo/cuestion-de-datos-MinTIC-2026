from __future__ import annotations

from decimal import Decimal

import pytest

from app.agent.deterministic_pipeline import ExecutionMetadata, execute_validated_plan
from app.agent.plan_validator import ValidatedMetric, ValidatedQueryPlan
from app.agent.query_plan import ColumnDataType, QueryOperation
from app.quality.claims import average_rounding


@pytest.mark.parametrize(
    ("raw", "decimals"),
    [("3.9660000000000000", 2), ("3", 0), ("3.50", 1), ("0.00123456", 4), ("1250.5", 1), ("0", 0)],
)
def test_average_rounding(raw: str, decimals: int) -> None:
    assert average_rounding(Decimal(raw)) == decimals


@pytest.mark.parametrize(
    ("operation", "display"),
    [(QueryOperation.AVG, "3,97"), (QueryOperation.SUM, "3,9660000000000000")],
)
async def test_only_averages_are_rounded_and_the_raw_value_survives(
    operation: QueryOperation, display: str
) -> None:
    plan = ValidatedQueryPlan(
        source_plan_hash="h",
        dataset_id="ji8i-4anb",
        operation=operation,
        dimensions=(),
        metrics=(
            ValidatedMetric(
                operation=operation, field_name="desercion", data_type=ColumnDataType.NUMBER
            ),
        ),
        filters=(),
        order_by=(),
        limit=100,
        include_group_count=False,
        purpose="deserción",
    )

    async def executor(payload: dict) -> dict:
        return {
            "ok": True,
            "canonical_soql": payload["soql"],
            "rows": [{f"metric_{operation.value}_1": "3.9660000000000000"}],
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
        ),
    )
    (claim,) = result.claims.claims
    assert claim.display_value == display
    assert claim.raw_value == Decimal("3.966")
