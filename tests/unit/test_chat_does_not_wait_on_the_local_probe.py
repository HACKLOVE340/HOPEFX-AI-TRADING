"""A local model server that accepts connections but does not answer must not
stall chat for minutes.

Measured 2026-12-07 with OLLAMA_BASE_URL pointing at a listener that accepted
TCP and never replied: one GET /api/chat/status took 73 s and made 26 readiness
probes (23 on the event loop thread); one "hi" on /api/chat/stream took 125 s
for an offline answer, and /health stalled 60 s meanwhile. Every
``build_providers()`` / ``can_answer`` / ``routing_facts`` call re-probed for 3 s.
"""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

import pytest


def test_repeated_readiness_questions_share_one_probe(monkeypatch):
    from ai import local_model
    from ai.gateway import adapters

    calls: list[float] = []

    def slow_probe(self, *, timeout_s: float = 5.0):
        calls.append(timeout_s)
        return False, "ollama unreachable (timeout)"

    monkeypatch.setattr(adapters.OllamaAdapter, "probe", slow_probe)
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:9")
    local_model.reset_probe_cache()

    for _ in range(25):
        assert local_model._default_probe() is False
    assert len(calls) == 1, f"{len(calls)} probes for one readiness answer"

    seen = local_model.last_probe()
    assert seen is not None
    assert seen["reachable"] is False
    assert "unreachable" in (seen["detail"] or "")


def test_the_measurement_expires(monkeypatch):
    from ai import local_model
    from ai.gateway import adapters

    answers = iter([(False, "down"), (True, "")])
    calls: list[int] = []

    def probe(self, *, timeout_s: float = 5.0):
        calls.append(1)
        return next(answers)

    monkeypatch.setattr(adapters.OllamaAdapter, "probe", probe)
    monkeypatch.setenv("LOCAL_MODEL_PROBE_TTL_S", "0")
    assert local_model._default_probe() is False
    assert local_model._default_probe() is True
    assert len(calls) == 2


def test_a_different_server_is_measured_afresh(monkeypatch):
    from ai import local_model
    from ai.gateway import adapters

    calls: list[str] = []

    def probe(self, *, timeout_s: float = 5.0):
        calls.append(adapters._ollama_base())
        return True, ""

    monkeypatch.setattr(adapters.OllamaAdapter, "probe", probe)
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:9")
    local_model._default_probe()
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:10")
    local_model._default_probe()
    assert calls == ["http://127.0.0.1:9", "http://127.0.0.1:10"]


@pytest.mark.asyncio
async def test_chat_status_does_not_block_the_event_loop(monkeypatch):
    """The status read probes; other requests on the worker must keep moving."""
    from ai.assistant import routing
    from api import chat

    def slow_status():
        time.sleep(2.0)  # what one blocking probe looks like to the loop
        return {
            "available": False,
            "backend": None,
            "model": None,
            "chain": {"reasoning": []},
            "vision": {"available": False},
            "local": {"ready": False},
            "egress": {},
            "detail": "down",
        }

    monkeypatch.setattr(routing, "routing_status", slow_status)

    gaps: list[float] = []
    stop = asyncio.Event()

    async def ticker():
        last = time.perf_counter()
        while not stop.is_set():
            await asyncio.sleep(0.02)
            now = time.perf_counter()
            gaps.append(now - last)
            last = now

    tick = asyncio.create_task(ticker())
    await chat.chat_status(SimpleNamespace(sub="u1"))
    stop.set()
    await tick
    assert max(gaps) < 1.0, f"event loop stalled {max(gaps):.2f}s during GET /api/chat/status"


def test_status_reports_why_the_local_model_is_not_ready(monkeypatch):
    from ai import local_model
    from ai.assistant import routing
    from ai.gateway import adapters

    monkeypatch.setattr(
        adapters.OllamaAdapter, "probe", lambda self, *, timeout_s=5.0: (False, "ollama unreachable (timeout)")
    )
    local_model.reset_probe_cache()
    status = routing.routing_status()
    assert status["local"]["ready"] is False
    assert status["local"]["probe"]["detail"] == "ollama unreachable (timeout)"
