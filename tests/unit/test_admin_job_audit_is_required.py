"""A fixed admin job does not start unless its start was audited.

`_log_superadmin_action` wrote the hash-chained `AuditLogEntry` row and, on any
DB or import error, logged and returned nothing — so "written" and "not written"
looked identical to every caller. `api/admin_jobs.py` is the one caller that
starts a process, which is the case where that difference matters: a job nobody
can prove was started is a job the chain cannot describe.

These tests make the audit write fail three ways — returning False, raising, and
the helper under it returning False — and assert the process never starts, the
run is not left behind, and the endpoint says so instead of returning 200.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import admin_jobs
from api.auth import TokenPayload, get_current_user
from api.superadmin._shared import require_superadmin_2fa

pytestmark = pytest.mark.unit


def _client(monkeypatch, *, audit) -> tuple[TestClient, list[dict]]:
    app = FastAPI()
    app.include_router(admin_jobs.router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="owner", role="superadmin")
    app.dependency_overrides[require_superadmin_2fa] = lambda: TokenPayload(
        sub="owner", role="superadmin", two_factor_verified=True
    )
    spawned: list[dict] = []
    monkeypatch.setattr(admin_jobs, "_spawn", lambda *a, **k: spawned.append({"argv": a[0]}))
    monkeypatch.setattr(admin_jobs, "_audit", audit)
    admin_jobs._RUNS.clear()
    admin_jobs._ACTIVE.clear()
    return TestClient(app, raise_server_exceptions=False), spawned


@pytest.fixture(autouse=True)
def _clean(monkeypatch, tmp_path):
    # Run records go to a per-test file, never the repository's data/ directory.
    monkeypatch.setattr(admin_jobs, "_store_path_override", str(tmp_path / "admin_jobs.sqlite3"))
    admin_jobs._RUNS.clear()
    admin_jobs._ACTIVE.clear()
    yield
    admin_jobs._RUNS.clear()
    admin_jobs._ACTIVE.clear()
    admin_jobs._release_durable()


def test_an_unaudited_start_refuses_to_spawn(monkeypatch):
    client, spawned = _client(monkeypatch, audit=lambda *a, **k: False)
    response = client.post("/api/admin/jobs/full_backtest/start", json={})
    assert response.status_code == 503
    assert "could not be audited" in response.json()["detail"]
    assert spawned == [], "the process must not start when its start is not on the chain"
    assert admin_jobs._RUNS == {}, "a refused run must not be left behind"
    assert admin_jobs._ACTIVE == {}, "the job must not be left marked active"


def test_an_audit_that_raises_does_not_start_the_job(monkeypatch):
    def _boom(*a, **k):
        raise RuntimeError("audit table unavailable")

    client, spawned = _client(monkeypatch, audit=_boom)
    response = client.post("/api/admin/jobs/full_backtest/start", json={})
    # The raise is the caller's own audit helper failing; whatever the status,
    # the process must not exist.
    assert response.status_code >= 500
    assert spawned == []
    assert admin_jobs._ACTIVE == {}


def test_the_shared_helper_reports_whether_the_row_committed(monkeypatch):
    """`_log_superadmin_action` must be able to say "not written"."""
    from api.superadmin import _shared

    class _NoDb:
        def __call__(self):
            raise RuntimeError("database unavailable")

    monkeypatch.setattr("database.connection.SessionLocal", _NoDb(), raising=False)
    assert _shared._log_superadmin_action("owner", "test.action", {}) is False

    with pytest.raises(_shared.AuditUnavailable):
        _shared.require_superadmin_audit("owner", "test.action", {})


def test_a_finish_is_attributed_to_the_operator_who_started_the_run(monkeypatch):
    written: list[tuple[str, str, dict]] = []

    def _audit(user, action, detail):
        written.append((user, action, detail))
        return True

    client, _ = _client(monkeypatch, audit=_audit)
    run_id = client.post("/api/admin/jobs/full_backtest/start", json={}).json()["run_id"]

    run = admin_jobs._RUNS[run_id]
    assert run.actor == "owner"
    run.status = "succeeded"
    admin_jobs._on_finish(run)

    finishes = [(actor, detail) for actor, action, detail in written if action == "admin_job.finish"]
    assert finishes, "finishing a run must be audited"
    assert finishes[0][0] == "owner", "a run's finish belongs to the operator who started it"
    assert finishes[0][1]["status"] == "succeeded"


def test_cancel_says_whether_it_was_recorded(monkeypatch):
    client, _ = _client(monkeypatch, audit=lambda *a, **k: False)
    # Start is refused while the audit is down, so seed a run directly.
    run = admin_jobs._Run(run_id="r1", job_id="full_backtest", actor="owner")
    admin_jobs._RUNS["r1"] = run
    cancelled = client.post("/api/admin/jobs/runs/r1/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["audit_acknowledged"] is False
