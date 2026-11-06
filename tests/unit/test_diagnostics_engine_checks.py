"""Checks of ``security/diagnostics.py`` the earlier tests did not reach.

The diagnostics report is what an operator reads to decide whether the system
is safe to trade. Three checks are pinned here: the Redis probe (it must use
the password, or a healthy but protected Redis reads as down), the database
probe, and the model-registry audit, which reports contradictions between
registry entries. Also covered: the sequential run mode, and the report's
summary helpers.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

import security.diagnostics as diag


def _engine() -> diag.DiagnosticsEngine:
    return diag.DiagnosticsEngine()


# ── Redis probe ─────────────────────────────────────────────────────────────


class _FakeRedisClient:
    def __init__(self, *, pong=True, ping_error: Exception | None = None, exists_error: bool = False) -> None:
        self._pong = pong
        self._ping_error = ping_error
        self._exists_error = exists_error
        self.closed = False

    async def ping(self):
        if self._ping_error is not None:
            raise self._ping_error
        return self._pong

    async def exists(self, key):
        if self._exists_error:
            raise ConnectionError("namespace read failed")
        return 1 if key == "alerts:critical" else 0

    async def aclose(self):
        self.closed = True


def test_redis_probe_is_a_warning_when_no_url_is_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("REDIS_URL", raising=False)
    result = asyncio.run(_engine()._check_redis())
    assert result.status == "warning"
    assert "REDIS_URL not configured" in result.message


def test_redis_probe_reports_healthy_with_namespace_status(monkeypatch: pytest.MonkeyPatch) -> None:
    import redis.asyncio as aioredis

    client = _FakeRedisClient()
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setattr(aioredis, "from_url", lambda *a, **k: client)
    result = asyncio.run(_engine()._check_redis())
    assert result.status == "ok"
    assert result.details["namespace_exists"] == {
        "heal:manifest": False,
        "alerts:critical": True,
        "fixes:approved": False,
    }
    assert client.closed is True


def test_redis_probe_treats_an_unreadable_namespace_as_absent(monkeypatch: pytest.MonkeyPatch) -> None:
    import redis.asyncio as aioredis

    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setattr(aioredis, "from_url", lambda *a, **k: _FakeRedisClient(exists_error=True))
    result = asyncio.run(_engine()._check_redis())
    assert result.status == "ok"
    assert set(result.details["namespace_exists"].values()) == {False}


def test_redis_probe_reports_a_falsy_ping_as_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    import redis.asyncio as aioredis

    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setattr(aioredis, "from_url", lambda *a, **k: _FakeRedisClient(pong=False))
    result = asyncio.run(_engine()._check_redis())
    assert result.status == "error"


def test_redis_probe_is_critical_when_redis_is_unreachable(monkeypatch: pytest.MonkeyPatch) -> None:
    import redis.asyncio as aioredis

    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setattr(aioredis, "from_url", lambda *a, **k: _FakeRedisClient(ping_error=ConnectionError("refused")))
    result = asyncio.run(_engine()._check_redis())
    assert result.status == "critical"
    assert "Redis unreachable" in result.message


def test_redis_probe_applies_the_password_to_the_url(monkeypatch: pytest.MonkeyPatch) -> None:
    """A protected Redis must be probed with its password, not reported down."""
    import redis.asyncio as aioredis

    seen: dict = {}

    def _from_url(url, **kwargs):
        seen["url"] = url
        return _FakeRedisClient()

    monkeypatch.setenv("REDIS_URL", "redis://cache.internal:6379/0")
    monkeypatch.setenv("REDIS_PASSWORD", "probe-pw")  # pragma: allowlist secret
    monkeypatch.setattr(aioredis, "from_url", _from_url)
    asyncio.run(_engine()._check_redis())
    assert seen["url"] == "redis://:probe-pw@cache.internal:6379/0"  # pragma: allowlist secret


# ── database probe ──────────────────────────────────────────────────────────


def test_database_probe_is_ok_when_a_session_answers(monkeypatch: pytest.MonkeyPatch) -> None:
    import database.connection as conn

    class _Session:
        def execute(self, stmt):
            return None

    def _get_db():
        yield _Session()

    monkeypatch.setattr(conn, "get_db", _get_db)
    result = asyncio.run(_engine()._check_database())
    assert result.status == "ok"


def test_database_probe_reports_a_session_that_returns_none(monkeypatch: pytest.MonkeyPatch) -> None:
    import database.connection as conn

    def _get_db():
        yield None

    monkeypatch.setattr(conn, "get_db", _get_db)
    result = asyncio.run(_engine()._check_database())
    assert result.status == "critical"


# ── model registry audit ────────────────────────────────────────────────────


def _registry(audit: dict | Exception):
    class _Reg:
        def audit_manifest(self):
            if isinstance(audit, Exception):
                raise audit
            return audit

    return SimpleNamespace(get_registry=lambda: _Reg())


def test_registry_audit_is_ok_when_nothing_contradicts(monkeypatch: pytest.MonkeyPatch) -> None:
    import ml.model_registry as mr

    monkeypatch.setattr(mr, "get_registry", _registry({}).get_registry)
    results = asyncio.run(_engine()._check_model_registry())
    assert results[0].status == "ok"


def test_registry_audit_names_the_serving_version_when_its_metrics_conflict(monkeypatch: pytest.MonkeyPatch) -> None:
    import ml.model_registry as mr

    audit = {
        "metric_conflicts": [{"active_among_them": True, "versions": ["v2", "v3"]}],
        "stale_metrics": [{"version": "v2"}],
        "missing_artifacts": ["ml/saved_models/v4.pkl"],
    }
    monkeypatch.setattr(mr, "get_registry", _registry(audit).get_registry)
    result = asyncio.run(_engine()._check_model_registry())[0]
    assert result.status == "critical"
    assert "including the version serving inference" in result.message
    assert "disagree with their artifact" in result.message
    assert "missing" in result.message


def test_registry_audit_failure_is_a_warning_not_a_crash(monkeypatch: pytest.MonkeyPatch) -> None:
    import ml.model_registry as mr

    monkeypatch.setattr(mr, "get_registry", _registry(RuntimeError("manifest unreadable")).get_registry)
    result = asyncio.run(_engine()._check_model_registry())[0]
    assert result.status == "warning"
    assert "manifest unreadable" in result.message


# ── full run, both modes ────────────────────────────────────────────────────


@pytest.mark.parametrize("parallel", [True, False])
def test_full_run_collects_every_check_in_either_mode(monkeypatch: pytest.MonkeyPatch, parallel: bool) -> None:
    engine = _engine()
    names = [
        "_check_env_vars",
        "_check_import_chain",
        "_check_database",
        "_check_redis",
        "_check_frontend_build",
        "_check_route_health",
        "_check_spa_routing",
        "_check_auth_flow",
        "_check_data_feeds",
        "_check_log_patterns",
        "_check_route_families",
        "_check_model_registry",
    ]

    def _stub(name):
        async def _run():
            return [diag.DiagnosticResult(check_name=name.removeprefix("_check_"), status="ok", message="stub")]

        return _run

    for n in names:
        monkeypatch.setattr(engine, n, _stub(n))

    report = asyncio.run(engine.run_full_diagnostic(parallel=parallel))
    assert len(report.results) == len(names)
    assert report.completed_at is not None
    assert engine.get_last_report() is report


# ── report helpers ──────────────────────────────────────────────────────────


def test_report_helpers_summarise_by_status() -> None:
    report = diag.DiagnosticReport(
        results=[
            diag.DiagnosticResult(check_name="a", status="ok", message="fine"),
            diag.DiagnosticResult(check_name="b", status="critical", message="down"),
            diag.DiagnosticResult(check_name="c", status="error", message="broken"),
        ]
    )
    assert report.has_critical() is True
    assert report.has_errors() is True
    grouped = report.by_status()
    assert [r.check_name for r in grouped["critical"]] == ["b"]
    assert report.summary() == "DiagnosticReport [1 ok, 1 error, 1 critical] in 0ms"
    assert report.to_dict()["results"][0]["check_name"] == "a"


def test_a_clean_report_has_no_critical_or_errors() -> None:
    report = diag.DiagnosticReport(results=[diag.DiagnosticResult(check_name="a", status="ok", message="fine")])
    assert report.has_critical() is False
    assert report.has_errors() is False


def test_the_engine_is_a_singleton() -> None:
    assert diag.get_diagnostics_engine() is diag.get_diagnostics_engine()


# ── check runner and auto-remediation ───────────────────────────────────────


def test_a_check_that_raises_becomes_an_error_result_not_a_crash() -> None:
    async def _boom():
        raise KeyError("missing config key")

    results = asyncio.run(_engine()._run_check("broken", _boom()))
    assert len(results) == 1
    assert results[0].status == "error"
    assert "KeyError" in results[0].message


@pytest.mark.parametrize(
    "returned,expected_len",
    [
        (diag.DiagnosticResult(check_name="x", status="ok", message="m"), 1),
        ([diag.DiagnosticResult(check_name="x", status="ok", message="m")] * 2, 2),
        (None, 0),
    ],
)
def test_a_check_may_return_one_result_a_list_or_nothing(returned, expected_len: int) -> None:
    async def _check():
        return returned

    assert len(asyncio.run(_engine()._run_check("x", _check()))) == expected_len


def test_auto_remediate_only_acts_on_critical_and_error_results(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = _engine()
    acted: list[str] = []

    async def _remediate(result):
        acted.append(result.check_name)
        return {"check": result.check_name, "action": "restarted"}

    monkeypatch.setattr(engine, "_remediate_result", _remediate)
    report = diag.DiagnosticReport(
        results=[
            diag.DiagnosticResult(check_name="healthy", status="ok", message=""),
            diag.DiagnosticResult(check_name="warn", status="warning", message=""),
            diag.DiagnosticResult(check_name="down", status="critical", message=""),
            diag.DiagnosticResult(check_name="broke", status="error", message=""),
        ]
    )
    actions = asyncio.run(engine.auto_remediate(report))
    assert acted == ["down", "broke"]
    assert [a["check"] for a in actions] == ["down", "broke"]


def test_auto_remediate_skips_results_with_no_action(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = _engine()

    async def _nothing(result):
        return None

    monkeypatch.setattr(engine, "_remediate_result", _nothing)
    report = diag.DiagnosticReport(results=[diag.DiagnosticResult(check_name="d", status="critical", message="")])
    assert asyncio.run(engine.auto_remediate(report)) == []
