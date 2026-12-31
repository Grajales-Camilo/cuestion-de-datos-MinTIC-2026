"""Recalifica una corrida ya guardada con otra suite, sin LLM ni Socrata.

Solo lee: vuelve a aplicar los criterios de aceptación a las respuestas
persistidas y no modifica los resultados originales de la corrida.

    python -m eval.rescore <eval_run_id> --suite golden-v3
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.config import get_settings
from app.db.engine import create_app_async_engine
from app.db.models import AgentRun, EvalCase, EvalCaseResult
from eval.loader import GoldenSuite, default_suite_path, load_golden_suite
from eval.metrics import CaseAssessment, assess_case


def rescore(
    suite: GoldenSuite, answers_by_seed: dict[int, dict]
) -> list[tuple[str, str, CaseAssessment | None]]:
    """Califica cada caso de la suite; ``None`` si la corrida no lo incluyó."""

    return [
        (
            case.case_id,
            case.case_type,
            assess_case(case, answers_by_seed[case.seed], acceptance=suite.acceptance)
            if case.seed in answers_by_seed
            else None,
        )
        for case in suite.cases
    ]


async def _load_answers(eval_run_id: uuid.UUID) -> dict[int, dict]:
    engine = create_app_async_engine(get_settings().sqlalchemy_database_url)
    try:
        async with async_sessionmaker(engine)() as session:
            rows = await session.execute(
                select(EvalCase.seed, EvalCaseResult.status_final, AgentRun.final_answer)
                .join(EvalCase, EvalCase.id == EvalCaseResult.case_id)
                .outerjoin(AgentRun, AgentRun.id == EvalCaseResult.agent_run_id)
                .where(EvalCaseResult.eval_run_id == eval_run_id)
            )
            return {seed: answer or {"status": status} for seed, status, answer in rows}
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("eval_run_id", type=uuid.UUID)
    parser.add_argument("--suite", default="golden-v3")
    args = parser.parse_args()
    suite = load_golden_suite(default_suite_path(args.suite))
    # psycopg asíncrono no funciona con el bucle por defecto de Windows.
    loop_factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    with asyncio.Runner(loop_factory=loop_factory) as runner:
        answers = runner.run(_load_answers(args.eval_run_id))
    if not answers:
        raise SystemExit("La corrida no existe o no tiene resultados.")
    results = rescore(suite, answers)
    for kind in ("positive", "negative"):
        graded = [item for _id, case_type, item in results if case_type == kind and item]
        print(f"{kind}: {sum(item.passed for item in graded)} de {len(graded)}")
    for case_id, _case_type, item in results:
        if item is None:
            print(f"{case_id}: sin resultado")
        else:
            print(f"{case_id}: {item.accepted_by or item.failure_reason or 'aprobado'}")


if __name__ == "__main__":
    main()
