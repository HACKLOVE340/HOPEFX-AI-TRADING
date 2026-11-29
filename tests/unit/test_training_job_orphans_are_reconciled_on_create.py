"""A job left ``running`` by a dead process must not block the next identical retrain.

TRAINING-JOB-ORPHANS-NEVER-RECONCILED: ``reconcile_orphans()`` had no caller, so
after a crash the idempotency check in ``create_job`` kept returning the dead job
and that model could never be retrained with the same spec without a database
edit. ``create_job`` now closes such a row as ``abandoned`` before its check,
but only when the row's own pid file names a process that is gone: a queued
row, or a running row whose pid is not written yet, is left alone.
"""

from __future__ import annotations

import subprocess
import sys

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture
def runner(tmp_path):
    from ops import training_job_runner

    return training_job_runner, tmp_path / "jobs.sqlite3", tmp_path / "artifacts"


def _dead_pid() -> int:
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return p.pid


def _mark_running(module, job, db, pid):
    module._set_state(job.job_id, "running", db_path=db, started_at=module._utcnow())
    from pathlib import Path

    if pid is not None:
        (Path(job.artifact_dir) / "pid").write_text(str(pid))


def test_a_running_row_whose_process_died_does_not_block_an_identical_retrain(runner):
    module, db, artifacts = runner
    spec = module.JobSpec("m", years=1, oos_years=1, smoke=True)
    first, created = module.create_job(spec, db_path=db, artifact_root=artifacts)
    assert created
    _mark_running(module, first, db, _dead_pid())

    second, created = module.create_job(spec, db_path=db, artifact_root=artifacts)

    assert created, "the dead job was returned as if it were still training"
    assert second.job_id != first.job_id
    assert module.get_job(first.job_id, db_path=db).state == "abandoned"


def test_a_running_row_with_a_live_process_still_blocks(runner):
    import os

    module, db, artifacts = runner
    spec = module.JobSpec("m", years=1, oos_years=1, smoke=True)
    first, _ = module.create_job(spec, db_path=db, artifact_root=artifacts)
    _mark_running(module, first, db, os.getpid())

    again, created = module.create_job(spec, db_path=db, artifact_root=artifacts)

    assert not created
    assert again.job_id == first.job_id
    assert module.get_job(first.job_id, db_path=db).state == "running"


@pytest.mark.parametrize("state", ["queued", "running-without-pid"])
def test_a_row_without_a_recorded_pid_is_never_guessed_dead(runner, state):
    module, db, artifacts = runner
    spec = module.JobSpec("m", years=1, oos_years=1, smoke=True)
    first, _ = module.create_job(spec, db_path=db, artifact_root=artifacts)
    if state == "running-without-pid":
        _mark_running(module, first, db, None)

    again, created = module.create_job(spec, db_path=db, artifact_root=artifacts)

    assert not created
    assert again.job_id == first.job_id
