"""Ninguna regla cambia un plan sin que se note (RF-205)."""

from __future__ import annotations

import json

import pytest

from tests.plan_snapshot import SNAPSHOT_PATH, collect, digests


@pytest.mark.asyncio
async def test_plans_match_the_accepted_snapshot() -> None:
    accepted = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    current = digests(await collect())
    changed = [
        question
        for question in {**accepted, **current}
        if accepted.get(question) != current.get(question)
    ]
    assert not changed, (
        f"cambiaron los planes de {len(changed)} preguntas, entre ellas {changed[:5]}. "
        "Compara los textos con `python -m tests.plan_snapshot --dump` antes y después del "
        "cambio; si es lo que buscabas, acéptalos con `--update`."
    )
