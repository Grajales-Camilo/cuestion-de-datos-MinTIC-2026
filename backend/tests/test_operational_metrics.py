"""Reglas de T-703 (pruebas.md §4.4) y contrato HTTP de `/v2/admin/metrics`."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr

import app.main as main
from app.config import Settings
from app.operational_metrics import (
    AdminMetricsResponse,
    CatalogIndexAggregate,
    CohortCounts,
    RunSample,
    aggregate_runs,
    classify_run,
    percentile_95,
)

SIMPLE = RunSample("completed", 10_000, Decimal("0.01"), "modelo-a", 1, 0, 1)
MULTISTEP = replace(SIMPLE, latency_ms=40_000, query_count=2, exploration_count=1)
COHORT = [SIMPLE] * 20 + [MULTISTEP] * 20


def _aggregate(runs=COHORT, counts=None, **changes):
    arguments = {
        "window": timedelta(days=7),
        "runtime": "deterministic",
        "deployment_version": "commit-a",
        **changes,
    }
    return aggregate_runs(runs, counts or CohortCounts(canary_ids_received=1), **arguments)


@pytest.mark.parametrize(
    ("queries", "explorations", "evidence", "expected"),
    [
        (1, 0, 1, "simple"),
        (1, 1, 1, "multistep"),
        (2, 0, 1, "multistep"),
        (1, 0, 2, "multistep"),
        (0, 1, 0, "multistep"),
        (0, 0, 0, "unclassified"),
        (1, 0, 0, "unclassified"),
    ],
)
def test_classification_uses_only_structured_signals(
    queries, explorations, evidence, expected
) -> None:
    run = replace(
        SIMPLE, query_count=queries, exploration_count=explorations, evidence_count=evidence
    )
    assert classify_run(run) == expected


def test_percentile_is_nearest_rank_and_keeps_outliers() -> None:
    assert percentile_95([]) is None
    assert percentile_95([7]) == 7
    assert percentile_95(list(range(1, 21))) == 19
    assert percentile_95([1] * 18 + [900, 900]) == 900


def test_complete_cohort_within_thresholds_passes() -> None:
    result = _aggregate()
    assert (result.verdict, result.verdict_reasons) == ("PASS", [])
    assert (result.simple.sample_size, result.simple.latency_p95_ms) == (20, 10_000)
    assert (result.multistep.sample_size, result.multistep.latency_p95_ms) == (20, 40_000)
    assert (result.cost.sample_size, result.cost.avg_usd) == (40, 0.01)


def test_thresholds_are_inclusive() -> None:
    runs = [replace(SIMPLE, latency_ms=20_000, estimated_cost_usd=Decimal("0.05"))] * 20
    runs += [replace(MULTISTEP, latency_ms=75_000, estimated_cost_usd=Decimal("0.05"))] * 20
    assert _aggregate(runs).verdict == "PASS"


@pytest.mark.parametrize(
    ("simple", "multistep", "reason"),
    [
        ({"latency_ms": 20_001}, {}, "simple_latency_above_threshold"),
        ({}, {"latency_ms": 75_001}, "multistep_latency_above_threshold"),
        ({}, {"estimated_cost_usd": Decimal("0.10")}, "cost_above_threshold"),
    ],
)
def test_each_threshold_breach_fails(simple, multistep, reason) -> None:
    result = _aggregate([replace(SIMPLE, **simple)] * 20 + [replace(MULTISTEP, **multistep)] * 20)
    assert (result.verdict, result.verdict_reasons) == ("FAIL", [reason])


@pytest.mark.parametrize(
    ("runs", "counts", "changes", "reason"),
    [
        (COHORT[1:], None, {}, "simple_sample_below_minimum"),
        (COHORT[:-1], None, {}, "multistep_sample_below_minimum"),
        ([*COHORT, replace(SIMPLE, latency_ms=None)], None, {}, "missing_latency"),
        ([*COHORT, replace(SIMPLE, estimated_cost_usd=None)], None, {}, "missing_cost"),
        ([*COHORT, replace(SIMPLE, llm_model="modelo-b")], None, {}, "multiple_llm_models"),
        (COHORT, CohortCounts(), {}, "canary_ids_not_provided"),
        (COHORT, CohortCounts(canary_ids_received=1, unattributed=1), {}, "unattributed_runs"),
        (COHORT, None, {"runtime": "legacy"}, "runtime_not_deterministic"),
        (COHORT, None, {"deployment_version": None}, "deployment_version_unknown"),
        (COHORT, None, {"window": timedelta(days=6)}, "window_shorter_than_7_days"),
    ],
)
def test_any_gap_is_insufficient_evidence(runs, counts, changes, reason) -> None:
    result = _aggregate(runs, counts, **changes)
    assert (result.verdict, result.verdict_reasons) == ("INSUFFICIENT_EVIDENCE", [reason])


def test_gap_takes_precedence_over_breach_and_reports_both() -> None:
    result = _aggregate([replace(SIMPLE, latency_ms=30_000)] * 20)
    assert result.verdict == "INSUFFICIENT_EVIDENCE"
    assert result.verdict_reasons == [
        "multistep_sample_below_minimum",
        "simple_latency_above_threshold",
    ]


def test_unclassified_and_running_runs_do_not_change_percentiles() -> None:
    unclassified = replace(SIMPLE, latency_ms=99_999, query_count=0, evidence_count=0)
    running = replace(SIMPLE, status="running", latency_ms=None, estimated_cost_usd=None)
    result = _aggregate([*COHORT, unclassified, running])
    assert result.verdict == "PASS"
    assert result.simple.latency_p95_ms == 10_000
    assert result.completeness.unclassified_count == 1
    assert result.completeness.non_terminal_count == 1


def test_empty_cohort_is_insufficient_not_an_error() -> None:
    result = _aggregate([])
    assert result.verdict == "INSUFFICIENT_EVIDENCE"
    assert result.cost.avg_usd is None


def test_deployment_version_prefers_explicit_value_over_render_commit(monkeypatch) -> None:
    def load() -> str | None:
        return Settings(
            _env_file=None, DATABASE_URL="postgresql://u:c@localhost:5432/db"
        ).deployment_version

    monkeypatch.delenv("DEPLOYMENT_VERSION", raising=False)
    monkeypatch.delenv("RENDER_GIT_COMMIT", raising=False)
    assert load() is None
    monkeypatch.setenv("RENDER_GIT_COMMIT", "abc123")
    assert load() == "abc123"
    monkeypatch.setenv("DEPLOYMENT_VERSION", "v2.0.0")
    assert load() == "v2.0.0"


def _response() -> AdminMetricsResponse:
    now = datetime(2027, 1, 8, tzinfo=UTC)
    aggregate = _aggregate()
    return AdminMetricsResponse(
        window_started_at=now - timedelta(days=7),
        window_ended_at=now,
        runtime="deterministic",
        deployment_version="commit-a",
        excluded_eval_count=0,
        excluded_canary_count=1,
        evaluation=None,
        catalog_index=CatalogIndexAggregate(stale_after_days=8, stale_dataset_count=0),
        **vars(aggregate),
    )


async def test_http_contract_requires_token_and_validates_window(monkeypatch) -> None:
    main.app.state.settings = SimpleNamespace(
        admin_token=SecretStr("correct-token"),
        sqlalchemy_database_url="postgresql+psycopg://usuario:clave@localhost:5432/no_db",
        agent_runtime="deterministic",
        deployment_version="commit-a",
        catalog_stale_after_days=8,
    )
    received = {}

    async def collect(_engine, **arguments):
        received.update(arguments)
        return _response()

    monkeypatch.setattr(main, "collect_admin_metrics", collect)
    url = "/v2/admin/metrics"
    headers = {"X-Admin-Token": "correct-token"}
    run_id = "00000000-0000-0000-0000-000000000001"
    async with AsyncClient(transport=ASGITransport(app=main.app), base_url="http://test") as client:
        without_token = await client.get(url)
        invalid_token = await client.get(url, headers={"X-Admin-Token": "wrong-token"})
        too_small = await client.get(url, params={"window_days": 0}, headers=headers)
        too_large = await client.get(url, params={"window_days": 91}, headers=headers)
        bad_id = await client.get(url, params={"exclude_run_id": "x"}, headers=headers)
        assert received == {}
        accepted = await client.get(url, params={"exclude_run_id": run_id}, headers=headers)

    assert [without_token.status_code, invalid_token.status_code] == [401, 401]
    assert [too_small.status_code, too_large.status_code, bad_id.status_code] == [422, 422, 422]
    assert too_small.json()["error"]["message_user"]
    assert accepted.status_code == 200
    assert received["window_days"] == 7
    assert [str(item) for item in received["canary_run_ids"]] == [run_id]
    assert run_id not in accepted.text
    assert accepted.json()["verdict"] == "PASS"
