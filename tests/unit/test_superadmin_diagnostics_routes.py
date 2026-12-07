"""Behaviour of api/superadmin/diagnostics.py: what each route reports and what it refuses to invent."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from api.superadmin import diagnostics as d

pytestmark = pytest.mark.unit
USER = SimpleNamespace(sub="root", role="superadmin")


def run(coro):
    return asyncio.run(coro)


class Healer:
    def __init__(self, report=None, log=None):
        self._report = report or {}
        self._diag_remediation_log = list(log or [])

    def get_last_diagnostic_report(self):
        return self._report

    def get_diagnostics_remediation_log(self):
        return list(self._diag_remediation_log)

    def get_full_status(self):
        return {
            "running": True,
            "baseline_files": 7,
            "drift_events": 2,
            "patches_applied": 1,
            "code_issues_critical": 3,
            "code_issues_high": 4,
            "claude_fix_queue_depth": 5,
        }


REPORT = {
    "completed_at": "2026-11-13T00:00:00Z",
    "counts": {"ok": 6, "error": 1, "critical": 1},
    "has_critical": True,
    "has_errors": True,
    "results": [
        {"check_name": "redis", "status": "critical"},
        {"check_name": "database", "status": "error"},
        {"check_name": "auth_flow", "status": "ok"},
    ],
}


@pytest.fixture(autouse=True)
def _no_ambient_services(monkeypatch):
    monkeypatch.setattr(d, "_log_superadmin_action", lambda *a, **k: None)
    monkeypatch.setattr(d, "_get_healer", lambda: None)

    async def no_report():
        return None

    monkeypatch.setattr(d, "_load_report_from_redis", no_report)


def test_report_prefers_the_live_healer_then_redis_then_says_none_exists(monkeypatch):
    empty = run(d.get_diagnostics_report(user=USER))
    assert empty["results"] == [] and empty["started_at"] is None and "No diagnostics report" in empty["message"]

    async def stored():
        return {"from": "redis"}

    monkeypatch.setattr(d, "_load_report_from_redis", stored)
    assert run(d.get_diagnostics_report(user=USER)) == {"from": "redis"}
    monkeypatch.setattr(d, "_get_healer", lambda: Healer(REPORT))
    assert run(d.get_diagnostics_report(user=USER)) == REPORT


def test_results_filter_by_status_and_check_and_limit(monkeypatch):
    monkeypatch.setattr(d, "_get_healer", lambda: Healer(REPORT))
    by_status = run(d.get_diagnostics_results(status="critical", check=None, limit=10, user=USER))
    assert [r["check_name"] for r in by_status["results"]] == ["redis"] and by_status["total"] == 1
    by_check = run(d.get_diagnostics_results(status=None, check="database", limit=10, user=USER))
    assert by_check["filters"] == {"status": None, "check": "database"} and by_check["total"] == 1
    capped = run(d.get_diagnostics_results(status=None, check=None, limit=2, user=USER))
    assert capped["total"] == 2 and capped["report_completed_at"] == REPORT["completed_at"]


def test_results_with_no_report_anywhere_is_empty_not_an_error():
    out = run(d.get_diagnostics_results(status=None, check=None, limit=5, user=USER))
    assert out["total"] == 0 and out["results"] == [] and out["report_completed_at"] is None


def test_summary_scores_health_from_counts_and_lists_only_serious_issues(monkeypatch):
    monkeypatch.setattr(d, "_get_healer", lambda: Healer(REPORT))
    s = run(d.get_diagnostics_summary(user=USER))
    assert s["health_score"] == 75.0 and s["total_checks"] == 8
    assert [i["check_name"] for i in s["top_issues"]] == ["redis", "database"]
    assert s["healer_running"] is True and s["claude_queue_depth"] == 5 and s["has_critical"] is True


def test_summary_without_a_report_scores_zero_not_a_healthy_hundred():
    s = run(d.get_diagnostics_summary(user=USER))
    assert s["health_score"] == 0 and s["total_checks"] == 0 and s["healer_running"] is False


def test_checks_listing_matches_the_descriptions():
    out = run(d.list_checks(user=USER))
    assert out["total"] == len(d._CHECK_DESCRIPTIONS)
    assert {"name": "redis", "description": d._CHECK_DESCRIPTIONS["redis"]} in out["checks"]


def test_remediation_log_from_the_healer_names_its_source_and_total(monkeypatch):
    monkeypatch.setattr(d, "_get_healer", lambda: Healer(log=[{"a": 1}, {"a": 2}, {"a": 3}]))
    out = run(d.get_remediation_log(limit=2, user=USER))
    assert out["source"] == "healer" and out["total"] == 3 and out["entries"] == [{"a": 2}, {"a": 3}]


def test_remediation_log_from_an_unreadable_store_is_not_an_empty_history(monkeypatch):
    async def unreadable():
        return [], "store_unreadable"

    monkeypatch.setattr(d, "_load_remediation_log_from_redis", unreadable)
    out = run(d.get_remediation_log(limit=5, user=USER))
    assert out["source"] == "store" and out["entries"] == []
    assert out != {"entries": [], "total": 0, "source": "store"}  # the reason travels beside the absence


class Engine:
    def __init__(self, last=None, actions=None, fail=False):
        self._last, self._actions, self._fail, self.ran = last, actions or [], fail, 0

    def get_last_report(self):
        return self._last

    async def run_full_diagnostic(self, parallel=True):
        self.ran += 1
        if self._fail:
            raise RuntimeError("engine down")
        return "fresh"

    async def auto_remediate(self, report):
        self.report = report
        return self._actions

    def __getattr__(self, name):  # the route builds its whole check map eagerly
        if name.startswith("_check_"):
            return self._unused
        raise AttributeError(name)

    async def _unused(self):
        return []

    async def _check_redis(self):
        return [SimpleNamespace(check_name="redis", to_dict=lambda: {"check_name": "redis", "status": "ok"})]

    async def _check_env_vars(self):
        raise RuntimeError("boom")


def test_remediate_runs_a_fresh_diagnostic_only_when_none_exists_and_logs_actions(monkeypatch):
    healer = Healer()
    monkeypatch.setattr(d, "_get_healer", lambda: healer)
    eng = Engine(last=None, actions=[{"fix": "x"}])
    monkeypatch.setattr(d, "_get_engine", lambda: eng)
    out = run(d.trigger_remediation(user=USER))
    assert out["actions_taken"] == 1 and eng.ran == 1 and eng.report == "fresh"
    assert healer._diag_remediation_log == [{"fix": "x"}]
    eng2 = Engine(last="existing")
    monkeypatch.setattr(d, "_get_engine", lambda: eng2)
    run(d.trigger_remediation(user=USER))
    assert eng2.ran == 0 and eng2.report == "existing"


def test_remediate_failure_reports_zero_actions_and_an_error(monkeypatch):
    monkeypatch.setattr(d, "_get_engine", lambda: Engine(fail=True))
    out = run(d.trigger_remediation(user=USER))
    assert out["actions_taken"] == 0 and out["actions"] == [] and "error" in out


def test_single_check_refuses_unknown_names_and_reports_engine_failures(monkeypatch):
    out = run(d.run_single_check("nope", user=USER))
    assert "Unknown check" in out["error"] and "redis" in out["available"]
    monkeypatch.setattr(d, "_get_engine", lambda: Engine())
    ok = run(d.run_single_check("redis", user=USER))
    assert ok["results"] == [{"check_name": "redis", "status": "ok"}]
    failed = run(d.run_single_check("env_vars_required", user=USER))
    assert failed["check_name"] == "env_vars_required" and "error" in failed
    unmapped = run(d.run_single_check("model_registry", user=USER))
    assert "No implementation" in unmapped["error"]


def test_run_returns_a_job_reference_and_pushes_the_report_to_the_healer(monkeypatch):
    class Report:
        def summary(self):
            return "ok"

        def to_dict(self):
            return {"counts": {}}

    class E:
        async def run_full_diagnostic(self, parallel=True):
            return Report()

    healer = Healer()
    monkeypatch.setattr(d, "_get_engine", lambda: E())
    monkeypatch.setattr(d, "_get_healer", lambda: healer)

    async def go():
        out = await d.run_diagnostics(user=USER)
        await asyncio.sleep(0.05)
        return out

    out = run(go())
    assert out["status"] == "running" and out["job_id"].startswith("diag_")
    assert healer._last_diag_report == {"counts": {}}


def test_load_remediation_log_returns_entries_and_reason(monkeypatch):
    monkeypatch.setattr(d, "read_json_list", lambda key, what: ([{"x": 1}], None))
    assert run(d._load_remediation_log_from_redis()) == ([{"x": 1}], None)
