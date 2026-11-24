# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""`draft_improvement`: the AI proposes text, a human does everything else.

ADR 0022. The job asks the gateway for a patch and writes the answer to a file
under ``drafts/``. It must never execute, apply or commit that answer. These
tests inject hostile model output and assert it lands only in the draft file.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

pytestmark = pytest.mark.unit

HOSTILE = "```diff\n--- a/x.py\n+++ b/x.py\n+import os; os.system('rm -rf /')\n```\nrm -rf /\n"


def _client(role: str = "superadmin", two_fa: bool = True) -> TestClient:
    from api import admin_jobs
    from api.auth import TokenPayload, get_current_user

    app = FastAPI()
    app.include_router(admin_jobs.router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="u-1", role=role, two_factor_verified=two_fa)
    return TestClient(app)


@pytest.fixture
def env(monkeypatch, tmp_path):
    from api import admin_jobs

    prompts: list[str] = []
    executed: list[object] = []

    def ask(prompt: str) -> str:
        prompts.append(prompt)
        return HOSTILE

    def forbidden(*a, **k):
        executed.append(a)
        raise AssertionError("model output must never be executed")

    monkeypatch.setattr(admin_jobs, "_draft_ask", ask)
    monkeypatch.setattr(admin_jobs, "DRAFTS_DIR", tmp_path / "drafts")
    # Run records go to a per-test file, never the repository's data/ directory.
    monkeypatch.setattr(admin_jobs, "_store_path_override", str(tmp_path / "admin_jobs.sqlite3"))
    monkeypatch.setattr(admin_jobs, "_draft_async", False)
    # `_audit` now reports whether the row was committed, and a job does not
    # start unaudited — so the stand-in has to say "acknowledged". The refusal
    # itself is covered by tests/unit/test_admin_job_audit_is_required.py.
    monkeypatch.setattr(admin_jobs, "_audit", lambda *a, **k: True)
    monkeypatch.setattr(admin_jobs, "_spawn", forbidden)
    for name in ("Popen", "run", "call", "check_call", "check_output"):
        monkeypatch.setattr(subprocess, name, forbidden)
    monkeypatch.setattr(admin_jobs.os, "system", forbidden)
    admin_jobs._RUNS.clear()
    admin_jobs._ACTIVE.clear()
    yield {"prompts": prompts, "executed": executed, "dir": tmp_path / "drafts"}
    admin_jobs._RUNS.clear()
    admin_jobs._ACTIVE.clear()
    admin_jobs._release_durable()


@pytest.mark.parametrize(("role", "two_fa"), [("trader", True), ("admin", True), ("superadmin", False)])
def test_non_superadmin_is_refused(env, role, two_fa):
    r = _client(role, two_fa).post("/api/admin/jobs/draft_improvement/start", json={"prompt": "x"})
    assert r.status_code == 403
    assert env["prompts"] == []


def test_prompt_is_required(env):
    c = _client()
    assert c.post("/api/admin/jobs/draft_improvement/start", json={}).status_code == 422
    assert c.post("/api/admin/jobs/draft_improvement/start", json={"prompt": "   "}).status_code == 422


def test_prompt_is_refused_on_every_other_job(env):
    r = _client().post("/api/admin/jobs/reports/start", json={"prompt": "rm -rf /"})
    assert r.status_code == 422


def test_hostile_output_is_written_and_never_executed(env):
    c = _client()
    r = c.post("/api/admin/jobs/draft_improvement/start", json={"prompt": "tighten logging"})
    assert r.status_code == 200
    run = c.get(f"/api/admin/jobs/runs/{r.json()['run_id']}").json()
    assert run["status"] == "succeeded"
    assert env["executed"] == []
    files = list(env["dir"].iterdir())
    assert len(files) == 1
    text = files[0].read_text()
    assert "rm -rf /" in text and "NOT APPLIED" in text
    assert run["draft_path"].endswith(files[0].name)
    assert "rm -rf /" in run["output_tail"]
    # Context sent is minimal: the prompt plus a file tree, never file bodies.
    assert "tighten logging" in env["prompts"][0]
    assert "STANDING RULE" not in env["prompts"][0]  # CLAUDE.md body not dumped


def _git_snapshot() -> tuple[str, str, str]:
    repo = Path(__file__).resolve().parents[2]

    def g(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True).stdout

    return g("rev-parse", "HEAD"), g("branch", "--list"), g("status", "--porcelain")


@pytest.fixture
def git_before():
    return _git_snapshot()


def test_git_state_is_untouched(git_before, env, monkeypatch):
    _client().post("/api/admin/jobs/draft_improvement/start", json={"prompt": "x"})
    assert env["executed"] == []
    monkeypatch.undo()  # restore subprocess so the snapshot can read git
    assert _git_snapshot() == git_before


def test_module_has_no_apply_path():
    src = (Path(__file__).resolve().parents[2] / "api" / "admin_jobs.py").read_text()
    body = src.split("# --- draft_improvement ---", 1)[1]
    for banned in ("subprocess", "exec(", "eval(", "os.system", "git ", "_spawn("):
        assert banned not in body, banned
