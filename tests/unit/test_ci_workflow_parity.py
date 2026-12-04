# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
tests/unit/test_ci_workflow_parity.py
=====================================
`ci.yml` and `tests.yml` run the same suite against the same coverage gate.
They must run it in the same environment, or the gate means two things.

They are not redundant — `tests.yml` also fires on pushes to `claude/**` and
`copilot/**`, which `ci.yml` does not cover, so feature branches get coverage
reporting from it. But it had no postgres service and set no `DATABASE_URL`,
so every DB-backed branch was skipped or took its fallback path. The identical
`.coveragerc` and identical `--cov-fail-under=70` then produced:

    ci.yml     71.53%   pass
    tests.yml  69.60%   fail

The gate was unreachable by construction, and `tests.yml` failed on **every**
commit to main. That is worse than having no gate: a check that can never pass
is a check nobody reads, and it sat red alongside genuine failures all day.

These tests pin the parity rather than the numbers. Coverage will move; what
must not move is the two workflows disagreeing about what they measure.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

_WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"


def _test_job(filename: str) -> dict:
    return yaml.safe_load((_WORKFLOWS / filename).read_text(encoding="utf-8"))["jobs"]["test"]


def _coverage_step(job: dict) -> dict:
    """The step that runs the suite under coverage.

    Since 2026-12-04 the suite is sharded (scripts/ci/shard_tests.py), so this
    step no longer carries the floor itself; `_gate_threshold` reads it from the
    job that combines every shard.
    """
    for step in job["steps"]:
        run = str(step.get("run", ""))
        if "pytest tests/" in run and "--cov" in run:
            return step
    raise AssertionError("no coverage-measured pytest step found")


def _gate_threshold(filename: str) -> str:
    """The whole-suite floor, from the combine job — or from the suite step if unsharded."""
    import re

    jobs = yaml.safe_load((_WORKFLOWS / filename).read_text(encoding="utf-8"))["jobs"]
    for job_name in ("coverage", "test"):
        for step in jobs.get(job_name, {}).get("steps", []):
            run = str(step.get("run", ""))
            m = re.search(r"coverage report[^\n]*--fail-under=(\d+)", run) or re.search(r"--cov-fail-under=(\d+)", run)
            if m and "--include" not in run:
                return m.group(1)
    raise AssertionError(f"{filename}: no whole-suite coverage floor found")


def test_both_workflows_provide_the_same_service_containers():
    """A missing database is why the two disagreed by two percentage points."""
    ci = _test_job("ci.yml")
    tests = _test_job("tests.yml")

    assert sorted(ci["services"]) == sorted(tests["services"]), (
        f"service sets differ: ci.yml={sorted(ci['services'])} tests.yml={sorted(tests['services'])}"
    )


def test_both_workflows_run_the_suite_against_the_same_database():
    ci_env = _coverage_step(_test_job("ci.yml"))["env"]
    tests_env = _coverage_step(_test_job("tests.yml"))["env"]

    assert "DATABASE_URL" in tests_env, "tests.yml runs the suite with no database configured"
    assert ci_env["DATABASE_URL"] == tests_env["DATABASE_URL"], (
        "the two workflows point at different databases, so their coverage cannot be compared"
    )


def test_both_workflows_gate_at_the_same_threshold():
    """If the thresholds ever diverge, the parity above stops mattering."""
    ci_gate = _gate_threshold("ci.yml")
    tests_gate = _gate_threshold("tests.yml")

    assert ci_gate == tests_gate == "70", f"ci.yml gates at {ci_gate}%, tests.yml at {tests_gate}%"


def test_both_workflows_use_the_same_coverage_config():
    """Different configs would measure different file sets under one threshold."""
    ci_run = _coverage_step(_test_job("ci.yml"))["run"]
    tests_run = _coverage_step(_test_job("tests.yml"))["run"]

    assert "--cov-config=.coveragerc" in ci_run
    assert "--cov-config=.coveragerc" in tests_run


def test_both_workflows_select_the_same_tests():
    """A different marker expression changes what is measured."""
    ci_run = _coverage_step(_test_job("ci.yml"))["run"]
    tests_run = _coverage_step(_test_job("tests.yml"))["run"]

    marker = "not slow and not e2e"
    assert marker in ci_run
    assert marker in tests_run


def test_the_postgres_service_is_reachable_at_the_url_the_env_points_to():
    """Wiring check: a service on a different port would fail at connect time."""
    job = _test_job("tests.yml")
    env = _coverage_step(job)["env"]

    assert "5432:5432" in job["services"]["postgres"]["ports"]
    assert "localhost:5432" in env["DATABASE_URL"]


#: A session branch looks like `arena/366e09af-hopefx-ai-trading`: a tool prefix, a short hex id that
#: dies with the session, and a slug. Patterns (`arena/**`) survive; literals do not.
_SESSION_BRANCH = re.compile(r"^(arena|agent|copilot|claude|codex|manus|warp)/[0-9a-f]{6,}[-_]")


def _push_branches(filename: str) -> list[str]:
    """`on.push.branches` of a workflow, read from the YAML rather than grepped.

    Grep was the wrong tool the last time this was measured in this repository: a comment quoting a
    branch name looked identical to a trigger. Here the comment explaining the fix names the dead
    branch it removed, and a text search would have reported the offender still present.
    """
    doc = yaml.safe_load((_WORKFLOWS / filename).read_text(encoding="utf-8")) or {}
    # YAML 1.1 resolves a bare `on:` key to True, so both spellings are checked.
    triggers = doc.get("on") if isinstance(doc.get("on"), dict) else doc.get(True)
    if not isinstance(triggers, dict):
        return []
    push = triggers.get("push")
    if isinstance(push, dict):
        return [b for b in (push.get("branches") or []) if isinstance(b, str)]
    return []


def test_no_workflow_hard_codes_a_session_branch():
    """An allowlist entry naming one session's branch is a trigger with an expiry date.

    `gates-self-hosted.yml` — the workflow its own header calls the gate of record — listed
    `arena/d4139f7a-hopefx-ai-trading`. That branch stopped carrying commits, so every session after
    it was un-gated by a file that looks configured, and nothing failed to say so: the job simply never
    started. A reviewer cannot see this in a diff, because a stale allowlist is not wrong-looking; the
    only fix that holds is a rule that refuses the shape.
    """
    offenders: list[str] = []
    for path in sorted(_WORKFLOWS.glob("*.yml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        triggers = doc.get("on") if isinstance(doc.get("on"), dict) else doc.get(True)
        if not isinstance(triggers, dict):
            continue
        for kind in ("push", "pull_request"):
            block = triggers.get(kind)
            if not isinstance(block, dict):
                continue
            for key in ("branches", "branches-ignore", "paths", "paths-ignore"):
                for value in block.get(key) or []:
                    if isinstance(value, str) and _SESSION_BRANCH.match(value):
                        offenders.append(f"{path.name}: on.{kind}.{key}: {value!r}")
    assert not offenders, (
        f"per-session branch names expire with the session; use a pattern (`arena/**`) or drop the trigger: {offenders}"
    )


def test_the_gate_of_record_fires_where_ci_fires():
    """`gates-self-hosted.yml` must not be narrower than the workflows that duplicate its checks.

    Asserted as a containment, not an equality: `ci.yml` may carry a trigger this gate does not need,
    but a commit that CI sees and the gate of record does not is a commit whose gates were never run —
    which is the failure mode this repository has been paying for since the runner stopped starting.
    """
    gates = _push_branches("gates-self-hosted.yml")
    ci = _push_branches("ci.yml")
    assert {"main", "develop"} <= set(gates), gates
    for pattern in ("arena/**", "agent/**"):
        assert pattern in gates, f"the gate of record is missing {pattern} while ci.yml has it: {gates}"
        assert pattern in ci, f"ci.yml lost {pattern}; update this test with a reason: {ci}"
    dead = [b for b in gates if _SESSION_BRANCH.match(b)]
    assert not dead, f"hard-coded session branch in the gate of record: {dead}"
