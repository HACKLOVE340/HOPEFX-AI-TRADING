# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""ADR 0062 item 4: the bounds on AI-authored pull requests are enforced.

The LLM auto-heal publisher (``security/github_pr_publisher.py``) opens a pull
request from a model-written fix. ADR 0062 (accepted 2026-11-25) made five
conditions part of the decision, not follow-ups. Before this test the publisher
checked none of them:

1. a path in ``ai/vault/protected.py`` is refused before any push;
4. open AI-authored PRs and PRs per day are capped, the PR is labelled
   AI-authored, carries the ``run_id``, the diff digest and "NOT REVIEWED";
5. workflow, hook and settings files are refused whatever the floor says.

Each test drives ``publish()`` with the GitHub calls faked, and asserts that a
refused proposal never reaches ``_create_branch`` (no push happens).
"""

from __future__ import annotations

import base64
from unittest.mock import patch

import pytest

import security.github_pr_publisher as pr_mod


class _Recorder:
    def __init__(self, existing_prs: list[dict] | None = None, list_fails: bool = False):
        self.branches: list[str] = []
        self.prs: list[dict] = []
        self.labels: list[str] = []
        self.existing_prs = existing_prs or []
        self.list_fails = list_fails

    async def get_branch_sha(self, client, repo, branch):
        return "base_sha"

    async def create_branch(self, client, repo, branch, sha):
        self.branches.append(branch)

    async def get_file(self, client, repo, path):
        return {"content": base64.b64encode(b"x = 1\n").decode(), "sha": "file_sha"}

    async def commit_file(self, client, repo, branch, path, content, message, file_sha):
        return "commit_sha"

    async def create_pr(self, client, repo, head, base, title, body, draft=True):
        self.prs.append({"head": head, "body": body, "draft": draft, "title": title})
        return {"number": 7, "html_url": "https://github.com/o/r/pull/7"}

    async def add_label(self, client, repo, pr_number, label):
        self.labels.append(label)

    async def list_ai_prs(self, client, repo):
        if self.list_fails:
            raise RuntimeError("network down")
        return self.existing_prs


def _patched(rec: _Recorder, **env):
    patches = [
        patch.object(pr_mod, "GITHUB_TOKEN", "ghp_test"),
        patch.object(pr_mod, "GITHUB_REPO", "o/r"),
        patch.object(pr_mod, "GITHUB_BASE_BRANCH", "main"),
        patch.object(pr_mod, "_get_branch_sha", rec.get_branch_sha),
        patch.object(pr_mod, "_create_branch", rec.create_branch),
        patch.object(pr_mod, "_get_file", rec.get_file),
        patch.object(pr_mod, "_commit_file", rec.commit_file),
        patch.object(pr_mod, "_create_pr", rec.create_pr),
        patch.object(pr_mod, "_add_label", rec.add_label),
        patch.object(pr_mod, "_list_ai_prs", rec.list_ai_prs),
    ]
    return patches


async def _publish(rec: _Recorder, monkeypatch, **kwargs):
    for name in ("AI_PR_MAX_OPEN", "AI_PR_MAX_PER_DAY"):
        monkeypatch.delenv(name, raising=False)
    for p in _patched(rec):
        p.start()
    try:
        return await pr_mod.GitHubPRPublisher().publish(**kwargs)
    finally:
        patch.stopall()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "target",
    [
        "api/auth.py",  # ai/vault floor
        "risk/manager.py",  # ai/vault floor (directory)
        "security/global_fortress.py",  # ai/vault floor
        ".github/workflows/ci.yml",  # condition 5
        ".pre-commit-config.yaml",  # condition 5
        ".claude/settings.json",  # condition 5 (settings)
        ".git/hooks/pre-commit",  # condition 5 (hooks)
        ".husky/pre-push",  # condition 5 (hooks)
    ],
)
async def test_protected_or_workflow_path_is_refused_before_any_push(monkeypatch, target):
    rec = _Recorder()
    result = await _publish(
        rec,
        monkeypatch,
        endpoint="/api/tca/x",
        original_code="x = 1",
        fix_code="x = 2",
        target_file=target,
    )
    assert result["status"] == "refused", result
    assert result["error"], "a refusal must carry its recorded reason"
    assert rec.branches == [], "a refused proposal must not create a branch"
    assert rec.prs == []


@pytest.mark.asyncio
async def test_endpoint_resolving_to_a_protected_file_is_refused(monkeypatch):
    rec = _Recorder()
    result = await _publish(rec, monkeypatch, endpoint="/api/auth/login", original_code="a", fix_code="b")
    assert result["status"] == "refused"
    assert rec.branches == []


@pytest.mark.asyncio
async def test_allowed_path_opens_a_draft_labelled_not_reviewed_pr(monkeypatch):
    rec = _Recorder()
    result = await _publish(
        rec,
        monkeypatch,
        endpoint="/api/tca/report",
        original_code="x = 1",
        fix_code="x = 2",
        run_id="run-123",
    )
    assert result["status"] == "created", result
    assert len(rec.prs) == 1
    pr = rec.prs[0]
    assert pr["draft"] is True, "AI-authored PRs are always drafts"
    assert "NOT REVIEWED" in pr["body"]
    assert "run-123" in pr["body"]
    assert result["diff_sha256"] in pr["body"]
    assert len(result["diff_sha256"]) == 64
    assert pr_mod.AI_AUTHORED_LABEL in rec.labels


@pytest.mark.asyncio
async def test_missing_run_id_is_stated_not_invented(monkeypatch):
    rec = _Recorder()
    result = await _publish(rec, monkeypatch, endpoint="/api/tca/report", original_code="x = 1", fix_code="x = 2")
    assert result["status"] == "created"
    assert "run_id: not recorded" in rec.prs[0]["body"]


@pytest.mark.asyncio
async def test_open_pr_cap_refuses(monkeypatch):
    rec = _Recorder(
        existing_prs=[
            {"head": {"ref": f"auto-heal/2026-{i}"}, "state": "open", "created_at": "2020-01-01T00:00:00Z"}
            for i in range(3)
        ]
    )
    result = await _publish(rec, monkeypatch, endpoint="/api/tca/report", original_code="x = 1", fix_code="x = 2")
    assert result["status"] == "refused"
    assert "open" in result["error"]
    assert rec.branches == []


@pytest.mark.asyncio
async def test_daily_cap_counts_closed_prs_too(monkeypatch):
    from datetime import datetime, timezone

    today = datetime.now(timezone.utc).strftime("%Y-%m-%dT01:00:00Z")
    rec = _Recorder(
        existing_prs=[{"head": {"ref": f"auto-heal/t-{i}"}, "state": "closed", "created_at": today} for i in range(3)]
    )
    result = await _publish(rec, monkeypatch, endpoint="/api/tca/report", original_code="x = 1", fix_code="x = 2")
    assert result["status"] == "refused"
    assert "today" in result["error"]
    assert rec.branches == []


@pytest.mark.asyncio
async def test_human_branches_do_not_count_toward_the_cap(monkeypatch):
    rec = _Recorder(
        existing_prs=[
            {"head": {"ref": f"feature/{i}"}, "state": "open", "created_at": "2020-01-01T00:00:00Z"} for i in range(10)
        ]
    )
    result = await _publish(rec, monkeypatch, endpoint="/api/tca/report", original_code="x = 1", fix_code="x = 2")
    assert result["status"] == "created"


@pytest.mark.asyncio
async def test_cap_check_failing_refuses_rather_than_publishing(monkeypatch):
    rec = _Recorder(list_fails=True)
    result = await _publish(rec, monkeypatch, endpoint="/api/tca/report", original_code="x = 1", fix_code="x = 2")
    assert result["status"] == "refused"
    assert rec.branches == []


@pytest.mark.asyncio
async def test_unparseable_cap_fails_closed(monkeypatch):
    rec = _Recorder()
    for p in _patched(rec):
        p.start()
    try:
        monkeypatch.setenv("AI_PR_MAX_OPEN", "lots")
        result = await pr_mod.GitHubPRPublisher().publish(
            endpoint="/api/tca/report", original_code="x = 1", fix_code="x = 2"
        )
    finally:
        patch.stopall()
    assert result["status"] == "refused"
    assert rec.branches == []


def test_path_refusal_helper_is_fail_closed_for_odd_input():
    assert pr_mod._path_refusal("") is not None
    assert pr_mod._path_refusal("../etc/passwd") is not None
    assert pr_mod._path_refusal("api/tca.py") is None
