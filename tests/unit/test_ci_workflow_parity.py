# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
tests/unit/test_ci_workflow_parity.py
=====================================
Since 2026-12-14 the full suite runs once, in `ci.yml` (`tests.yml` keeps
only its gate jobs). The history below is why the remaining checks exist: they
pin that the one copy runs in the environment its gate assumes.

Before that, `ci.yml` and `tests.yml` both ran the suite against the same
coverage gate, and had to run it in the same environment, or the gate meant two
things.

They are not redundant — `tests.yml` runs on pull requests to `develop` as
well as `main`, which `ci.yml` does not cover. (Until 2026-12-13 it also fired
on pushes to `claude/**` and `copilot/**`; those branches are now tested through
their pull request, see test_ci_runs_once_per_change.py.) But it had no postgres service and set no `DATABASE_URL`,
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


def _workflows_running_the_full_suite() -> list[str]:
    """Every workflow with a job that runs the coverage-measured `pytest tests/` suite."""
    found = []
    for path in sorted(_WORKFLOWS.glob("*.yml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for job in (doc.get("jobs") or {}).values():
            if any(
                "pytest tests/" in str(step.get("run", "")) and "--cov" in str(step.get("run", ""))
                for step in (job or {}).get("steps") or []
            ):
                found.append(path.name)
                break
    return found


def test_the_full_suite_runs_in_exactly_one_workflow():
    """Since 2026-12-14 the suite runs once, in ci.yml.

    ci.yml and tests.yml both ran the full 16-shard suite on the same pull
    requests and main pushes, with the same command and gate, so every change
    queued the shards twice behind a queue of about six concurrent jobs. The
    parity tests that used to stand here existed to keep the two copies
    measuring the same thing; with one copy there is nothing to keep in step,
    and a second copy coming back is what this test refuses.
    """
    assert _workflows_running_the_full_suite() == ["ci.yml"]
    jobs = yaml.safe_load((_WORKFLOWS / "tests.yml").read_text(encoding="utf-8"))["jobs"]
    assert not {"test", "coverage", "coverage-gate"} & set(jobs), sorted(jobs)


def test_the_suite_runs_with_its_services():
    """A missing database once moved coverage by two points (71.53% vs 69.60%)."""
    assert {"postgres", "redis"} <= set(_test_job("ci.yml")["services"])


def test_the_suite_runs_against_a_database():
    env = _coverage_step(_test_job("ci.yml"))["env"]
    assert "DATABASE_URL" in env, "ci.yml runs the suite with no database configured"
    assert env.get("HOPEFX_REQUIRE_POSTGRES") == "1", "a missing database must fail, not skip"


def test_the_suite_gates_at_seventy_percent():
    assert _gate_threshold("ci.yml") == "70"


def test_the_suite_uses_the_coverage_config():
    assert "--cov-config=.coveragerc" in _coverage_step(_test_job("ci.yml"))["run"]


def test_the_suite_selects_the_fast_tests():
    """A different marker expression changes what is measured."""
    assert "not slow and not e2e" in _coverage_step(_test_job("ci.yml"))["run"]


def test_core_keeps_its_eighty_percent_floor():
    """The one floor only tests.yml enforced moved to ci.yml with the suite."""
    text = (_WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
    assert 'coverage report --rcfile=.coveragerc --include="core/*" --fail-under=80' in text


def test_the_postgres_service_is_reachable_at_the_url_the_env_points_to():
    """Wiring check: a service on a different port would fail at connect time."""
    job = _test_job("ci.yml")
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


# --- The PostgreSQL client must match the PostgreSQL service ------------------------------------
#
# Hosted run 2026-12-06 (test (3.12, 3), head d5be1543d): tests.yml had no client step, so the
# restore proof used the runner image's own PostgreSQL 18 `pg_dump`, which writes
# `SET transaction_timeout = 0;` (a 17+ setting) into a dump the `postgres:16` service then
# refused. Every workflow that runs the unfiltered-by-slow suite against a Postgres service must
# put a client of the SERVICE's major on PATH before pytest, and must compare majors in its own step.

_PG_CLIENT_STEP = "PostgreSQL client from the service's own image"


def _workflows_running_the_suite_against_postgres() -> list[str]:
    found = []
    for path in sorted(_WORKFLOWS.glob("*.yml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for job in (doc.get("jobs") or {}).values():
            services = (job or {}).get("services") or {}
            has_pg = any("postgres" in str((svc or {}).get("image", "")) for svc in services.values())
            runs_suite = any(
                "pytest tests/" in str(step.get("run", "")) and "not slow" in str(step.get("run", ""))
                for step in (job or {}).get("steps") or []
            )
            if has_pg and runs_suite:
                found.append(path.name)
                break
    return found


def test_the_suite_workflows_with_postgres_are_found():
    # Guards the guard: an empty list would make the parametrised checks below vacuous.
    assert "ci.yml" in _workflows_running_the_suite_against_postgres()


@pytest.mark.parametrize("filename", ["ci.yml"])
def test_postgres_client_comes_from_the_service_image_before_pytest(filename):
    doc = yaml.safe_load((_WORKFLOWS / filename).read_text(encoding="utf-8"))
    job = doc["jobs"]["test"]
    steps = job["steps"]
    names = [str(s.get("name", "")) for s in steps]
    idx = next((i for i, n in enumerate(names) if n.startswith(_PG_CLIENT_STEP)), None)
    assert idx is not None, f"{filename} has no '{_PG_CLIENT_STEP}' step"
    suite_idx = steps.index(_coverage_step(job))
    assert idx < suite_idx, "the client step must run before the pytest step"

    run = steps[idx]["run"]
    service_image = job["services"]["postgres"]["image"]
    # No hard-coded second copy of the image: it is read from the running service container.
    assert not re.search(r"postgres:\d", run), "client step hard-codes a postgres image tag"
    assert "docker ps" in run and "publish=5432" in run
    # Wrappers for both tools, put on PATH for later steps.
    assert "psql pg_dump" in run and "$GITHUB_PATH" in run
    # Majors compared, and a mismatch fails THIS step rather than the restore test's traceback.
    assert "pg_dump --version" in run and "SHOW server_version_num" in run
    assert re.search(r'\[ "\$client_major" != "\$server_major" \]', run)
    mismatch = run.split('"$client_major" != "$server_major"', 1)[1]
    assert "exit 1" in mismatch
    # The service really is a PostgreSQL image whose tag fixes a major (what the step derives from).
    assert re.match(r"postgres:\d+", service_image), service_image


def test_every_workflow_that_runs_the_suite_with_postgres_has_the_client_step():
    for filename in _workflows_running_the_suite_against_postgres():
        doc = yaml.safe_load((_WORKFLOWS / filename).read_text(encoding="utf-8"))
        has_step = any(
            str(step.get("name", "")).startswith(_PG_CLIENT_STEP)
            for job in doc["jobs"].values()
            for step in job.get("steps") or []
        )
        assert has_step, f"{filename} runs the suite against Postgres without a matching client"
