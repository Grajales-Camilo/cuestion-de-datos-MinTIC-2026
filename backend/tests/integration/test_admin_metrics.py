"""Integración T-703 de `/v2/admin/metrics` contra PostgreSQL real."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.agent.durability import delete_run_with_metrics
from app.agent.worker_lease import register_worker_instance
from app.config import normalize_database_url_for_sqlalchemy
from app.db.models import (
    AgentRun,
    AgentRunEvent,
    CatalogDataset,
    EvalRun,
    EvalSuite,
    EvidenceResult,
)
from app.operational_metrics import collect_admin_metrics

pytestmark = pytest.mark.integration

NOW = datetime(2027, 1, 20, 12, tzinfo=UTC)
PRIVATE_TEXT = "pregunta-privada-que-no-debe-salir"
DATASET_ID = "aaaa-0001"


@pytest.fixture
async def engine(isolated_database_url):
    engine = create_async_engine(
        normalize_database_url_for_sqlalchemy(isolated_database_url), pool_pre_ping=True
    )
    async with async_sessionmaker(engine)() as session, session.begin():
        session.add(
            CatalogDataset(
                id=DATASET_ID, name="Fuente", metadata_synced_at=NOW - timedelta(days=30)
            )
        )
    yield engine
    await engine.dispose()


async def _worker(engine, started_at, *, version="commit-b", runtime="deterministic") -> str:
    worker_id = await register_worker_instance(
        engine, 120, deployment_version=version, agent_runtime=runtime
    )
    async with engine.begin() as connection:
        await connection.execute(
            text("UPDATE worker_instances SET started_at = :started_at WHERE id = :id"),
            {"started_at": started_at, "id": worker_id},
        )
    return worker_id


async def _run(engine, worker_id, *, multistep=False, created_at=None, **values) -> uuid.UUID:
    run_id = uuid.uuid4()
    created_at = created_at or NOW - timedelta(days=1)
    async with async_sessionmaker(engine)() as session, session.begin():
        session.add(
            AgentRun(
                **{
                    "id": run_id,
                    "question": PRIVATE_TEXT,
                    "status": "completed",
                    "worker_instance_id": worker_id,
                    "run_access_token_hash": "x" * 64,
                    "run_access_token_expires_at": created_at + timedelta(days=90),
                    "retention_class": "user",
                    "llm_model": "modelo-a",
                    "latency_ms": 30_000 if multistep else 5_000,
                    "estimated_cost_usd": Decimal("0.01"),
                    "created_at": created_at,
                    **values,
                }
            )
        )
        await session.flush()
        # El primer paso lleva un uso parcial: solo cuenta el último.
        final = {"queries": 2 if multistep else 1, "explorations": 1 if multistep else 0}
        for seq, usage in enumerate([{"queries": 0, "explorations": 0}, final, None], start=1):
            session.add(
                AgentRunEvent(
                    run_id=run_id,
                    seq=seq,
                    event_type="step",
                    payload={"detail": {"usage": usage} if usage else {}},
                    created_at=created_at,
                )
            )
        session.add(
            EvidenceResult(
                run_id=run_id,
                dataset_id=DATASET_ID,
                soql_query="SELECT 1",
                executed_at=created_at,
                source_url="https://www.datos.gov.co",
                rows=[{"valor": PRIVATE_TEXT}],
                citation={},
            )
        )
    return run_id


async def _collect(engine, **changes):
    arguments = {
        "now": NOW,
        "window_days": 7,
        "runtime": "deterministic",
        "deployment_version": "commit-b",
        "canary_run_ids": [uuid.uuid4()],
        "catalog_stale_after_days": 8,
        **changes,
    }
    return await collect_admin_metrics(engine, **arguments)


async def test_cohort_excludes_eval_canary_and_other_versions(engine) -> None:
    old = await _worker(engine, NOW - timedelta(days=20), version="commit-a")
    current = await _worker(engine, NOW - timedelta(days=10))
    for _ in range(20):
        await _run(engine, current)
        await _run(engine, current, multistep=True)
    slow = {"latency_ms": 500_000, "estimated_cost_usd": Decimal("9")}
    canary = await _run(engine, current, **slow)
    await _run(engine, current, retention_class="eval", **slow)
    await _run(engine, old, **slow)
    await _run(engine, current, created_at=NOW - timedelta(days=8), **slow)

    result = await _collect(engine, canary_run_ids=[canary])

    assert (result.verdict, result.verdict_reasons) == ("PASS", [])
    assert (result.simple.sample_size, result.simple.latency_p95_ms) == (20, 5_000)
    assert (result.multistep.sample_size, result.multistep.latency_p95_ms) == (20, 30_000)
    assert (result.cost.sample_size, result.cost.avg_usd) == (40, 0.01)
    assert (result.excluded_eval_count, result.excluded_canary_count) == (1, 1)
    assert result.completeness.excluded_other_version_count == 1
    assert result.window_started_at == NOW - timedelta(days=7)
    assert result.catalog_index.stale_dataset_count == 1
    assert result.evaluation is None
    body = result.model_dump_json()
    assert PRIVATE_TEXT not in body
    assert str(canary) not in body


async def test_window_is_cut_by_a_deployment_but_not_by_a_restart(engine) -> None:
    await _worker(engine, NOW - timedelta(days=30))
    await _worker(engine, NOW - timedelta(days=12), runtime="legacy")
    await _worker(engine, NOW - timedelta(days=9))
    await _worker(engine, NOW - timedelta(days=2))

    whole = await _collect(engine, window_days=30)
    assert whole.window_started_at == NOW - timedelta(days=9)
    assert "window_shorter_than_7_days" not in whole.verdict_reasons

    await _worker(engine, NOW - timedelta(days=1), version="commit-c")
    await _worker(engine, NOW - timedelta(hours=12))
    cut = await _collect(engine, window_days=30)
    assert cut.window_started_at == NOW - timedelta(hours=12)
    assert "window_shorter_than_7_days" in cut.verdict_reasons


async def test_missing_data_and_deleted_runs_are_reported(engine) -> None:
    current = await _worker(engine, NOW - timedelta(days=10))
    await _run(engine, current, status="failed", latency_ms=None, estimated_cost_usd=None)
    await _run(engine, None)
    deleted = await _run(engine, current)
    await delete_run_with_metrics(
        engine, deleted, deletion_reason="user_requested", retention_hash_salt="s" * 32
    )
    async with engine.begin() as connection:
        await connection.execute(
            text("UPDATE technical_metrics SET deleted_at = :at"), {"at": NOW - timedelta(hours=1)}
        )

    result = await _collect(engine)

    assert result.verdict == "INSUFFICIENT_EVIDENCE"
    assert {"missing_latency", "missing_cost", "unattributed_runs"} <= set(result.verdict_reasons)
    assert result.completeness.terminal_status_counts == {"failed": 1}
    assert result.completeness.unattributed_count == 1
    assert result.completeness.deleted_user_runs_count == 1


async def test_evaluation_comes_from_the_latest_finished_eval_run(engine) -> None:
    suite_id = uuid.uuid4()
    async with async_sessionmaker(engine)() as session, session.begin():
        session.add(EvalSuite(id=suite_id, name="suite-x", created_at=NOW))
        await session.flush()
        for commit, finished_at, rate in [
            ("viejo", NOW - timedelta(days=2), "0.5"),
            ("nuevo", NOW - timedelta(days=1), "0.85"),
            ("sin-terminar", None, None),
        ]:
            session.add(
                EvalRun(
                    suite_id=suite_id,
                    git_commit=commit,
                    llm_provider="google",
                    llm_model="modelo-a",
                    eval_seed=1,
                    config_snapshot={},
                    started_at=NOW - timedelta(days=3),
                    finished_at=finished_at,
                    success_rate=Decimal(rate) if rate else None,
                )
            )

    result = await _collect(engine)

    assert result.evaluation is not None
    assert (result.evaluation.git_commit, result.evaluation.success_rate) == ("nuevo", 0.85)
    assert result.verdict == "INSUFFICIENT_EVIDENCE"
