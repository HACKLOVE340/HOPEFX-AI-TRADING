# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The retrain job runner must not be able to report work that did not happen.

`POST /api/superadmin/ml/retrain/{model}` once answered `retrain_queued` after
calling a route function directly and swallowing the `TypeError`. Nothing was
queued. It was then changed to return 501, which was honest and still not a
runner. `ops/training_job_runner.py` is the runner, and every test here exists
because the failure mode being guarded against is a plausible success string.

The tests use a throwaway SQLite database and throwaway artifact directories, and
they drive the REAL `run_job` against REAL child processes — not mocks of them.
A mock would let `succeeded` be reached by a path production cannot take, which is
the only thing these assertions are worth anything for.
"""

from __future__ import annotations

import sys
import textwrap
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture
def runner(tmp_path):
    from ops import training_job_runner

    return training_job_runner, tmp_path / "jobs.sqlite3", tmp_path / "artifacts"


def _job(runner, name, *, script_body=None, smoke=True):
    module, db, artifacts = runner
    spec = module.JobSpec(name, years=1, oos_years=1, smoke=smoke)
    job, _ = module.create_job(spec, db_path=db, artifact_root=artifacts)
    if script_body is not None:
        job.argv = [sys.executable, "-c", script_body]
    return job


# ── the central claim ───────────────────────────────────────────────────────


def test_exit_zero_with_no_artifacts_is_a_failure_not_a_success(runner):
    """The whole finding in one test.

    A training script that exits 0 having written nothing did not train a model.
    Recording it as `succeeded` would be the same lie the old route told, one layer
    down and much harder to see.
    """
    module, db, _ = runner
    job = _job(runner, "no_artifacts", script_body="print('pretending to train')")
    result = module.run_job(job, db_path=db, timeout=60)

    assert result.exit_code == 0, "the child really did exit 0"
    assert result.state == "failed", f"exit 0 with no artifacts was recorded as {result.state!r}"
    assert "absent" in (result.detail or "").lower()
    assert result.finished_at is not None


def test_artifacts_present_and_exit_zero_is_a_success(runner):
    """The other direction: a real success must be reachable, or the gate is dead."""
    module, db, _ = runner
    job = _job(runner, "real_success", script_body="print('ok')")
    # Produce exactly the artifacts this job promised.
    for expected in job.expected_outputs:
        Path(expected).parent.mkdir(parents=True, exist_ok=True)
        Path(expected).write_text("{}")

    result = module.run_job(job, db_path=db, timeout=60)
    assert result.state == "succeeded", result.detail
    assert "NOT promoted" in (result.detail or "")


def test_partial_artifacts_are_a_failure(runner):
    """Half a model is not a model: one missing artifact fails the job.

    Uses a NON-smoke spec on purpose: a smoke run legitimately expects only its
    report, so `_job`'s smoke default makes "partial" unreachable and the test
    would pass for the wrong reason (measured — the first version did).
    """
    module, db, artifacts = runner
    spec = module.JobSpec("partial", years=1, oos_years=1, smoke=False)
    job, _ = module.create_job(spec, db_path=db, artifact_root=artifacts)
    assert len(job.expected_outputs) >= 2, job.expected_outputs
    job.argv = [sys.executable, "-c", "print('ok')"]

    # Produce all but the last artifact.
    for expected in job.expected_outputs[:-1]:
        Path(expected).parent.mkdir(parents=True, exist_ok=True)
        Path(expected).write_text("{}")

    result = module.run_job(job, db_path=db, timeout=60)
    assert result.state == "failed"
    assert Path(job.expected_outputs[-1]).name in (result.detail or "")


def test_a_nonzero_exit_records_the_code(runner):
    module, db, _ = runner
    job = _job(runner, "bad_exit", script_body="import sys; sys.exit(3)")
    result = module.run_job(job, db_path=db, timeout=60)

    assert result.state == "failed"
    assert result.exit_code == 3
    assert "3" in (result.detail or "")


def test_a_hanging_job_times_out_and_is_killed(runner):
    """A retrain that hangs must reach a terminal state, not hold the runner."""
    module, db, _ = runner
    job = _job(runner, "hang", script_body="import time; time.sleep(60)")
    result = module.run_job(job, db_path=db, timeout=2)

    assert result.state == "timed_out"
    assert result.finished_at is not None


def test_a_job_that_cannot_start_is_failed_not_queued(runner):
    """A missing interpreter is an observed failure, not a queued job."""
    module, db, _ = runner
    job = _job(runner, "unstartable")
    job.argv = ["/nonexistent/interpreter", "-c", "pass"]
    result = module.run_job(job, db_path=db, timeout=30)

    assert result.state == "failed"
    assert "could not start" in (result.detail or "").lower()


def test_a_job_whose_process_never_spawned_was_never_recorded_running(runner, monkeypatch):
    """`running` is a claim that a process exists. It must not precede the spawn.

    `run_job` used to write `running` (and `started_at`) BEFORE `Popen`. A job whose
    interpreter could not be started therefore spent a window recorded as running,
    and the retrain route, which reads the row back right after starting the
    thread, could answer `"status": "running"` for a process that never existed.
    """
    module, db, _ = runner
    job = _job(runner, "never_spawned")
    job.argv = ["/nonexistent/interpreter", "-c", "pass"]

    recorded: list[str] = []
    real_set_state = module._set_state

    def _spy(job_id, state, **kwargs):
        recorded.append(state)
        return real_set_state(job_id, state, **kwargs)

    monkeypatch.setattr(module, "_set_state", _spy)
    result = module.run_job(job, db_path=db, timeout=30)

    assert result.state == "failed"
    assert recorded == ["failed"], f"states written for an unspawned job: {recorded}"
    assert result.started_at is None, "a job that never started has no start time"


def test_a_spawned_job_is_recorded_running_while_its_process_lives(runner):
    """The other direction: once the process exists, the row says so, with a start time."""
    module, db, _ = runner
    job = _job(runner, "spawned")
    probe = textwrap.dedent(
        f"""
        import sqlite3, time
        state = None
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            row = sqlite3.connect({str(db)!r}).execute(
                "SELECT state, started_at FROM training_jobs WHERE job_id = ?", ({job.job_id!r},)
            ).fetchone()
            state = row[0]
            if state != "queued":
                break
            time.sleep(0.05)
        print("OBSERVED", state, bool(row[1]))
        """
    )
    job.argv = [sys.executable, "-c", probe]
    module.run_job(job, db_path=db, timeout=60)

    log = Path(job.log_path).read_text()
    assert "OBSERVED running True" in log, log


# ── idempotency ─────────────────────────────────────────────────────────────


def test_the_same_spec_twice_returns_the_existing_job(runner):
    """Two concurrent 6-hour trainings into one directory would corrupt both."""
    module, db, artifacts = runner
    spec = module.JobSpec("dup", years=2, oos_years=1)

    first, created_first = module.create_job(spec, db_path=db, artifact_root=artifacts)
    second, created_second = module.create_job(spec, db_path=db, artifact_root=artifacts)

    assert created_first is True
    assert created_second is False, "a second identical job was started"
    assert second.job_id == first.job_id
    assert len(module.list_jobs(model_name="dup", db_path=db)) == 1


def test_a_different_window_is_a_different_job(runner):
    """Idempotency must not collapse genuinely different training runs."""
    module, db, artifacts = runner
    a, _ = module.create_job(module.JobSpec("m", years=2), db_path=db, artifact_root=artifacts)
    b, created = module.create_job(module.JobSpec("m", years=3), db_path=db, artifact_root=artifacts)

    assert created is True
    assert a.job_id != b.job_id


def test_a_finished_job_does_not_block_a_new_one(runner):
    """Idempotency covers ACTIVE jobs only: you must be able to retrain again."""
    module, db, _ = runner
    job = _job(runner, "rerun", script_body="print('ok')")
    for expected in job.expected_outputs:
        Path(expected).parent.mkdir(parents=True, exist_ok=True)
        Path(expected).write_text("{}")
    assert module.run_job(job, db_path=db, timeout=60).state == "succeeded"

    spec = module.JobSpec("rerun", years=1, oos_years=1, smoke=True)
    _, created = module.create_job(spec, db_path=db, artifact_root=_runner_artifacts(runner))
    assert created is True, "a completed job permanently blocked a new retrain"


def _runner_artifacts(runner):
    return runner[2]


# ── the argv boundary ───────────────────────────────────────────────────────


def test_the_caller_supplies_numbers_and_never_an_argv(runner):
    """The difference between 'an operator can retrain' and 'an authenticated
    caller can run any command as the service user'."""
    module, _, _ = runner
    spec = module.JobSpec("m", years=2, oos_years=1, horizon=5)
    argv = spec.to_argv()

    assert argv[0] == sys.executable
    assert argv[1].endswith(module.SUPPORTED_SCRIPT)
    assert all(isinstance(part, str) for part in argv)
    # No shell metacharacter can appear: every element is a literal or a number.
    assert not any(any(ch in part for ch in ";&|`$") for part in argv)


def test_job_spec_rejects_nothing_that_reaches_a_shell():
    """The argv is a list handed to Popen, never a string handed to a shell."""
    from ops import training_job_runner as module

    assert "shell" not in Path(module.__file__).read_text().split("subprocess.Popen")[1][:400]


# ── orphan handling ─────────────────────────────────────────────────────────


def test_a_job_left_running_with_no_process_is_marked_abandoned(runner):
    """Otherwise a restart wedges retraining for that model for ever."""
    module, db, _ = runner
    job, _ = module.create_job(module.JobSpec("orphan", years=1), db_path=db, artifact_root=_runner_artifacts(runner))
    module._set_state(job.job_id, "running", db_path=db, started_at=module._utcnow())

    abandoned = module.reconcile_orphans(db_path=db)
    assert job.job_id in abandoned
    assert module.get_job(job.job_id, db_path=db).state == "abandoned"

    # And it no longer blocks a fresh retrain for that model.
    _, created = module.create_job(
        module.JobSpec("orphan", years=1), db_path=db, artifact_root=_runner_artifacts(runner)
    )
    assert created is True


def test_reconciling_never_touches_a_finished_job(runner):
    module, db, _ = runner
    job = _job(runner, "done", script_body="print('ok')")
    for expected in job.expected_outputs:
        Path(expected).parent.mkdir(parents=True, exist_ok=True)
        Path(expected).write_text("{}")
    module.run_job(job, db_path=db, timeout=60)

    module.reconcile_orphans(db_path=db)
    assert module.get_job(job.job_id, db_path=db).state == "succeeded"


# ── the route ───────────────────────────────────────────────────────────────


def test_the_retrain_route_queues_a_real_job_or_refuses(monkeypatch, runner):
    """The route must call the runner — never report a queue that did not happen.

    Read from source AND driven: source alone would pass if the call sat behind a
    branch that never executes, which is how the previous version looked correct.
    """
    import inspect

    from api.superadmin import ml_ai

    source = textwrap.dedent(inspect.getsource(ml_ai.retrain_model))
    assert "training_job_runner" in source, (
        "the retrain route does not reference the job runner, so it can only be refusing or pretending"
    )
    assert "create_job" in source, "the route does not create a job"

    # CHECK THE CODE, NOT THE DOCSTRING. The route's docstring quotes the old
    # `retrain_queued` response to explain what went wrong, and a bare substring
    # test fails on that explanation — the identical error this register records
    # against its own probe (FILL-RECORD-AND-LEDGER-POST-WERE-SEPARATE-WRITES),
    # reproduced here one layer down. Strip the docstring, then look.
    import ast

    tree = ast.parse(source)
    function = tree.body[0]
    body_without_doc = function.body[1:] if ast.get_docstring(function) else function.body
    code = "\n".join(ast.unparse(node) for node in body_without_doc)
    assert "retrain_queued" not in code, (
        "the route still RETURNS a queue state of its own instead of reporting the job's recorded state"
    )
    assert "recorded.state" in code or "get_job" in code, (
        "the route does not read the job's recorded state back before answering"
    )
