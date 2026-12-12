"""Tests for the observability monitor (§15)."""

import time

import pytest

from ai.observability.monitor import (
    AIMonitor,
    ErrorStats,
    LatencyStats,
    TokenUsage,
    ToolCallStats,
    get_monitor,
    timed_operation,
)


class TestLatencyStats:
    def test_empty(self):
        s = LatencyStats()
        d = s.to_dict()
        assert d["count"] == 0
        assert d["average_ms"] == 0

    def test_record(self):
        s = LatencyStats()
        s.record(10.0)
        s.record(20.0)
        s.record(30.0)
        d = s.to_dict()
        assert d["count"] == 3
        assert d["min_ms"] == 10
        assert d["max_ms"] == 30
        assert d["average_ms"] == 20


class TestErrorStats:
    def test_record_error(self):
        s = ErrorStats()
        s.record("TimeoutError")
        s.record("TimeoutError")
        s.record("ConnectionError")
        d = s.to_dict()
        assert d["total"] == 3
        assert d["by_type"]["TimeoutError"] == 2
        assert d["by_type"]["ConnectionError"] == 1

    def test_rate(self):
        s = ErrorStats()
        s.record("Error")
        s.record_success()
        s.record_success()
        s.record_success()
        assert s.rate == pytest.approx(0.25)


class TestTokenUsage:
    def test_record(self):
        t = TokenUsage()
        t.record(100, 50)
        t.record(200, 80)
        d = t.to_dict()
        assert d["prompt_tokens"] == 300
        assert d["completion_tokens"] == 130
        assert d["total_tokens"] == 430
        assert d["call_count"] == 2


class TestToolCallStats:
    def test_record(self):
        s = ToolCallStats()
        s.record("get_balance", True)
        s.record("get_balance", True)
        s.record("place_order", False)
        d = s.to_dict()
        assert d["total"] == 3
        assert d["success"] == 2
        assert d["failure"] == 1
        assert d["success_rate"] == pytest.approx(2 / 3, abs=0.01)


class TestAIMonitor:
    def test_singleton(self):
        m1 = get_monitor()
        m2 = get_monitor()
        assert m1 is m2

    def test_record_latency(self):
        m = AIMonitor()
        m.record_latency("deterministic", "generate", 10.0)
        m.record_latency("deterministic", "generate", 20.0)
        report = m.get_report()
        assert report["latency_by_backend"]["deterministic"]["count"] == 2

    def test_record_error(self):
        m = AIMonitor()
        m.record_error("deterministic", "generate", "TimeoutError")
        m.record_success("deterministic", "generate")
        report = m.get_report()
        assert report["errors_by_backend"]["deterministic"]["total"] == 1

    def test_record_tokens(self):
        m = AIMonitor()
        m.record_tokens("deterministic", 100, 50)
        report = m.get_report()
        assert report["token_usage"]["total_tokens"] == 150

    def test_record_tool_call(self):
        m = AIMonitor()
        m.record_tool_call("get_balance", True)
        m.record_tool_call("place_order", False)
        report = m.get_report()
        assert report["tool_calls"]["total"] == 2
        assert report["tool_calls"]["success_rate"] == pytest.approx(0.5)

    def test_record_call_fallback(self):
        m = AIMonitor()
        m.record_call(fallback_used=False)
        m.record_call(fallback_used=True)
        m.record_call(fallback_used=True)
        report = m.get_report()
        assert report["summary"]["total_calls"] == 3
        assert report["summary"]["fallback_calls"] == 2

    def test_alerts_on_high_fallback_rate(self):
        m = AIMonitor()
        for _ in range(10):
            m.record_call(fallback_used=True)
        alerts = m.check_alerts()
        fallback_alerts = [a for a in alerts if a["type"] == "fallback_rate"]
        assert len(fallback_alerts) > 0

    def test_alerts_on_high_error_rate(self):
        m = AIMonitor()
        for _ in range(20):
            m.record_error("deterministic", "generate", "Error")
        alerts = m.check_alerts()
        error_alerts = [a for a in alerts if a["type"] == "error_rate"]
        assert len(error_alerts) > 0

    def test_no_alerts_when_healthy(self):
        m = AIMonitor()
        for _ in range(10):
            m.record_latency("deterministic", "generate", 5.0)
            m.record_success("deterministic", "generate")
            m.record_call(fallback_used=False)
        alerts = m.check_alerts()
        assert alerts == []

    def test_eval_drift_detection(self):
        m = AIMonitor()
        m.record_eval("deterministic", 0.9, 0.9)
        m.record_eval("deterministic", 0.7, 0.7)
        drift_alerts = [a for a in m.alerts if a["type"] == "eval_drift"]
        assert len(drift_alerts) > 0

    def test_session_tracking(self):
        m = AIMonitor()
        m.session_start()
        m.session_start()
        assert m.get_report()["summary"]["active_sessions"] == 2
        m.session_end()
        assert m.get_report()["summary"]["active_sessions"] == 1

    def test_export_json(self):
        m = AIMonitor()
        m.record_latency("deterministic", "generate", 10.0)
        js = m.export_json()
        assert "deterministic" in js
        assert "latency_by_backend" in js


class TestTimedOperation:
    def test_records_success(self):
        m = AIMonitor()
        with timed_operation(m, "deterministic", "generate"):
            time.sleep(0.001)
        report = m.get_report()
        assert report["latency_by_backend"]["deterministic"]["count"] == 1
        assert report["summary"]["total_calls"] == 1

    def test_records_error(self):
        m = AIMonitor()
        try:
            with timed_operation(m, "deterministic", "generate"):
                raise ValueError("test error")
        except ValueError:
            pass
        report = m.get_report()
        assert report["errors_by_backend"]["deterministic"]["total"] == 1

    def test_records_fallback(self):
        m = AIMonitor()
        with timed_operation(m, "deterministic", "generate", fallback_used=True):
            pass
        report = m.get_report()
        assert report["summary"]["fallback_calls"] == 1
