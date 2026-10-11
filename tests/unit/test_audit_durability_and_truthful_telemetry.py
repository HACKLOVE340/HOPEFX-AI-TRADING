# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Durability refusal and truthful telemetry regression tests."""

from __future__ import annotations

import pytest

from ai.gateway import audit
from api import observability

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _clean_audit():
    audit.reset_for_testing()
    yield
    audit.reset_for_testing()


def _audit_kwargs() -> dict:
    return {
        "operator": "owner",
        "role": "tool",
        "prompt": "check the paper account",
        "attempts": [],
        "served_by": None,
        "model": None,
        "latency_ms": 1.0,
        "cost_usd": 0.0,
        "tokens_in": 0,
        "tokens_out": 0,
    }


def test_high_impact_audit_refuses_without_a_durable_sink():
    with pytest.raises(audit.AuditPersistenceUnavailable):
        audit.record_high_impact_call(**_audit_kwargs())

    assert audit.records()[0]["storage"] == "in_memory_ring_buffer"
    assert audit.records()[0]["durability"] == "refused_not_durable"


def test_high_impact_audit_refuses_when_sink_outage_occurs(caplog):
    def outage(_entry):
        raise OSError("audit store unavailable")

    audit.set_durable_sink(outage)
    with caplog.at_level("ERROR"), pytest.raises(audit.AuditPersistenceUnavailable):
        audit.record_high_impact_call(**_audit_kwargs())

    assert audit.sink_health()["state"] == "unhealthy"
    assert audit.records()[0]["storage"] == "in_memory_ring_buffer"
    assert audit.records()[0]["durability"] == "refused_not_durable"
    assert any("DURABLE WRITE FAILED" in record.getMessage() for record in caplog.records)


def test_low_impact_best_effort_is_explicit_and_labels_ring_fallback():
    audit.set_durable_sink(lambda _entry: False)

    entry = audit.record_low_impact_call(**_audit_kwargs())

    assert entry["storage"] == "in_memory_ring_buffer"
    assert entry["durability"] == "best_effort_unavailable"
    assert audit.sink_health()["state"] == "unhealthy"


def test_explicit_high_impact_mode_cannot_be_best_effort():
    with pytest.raises(audit.AuditPersistenceUnavailable):
        audit.record_call(**_audit_kwargs(), impact="high")


@pytest.mark.asyncio
async def test_metrics_do_not_report_zero_for_an_unavailable_backend(monkeypatch):
    monkeypatch.setattr(observability, "_get_telemetry", lambda: None)

    result = await observability.get_metrics(period="1h")

    assert result["availability"] == "unavailable"
    assert result["measurement_status"] == "partial"
    assert result["memory_percent"] is None
    assert result["request_rate"] is None
    assert result["latency_p95_ms"] is None
    assert result["unavailable_reason"] == "telemetry_not_configured"


@pytest.mark.asyncio
async def test_metrics_backend_outage_is_not_rendered_as_zero(monkeypatch):
    class BrokenTelemetry:
        async def get_metrics(self, *, period):
            raise OSError(f"backend down for {period}")

    monkeypatch.setattr(observability, "_get_telemetry", lambda: BrokenTelemetry())

    result = await observability.get_metrics()

    assert result["availability"] == "unavailable"
    assert result["request_rate"] is None
    assert result["error_rate"] is None
    assert result["unavailable_reason"] == "telemetry_read_failed"


@pytest.mark.asyncio
async def test_explicit_unavailable_metrics_scrub_legacy_zero_sentinels(monkeypatch):
    class UnavailableTelemetry:
        async def get_metrics(self, *, period):
            return {
                "availability": "unavailable",
                "measurement_status": "unmeasured",
                "request_rate": 0.0,
                "error_rate": 0.0,
                "unavailable_reason": "sink_outage",
            }

    monkeypatch.setattr(observability, "_get_telemetry", lambda: UnavailableTelemetry())

    result = await observability.get_metrics()

    assert result["availability"] == "unavailable"
    assert result["measurement_status"] == "unmeasured"
    assert result["request_rate"] is None
    assert result["error_rate"] is None
    assert result["unavailable_reason"] == "sink_outage"


@pytest.mark.asyncio
async def test_legacy_metrics_payload_preserves_measured_zero(monkeypatch):
    class LegacyTelemetry:
        async def get_metrics(self, *, period):
            return {"request_rate": 0.0, "error_rate": 0.0}

    monkeypatch.setattr(observability, "_get_telemetry", lambda: LegacyTelemetry())

    result = await observability.get_metrics()

    assert result["availability"] == "measured"
    assert result["measurement_status"] == "partial"
    assert result["request_rate"] == 0.0
    assert result["error_rate"] == 0.0


@pytest.mark.asyncio
async def test_trace_sink_outage_is_explicitly_unmeasured(monkeypatch):
    class BrokenTelemetry:
        async def get_recent_traces(self, *, limit):
            raise OSError("trace sink unavailable")

    monkeypatch.setattr(observability, "_get_telemetry", lambda: BrokenTelemetry())

    result = await observability.get_traces(limit=10)

    assert result["traces"] == []
    assert result["total"] == 0
    assert result["availability"] == "unavailable"
    assert result["measurement_status"] == "unmeasured"
    assert result["unavailable_reason"] == "telemetry_read_failed"


@pytest.mark.asyncio
async def test_empty_traces_and_histogram_are_distinguished_from_unavailable(monkeypatch):
    class EmptyTelemetry:
        async def get_recent_traces(self, *, limit):
            return []

        async def get_latency_histogram(self, *, service, period):
            return None

    monkeypatch.setattr(observability, "_get_telemetry", lambda: EmptyTelemetry())

    traces = await observability.get_traces(limit=10)
    histogram = await observability.get_latency_histogram(service=None, period="1h")

    assert traces["availability"] == "measured"
    assert traces["total"] == 0
    assert histogram["availability"] == "unavailable"
    assert histogram["measurement_status"] == "unmeasured"
    assert histogram["p50"] is None
    assert histogram["p95"] is None
    assert histogram["p99"] is None


@pytest.mark.asyncio
async def test_measured_zero_metrics_remain_zero(monkeypatch):
    class MeasuredTelemetry:
        async def get_metrics(self, *, period):
            return {
                "cpu_percent": 0.0,
                "memory_percent": 0.0,
                "request_rate": 0.0,
                "error_rate": 0.0,
                "latency_p50_ms": 0.0,
            }

    monkeypatch.setattr(observability, "_get_telemetry", lambda: MeasuredTelemetry())

    result = await observability.get_metrics()

    assert result["availability"] == "measured"
    assert result["request_rate"] == 0.0
    assert result["error_rate"] == 0.0


@pytest.mark.asyncio
async def test_services_do_not_invent_zero_uptime_when_component_omits_it(monkeypatch):
    import importlib

    app_state_module = importlib.import_module("core.app_state")

    class Registry:
        def list_components(self):
            return [{"name": "synthetic", "status": "healthy"}]

    class State:
        component_registry = Registry()

    monkeypatch.setattr(app_state_module, "app_state", State())

    result = await observability.get_services()

    assert result["availability"] == "measured"
    assert result["measurement_status"] == "measured"
    assert result["services"][0]["uptime_seconds"] is None


@pytest.mark.asyncio
async def test_component_registry_sink_outage_is_not_an_empty_healthy_result(monkeypatch):
    import importlib

    app_state_module = importlib.import_module("core.app_state")

    class BrokenRegistry:
        def list_components(self):
            raise OSError("component sink unavailable")

    class State:
        component_registry = BrokenRegistry()

    monkeypatch.setattr(app_state_module, "app_state", State())

    result = await observability.get_services()

    assert result["services"]
    assert all(service["status"] == "unavailable" for service in result["services"])
    assert result["availability"] == "unavailable"
    assert result["measurement_status"] == "unmeasured"
    assert result["unavailable_reason"] == "component_registry_read_failed"


@pytest.mark.asyncio
async def test_missing_alert_telemetry_is_not_reported_as_no_active_alerts(monkeypatch):
    import importlib

    app_state_module = importlib.import_module("core.app_state")
    monkeypatch.setattr(app_state_module, "app_state", object())

    result = await observability.get_observability_alerts(limit=50)

    assert result["alerts"] == []
    assert result["availability"] == "unavailable"
    assert result["measurement_status"] == "unmeasured"
    assert result["unavailable_reason"] == "observability_alerts_not_configured"
