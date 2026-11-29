# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
"""A real, idempotent per-model training job runner.

Why this file exists
--------------------
`POST /api/superadmin/ml/retrain/{model_name}` used to call a FastAPI route
function directly, swallow the resulting `TypeError`, and answer
`retrain_queued`. Nothing was queued. It was then changed to return 501 with
"no per-model training job is wired" — honest, and still nothing was wired. This
module is the runner that 501 was waiting for.

The design constraint that matters
----------------------------------
**This module must never be able to report a job that did not run.** Every other
property is negotiable; that one is not, because the previous implementation's
whole failure was a plausible-looking success string. Concretely:

* A job row is written BEFORE the process starts, in state ``queued``.
* The state moves to ``running``/``succeeded``/``failed``/``timed_out`` only from
  an observed process outcome — exit code, signal, or timeout. There is no other
  way to reach ``succeeded``.
* ``succeeded`` is set only when the exit code is 0 AND the artifacts the step was
  told to produce actually exist. A training script that exits 0 having written
  nothing is recorded as ``failed`` with the reason, because that is a failure.
* A crash in this process leaves the row in ``running`` (its started_at present,
  finished_at absent) rather than ``succeeded``. An unread row is visible as
  unfinished, which is the truth.
* **Nothing is promoted here.** A successful job produces artifacts in a
  per-job directory. Promotion is a separate, reviewed action; a training job that
  could make itself live would be the single most dangerous thing in the app.

Idempotency
-----------
`(model_name, spec_digest)` identifies a job. A second request for the same model
with the same command returns the EXISTING job instead of starting another one.
That matters because a retrain is expensive and the caller is a human clicking a
button that may be double-submitted; two concurrent 6-hour trainings against the
same output directory would corrupt each other's artifacts.

What this does not do
---------------------
It does not queue durably across a restart: there is no worker here, so a job
whose process died with the server is left as ``running`` with no process, and
`reconcile_orphans()` marks it ``abandoned`` when asked. Pretending it is
``queued`` would mean a later reader waits for something that will never start.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import signal
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[1]

#: Where job records live. Deliberately beside the other runtime state, NOT in the
#: repository: a job table is operational history, not source.
DEFAULT_DB = Path(os.getenv("HOPEFX_JOB_DB", str(REPO_ROOT / "instance" / "training_jobs.sqlite3")))

#: Where a job's artifacts go. One directory per job, so two jobs can never write
#: the same file even if they are somehow started concurrently.
DEFAULT_ARTIFACT_ROOT = Path(os.getenv("HOPEFX_JOB_ARTIFACTS", str(REPO_ROOT / "instance" / "training_jobs")))

#: The only script this runner will execute. A caller supplies a MODEL NAME and
#: options; it never supplies an argv. That is the difference between "an operator
#: can retrain a model" and "an authenticated caller can run any command as the
#: service user".
SUPPORTED_SCRIPT = "scripts/retrain_horizon5.py"

#: Default wall-clock ceiling. A retrain that hangs must end, not hold a worker
#: for ever; the value is generous because training on 8 years is minutes-to-hours.
DEFAULT_TIMEOUT_SECONDS = int(os.getenv("HOPEFX_RETRAIN_TIMEOUT", "14400"))

TERMINAL_STATES = frozenset({"succeeded", "failed", "timed_out", "abandoned", "cancelled"})
ACTIVE_STATES = frozenset({"queued", "running"})


def _utcnow() -> str:
    return datetime.now(UTC).isoformat()


def _connect(db_path: Path | None = None):
    import sqlite3

    path = Path(db_path or DEFAULT_DB)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


_SCHEMA = """
CREATE TABLE IF NOT EXISTS training_jobs (
    job_id           TEXT PRIMARY KEY,
    model_name       TEXT NOT NULL,
    spec_digest      TEXT NOT NULL,
    state            TEXT NOT NULL,
    argv             TEXT NOT NULL,
    artifact_dir     TEXT NOT NULL,
    log_path         TEXT NOT NULL,
    requested_by     TEXT,
    created_at       TEXT NOT NULL,
    started_at       TEXT,
    finished_at      TEXT,
    exit_code        INTEGER,
    detail           TEXT,
    expected_outputs TEXT NOT NULL DEFAULT '[]'
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_training_jobs_active_spec
    ON training_jobs (model_name, spec_digest)
    WHERE state IN ('queued', 'running');
CREATE INDEX IF NOT EXISTS ix_training_jobs_model ON training_jobs (model_name, created_at);
"""


def ensure_schema(db_path: Path | None = None) -> None:
    conn = _connect(db_path)
    try:
        conn.executescript(_SCHEMA)
    finally:
        conn.close()


@dataclass(frozen=True)
class JobSpec:
    """A validated, reproducible retrain request.

    `argv` is built HERE from typed fields. No caller-supplied string ever reaches
    a shell: the list form of `subprocess` is used and the elements are literals
    or validated numbers.
    """

    model_name: str
    years: int = 8
    oos_years: int = 3
    horizon: int = 5
    smoke: bool = False
    no_macro: bool = False

    def to_argv(self) -> list[str]:
        argv = [
            sys.executable,
            str(REPO_ROOT / SUPPORTED_SCRIPT),
            "--years",
            str(self.years),
            "--oos-years",
            str(self.oos_years),
            "--horizon",
            str(self.horizon),
        ]
        if self.smoke:
            argv.append("--smoke")
        if self.no_macro:
            argv.append("--no-macro")
        return argv

    def digest(self) -> str:
        """Stable identity for idempotency. Excludes nothing that affects output."""
        payload = json.dumps(
            {
                "model": self.model_name,
                "years": self.years,
                "oos_years": self.oos_years,
                "horizon": self.horizon,
                "smoke": self.smoke,
                "no_macro": self.no_macro,
                "script": SUPPORTED_SCRIPT,
            },
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode()).hexdigest()[:32]


@dataclass
class Job:
    job_id: str
    model_name: str
    spec_digest: str
    state: str
    argv: list[str]
    artifact_dir: str
    log_path: str
    requested_by: str | None = None
    created_at: str = ""
    started_at: str | None = None
    finished_at: str | None = None
    exit_code: int | None = None
    detail: str | None = None
    expected_outputs: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _row_to_job(row) -> Job:
    payload = dict(row)
    payload["argv"] = json.loads(payload.get("argv") or "[]")
    payload["expected_outputs"] = json.loads(payload.get("expected_outputs") or "[]")
    return Job(**payload)


def get_job(job_id: str, *, db_path: Path | None = None) -> Job | None:
    conn = _connect(db_path)
    try:
        row = conn.execute("SELECT * FROM training_jobs WHERE job_id = ?", (job_id,)).fetchone()
    finally:
        conn.close()
    return _row_to_job(row) if row else None


def list_jobs(*, model_name: str | None = None, limit: int = 50, db_path: Path | None = None) -> list[Job]:
    conn = _connect(db_path)
    try:
        if model_name:
            rows = conn.execute(
                "SELECT * FROM training_jobs WHERE model_name = ? ORDER BY created_at DESC LIMIT ?",
                (model_name, int(limit)),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM training_jobs ORDER BY created_at DESC LIMIT ?", (int(limit),)
            ).fetchall()
    finally:
        conn.close()
    return [_row_to_job(r) for r in rows]


def _expected_outputs(artifact_dir: Path, spec: JobSpec) -> list[str]:
    """The artifacts a successful run of this script must leave behind.

    Named explicitly so `succeeded` can be checked rather than inferred from an
    exit code. The smoke path writes the report files; the full path also writes
    the model and its sidecar.
    """
    names = ["horizon5_training_report.json"]
    if not spec.smoke:
        names.extend(["advanced_oos.pkl", "advanced_oos_meta.json"])
    return [str(artifact_dir / n) for n in names]


def create_job(
    spec: JobSpec,
    *,
    requested_by: str | None = None,
    db_path: Path | None = None,
    artifact_root: Path | None = None,
) -> tuple[Job, bool]:
    """Create (or return the existing active) job for this spec.

    Returns ``(job, created)``. ``created`` is False when an identical job is
    already queued or running — the caller should report that, not pretend a
    second training started.
    """
    ensure_schema(db_path)
    digest = spec.digest()
    conn = _connect(db_path)
    try:
        existing = conn.execute(
            "SELECT * FROM training_jobs WHERE model_name = ? AND spec_digest = ? "
            "AND state IN ('queued', 'running') LIMIT 1",
            (spec.model_name, digest),
        ).fetchone()
        if existing:
            found = _row_to_job(existing)
            if not _provably_dead(found):
                return found, False
            # TRAINING-JOB-ORPHANS-NEVER-RECONCILED: a row left ``running`` by a
            # process that is gone would otherwise block this spec forever.
            conn.close()
            _set_state(
                found.job_id,
                "abandoned",
                db_path=db_path,
                detail="no live process for this job — the runner restarted or the process died",
                finished_at=_utcnow(),
            )
            logger.warning("training job %s abandoned: its recorded process is gone", found.job_id)
            conn = _connect(db_path)

        job_id = f"job_{uuid.uuid4().hex[:16]}"
        root = Path(artifact_root or DEFAULT_ARTIFACT_ROOT)
        artifact_dir = root / job_id
        artifact_dir.mkdir(parents=True, exist_ok=True)
        log_path = root / f"{job_id}.log"
        job = Job(
            job_id=job_id,
            model_name=spec.model_name,
            spec_digest=digest,
            state="queued",
            argv=spec.to_argv() + ["--output-dir", str(artifact_dir)],
            artifact_dir=str(artifact_dir),
            log_path=str(log_path),
            requested_by=requested_by,
            created_at=_utcnow(),
            expected_outputs=_expected_outputs(artifact_dir, spec),
        )
        conn.execute(
            "INSERT INTO training_jobs (job_id, model_name, spec_digest, state, argv, "
            "artifact_dir, log_path, requested_by, created_at, expected_outputs) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                job.job_id,
                job.model_name,
                job.spec_digest,
                job.state,
                json.dumps(job.argv),
                job.artifact_dir,
                job.log_path,
                job.requested_by,
                job.created_at,
                json.dumps(job.expected_outputs),
            ),
        )
    finally:
        conn.close()
    return job, True


def _set_state(
    job_id: str,
    state: str,
    *,
    db_path: Path | None = None,
    detail: str | None = None,
    exit_code: int | None = None,
    started_at: str | None = None,
    finished_at: str | None = None,
) -> None:
    sets = ["state = ?"]
    args: list[Any] = [state]
    if detail is not None:
        sets.append("detail = ?")
        args.append(detail)
    if exit_code is not None:
        sets.append("exit_code = ?")
        args.append(exit_code)
    if started_at is not None:
        sets.append("started_at = ?")
        args.append(started_at)
    if finished_at is not None:
        sets.append("finished_at = ?")
        args.append(finished_at)
    args.append(job_id)
    conn = _connect(db_path)
    try:
        conn.execute(f"UPDATE training_jobs SET {', '.join(sets)} WHERE job_id = ?", args)
    finally:
        conn.close()


def _missing_outputs(job: Job) -> list[str]:
    return [p for p in job.expected_outputs if not Path(p).exists()]


def run_job(job: Job, *, db_path: Path | None = None, timeout: int | None = None) -> Job:
    """Execute one job to a terminal state and return the observed result.

    Every state transition below is caused by an OBSERVED outcome. The success
    branch additionally requires the expected artifacts to exist: a training run
    that exits 0 and writes nothing has not trained a model, and recording it as
    a success is exactly the failure this module was written to remove.
    """
    limit = int(timeout if timeout is not None else DEFAULT_TIMEOUT_SECONDS)
    # `running` is NOT written here. It is a claim that a process exists, so it is
    # recorded only after `Popen` returns (below). Until 2026-11-23 it was written
    # first, and a job whose interpreter could not be spawned was briefly recorded
    # as running; the retrain route reads the row back straight after starting the
    # thread, so it could answer "running" for a process that never existed.

    Path(job.log_path).parent.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.setdefault("PYTHONPATH", str(REPO_ROOT))

    started_wall = time.monotonic()
    try:
        with open(job.log_path, "wb") as log:
            process = subprocess.Popen(
                job.argv,
                cwd=str(REPO_ROOT),
                stdout=log,
                stderr=subprocess.STDOUT,
                env=env,
                start_new_session=True,
            )
            try:
                _set_state(job.job_id, "running", db_path=db_path, started_at=_utcnow())
            except Exception:
                # The row cannot be made to say the process exists, so the process
                # must not exist: kill it, then let the failure below record why.
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(os.getpgid(process.pid), signal.SIGKILL)
                process.wait(timeout=30)
                raise
            # Record the pid so a restart can tell "still training" from
            # "abandoned" instead of guessing. Written after spawn, before wait.
            with contextlib.suppress(OSError):
                (Path(job.artifact_dir) / "pid").write_text(str(process.pid))
            try:
                exit_code = process.wait(timeout=limit)
            except subprocess.TimeoutExpired:
                # Kill the whole process GROUP: training spawns children, and
                # killing only the parent leaves them writing artifacts.
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(os.getpgid(process.pid), signal.SIGKILL)
                process.wait(timeout=30)
                _set_state(
                    job.job_id,
                    "timed_out",
                    db_path=db_path,
                    detail=f"killed after exceeding {limit}s; see {job.log_path}",
                    exit_code=-signal.SIGKILL,
                    finished_at=_utcnow(),
                )
                return get_job(job.job_id, db_path=db_path) or job
    except Exception as exc:  # could not even start: an observed failure, not a queue
        _set_state(
            job.job_id,
            "failed",
            db_path=db_path,
            detail=f"could not start: {type(exc).__name__}: {exc}",
            finished_at=_utcnow(),
        )
        return get_job(job.job_id, db_path=db_path) or job

    elapsed = round(time.monotonic() - started_wall, 1)
    fresh = get_job(job.job_id, db_path=db_path) or job
    missing = _missing_outputs(fresh)

    if exit_code != 0:
        _set_state(
            job.job_id,
            "failed",
            db_path=db_path,
            detail=f"exit code {exit_code} after {elapsed}s; see {job.log_path}",
            exit_code=exit_code,
            finished_at=_utcnow(),
        )
    elif missing:
        # Exited 0 and produced nothing. Recorded as a failure WITH the reason,
        # because "the script said it was fine" is not evidence a model exists.
        _set_state(
            job.job_id,
            "failed",
            db_path=db_path,
            detail=(
                f"exit code 0 after {elapsed}s but {len(missing)} expected artifact(s) "
                f"are absent: {', '.join(Path(m).name for m in missing)}"
            ),
            exit_code=exit_code,
            finished_at=_utcnow(),
        )
    else:
        _set_state(
            job.job_id,
            "succeeded",
            db_path=db_path,
            detail=(
                f"exit code 0 after {elapsed}s; {len(fresh.expected_outputs)} artifact(s) "
                f"in {fresh.artifact_dir}. NOT promoted — promotion is a separate reviewed step."
            ),
            exit_code=exit_code,
            finished_at=_utcnow(),
        )
    return get_job(job.job_id, db_path=db_path) or job


def start_job_thread(job: Job, *, db_path: Path | None = None, timeout: int | None = None) -> threading.Thread:
    """Run a job on a background thread and return it.

    Deliberately a plain thread rather than a Celery task: there is no broker in
    this deployment (measured — `core.redis_client` does not exist), and a design
    that depends on absent infrastructure is how the old implementation came to
    report a queue that never ran. When a broker exists this is the single
    function to replace.
    """

    def _target() -> None:
        try:
            run_job(job, db_path=db_path, timeout=timeout)
        except Exception:
            logger.exception("training job %s crashed outside its own error handling", job.job_id)

    thread = threading.Thread(target=_target, name=f"retrain-{job.job_id}", daemon=True)
    thread.start()
    return thread


def reconcile_orphans(*, db_path: Path | None = None) -> list[str]:
    """Mark ACTIVE jobs with no live process as ``abandoned``.

    Called at startup and on demand. A job left in ``running`` by a server restart
    has no process; leaving it active means every later idempotency check for that
    model returns a job that will never finish, and the model can never be retrained
    again without a manual database edit. ``abandoned`` says what happened.
    """
    ensure_schema(db_path)
    conn = _connect(db_path)
    try:
        rows = conn.execute("SELECT * FROM training_jobs WHERE state IN ('queued', 'running')").fetchall()
    finally:
        conn.close()

    abandoned: list[str] = []
    for row in rows:
        job = _row_to_job(row)
        if _process_alive(job):
            continue
        _set_state(
            job.job_id,
            "abandoned",
            db_path=db_path,
            detail="no live process for this job — the runner restarted or the process died",
            finished_at=_utcnow(),
        )
        abandoned.append(job.job_id)
    if abandoned:
        logger.warning("reconciled %d abandoned training job(s): %s", len(abandoned), abandoned)
    return abandoned


def _provably_dead(job: Job) -> bool:
    """True only for a ``running`` row whose own pid file names a process that is gone.

    Narrower than ``not _process_alive``: a queued row, or a running row whose
    pid is not written yet (the instant between spawn and the pid write), may
    belong to a live runner in another worker, so it is never guessed dead here.
    """
    if job.state != "running":
        return False
    pid_file = Path(job.artifact_dir) / "pid"
    if not pid_file.exists():
        return False
    try:
        int(pid_file.read_text().strip())
    except (OSError, ValueError):
        return False
    return not _process_alive(job)


def _process_alive(job: Job) -> bool:
    """Whether a process for this job is plausibly still running.

    Conservative in the safe direction: it may return True for a job whose process
    died in this same instant, which leaves the row ``running`` — an unfinished
    record — rather than wrongly closing a live training run.
    """
    if job.state != "running" or not job.started_at:
        return False
    pid_file = Path(job.artifact_dir) / "pid"
    if not pid_file.exists():
        return False
    try:
        pid = int(pid_file.read_text().strip())
    except (OSError, ValueError):
        return False
    try:
        os.kill(pid, 0)
    except (OSError, ProcessLookupError):
        return False
    return True
