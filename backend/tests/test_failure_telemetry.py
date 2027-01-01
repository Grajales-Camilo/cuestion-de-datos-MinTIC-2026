"""Una corrida determinista fallida o cancelada conserva latencia, tokens y costo (T-703)."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

from app.agent import runner
from app.agent.deterministic_pipeline import DeterministicPersistenceCancelled
from app.agent.deterministic_runtime import (
    DeterministicRunCancelled,
    DeterministicToolInfrastructureError,
    SynthesisIntegrityError,
)
from app.llm.factory import LLMProviderError, LLMStructuredOutputError

FAILURES = [
    (DeterministicToolInfrastructureError("SOCRATA_TIMEOUT", "tardó"), "SOCRATA_TIMEOUT"),
    (LLMStructuredOutputError("inválida"), "STRUCTURED_OUTPUT_INVALID"),
    (LLMProviderError("caído"), "LLM_PROVIDER_ERROR"),
    (SynthesisIntegrityError("cifra huérfana"), "STRUCTURED_OUTPUT_INVALID"),
    (RuntimeError("imprevisto"), "INTERNAL"),
]


async def _fail_with(monkeypatch, error: Exception, *, telemetry_error: Exception | None = None):
    saved, terminal = [], []

    class Engine:
        async def dispose(self):
            return None

    async def get_run(*_args):
        return SimpleNamespace(question="¿Cuántas bibliotecas hay?")

    def build(**options):
        # Consumo previo al fallo, como el de un plan ya propuesto.
        usage = options["usage"]
        usage.input_tokens, usage.output_tokens, usage.estimated_cost_usd = 120, 30, 0.002
        raise error

    async def save(_engine, _run_id, **values):
        if telemetry_error is not None:
            raise telemetry_error
        saved.append(values)

    async def finish(_engine, _run_id, **values):
        terminal.append(values["error_code"])

    monkeypatch.setattr(runner, "create_app_async_engine", lambda *_a, **_k: Engine())
    monkeypatch.setattr(runner, "get_run", get_run)
    monkeypatch.setattr(runner, "GoogleGenerativeAIEmbeddings", lambda **_k: object())
    monkeypatch.setattr(runner, "build_real_runtime_dependencies", build)
    monkeypatch.setattr(runner, "persist_run_telemetry", save)
    monkeypatch.setattr(runner, "write_terminal_event_once", finish)
    settings = SimpleNamespace(
        sqlalchemy_database_url="postgresql://sintetica",
        embedding_model="modelo",
        google_api_key=None,
        llm_provider="google",
        llm_model="modelo",
    )
    await runner.execute_deterministic_agent_run_async(settings, uuid.uuid4())
    return saved, terminal


@pytest.mark.parametrize(("error", "code"), FAILURES, ids=lambda item: type(item).__name__)
async def test_every_failure_keeps_latency_and_cost(monkeypatch, error, code) -> None:
    saved, terminal = await _fail_with(monkeypatch, error)
    assert terminal == [code]
    assert len(saved) == 1
    assert saved[0]["latency_ms"] >= 0
    assert (saved[0]["input_tokens"], saved[0]["output_tokens"]) == (120, 30)
    assert saved[0]["estimated_cost_usd"] == 0.002


async def test_a_telemetry_failure_does_not_hide_the_terminal_event(monkeypatch) -> None:
    saved, terminal = await _fail_with(
        monkeypatch, LLMProviderError("caído"), telemetry_error=RuntimeError("base caída")
    )
    assert not saved
    assert terminal == ["LLM_PROVIDER_ERROR"]


@pytest.mark.parametrize(
    "error",
    [DeterministicRunCancelled("cancelada"), DeterministicPersistenceCancelled("cancelada")],
    ids=lambda item: type(item).__name__,
)
async def test_a_cancelled_run_keeps_cost_without_a_terminal_event(monkeypatch, error) -> None:
    saved, terminal = await _fail_with(monkeypatch, error)
    assert terminal == []
    assert len(saved) == 1
    assert saved[0]["estimated_cost_usd"] == 0.002
