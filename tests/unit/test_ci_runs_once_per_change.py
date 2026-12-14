# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Hosted CI must run each heavy pipeline once per change, and drop superseded runs.

Measured 2026-12-13: 118 workflow runs queued behind about six running jobs, with
one pull-request head alone queueing about 110 jobs. Three causes, each pinned here:

* ``tests.yml`` fired on ``push`` to ``claude/**`` and ``copilot/**`` AND on the
  ``pull_request`` for the same branch. Its concurrency group is keyed on
  ``github.ref``, and a push (``refs/heads/x``) and a pull request
  (``refs/pull/N/merge``) have different refs, so the full 16-shard suite ran
  twice for every push to an open pull request.
* ``docker-smoke.yml`` and ``security-scan.yml`` either keyed their group on
  ``github.sha`` (a group per commit supersedes nothing) or had no group, so every
  push queued another complete run behind the stale one.
* ``docker-smoke.yml`` and ``docker-compose-smoke-test.yml`` used the SAME group
  string. Concurrency groups are repository-wide, so when both fired for one
  commit the compose test's ``cancel-in-progress: true`` cancelled the stack smoke
  test.

Nothing here removes a check. ``main`` keeps every run (its runs are the release
record), ``arena/**`` / ``agent/**`` keep their owner-decided push triggers
(2026-11-14), and ``gates-self-hosted.yml`` is untouched.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from scripts.ci import gate_sweep

pytestmark = pytest.mark.unit

_WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"

#: The workflows that queue the most hosted jobs per change.
_HEAVY = (
    "ci.yml",
    "tests.yml",
    "security-scan.yml",
    "docker-smoke.yml",
    "docker-compose-smoke-test.yml",
    "codeql.yml",
    "codacy.yml",
)

_KEEP_MAIN = "${{ github.ref != 'refs/heads/main' }}"


def _doc(name: str) -> dict:
    return yaml.safe_load((_WORKFLOWS / name).read_text(encoding="utf-8")) or {}


def _triggers(doc: dict) -> dict:
    # YAML 1.1 resolves a bare `on:` key to True.
    trig = doc.get("on") if isinstance(doc.get("on"), dict) else doc.get(True)
    return trig if isinstance(trig, dict) else {}


def _push_branches(name: str) -> list[str]:
    push = _triggers(_doc(name)).get("push")
    return list(push.get("branches") or []) if isinstance(push, dict) else []


def test_tests_workflow_does_not_also_run_on_pushes_to_session_branches():
    """A session branch with an open PR is tested through the PR, not a second time by push."""
    branches = _push_branches("tests.yml")
    assert "claude/**" not in branches, branches
    assert "copilot/**" not in branches, branches
    # Still tested where it was: every push to main/develop, every PR, and the owner-decided
    # arena/agent branches.
    assert {"main", "develop", "arena/**", "agent/**"} <= set(branches), branches
    pr = _triggers(_doc("tests.yml")).get("pull_request")
    assert isinstance(pr, dict) and {"main", "develop"} <= set(pr.get("branches") or []), pr


def test_compose_smoke_does_not_also_run_on_pushes_to_session_branches():
    branches = _push_branches("docker-compose-smoke-test.yml")
    assert "claude/**" not in branches, branches
    assert "copilot/**" not in branches, branches
    assert {"main", "develop"} <= set(branches), branches


@pytest.mark.parametrize("name", _HEAVY)
def test_heavy_workflows_cancel_superseded_runs_except_on_main(name):
    conc = _doc(name).get("concurrency")
    assert isinstance(conc, dict), f"{name} has no concurrency group, so stale runs pile up"
    group = str(conc.get("group", ""))
    assert "github.ref" in group, f"{name}: group must be per branch/PR: {group!r}"
    assert "github.sha" not in group, f"{name}: a per-commit group supersedes nothing: {group!r}"
    assert str(conc.get("cancel-in-progress")) == _KEEP_MAIN, (
        f"{name}: superseded runs must be cancelled on branches and PRs, never on main: {conc!r}"
    )


def test_concurrency_groups_are_unique_across_workflows():
    """Groups are repository-wide: two workflows sharing one cancel each other's runs."""
    seen: dict[str, str] = {}
    clashes: list[str] = []
    for path in sorted(_WORKFLOWS.glob("*.yml")):
        conc = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("concurrency")
        if not isinstance(conc, dict):
            continue
        group = str(conc.get("group", ""))
        if group in seen:
            clashes.append(f"{seen[group]} and {path.name}: {group!r}")
        seen[group] = path.name
    assert not clashes, clashes


def test_dropping_session_branch_pushes_loses_no_gate():
    """Every gate script tests.yml runs is one the gate sweep discovers, and tests.yml still runs on pull requests.

    Removing the ``claude/**`` push trigger must not orphan a gate: each one still runs through the pull
    request, and each name it calls is a real ``scripts/ci/gate_*.py`` that ``gate_sweep`` enumerates.
    """
    import re

    text = (_WORKFLOWS / "tests.yml").read_text(encoding="utf-8")
    called = set(re.findall(r"scripts/ci/(gate_[a-z0-9_]+\.py)", text))
    discovered = {p.name for p in gate_sweep.CI_DIR.glob("gate_*.py")} - {"gate_sweep.py"}
    assert called, "tests.yml calls no gate script; the regex no longer reads it"
    assert called <= discovered, f"tests.yml calls gate scripts that do not exist: {sorted(called - discovered)}"
    pr = _triggers(_doc("tests.yml")).get("pull_request") or {}
    assert "main" in (pr.get("branches") or []), "tests.yml no longer runs on pull requests to main"
