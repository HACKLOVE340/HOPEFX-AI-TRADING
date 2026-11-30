# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Admin job run state survives a restart, and an interrupted run is never resumed.

`api/admin_jobs.py` kept run state only in process memory, so a restart erased
every record of a run that was in flight: nothing said it had been running,
nothing said whether it crashed, and the next request knew nothing. The run is
now recorded in a `DurableTaskStore` file. A run whose owning API process died
is detected — by taking the dead process's owner lock, which the kernel releases
on death — and marked FAILED ("interrupted"), a terminal state with no path back
to running. Nothing is re-executed: the only way to do the work again is a fresh
explicit start.
"""

from __future__ import annotations

import hashlib
import inspect
import json
import os
import signal
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]


def _client() -> TestClient:
    from api import admin_jobs
    from api.auth import TokenPayload, get_current_user

    app = FastAPI()
    app.include_router(admin_jobs.router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(
        sub="owner-1", role="superadmin", two_factor_verified=True
    )
    return TestClient(app)


@pytest.fixture
def jobs(monkeypatch, tmp_path):
    from api import admin_jobs

    spawned: list[list[str]] = []
    audits: list[tuple[str, dict]] = []

    def fake_spawn(argv, env, timeout_s, run):
        spawned.append(list(argv))  # left "running"; the test finishes it

    def fake_audit(user, action, detail):
        audits.append((action, dict(detail)))
        return True

    monkeypatch.setattr(admin_jobs, "_spawn", fake_spawn)
    monkeypatch.setattr(admin_jobs, "_audit", fake_audit)
    monkeypatch.setattr(admin_jobs, "_store_path_override", str(tmp_path / "admin_jobs.sqlite3"))
    admin_jobs._RUNS.clear()
    admin_jobs._ACTIVE.clear()
    yield admin_jobs, spawned, audits, tmp_path
    admin_jobs._RUNS.clear()
    admin_jobs._ACTIVE.clear()
    admin_jobs._release_durable()


def _simulate_restart_of(admin_jobs, run_id: str, tmp_path: Path) -> None:
    """Leave the durable row exactly as a process killed mid-run leaves it.

    The row stays RUNNING and names an owner lock that nobody holds any more (the
    kernel released it when the process died). This process's memory of the run
    is gone, as it would be in a fresh process.
    """
    from ai.jobs.durable import RUNNING

    store = admin_jobs._durable()
    row = store.task(run_id)
    assert row["state"] == RUNNING
    dead_lock = tmp_path / "admin_job_owners" / "dead-process.lock"
    dead_lock.parent.mkdir(parents=True, exist_ok=True)
    dead_lock.write_bytes(b"")
    params = json.loads(row["params"])
    params["owner_lock"] = str(dead_lock)
    with store._conn() as c:  # what the dead process wrote, nothing more
        c.execute("UPDATE durable_tasks SET params=? WHERE task_id=?", (json.dumps(params), run_id))
    admin_jobs._RUNS.clear()
    admin_jobs._ACTIVE.clear()


def test_a_started_run_is_recorded_durably(jobs):
    admin_jobs, _spawned, _audits, _tmp = jobs
    from ai.jobs.durable import RUNNING

    run_id = _client().post("/api/admin/jobs/full_backtest/start", json={}).json()["run_id"]
    row = admin_jobs._durable().task(run_id)
    assert row["state"] == RUNNING
    assert row["name"] == "full_backtest" and row["owner"] == "owner-1"


def test_an_orphaned_run_is_marked_interrupted_and_never_reexecuted(jobs):
    admin_jobs, spawned, audits, tmp_path = jobs
    from ai.jobs.durable import FAILED

    c = _client()
    run_id = c.post("/api/admin/jobs/retrain_model/start", json={}).json()["run_id"]
    assert len(spawned) == 1

    _simulate_restart_of(admin_jobs, run_id, tmp_path)

    # The next request after the "restart" detects it.
    r = c.get(f"/api/admin/jobs/runs/{run_id}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "interrupted"
    assert body["recorded"] is True
    assert "not resumed" in body["reason"]

    row = admin_jobs._durable().task(run_id)
    assert row["state"] == FAILED, "an orphan must end in a terminal state with no edge back to running"
    events = [h["event"] for h in admin_jobs._durable().history(run_id)]
    assert "state:running->failed" in events
    assert "resumed_after_interrupt" not in events

    # Nothing was re-executed: not by the detection, not by listing, not later.
    c.get("/api/admin/jobs")
    c.get(f"/api/admin/jobs/runs/{run_id}")
    assert len(spawned) == 1, "an interrupted run must never be re-spawned automatically"
    assert any(a == "admin_job.interrupted" and d["run_id"] == run_id for a, d in audits)

    # The job is not left blocked, and doing the work again needs an explicit,
    # new, separately audited start with a different run id.
    r2 = c.post("/api/admin/jobs/retrain_model/start", json={})
    assert r2.status_code == 200, r2.text
    assert r2.json()["run_id"] != run_id
    assert len(spawned) == 2
    assert admin_jobs._durable().task(run_id)["state"] == FAILED


def test_a_run_whose_owner_is_alive_is_left_running(jobs):
    """Another worker's live run must not be failed: up to 4 workers share the file."""
    admin_jobs, spawned, _audits, tmp_path = jobs
    from ai.jobs.durable import RUNNING

    c = _client()
    run_id = c.post("/api/admin/jobs/full_backtest/start", json={}).json()["run_id"]
    # This process is alive and holds its owner lock: forget the run in memory
    # (as a sibling worker would never have had it) and reconcile.
    admin_jobs._RUNS.clear()
    admin_jobs._ACTIVE.clear()
    assert admin_jobs._reconcile_orphans() == []
    assert admin_jobs._durable().task(run_id)["state"] == RUNNING
    body = c.get(f"/api/admin/jobs/runs/{run_id}").json()
    assert body["status"] == "running" and body["recorded"] is True
    assert len(spawned) == 1


_PREVIOUS_PROCESS = textwrap.dedent(
    """
    import sys, time
    from api import admin_jobs
    from api.auth import TokenPayload
    admin_jobs._store_path_override = sys.argv[1]
    admin_jobs._spawn = lambda argv, env, timeout_s, run: None
    admin_jobs._audit = lambda *a, **k: True
    out = admin_jobs.start_job("full_backtest", None, TokenPayload(sub="owner-1", role="superadmin"))
    print(out["run_id"], flush=True)
    time.sleep(120)
    """
)


def test_a_real_process_killed_mid_run_is_detected_only_after_it_dies(jobs):
    admin_jobs, spawned, _audits, tmp_path = jobs
    from ai.jobs.durable import FAILED, RUNNING

    proc = subprocess.Popen(  # nosec B603 - fixed argv, test only
        [sys.executable, "-c", _PREVIOUS_PROCESS, str(tmp_path / "admin_jobs.sqlite3")],
        cwd=str(REPO),
        env={**os.environ, "PYTHONPATH": str(REPO)},
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    try:
        assert proc.stdout is not None
        run_id = proc.stdout.readline().strip()
        assert run_id, "the previous process did not start a run"
        # While it lives, its lock is held: the run is not an orphan.
        assert admin_jobs._reconcile_orphans() == []
        assert admin_jobs._durable().task(run_id)["state"] == RUNNING
        proc.send_signal(signal.SIGKILL)  # no clean finish is recorded
        proc.wait(timeout=10)
        deadline = time.monotonic() + 5
        found: list[str] = []
        while time.monotonic() < deadline and not found:
            found = admin_jobs._reconcile_orphans()
        assert found == [run_id]
        assert admin_jobs._durable().task(run_id)["state"] == FAILED
        assert spawned == [], "this process never spawned it, and must not now"
    finally:
        if proc.poll() is None:
            proc.kill()


def test_an_interrupted_record_cannot_be_moved_back_to_running(jobs):
    admin_jobs, _spawned, _audits, tmp_path = jobs
    from ai.jobs.durable import RUNNING, TaskRefused

    run_id = _client().post("/api/admin/jobs/reports/start", json={}).json()["run_id"]
    _simulate_restart_of(admin_jobs, run_id, tmp_path)
    assert admin_jobs._reconcile_orphans() == [run_id]
    with pytest.raises(TaskRefused):
        admin_jobs._durable().transition(run_id, RUNNING)


def test_a_draft_started_first_in_a_fresh_process_is_not_an_orphan(jobs, monkeypatch):
    """Opening the store must never drop the owner lock a just-written row names."""
    admin_jobs, _spawned, _audits, _tmp = jobs
    from ai.jobs.durable import RUNNING

    admin_jobs._release_durable()  # nothing open yet, as in a fresh process
    monkeypatch.setattr(admin_jobs, "_draft_async", False)
    monkeypatch.setattr(admin_jobs, "_run_draft", lambda run, prompt: None)  # still in flight
    from api.auth import TokenPayload

    run_id = admin_jobs._start_draft("x", TokenPayload(sub="owner-1", role="superadmin"))["run_id"]
    assert admin_jobs._reconcile_orphans() == []
    assert admin_jobs._durable().task(run_id)["state"] == RUNNING


def test_admin_jobs_never_uses_a_resume_path():
    src = (REPO / "api" / "admin_jobs.py").read_text(encoding="utf-8")
    for banned in ("DurableTaskRunner", "resolve_escalation", "ESCALATED", "CHECKPOINTED"):
        assert banned not in src, banned


def test_a_clean_finish_reports_exactly_as_before(jobs):
    admin_jobs, _spawned, _audits, _tmp = jobs
    from ai.jobs.durable import SUCCEEDED

    c = _client()
    run_id = c.post("/api/admin/jobs/reports/start", json={}).json()["run_id"]
    run = admin_jobs._RUNS[run_id]
    run.status, run.exit_code = "succeeded", 0
    admin_jobs._on_finish(run)

    body = c.get(f"/api/admin/jobs/runs/{run_id}").json()
    # The in-memory answer, with the same keys as before this change.
    assert set(body) == {
        "run_id",
        "job_id",
        "status",
        "started_at",
        "finished_at",
        "exit_code",
        "output_tail",
        "draft_path",
    }
    assert body["status"] == "succeeded" and body["exit_code"] == 0
    cancel = c.post(f"/api/admin/jobs/runs/{run_id}/cancel").json()
    assert cancel["status"] == "succeeded" and cancel["audit_acknowledged"] is True
    assert set(cancel) == set(body) | {"audit_acknowledged"}
    assert admin_jobs._durable().task(run_id)["state"] == SUCCEEDED
    listing = c.get("/api/admin/jobs").json()
    assert all(j["running_run_id"] is None for j in listing)
    assert all(set(j) == {"id", "title", "description", "options", "timeout_s", "running_run_id"} for j in listing)


@pytest.mark.parametrize(
    ("status", "state"),
    [("failed", "failed"), ("timeout", "failed"), ("cancelled", "cancelled")],
)
def test_every_finish_status_is_recorded(jobs, status, state):
    admin_jobs, _spawned, _audits, _tmp = jobs
    run_id = _client().post("/api/admin/jobs/reports/start", json={}).json()["run_id"]
    run = admin_jobs._RUNS[run_id]
    run.status = status
    admin_jobs._on_finish(run)
    row = admin_jobs._durable().task(run_id)
    assert row["state"] == state and row["reason"].split(":")[0] == status


def test_a_start_that_cannot_be_recorded_is_refused(jobs, monkeypatch):
    admin_jobs, spawned, audits, _tmp = jobs

    def broken():
        raise OSError("read-only file system")

    monkeypatch.setattr(admin_jobs, "_durable", broken)
    r = _client().post("/api/admin/jobs/reports/start", json={})
    assert r.status_code == 503, r.text
    assert spawned == [] and audits == []
    assert admin_jobs._RUNS == {} and admin_jobs._ACTIVE == {}


def test_a_failed_finish_write_still_frees_the_job(jobs, monkeypatch):
    admin_jobs, _spawned, _audits, _tmp = jobs
    c = _client()
    run_id = c.post("/api/admin/jobs/reports/start", json={}).json()["run_id"]

    def broken():
        raise OSError("disk full")

    monkeypatch.setattr(admin_jobs, "_durable", broken)
    run = admin_jobs._RUNS[run_id]
    run.status = "succeeded"
    admin_jobs._on_finish(run)
    assert admin_jobs._ACTIVE == {}


def test_an_unaudited_start_leaves_no_running_record(jobs, monkeypatch):
    admin_jobs, spawned, _audits, _tmp = jobs
    from ai.jobs.durable import CANCELLED, PENDING, RUNNING

    monkeypatch.setattr(admin_jobs, "_audit", lambda *a, **k: False)
    r = _client().post("/api/admin/jobs/reports/start", json={})
    assert r.status_code == 503
    rows = admin_jobs._durable().tasks_in_states((PENDING, RUNNING, CANCELLED))
    assert [row["state"] for row in rows] == [CANCELLED]
    assert spawned == []


# --- the separate safety mechanisms are untouched -----------------------------

_JOBS_SHA256 = "c589de520c9e7176b9c4e322788fb38f3db114196ca46bb493b1f57ee99eb6a2"  # pragma: allowlist secret - source hash, not a secret
_BUILD_ARGV_SHA256 = "b8e7be2c32b9da84a2c4005a4f98fe1fb0c3501ac1e5c43fee0c70289bc7b56c"  # pragma: allowlist secret - source hash, not a secret
_CHILD_ENV_SHA256 = "c209304d4c2e80f7d01f33246fb40246428e9294b460163bd1076007566922a4"  # pragma: allowlist secret - source hash, not a secret


def test_the_argv_table_env_scrub_and_2fa_dependency_are_unchanged():
    """Hashes taken at fcc6b5d10, before this change. Any edit to these must be deliberate.

    ``_CHILD_ENV_SHA256`` and ``_JOBS_SHA256`` were deliberately re-taken after
    commit 1a608d59a ("api/admin_jobs.py's learning_resolve job keeps
    LEARNING_CAPTURE_DB"), which gave ``child_env`` an optional ``job`` argument
    and ``Job`` an ``extra_env_passthrough`` field; the canonical jobs JSON now
    includes that field, so the new surface is pinned, not hashed away.
    ``_BUILD_ARGV_SHA256`` is unchanged.

    ``_JOBS_SHA256`` was re-taken a second time when ten read-only / verify jobs
    were added to the catalogue (the commit that adds
    tests/unit/test_admin_job_catalogue.py). ``build_argv`` and ``child_env`` are
    untouched, and the passthrough pin below is kept as strict as before: exactly
    one job, ``learning_resolve``, and nothing else.
    """
    from api import admin_jobs
    from api.superadmin._shared import require_superadmin_2fa

    canon = json.dumps(
        {
            k: {
                "title": j.title,
                "script": j.script,
                "timeout_s": j.timeout_s,
                "option_argv": {n: {v: list(f) for v, f in vals.items()} for n, vals in j.option_argv.items()},
                "extra_env_passthrough": list(j.extra_env_passthrough),
            }
            for k, j in admin_jobs.JOBS.items()
        },
        sort_keys=True,
    )
    assert hashlib.sha256(canon.encode()).hexdigest() == _JOBS_SHA256
    assert hashlib.sha256(inspect.getsource(admin_jobs.build_argv).encode()).hexdigest() == _BUILD_ARGV_SHA256
    assert hashlib.sha256(inspect.getsource(admin_jobs.child_env).encode()).hexdigest() == _CHILD_ENV_SHA256
    assert admin_jobs._BASE_ENV_ALLOWLIST == ("PATH", "LANG", "LC_ALL", "TZ", "HOME")
    # Only these jobs may pass extra env vars through the scrub, and only these
    # file paths (no secrets). audio_retention_purge added 2026-11-30 (owner
    # decision: audio retention enforced by a purge job).
    passthrough = {k: j.extra_env_passthrough for k, j in admin_jobs.JOBS.items() if j.extra_env_passthrough}
    assert passthrough == {
        "learning_resolve": ("LEARNING_CAPTURE_DB",),
        "audio_retention_purge": ("HOPEFX_AUDIO_DIR", "HOPEFX_CONSENT_STORE"),
    }
    routes = [r for r in admin_jobs.router.routes]
    assert len(routes) == 4
    for route in routes:
        assert [d.call for d in route.dependant.dependencies] == [require_superadmin_2fa], route.path
