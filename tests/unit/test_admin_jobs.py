# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Superadmin heavy jobs: fixed argv, scrubbed env, process-group kill.

The jobs API exists so heavy work (retraining, a large backtest, reports) can be
started without a free-form terminal. Every property that makes that safe is
pinned here: only a 2FA superadmin reaches it, the argv is a constant chosen
from a fixed table, the child environment carries no secrets, and a timeout or
cancel kills the whole process group, not just the direct child.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]


def _client(role: str = "superadmin", two_fa: bool = True) -> TestClient:
    from api import admin_jobs
    from api.auth import TokenPayload, get_current_user

    app = FastAPI()
    app.include_router(admin_jobs.router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="u-1", role=role, two_factor_verified=two_fa)
    return TestClient(app)


@pytest.fixture(autouse=True)
def _fake_spawn(monkeypatch, tmp_path):
    """Never start a real training run from a unit test."""
    from api import admin_jobs

    # Run records go to a per-test file, never the repository's data/ directory.
    monkeypatch.setattr(admin_jobs, "_store_path_override", str(tmp_path / "admin_jobs.sqlite3"))

    calls: list[dict] = []

    def fake(argv, env, timeout_s, run):
        calls.append({"argv": list(argv), "env": dict(env), "timeout_s": timeout_s})
        # Leave the run "running" so 409 can be observed; tests finish it.

    monkeypatch.setattr(admin_jobs, "_spawn", fake)
    # `_audit` now reports whether the row was committed, and a job does not
    # start unaudited — so the stand-in has to say "acknowledged". The refusal
    # itself is covered by tests/unit/test_admin_job_audit_is_required.py.
    monkeypatch.setattr(admin_jobs, "_audit", lambda *a, **k: True)
    admin_jobs._RUNS.clear()
    admin_jobs._ACTIVE.clear()
    yield calls
    admin_jobs._RUNS.clear()
    admin_jobs._ACTIVE.clear()
    admin_jobs._release_durable()


@pytest.mark.parametrize(("role", "two_fa"), [("trader", True), ("admin", True), ("superadmin", False)])
def test_only_a_2fa_superadmin_reaches_any_route(role, two_fa):
    c = _client(role, two_fa)
    assert c.get("/api/admin/jobs").status_code == 403
    assert c.post("/api/admin/jobs/reports/start", json={}).status_code == 403
    assert c.get("/api/admin/jobs/runs/x").status_code == 403
    assert c.post("/api/admin/jobs/runs/x/cancel").status_code == 403


def test_list_shape():
    body = _client().get("/api/admin/jobs").json()
    ids = {j["id"] for j in body}
    assert {"retrain_model", "full_backtest", "reports"} <= ids
    for j in body:
        assert set(j) == {"id", "title", "description", "options", "timeout_s", "running_run_id"}
        assert all(isinstance(v, list) and v for v in j["options"].values())
        assert j["running_run_id"] is None


def test_unknown_job_404_and_unknown_run_404():
    c = _client()
    assert c.post("/api/admin/jobs/nope/start", json={}).status_code == 404
    assert c.get("/api/admin/jobs/runs/nope").status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        {"options": {"years": "8; rm -rf /"}},
        {"options": {"bogus": "8"}},
        {"argv": ["-c", "print(1)"]},
        {"options": {"years": 8}},
    ],
)
def test_free_form_input_is_rejected(body, _fake_spawn):
    r = _client().post("/api/admin/jobs/retrain_model/start", json=body)
    assert r.status_code == 422, r.text
    assert _fake_spawn == []


def test_argv_is_constant_and_env_is_scrubbed(monkeypatch, _fake_spawn):
    monkeypatch.setenv("SECURITY_JWT_SECRET", "s3cret")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@h/db")
    monkeypatch.setenv("OANDA_API_KEY", "k")
    r = _client().post("/api/admin/jobs/retrain_model/start", json={"options": {"years": "20"}})
    assert r.status_code == 200, r.text
    call = _fake_spawn[0]
    assert call["argv"] == [sys.executable, str(REPO / "ml" / "train_with_macro.py"), "--years", "20"]
    from api.admin_jobs import _BASE_ENV_ALLOWLIST

    allowed = set(_BASE_ENV_ALLOWLIST) | {"PYTHONPATH", "PYTHONNOUSERSITE", "PYTHONDONTWRITEBYTECODE"}
    assert set(call["env"]) <= allowed
    assert "s3cret" not in repr(call["env"]) and "postgresql" not in repr(call["env"])


def test_every_job_argv_resolves_to_a_real_entry_point():
    from api.admin_jobs import JOBS, build_argv

    for job in JOBS.values():
        for name, values in job.options.items():
            for v in values:
                argv = build_argv(job, {name: v})
                assert argv[0] == sys.executable
                assert Path(argv[1]).is_file(), argv


def test_second_start_is_409_and_run_shape(_fake_spawn):
    c = _client()
    run_id = c.post("/api/admin/jobs/reports/start", json={}).json()["run_id"]
    assert c.post("/api/admin/jobs/reports/start", json={}).status_code == 409
    run = c.get(f"/api/admin/jobs/runs/{run_id}").json()
    assert set(run) == {
        "run_id",
        "job_id",
        "status",
        "started_at",
        "finished_at",
        "exit_code",
        "output_tail",
        "draft_path",
    }
    assert run["status"] == "running" and run["job_id"] == "reports"
    listed = {j["id"]: j for j in c.get("/api/admin/jobs").json()}
    assert listed["reports"]["running_run_id"] == run_id


def test_timeout_kills_the_whole_process_group(tmp_path):
    from api import admin_jobs

    pidfile = tmp_path / "grandchild.pid"
    code = (
        "import subprocess,sys,time;"
        "p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)']);"
        f"open({str(pidfile)!r},'w').write(str(p.pid));print('started',flush=True);time.sleep(60)"
    )
    run = admin_jobs._Run(run_id="t1", job_id="test")
    admin_jobs._real_spawn([sys.executable, "-c", code], dict(os.environ), 2, run, wait=True)
    assert run.status == "timeout"
    assert "started" in run.output_tail
    gpid = int(pidfile.read_text())
    deadline = time.time() + 5
    while time.time() < deadline:
        try:
            os.kill(gpid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.1)
    else:
        pytest.fail("grandchild survived the timeout")


def test_output_tail_is_capped():
    from api import admin_jobs

    run = admin_jobs._Run(run_id="t2", job_id="test")
    admin_jobs._real_spawn([sys.executable, "-c", "print('x'*100000)"], dict(os.environ), 30, run, wait=True)
    assert run.status == "succeeded" and run.exit_code == 0
    assert len(run.output_tail) <= admin_jobs.OUTPUT_TAIL_CHARS


def test_router_is_registered_on_the_production_app():
    src = (REPO / "core" / "router_registry.py").read_text(encoding="utf-8")
    assert "from api.admin_jobs import router" in src


# ── Jobs added 2026-10-02: Monte Carlo, documentation figures, schema check ──
@pytest.mark.parametrize(
    ("job_id", "options", "expected_tail"),
    [
        ("monte_carlo", {}, ["scripts/reconcile_backtest.py", "--mc-runs", "200"]),
        ("monte_carlo", {"runs": "1000"}, ["scripts/reconcile_backtest.py", "--mc-runs", "1000"]),
        ("doc_metrics", {}, ["scripts/doc_metrics.py", "--check"]),
        ("doc_metrics", {"mode": "sync"}, ["scripts/doc_metrics.py", "--sync"]),
        ("reports", {"report": "schema_migrations"}, ["scripts/schema_migration_check.py"]),
    ],
)
def test_new_jobs_have_constant_argv_and_scrubbed_env(monkeypatch, _fake_spawn, job_id, options, expected_tail):
    monkeypatch.setenv("SECURITY_JWT_SECRET", "s3cret")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@h/db")
    r = _client().post(f"/api/admin/jobs/{job_id}/start", json={"options": options})
    assert r.status_code == 200, r.text
    call = _fake_spawn[0]
    script, *flags = expected_tail
    assert call["argv"] == [sys.executable, str(REPO / script), *flags]
    from api.admin_jobs import _BASE_ENV_ALLOWLIST

    assert set(call["env"]) <= set(_BASE_ENV_ALLOWLIST) | {"PYTHONPATH", "PYTHONNOUSERSITE", "PYTHONDONTWRITEBYTECODE"}
    assert "s3cret" not in repr(call["env"]) and "postgresql" not in repr(call["env"])


@pytest.mark.parametrize(
    ("job_id", "options"),
    [
        ("monte_carlo", {"runs": "5000"}),
        ("monte_carlo", {"runs": "200 --cost 0"}),
        ("doc_metrics", {"mode": "refresh"}),
        ("doc_metrics", {"mode": "--sync; id"}),
        ("reports", {"report": "../../etc/passwd"}),
    ],
)
def test_new_jobs_reject_unknown_options(_fake_spawn, job_id, options):
    r = _client().post(f"/api/admin/jobs/{job_id}/start", json={"options": options})
    assert r.status_code == 422, r.text
    assert _fake_spawn == []


def test_new_jobs_are_listed():
    listed = {j["id"]: j for j in _client().get("/api/admin/jobs").json()}
    assert listed["monte_carlo"]["options"] == {"runs": ["200", "1000"]}
    assert listed["doc_metrics"]["options"] == {"mode": ["check", "sync"]}
    assert "schema_migrations" in listed["reports"]["options"]["report"]


def test_learning_resolve_passes_through_a_non_default_capture_db(monkeypatch, _fake_spawn):
    """``LEARNING_CAPTURE_DB`` is read-only, non-secret config (a file path), not
    a secret or the DB URL. The scrub must still drop everything else."""
    monkeypatch.setenv("SECURITY_JWT_SECRET", "s3cret")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@h/db")
    monkeypatch.setenv("LEARNING_CAPTURE_DB", "/var/lib/hopefx/custom_capture.sqlite")
    r = _client().post("/api/admin/jobs/learning_resolve/start", json={})
    assert r.status_code == 200, r.text
    call = _fake_spawn[0]
    assert call["env"].get("LEARNING_CAPTURE_DB") == "/var/lib/hopefx/custom_capture.sqlite"
    from api.admin_jobs import _BASE_ENV_ALLOWLIST

    allowed = set(_BASE_ENV_ALLOWLIST) | {
        "PYTHONPATH",
        "PYTHONNOUSERSITE",
        "PYTHONDONTWRITEBYTECODE",
        "LEARNING_CAPTURE_DB",
    }
    assert set(call["env"]) <= allowed
    assert "s3cret" not in repr(call["env"]) and "postgresql" not in repr(call["env"])


def test_other_jobs_never_receive_learning_capture_db(monkeypatch, _fake_spawn):
    monkeypatch.setenv("LEARNING_CAPTURE_DB", "/var/lib/hopefx/custom_capture.sqlite")
    r = _client().post("/api/admin/jobs/retrain_model/start", json={"options": {"years": "20"}})
    assert r.status_code == 200, r.text
    call = _fake_spawn[0]
    assert "LEARNING_CAPTURE_DB" not in call["env"]
