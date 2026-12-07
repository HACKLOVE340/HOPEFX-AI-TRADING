"""ci.yml has a job that BUILDS the frontend and runs everything that needs the build.

Owner decision 2026-12-04 (MASTER_OUTSTANDING §A28): add the frontend CI job.
Before it, nothing in CI ran ``npm run build``: the existing ``frontend`` job
type-checks and runs vitest only, and the Python shards see the one-line
placeholder ``static/index.html`` that ``tests/conftest.py`` writes, so every
build-dependent test skipped (``tests/unit/_frontend_build.py``) and the frontend
ratchets ran only from a developer's pre-commit hook.

This pins the job's contract so it cannot quietly lose a step:

* Node and the ``npm ci`` flags come from the Dockerfile's ``frontend-builder``
  stage — read from the Dockerfile, not restated, so the image and CI install the
  same tree the same way (``--legacy-peer-deps`` is a documented workaround).
* ``npm run typecheck``, ``npm run build`` and ``npm test`` all run.
* Every ``scripts/frontend_*ratchet*.py`` runs with ``--check``; the artifact
  declaration runs with ``--require-build-output``.
* Every test file that uses the build helper runs with
  ``HOPEFX_REQUIRE_FRONTEND_BUILD=1``, so a build that stopped producing output
  fails instead of skipping. A new build-dependent test file must be added.
* Actions are pinned to full commit SHAs and the token is read-only.

GitHub billing blocks hosted jobs (2026-12-04), so this job has not run hosted.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
CI = REPO / ".github" / "workflows" / "ci.yml"
JOB = "frontend-build"


@pytest.fixture(scope="module")
def workflow() -> dict:
    return yaml.safe_load(CI.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def job(workflow) -> dict:
    jobs = workflow["jobs"]
    assert JOB in jobs, f"ci.yml has no `{JOB}` job"
    return jobs[JOB]


def _run_text(job: dict) -> str:
    return "\n".join(str(step.get("run", "")) for step in job["steps"])


def _dockerfile_frontend_stage() -> str:
    text = (REPO / "Dockerfile").read_text(encoding="utf-8")
    start = text.index("AS frontend-builder")
    end = text.index("\nFROM ", start)
    return text[start:end]


def test_existing_job_names_are_kept(workflow) -> None:
    for name in ("frontend", "e2e", "test", "coverage", "pre-commit"):
        assert name in workflow["jobs"], name


def test_node_major_matches_the_dockerfile(job) -> None:
    stage_head = (REPO / "Dockerfile").read_text(encoding="utf-8")
    major = re.search(r"FROM node:(\d+)-alpine AS frontend-builder", stage_head).group(1)
    setup = [s for s in job["steps"] if str(s.get("uses", "")).startswith("actions/setup-node@")]
    assert setup, "no actions/setup-node step"
    assert str(setup[0]["with"]["node-version"]) == major


def test_npm_ci_uses_the_dockerfile_flags(job) -> None:
    flags = re.search(r"RUN npm ci([^\n]*)", _dockerfile_frontend_stage()).group(1).split()
    run = _run_text(job)
    line = next(ln.strip() for ln in run.splitlines() if ln.strip().startswith("npm ci"))
    assert line.split()[2:] == flags, (line, flags)


def test_typecheck_build_and_unit_tests_run(job) -> None:
    run = _run_text(job)
    for command in ("npm run typecheck", "npm run build", "npm test"):
        assert command in run, command


def test_every_frontend_ratchet_runs_in_check_mode(job) -> None:
    run = _run_text(job)
    ratchets = sorted(p.name for p in (REPO / "scripts").glob("frontend_*ratchet*.py"))
    assert ratchets, "no ratchet scripts found"
    for name in ratchets:
        assert re.search(rf"python scripts/{re.escape(name)} --check\b", run), name
    assert "python scripts/frontend_artifact.py --require-build-output" in run


def test_every_build_dependent_test_file_runs_with_the_build_required(job) -> None:
    users = sorted(
        str(p.relative_to(REPO))
        for p in (REPO / "tests").rglob("test_*.py")
        if re.search(
            r"^from tests\.unit\._frontend_build import", p.read_text(encoding="utf-8", errors="replace"), re.M
        )
    )
    assert users, "no test imports tests/unit/_frontend_build.py"
    steps = [s for s in job["steps"] if "pytest" in str(s.get("run", ""))]
    assert steps, "no pytest step"
    step = steps[0]
    assert str(step.get("env", {}).get("HOPEFX_REQUIRE_FRONTEND_BUILD")) == "1"
    for path in [*users, "tests/unit/test_the_server_serves_the_app_it_claims.py"]:
        assert path in step["run"], path


def test_actions_are_pinned_and_the_token_is_read_only(job) -> None:
    assert job.get("permissions") == {"contents": "read"}
    for step in job["steps"]:
        uses = step.get("uses")
        if uses:
            assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", uses), uses
    checkout = next(s for s in job["steps"] if str(s.get("uses", "")).startswith("actions/checkout@"))
    assert checkout["with"]["persist-credentials"] is False
