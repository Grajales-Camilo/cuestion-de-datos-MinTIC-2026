"""Agregado operativo de `GET /v2/admin/metrics` (T-703, RF-703, RNF-001/RNF-009).

Implementa `contracts/api-rest.md` §9 y `pruebas.md` §4.4. Solo lee trazas
estructuradas: nunca consulta preguntas, filas, narrativas ni citas, y la
respuesta no contiene identificadores de corrida.
"""

from __future__ import annotations

import math
import uuid
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

LATENCY_SIMPLE_P95_MS = 20_000  # RNF-001
LATENCY_MULTISTEP_P95_MS = 75_000  # RNF-001
COST_AVG_USD = Decimal("0.05")  # RNF-009
MIN_SAMPLE_PER_STRATUM = 20  # pruebas.md §4.4
MIN_WINDOW = timedelta(days=7)  # pruebas.md §4.4

Stratum = Literal["simple", "multistep", "unclassified"]
Verdict = Literal["PASS", "FAIL", "INSUFFICIENT_EVIDENCE"]


class LatencyStratum(BaseModel):
    sample_size: int
    latency_p95_ms: int | None


class CostAggregate(BaseModel):
    sample_size: int
    avg_usd: float | None


class Completeness(BaseModel):
    """Denominadores, nulos y huecos de la cohorte (pruebas.md §4.4)."""

    window_complete: bool
    terminal_count: int
    terminal_status_counts: dict[str, int]
    non_terminal_count: int
    unclassified_count: int
    null_latency_count: int
    null_cost_count: int
    unattributed_count: int
    excluded_other_version_count: int
    deleted_user_runs_count: int
    canary_ids_received: int


class EvaluationAggregate(BaseModel):
    """Última evaluación terminada (RNF-002…RNF-005). No es tráfico real."""

    suite: str
    git_commit: str
    llm_model: str
    finished_at: datetime
    case_count: int
    success_rate: float | None
    recall_at_10: float | None
    claims_coverage: float | None
    claims_reproducible: float | None
    orphan_figures_count: int | None
    fabrication_count: int | None


class CatalogIndexAggregate(BaseModel):
    stale_after_days: int
    stale_dataset_count: int


class AdminMetricsResponse(BaseModel):
    window_started_at: datetime
    window_ended_at: datetime
    runtime: str
    deployment_version: str | None
    llm_models: list[str]
    simple: LatencyStratum
    multistep: LatencyStratum
    cost: CostAggregate
    completeness: Completeness
    excluded_eval_count: int
    excluded_canary_count: int
    verdict: Verdict
    verdict_reasons: list[str]
    evaluation: EvaluationAggregate | None
    catalog_index: CatalogIndexAggregate


@dataclass(frozen=True)
class RunSample:
    """Señales técnicas de una corrida, sin contenido de usuario."""

    status: str
    latency_ms: int | None
    estimated_cost_usd: Decimal | None
    llm_model: str | None
    query_count: int
    exploration_count: int
    evidence_count: int


@dataclass(frozen=True)
class CohortCounts:
    excluded_eval: int = 0
    excluded_canary: int = 0
    unattributed: int = 0
    other_version: int = 0
    deleted_user_runs: int = 0
    canary_ids_received: int = 0


@dataclass(frozen=True)
class OperationalAggregate:
    llm_models: list[str]
    simple: LatencyStratum
    multistep: LatencyStratum
    cost: CostAggregate
    completeness: Completeness
    verdict: Verdict
    verdict_reasons: list[str]


def classify_run(run: RunSample) -> Stratum:
    """Estratos de T-703.

    Una corrida sin consulta o sin evidencia, y sin exploraciones, no es simple
    ni multietapa: se informa aparte y no altera ningún p95.
    """

    if run.query_count > 1 or run.evidence_count > 1 or run.exploration_count > 0:
        return "multistep"
    if run.query_count == 1 and run.evidence_count == 1:
        return "simple"
    return "unclassified"


def percentile_95(values: Sequence[int]) -> int | None:
    """Percentil por rango más cercano, igual que la puerta de evaluación."""

    if not values:
        return None
    return sorted(values)[math.ceil(0.95 * len(values)) - 1]


def aggregate_runs(
    runs: Sequence[RunSample],
    counts: CohortCounts,
    *,
    window: timedelta,
    runtime: str,
    deployment_version: str | None,
) -> OperationalAggregate:
    """Aplica umbrales y la regla `INSUFFICIENT_EVIDENCE` de pruebas.md §4.4."""

    terminal = [run for run in runs if run.status != "running"]
    latencies: dict[Stratum, list[int]] = {"simple": [], "multistep": [], "unclassified": []}
    unclassified = 0
    status_counts: dict[str, int] = {}
    for run in terminal:
        stratum = classify_run(run)
        unclassified += stratum == "unclassified"
        status_counts[run.status] = status_counts.get(run.status, 0) + 1
        if run.latency_ms is not None:
            latencies[stratum].append(run.latency_ms)
    costs = [run.estimated_cost_usd for run in terminal if run.estimated_cost_usd is not None]
    null_latency = sum(run.latency_ms is None for run in terminal)
    null_cost = len(terminal) - len(costs)
    llm_models = sorted({run.llm_model for run in terminal if run.llm_model})
    simple = LatencyStratum(
        sample_size=len(latencies["simple"]), latency_p95_ms=percentile_95(latencies["simple"])
    )
    multistep = LatencyStratum(
        sample_size=len(latencies["multistep"]),
        latency_p95_ms=percentile_95(latencies["multistep"]),
    )
    average_cost = sum(costs, Decimal(0)) / len(costs) if costs else None
    window_complete = window >= MIN_WINDOW

    gaps = [
        ("runtime_not_deterministic", runtime != "deterministic"),
        ("deployment_version_unknown", deployment_version is None),
        ("window_shorter_than_7_days", not window_complete),
        # T-701 deja al menos una corrida sintética tras restaurar el runtime.
        ("canary_ids_not_provided", counts.canary_ids_received == 0),
        ("unattributed_runs", counts.unattributed > 0),
        ("multiple_llm_models", len(llm_models) > 1),
        ("simple_sample_below_minimum", simple.sample_size < MIN_SAMPLE_PER_STRATUM),
        ("multistep_sample_below_minimum", multistep.sample_size < MIN_SAMPLE_PER_STRATUM),
        ("missing_latency", null_latency > 0),
        ("missing_cost", null_cost > 0),
    ]
    breaches = [
        ("simple_latency_above_threshold", (simple.latency_p95_ms or 0) > LATENCY_SIMPLE_P95_MS),
        (
            "multistep_latency_above_threshold",
            (multistep.latency_p95_ms or 0) > LATENCY_MULTISTEP_P95_MS,
        ),
        ("cost_above_threshold", (average_cost or Decimal(0)) > COST_AVG_USD),
    ]
    gap_codes = [code for code, active in gaps if active]
    breach_codes = [code for code, active in breaches if active]
    verdict: Verdict = (
        "INSUFFICIENT_EVIDENCE" if gap_codes else "FAIL" if breach_codes else "PASS"
    )
    return OperationalAggregate(
        llm_models=llm_models,
        simple=simple,
        multistep=multistep,
        cost=CostAggregate(
            sample_size=len(costs),
            avg_usd=float(average_cost) if average_cost is not None else None,
        ),
        completeness=Completeness(
            window_complete=window_complete,
            terminal_count=len(terminal),
            terminal_status_counts=status_counts,
            non_terminal_count=len(runs) - len(terminal),
            unclassified_count=unclassified,
            null_latency_count=null_latency,
            null_cost_count=null_cost,
            unattributed_count=counts.unattributed,
            excluded_other_version_count=counts.other_version,
            deleted_user_runs_count=counts.deleted_user_runs,
            canary_ids_received=counts.canary_ids_received,
        ),
        verdict=verdict,
        verdict_reasons=gap_codes + breach_codes,
    )


# Inicio del despliegue vigente: primera instancia con esta versión y runtime
# posterior a la última instancia distinta. Un reinicio no corta la ventana.
_DEPLOYED_SINCE_SQL = text(
    """
    SELECT min(started_at) FROM worker_instances
    WHERE deployment_version = CAST(:version AS text) AND agent_runtime = CAST(:runtime AS text)
      AND started_at > coalesce(
        (SELECT max(started_at) FROM worker_instances
         WHERE (deployment_version IS DISTINCT FROM CAST(:version AS text)
                OR agent_runtime IS DISTINCT FROM CAST(:runtime AS text))
           AND started_at <= :now),
        '-infinity'::timestamptz)
      AND started_at <= :now
    """
)

_RUNS_SQL = text(
    """
    SELECT r.id, r.status, r.retention_class, r.latency_ms, r.estimated_cost_usd, r.llm_model,
           r.worker_instance_id IS NOT NULL AS has_worker,
           (w.deployment_version = CAST(:version AS text)
            AND w.agent_runtime = CAST(:runtime AS text)) IS TRUE AS current,
           usage.detail AS usage,
           (SELECT count(*) FROM evidence_results e WHERE e.run_id = r.id) AS evidence_count
    FROM agent_runs r
    LEFT JOIN worker_instances w ON w.id = r.worker_instance_id
    LEFT JOIN LATERAL (
        SELECT ev.payload -> 'detail' -> 'usage' AS detail
        FROM agent_run_events ev
        WHERE ev.run_id = r.id AND ev.event_type = 'step'
          AND jsonb_typeof(ev.payload -> 'detail' -> 'usage') = 'object'
        ORDER BY ev.seq DESC LIMIT 1
    ) usage ON true
    WHERE r.created_at >= :started_at AND r.created_at < :ended_at
    """
)

_EVALUATION_SQL = text(
    """
    SELECT s.name AS suite, r.git_commit, r.llm_model, r.finished_at, r.success_rate,
           r.recall_at_10, r.claims_coverage, r.claims_reproducible,
           r.orphan_figures_count, r.fabrication_count,
           (SELECT count(*) FROM eval_case_results c WHERE c.eval_run_id = r.id) AS case_count
    FROM eval_runs r JOIN eval_suites s ON s.id = r.suite_id
    WHERE r.finished_at IS NOT NULL
    ORDER BY r.finished_at DESC LIMIT 1
    """
)


def _optional_float(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None


async def _latest_evaluation(connection: AsyncConnection) -> EvaluationAggregate | None:
    row = (await connection.execute(_EVALUATION_SQL)).one_or_none()
    if row is None:
        return None
    return EvaluationAggregate(
        suite=row.suite,
        git_commit=row.git_commit,
        llm_model=row.llm_model,
        finished_at=row.finished_at,
        case_count=row.case_count,
        success_rate=_optional_float(row.success_rate),
        recall_at_10=_optional_float(row.recall_at_10),
        claims_coverage=_optional_float(row.claims_coverage),
        claims_reproducible=_optional_float(row.claims_reproducible),
        orphan_figures_count=row.orphan_figures_count,
        fabrication_count=row.fabrication_count,
    )


async def collect_admin_metrics(
    engine: AsyncEngine,
    *,
    now: datetime,
    window_days: int,
    runtime: str,
    deployment_version: str | None,
    canary_run_ids: Collection[uuid.UUID],
    catalog_stale_after_days: int,
) -> AdminMetricsResponse:
    """Calcula la cohorte del despliegue vigente en una transacción de solo lectura."""

    now = now.astimezone(UTC)
    identity = {"version": deployment_version, "runtime": runtime}
    async with engine.connect() as connection, connection.begin():
        await connection.execute(
            text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        )
        deployed_since = (
            await connection.scalar(_DEPLOYED_SINCE_SQL, {**identity, "now": now})
            if deployment_version is not None
            else None
        )
        started_at = now - timedelta(days=window_days)
        if deployed_since is not None:
            started_at = max(started_at, deployed_since.astimezone(UTC))
        rows = (
            await connection.execute(
                _RUNS_SQL, {**identity, "started_at": started_at, "ended_at": now}
            )
        ).all()
        deleted_user_runs = await connection.scalar(
            text(
                "SELECT count(*) FROM technical_metrics WHERE retention_class_origin = 'user' "
                "AND deleted_at >= :started_at AND deleted_at < :ended_at"
            ),
            {"started_at": started_at, "ended_at": now},
        )
        evaluation = await _latest_evaluation(connection)
        stale_count = await connection.scalar(
            text(
                "SELECT count(*) FROM catalog_datasets "
                "WHERE api_active AND metadata_synced_at < :limit"
            ),
            {"limit": now - timedelta(days=catalog_stale_after_days)},
        )

    canary_ids = set(canary_run_ids)
    excluded_eval = excluded_canary = unattributed = other_version = 0
    runs: list[RunSample] = []
    for row in rows:
        if row.retention_class == "eval":
            excluded_eval += 1
        elif row.id in canary_ids:
            excluded_canary += 1
        elif not row.has_worker:
            unattributed += 1
        elif not row.current:
            other_version += 1
        else:
            usage = row.usage or {}
            runs.append(
                RunSample(
                    status=row.status,
                    latency_ms=row.latency_ms,
                    estimated_cost_usd=row.estimated_cost_usd,
                    llm_model=row.llm_model,
                    query_count=int(usage.get("queries") or 0),
                    exploration_count=int(usage.get("explorations") or 0),
                    evidence_count=row.evidence_count,
                )
            )
    aggregate = aggregate_runs(
        runs,
        CohortCounts(
            excluded_eval=excluded_eval,
            excluded_canary=excluded_canary,
            unattributed=unattributed,
            other_version=other_version,
            deleted_user_runs=deleted_user_runs or 0,
            canary_ids_received=len(canary_ids),
        ),
        window=now - started_at,
        runtime=runtime,
        deployment_version=deployment_version,
    )
    return AdminMetricsResponse(
        window_started_at=started_at,
        window_ended_at=now,
        runtime=runtime,
        deployment_version=deployment_version,
        llm_models=aggregate.llm_models,
        simple=aggregate.simple,
        multistep=aggregate.multistep,
        cost=aggregate.cost,
        completeness=aggregate.completeness,
        excluded_eval_count=excluded_eval,
        excluded_canary_count=excluded_canary,
        verdict=aggregate.verdict,
        verdict_reasons=aggregate.verdict_reasons,
        evaluation=evaluation,
        catalog_index=CatalogIndexAggregate(
            stale_after_days=catalog_stale_after_days, stale_dataset_count=stale_count or 0
        ),
    )
