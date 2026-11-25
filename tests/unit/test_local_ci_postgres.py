"""local_ci's Postgres-marked tests job and its --pytest-path subset.

GitHub Actions runs the Alembic chain, create_all() and restore tests against a
real PostgreSQL service. Locally those tests skip without a server, and a skip
proves nothing, so the job is UNMEASURED unless ``LOCAL_CI_POSTGRES_URL`` names a
server and every test ran.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from scripts import local_ci

pytestmark = pytest.mark.unit


# ── Postgres-marked tests ───────────────────────────────────────────────────


def test_postgres_job_is_unmeasured_when_no_url(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in local_ci.POSTGRES_URL_ENVS:
        monkeypatch.delenv(var, raising=False)
    job = local_ci.plan_postgres_job("3.12", "/py")
    assert job.status == local_ci.UNMEASURED
    assert local_ci.POSTGRES_URL_ENV in job.reason
    assert not job.argv, "nothing may be run without a URL"


def test_postgres_job_runs_the_postgres_tests_requiring_a_server(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(local_ci.POSTGRES_URL_ENV, "postgresql://u@127.0.0.1:5432/postgres")
    job = local_ci.plan_postgres_job("3.12", "/py")
    assert job.argv[:3] == ["/py", "-m", "pytest"]
    for test in local_ci.POSTGRES_TESTS:
        assert (REPO / test).is_file(), test
        assert test in job.argv
    env = local_ci.postgres_env()
    assert env["HOPEFX_REQUIRE_POSTGRES"] == "1"
    assert env["TEST_POSTGRES_URL"] == "postgresql://u@127.0.0.1:5432/postgres"
    assert env["HOPEFX_TEST_PG_URL"] == env["TEST_POSTGRES_URL"]


def test_a_skipped_postgres_test_is_not_a_pass(tmp_path: Path) -> None:
    junit = tmp_path / "j.xml"
    junit.write_text(
        '<testsuites><testsuite><testcase classname="tests.unit.t" name="a" file="tests/unit/t.py"/>'
        '<testcase classname="tests.unit.t" name="b" file="tests/unit/t.py"><skipped message="no server"/></testcase>'
        "</testsuite></testsuites>"
    )
    job = local_ci.Job("postgres-tests", "3.12", ["x"], exit_code=0)
    local_ci.classify_postgres(job, junit)
    assert job.status == local_ci.UNMEASURED
    assert "skipped" in job.reason


def test_pytest_path_replaces_the_default_suite_and_is_in_the_recorded_argv() -> None:
    interp = local_ci.Interp("3.12", sys.executable, "3.12.0", True)
    jobs = local_ci.plan_jobs("full", [interp], REPO, False, [], ["tests/unit/test_local_ci.py"])
    argv = next(j.argv for j in jobs if j.name == "pytest-fast")
    assert "tests/unit/test_local_ci.py" in argv
    assert "tests/" not in argv, "a subset run must not also run the whole suite"
    default = local_ci.plan_jobs("full", [interp], REPO, False, [])
    assert "tests/" in next(j.argv for j in default if j.name == "pytest-fast")


def test_full_profile_plans_the_postgres_job_and_fast_does_not() -> None:
    interp = local_ci.Interp("3.12", sys.executable, "3.12.0", True)
    assert any(j.name == "postgres-tests" for j in local_ci.plan_jobs("full", [interp], REPO, False, []))
    assert not any(j.name == "postgres-tests" for j in local_ci.plan_jobs("fast", [interp], REPO, False, []))


@pytest.mark.parametrize("var", ["LOCAL_CI_POSTGRES_URL", "TEST_POSTGRES_URL", "HOPEFX_TEST_PG_URL"])
def test_any_of_the_documented_url_variables_enables_the_job(monkeypatch: pytest.MonkeyPatch, var: str) -> None:
    for name in local_ci.POSTGRES_URL_ENVS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv(var, "postgresql://u@127.0.0.1:5432/postgres")
    job = local_ci.plan_postgres_job("3.12", "/py")
    assert job.argv, f"{var} was ignored"
    assert local_ci.postgres_env()["TEST_POSTGRES_URL"] == "postgresql://u@127.0.0.1:5432/postgres"
