# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Superadmin heavy jobs — fixed, pre-written commands, never a terminal.

Heavy work (retraining, a large backtest, the measurement reports) runs here as
one of a FIXED set of jobs. There is no free-form code and no free-form
argument anywhere on this surface:

* Each job is a constant argv. An option's value is looked up in a table of
  allowed values and maps to a constant argv fragment; the request string is
  never interpolated. An unknown option name or value is 422.
* The child runs with ``sys.executable`` and a scrubbed environment: only
  ``_BASE_ENV_ALLOWLIST`` (non-secret locale/path vars) plus ``PYTHONPATH`` set
  to the repository root. No job receives ``DATABASE_URL``, a JWT secret, a
  broker key or a proxy URL (proxy URLs can embed credentials). The jobs
  included need none of them: training and the backtest fetch public market
  data and write under the repository; the reports read the repository.
  A deployment that needs an egress proxy for yfinance will see the retrain
  and backtest jobs fail with a network error — that is the visible failure,
  not a reason to forward the parent's environment.
* Each run starts a new session (its own process group). On timeout or cancel
  the whole group is killed, so a training script's worker processes go too.
* Output is merged stdout+stderr, capped to the last ``OUTPUT_TAIL_CHARS``.
* One concurrent run per job (409 otherwise). Start and finish are written to
  the superadmin audit chain via ``_log_superadmin_action``.
* Every route requires ``require_superadmin_2fa``.

Deliberately NOT here (2026-10-02): a dependency scan (``pip-audit`` is not
installed; ``npm audit`` is not a Python entry point), walk-forward
optimisation (``backtesting/walk_forward.py`` has no CLI), a database
reconciliation (``scripts/backfill_check.py`` needs ``DATABASE_URL``, which
this env withholds by design), a provenance "rebuild"
(``model_provenance_report.py --adopt`` re-baselines a ratchet — loosening a
gate, not rebuilding checksums) and a feed resync (no one-shot CLI exists).

Run state is in-process memory: a restart forgets finished runs, and kills the
children with the process. That is a deliberate limit, not persistence.
"""

from __future__ import annotations

import collections
import contextlib
import logging
import os
import signal
import subprocess  # nosec B404 - fixed argv lists with sys.executable, no shell
import sys
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict

from api.auth import TokenPayload
from api.superadmin._shared import _log_superadmin_action, require_superadmin_2fa

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/admin/jobs", tags=["Admin Jobs"])

REPO_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_TAIL_CHARS = 16_000
_BASE_ENV_ALLOWLIST = ("PATH", "LANG", "LC_ALL", "TZ", "HOME")


@dataclass(frozen=True)
class Job:
    id: str
    title: str
    description: str
    script: str  # repository-relative path of the entry point
    timeout_s: int
    # option name -> {allowed value -> constant argv fragment}. The first value
    # is the default.
    option_argv: dict[str, dict[str, tuple[str, ...]]] = field(default_factory=dict)

    @property
    def options(self) -> dict[str, list[str]]:
        return {name: list(values) for name, values in self.option_argv.items()}


JOBS: dict[str, Job] = {
    j.id: j
    for j in (
        Job(
            id="retrain_model",
            title="Retrain the XAUUSD model",
            description="ml/train_with_macro.py — walk-forward training with macro features.",
            script="ml/train_with_macro.py",
            timeout_s=3600,
            option_argv={"years": {"8": ("--years", "8"), "20": ("--years", "20"), "50": ("--years", "50")}},
        ),
        Job(
            id="full_backtest",
            title="Multi-symbol backtest",
            description="backtesting/multi_symbol_backtest.py — OOS backtest with the Sharpe gate.",
            script="backtesting/multi_symbol_backtest.py",
            timeout_s=3600,
            option_argv={"mode": {"smoke": ("--smoke",), "standard": (), "extended": ("--extended",)}},
        ),
        Job(
            id="reports",
            title="Measurement reports",
            description="Backlog, model provenance or drift-guard report, measured from the code.",
            script="",  # chosen by the 'report' option
            timeout_s=600,
            option_argv={
                "report": {
                    "backlog": ("scripts/backlog_report.py",),
                    "model_provenance": ("scripts/model_provenance_report.py",),
                    "drift_guard": ("scripts/drift_guard_report.py",),
                    "schema_migrations": ("scripts/schema_migration_check.py",),
                }
            },
        ),
        Job(
            id="monte_carlo",
            title="Monte Carlo risk simulation",
            description=(
                "scripts/reconcile_backtest.py — reconciled OOS backtest plus Monte Carlo drawdown "
                "distribution. Rewrites data/monte_carlo_results.json and data/reconciled_backtest.json "
                "(tracked: review with git diff)."
            ),
            script="scripts/reconcile_backtest.py",
            timeout_s=1800,
            option_argv={"runs": {"200": ("--mc-runs", "200"), "1000": ("--mc-runs", "1000")}},
        ),
        Job(
            id="doc_metrics",
            title="Documentation figures",
            description=(
                "scripts/doc_metrics.py — check stated figures (default), or sync the per-commit "
                "figures in the docs (rewrites tracked files: review with git diff)."
            ),
            script="scripts/doc_metrics.py",
            timeout_s=600,
            option_argv={"mode": {"check": ("--check",), "sync": ("--sync",)}},
        ),
    )
}


def build_argv(job: Job, options: dict[str, str] | None) -> list[str]:
    """Resolve options to a constant argv. Raises 422 on anything unknown."""
    options = options or {}
    for name, value in options.items():
        if name not in job.option_argv or not isinstance(value, str) or value not in job.option_argv[name]:
            raise HTTPException(status_code=422, detail=f"Unknown option or value: {name!r}")
    chosen = {name: options.get(name, next(iter(values))) for name, values in job.option_argv.items()}
    if job.id == "reports":
        return [sys.executable, str(REPO_ROOT / job.option_argv["report"][chosen["report"]][0])]
    argv = [sys.executable, str(REPO_ROOT / job.script)]
    for name in job.option_argv:
        argv.extend(job.option_argv[name][chosen[name]])
    return argv


def child_env() -> dict[str, str]:
    env = {k: os.environ[k] for k in _BASE_ENV_ALLOWLIST if k in os.environ}
    env["PYTHONPATH"] = str(REPO_ROOT)
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


@dataclass
class _Run:
    run_id: str
    job_id: str
    status: str = "running"
    started_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    finished_at: datetime | None = None
    exit_code: int | None = None
    output_tail: str = ""
    proc: subprocess.Popen | None = None
    cancel_requested: bool = False
    lock: threading.Lock = field(default_factory=threading.Lock)

    def as_dict(self) -> dict:
        return {
            "run_id": self.run_id,
            "job_id": self.job_id,
            "status": self.status,
            "started_at": self.started_at.isoformat(),
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
            "exit_code": self.exit_code,
            "output_tail": self.output_tail,
        }


_RUNS: dict[str, _Run] = {}
_ACTIVE: dict[str, str] = {}  # job_id -> run_id
_STATE_LOCK = threading.Lock()


def _audit(user: TokenPayload | str, action: str, detail: dict) -> None:
    _log_superadmin_action(user, action, detail)


def _kill_group(proc: subprocess.Popen) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(proc.pid, signal.SIGKILL)


def _real_spawn(argv: list[str], env: dict[str, str], timeout_s: int, run: _Run, wait: bool = False) -> None:
    """Start *argv* in its own process group and supervise it."""
    proc = subprocess.Popen(  # nosec B603 - argv is built from the fixed JOBS table only
        argv,
        cwd=str(REPO_ROOT),
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    run.proc = proc
    tail: collections.deque[str] = collections.deque()
    size = [0]

    def _reader() -> None:
        assert proc.stdout is not None
        for raw in iter(lambda: proc.stdout.read(4096), b""):
            chunk = raw.decode(errors="replace")
            tail.append(chunk)
            size[0] += len(chunk)
            while size[0] > OUTPUT_TAIL_CHARS and len(tail) > 1:
                size[0] -= len(tail.popleft())
            run.output_tail = "".join(tail)[-OUTPUT_TAIL_CHARS:]

    def _supervise() -> None:
        reader = threading.Thread(target=_reader, daemon=True)
        reader.start()
        timed_out = False
        try:
            proc.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_group(proc)
            proc.wait()
        # The direct child may have exited while its group lives on.
        _kill_group(proc)
        reader.join(timeout=5)
        with run.lock:
            run.exit_code = proc.returncode
            run.finished_at = datetime.now(timezone.utc)
            if run.cancel_requested:
                run.status = "cancelled"
            elif timed_out:
                run.status = "timeout"
            else:
                run.status = "succeeded" if proc.returncode == 0 else "failed"
        _on_finish(run)

    if wait:
        _supervise()
    else:
        threading.Thread(target=_supervise, daemon=True, name=f"admin-job-{run.run_id}").start()


def _on_finish(run: _Run) -> None:
    with _STATE_LOCK:
        if _ACTIVE.get(run.job_id) == run.run_id:
            _ACTIVE.pop(run.job_id, None)
    _audit(
        "system",
        "admin_job.finish",
        {"job_id": run.job_id, "run_id": run.run_id, "status": run.status, "exit_code": run.exit_code},
    )


_spawn = _real_spawn


class StartBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    options: dict[str, str] | None = None


def _get_run(run_id: str) -> _Run:
    run = _RUNS.get(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Unknown run")
    return run


@router.get("")
def list_jobs(user: TokenPayload = Depends(require_superadmin_2fa)) -> list[dict]:
    return [
        {
            "id": j.id,
            "title": j.title,
            "description": j.description,
            "options": j.options,
            "timeout_s": j.timeout_s,
            "running_run_id": _ACTIVE.get(j.id),
        }
        for j in JOBS.values()
    ]


@router.post("/{job_id}/start")
def start_job(job_id: str, body: StartBody | None = None, user: TokenPayload = Depends(require_superadmin_2fa)) -> dict:
    job = JOBS.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Unknown job")
    argv = build_argv(job, body.options if body else None)
    with _STATE_LOCK:
        if job_id in _ACTIVE:
            raise HTTPException(status_code=409, detail="Job already running")
        run = _Run(run_id=uuid.uuid4().hex, job_id=job_id)
        _RUNS[run.run_id] = run
        _ACTIVE[job_id] = run.run_id
    _audit(user, "admin_job.start", {"job_id": job_id, "run_id": run.run_id, "argv": argv[1:]})
    try:
        _spawn(argv, child_env(), job.timeout_s, run)
    except Exception as exc:
        with _STATE_LOCK:
            _ACTIVE.pop(job_id, None)
        run.status, run.finished_at, run.output_tail = "failed", datetime.now(timezone.utc), f"spawn failed: {exc}"
        _audit(user, "admin_job.finish", {"job_id": job_id, "run_id": run.run_id, "status": "failed"})
    return {"run_id": run.run_id}


@router.get("/runs/{run_id}")
def get_run(run_id: str, user: TokenPayload = Depends(require_superadmin_2fa)) -> dict:
    return _get_run(run_id).as_dict()


@router.post("/runs/{run_id}/cancel")
def cancel_run(run_id: str, user: TokenPayload = Depends(require_superadmin_2fa)) -> dict:
    run = _get_run(run_id)
    with run.lock:
        if run.status == "running":
            run.cancel_requested = True
            if run.proc is not None:
                _kill_group(run.proc)
    _audit(user, "admin_job.cancel", {"job_id": run.job_id, "run_id": run_id})
    return run.as_dict()
