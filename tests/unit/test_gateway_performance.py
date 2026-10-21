# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Provider speed telemetry is measured at the gateway boundary, not guessed."""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


class _BufferedProvider:
    def complete(self, **_kwargs):
        return SimpleNamespace(text="A bounded answer.", tokens_in=4, tokens_out=3, cost_usd=0.0)


class _StreamingProvider:
    supports_streaming = True

    def stream(self, **_kwargs):
        from ai.gateway.adapters import StreamChunk

        yield StreamChunk(text="First ", tokens_in=4)
        time.sleep(0.003)
        yield StreamChunk(text="chunk.", tokens_out=3)


def _single_local_chain(monkeypatch):
    from ai.gateway import client as gateway_client
    from ai.gateway.chain import ChainLeg

    monkeypatch.setattr(gateway_client, "resolve_chain", lambda _role: (ChainLeg("ollama", "test-local"),))
    monkeypatch.setattr(gateway_client.breakers, "is_open", lambda _provider: False)


def test_buffered_provider_call_is_measured_but_has_no_invented_ttfc(monkeypatch):
    from ai.gateway import audit
    from ai.gateway.client import GatewayClient, ModelRequest

    audit.reset_for_testing()
    _single_local_chain(monkeypatch)
    client = GatewayClient(providers={"ollama": _BufferedProvider()})
    client._cache = None

    response = client.call_sync(ModelRequest(role="reasoning", prompt="hello"), operator="speed-test")

    record = audit.records()[-1]
    assert response.execution_path == "buffered"
    assert response.provider_call_ms is not None and response.provider_call_ms >= 0
    assert response.time_to_first_chunk_ms is None
    assert response.output_tokens_per_second is None
    assert record["timings"]["provider_call_ms"] >= 0
    assert record["attempts"][-1]["elapsed_ms"] >= 0
    assert "hello" not in str(record)


def test_streaming_call_measures_first_visible_chunk_and_reported_output_rate(monkeypatch):
    from ai.gateway import audit
    from ai.gateway.client import GatewayClient, ModelRequest

    audit.reset_for_testing()
    _single_local_chain(monkeypatch)
    client = GatewayClient(providers={"ollama": _StreamingProvider()})
    client._cache = None
    completed = []

    chunks = list(
        client.stream_sync(
            ModelRequest(role="reasoning", prompt="hello"),
            operator="speed-test",
            on_complete=completed.append,
        )
    )

    assert "".join(chunks) == "First chunk."
    response = completed[0]
    assert response.execution_path == "streaming"
    assert response.provider_call_ms is not None and response.provider_call_ms > 0
    assert response.time_to_first_chunk_ms is not None and response.time_to_first_chunk_ms >= 0
    assert response.generation_after_first_chunk_ms is not None
    assert response.output_tokens_per_second is not None and response.output_tokens_per_second > 0
    timing = audit.records()[-1]["timings"]
    assert timing["time_to_first_chunk_ms"] is not None
    assert timing["output_tokens_per_second"] > 0


def test_audit_timing_allowlist_rejects_arbitrary_payloads_and_keeps_nulls():
    from ai.gateway import audit

    audit.reset_for_testing()
    record = audit.record_call(
        operator="speed-test",
        role="reasoning",
        prompt="private prompt content",
        attempts=[],
        served_by="ollama",
        model="test-local",
        latency_ms=5.0,
        cost_usd=0.0,
        tokens_in=0,
        tokens_out=0,
        timings={
            "execution_path": "streaming",
            "provider_call_ms": 5,
            "time_to_first_chunk_ms": None,
            "api_key": "must-not-persist",
            "prompt": "must-not-persist",
            "output_tokens_per_second": float("nan"),
        },
    )

    assert record["timings"] == {
        "execution_path": "streaming",
        "provider_call_ms": 5.0,
        "time_to_first_chunk_ms": None,
    }
    assert "private prompt content" not in str(record)
    assert "must-not-persist" not in str(record)
    assert "api_key" not in record["timings"]


def test_speed_summary_groups_provider_attempts_and_keeps_unmeasured_metrics_null():
    from ai.gateway.performance import summarize

    result = summarize(
        [
            {
                "role": "reasoning",
                "served_by": "openai",
                "model": "model-a",
                "latency_ms": 90.0,
                "attempts": [
                    {"provider": "anthropic", "model": "model-b", "reason": "timeout", "elapsed_ms": 40.0},
                    {"provider": "openai", "model": "model-a", "reason": "served", "elapsed_ms": 50.0},
                ],
                "timings": {
                    "execution_path": "streaming",
                    "provider_call_ms": 50.0,
                    "time_to_first_chunk_ms": 15.0,
                    "output_tokens_per_second": 20.0,
                },
            },
            {
                "role": "reasoning",
                "served_by": "ollama",
                "model": "model-c",
                "latency_ms": 110.0,
                "attempts": [{"provider": "ollama", "model": "model-c", "reason": "served", "elapsed_ms": 110.0}],
                "timings": {"execution_path": "buffered", "provider_call_ms": 110.0},
            },
            {
                "role": "reasoning",
                "served_by": "cache",
                "model": "model-a",
                "latency_ms": 0.0,
                "attempts": [{"provider": "cache", "model": "model-a", "reason": "cache_hit"}],
                "timings": {"execution_path": "cache"},
            },
        ]
    )

    by_provider = {row["provider"]: row for row in result["models"]}
    assert set(by_provider) == {"anthropic", "openai", "ollama"}
    assert by_provider["openai"]["fallback_responses"] == 1
    assert by_provider["openai"]["provider_call_ms"]["p50"] == 50.0
    assert by_provider["openai"]["time_to_first_chunk_ms"]["p50"] == 15.0
    assert by_provider["ollama"]["time_to_first_chunk_ms"]["p50"] is None
    assert by_provider["ollama"]["time_to_first_chunk_ms"]["reason_unmeasured"]
    assert by_provider["anthropic"]["failed_attempts"] == 1
    assert result["sampled_records"] == 3


def test_no_records_reports_absence_not_zero():
    from ai.gateway.performance import summarize

    result = summarize([])
    assert result["models"] == []
    assert result["reason"]
    assert result["sampled_records"] == 0
