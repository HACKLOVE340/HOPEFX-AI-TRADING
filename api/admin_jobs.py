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

Run state: the live view (``_RUNS`` / ``_ACTIVE``, output tail, the ``Popen``)
is process memory. Each run is ALSO recorded in a ``DurableTaskStore`` file
(``HOPEFX_ADMIN_JOBS_STORE``, default ``data/admin_jobs.sqlite3``) — the STORE
only, never ``ai.jobs.durable``'s runner, whose job is to resume. A run whose
owning API process died (detected by taking that process's owner ``flock``,
which the kernel releases on death) is marked FAILED with reason
``interrupted: ...`` and reported as status ``interrupted``. FAILED is terminal:
an interrupted run is never resumed or re-executed; doing the work again needs a
fresh, explicit, separately audited start. A start whose record cannot be
written is refused (503), like an unaudited start. The child runs in its own
session and may outlive a dead API; reconcile records whether its process group
still exists and never kills it (pid reuse).
"""

from __future__ import annotations

import collections
import contextlib
import json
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

from ai.jobs.durable import CANCELLED, FAILED, PENDING, RUNNING, SUCCEEDED, DurableTaskStore, TaskRefused, TaskSpec
from api.auth import TokenPayload
from api.superadmin._shared import _log_superadmin_action, require_superadmin_2fa

try:  # POSIX only; without it no run is ever declared orphaned (death unprovable)
    import fcntl as _fcntl
except ImportError:  # pragma: no cover - Windows
    _fcntl = None  # type: ignore[assignment]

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
    # Extra env var NAMES (never values) this job's child may read, on top of
    # ``_BASE_ENV_ALLOWLIST``. Each must be read-only, non-secret config a
    # deployment might reasonably point at a non-default path or value -- never
    # a DB URL, a credential or a proxy setting. The scrub still drops those.
    extra_env_passthrough: tuple[str, ...] = ()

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
            id="draft_improvement",
            title="Draft an improvement (AI proposes, human applies)",
            description="Asks the routed model for a patch and writes it to drafts/. "
            "Never applied, run or committed — ADR 0022.",
            script="",  # no child process: see _run_draft
            timeout_s=300,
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
            id="learning_resolve",
            title="Learning loop: resolve captured decisions",
            description=(
                "scripts/learning_cycle.py --capture-db — labels signal-engine decisions whose horizon "
                "has passed from later captured prices, then builds datasets. Never trains, approves "
                "or promotes."
            ),
            script="scripts/learning_cycle.py",
            timeout_s=900,
            option_argv={"stages": {"resolve_datasets": ("--from-capture", "--stages", "resolve,datasets")}},
            # scripts/learning_cycle.py's --capture-db also defaults from this
            # var (os.getenv("LEARNING_CAPTURE_DB", ...)). It is a file path, not
            # a secret, so an operator pointing this job at a non-default
            # capture DB must still be able to -- the base scrub otherwise drops
            # every env var that is not in _BASE_ENV_ALLOWLIST.
            extra_env_passthrough=("LEARNING_CAPTURE_DB",),
        ),
        Job(
            id="audio_retention_purge",
            title="Purge audio past its retention",
            description=(
                "scripts/purge_audio.py — deletes presence audio clips older than the superadmin's "
                "audio retention setting (every clip when the setting is None)."
            ),
            script="scripts/purge_audio.py",
            timeout_s=300,
            extra_env_passthrough=("HOPEFX_AUDIO_DIR", "HOPEFX_CONSENT_STORE"),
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
        Job(
            id="statistical_evidence",
            title="Statistical evidence report",
            description="scripts/statistical_evidence_report.py - one reproducible statistical-state report for the model roster. Dry run: writes nothing.",
            script="scripts/statistical_evidence_report.py",
            timeout_s=600,
        ),
        Job(
            id="component_skill_check",
            title="Component skill ledger check",
            description="scripts/measure_component_skill.py --check - verifies the committed ledger against the weighting rule. Never re-measures or rewrites it.",
            script="scripts/measure_component_skill.py",
            timeout_s=900,
            option_argv={"mode": {"check": ("--check",)}},
        ),
        Job(
            id="experiment_lineage_check",
            title="Experiment lineage check",
            description="scripts/experiment_lineage.py check - validates every experiment record and its hashes. Creates and transitions nothing.",
            script="scripts/experiment_lineage.py",
            timeout_s=600,
            option_argv={"mode": {"check": ("check",)}},
        ),
        Job(
            id="ai_domain_check",
            title="AI domain capability check",
            description="scripts/ai_domain_capabilities.py --check - the 60-domain register against the code. Read-only.",
            script="scripts/ai_domain_capabilities.py",
            timeout_s=300,
            option_argv={"mode": {"check": ("--check",)}},
        ),
        Job(
            id="ai_crosswalk_check",
            title="AI capability crosswalk check",
            description="scripts/ai_capability_crosswalk.py --check - the 320-capability crosswalk against the code. Read-only.",
            script="scripts/ai_capability_crosswalk.py",
            timeout_s=300,
            option_argv={"mode": {"check": ("--check",)}},
        ),
        Job(
            id="correction_register_check",
            title="Correction register check",
            description="scripts/correction_register.py --check - fails if the register document has drifted from the probes. Never rewrites it.",
            script="scripts/correction_register.py",
            timeout_s=900,
            option_argv={"mode": {"check": ("--check",)}},
        ),
        Job(
            id="gate_evidence_check",
            title="Gate evidence check",
            description="scripts/gate_evidence.py --check - which safety gates are proven able to fail. Never generates or adopts rows.",
            script="scripts/gate_evidence.py",
            timeout_s=600,
            option_argv={"mode": {"check": ("--check",)}},
        ),
        Job(
            id="aos_conformance_check",
            title="AOS conformance check",
            description="scripts/aos_conformance.py --check - AI OS invariant register resolved against the code. Read-only.",
            script="scripts/aos_conformance.py",
            timeout_s=300,
            option_argv={"mode": {"check": ("--check",)}},
        ),
        Job(
            id="spatial_capabilities_check",
            title="Spatial capability check",
            description="scripts/spatial_capabilities.py --check - spatial capability evidence resolved against the code. Read-only.",
            script="scripts/spatial_capabilities.py",
            timeout_s=300,
            option_argv={"mode": {"check": ("--check",)}},
        ),
        Job(
            id="local_ci_verify",
            title="Local CI evidence chain verify",
            description="scripts/local_ci.py --verify - verifies the local-CI evidence hash chain. Runs no job and records nothing.",
            script="scripts/local_ci.py",
            timeout_s=300,
            option_argv={"mode": {"verify": ("--verify",)}},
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


def child_env(job: Job | None = None) -> dict[str, str]:
    env = {k: os.environ[k] for k in _BASE_ENV_ALLOWLIST if k in os.environ}
    if job is not None:
        for name in job.extra_env_passthrough:
            if name in os.environ:
                env[name] = os.environ[name]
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
    draft_path: str | None = None
    proc: subprocess.Popen | None = None
    cancel_requested: bool = False
    #: The superadmin who started the run. Finish/cancel are attributed to this
    #: operator, not to "system" — an audit row naming nobody is not attribution.
    actor: str = "system"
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
            "draft_path": self.draft_path,
        }


_RUNS: dict[str, _Run] = {}
_ACTIVE: dict[str, str] = {}  # job_id -> run_id
_STATE_LOCK = threading.Lock()


# --- durable run record ---
#
# Additive: every in-memory transition above also writes the durable store. The
# store is a RECORD, not an executor: nothing here ever starts, resumes or
# re-runs a job. See the module docstring and
# tests/unit/test_admin_job_runs_survive_restart.py.

STORE_ENV = "HOPEFX_ADMIN_JOBS_STORE"
_DEFAULT_STORE = "data/admin_jobs.sqlite3"
#: Tests point this at tmp_path; production reads STORE_ENV.
_store_path_override: str | None = None
_DURABLE_LOCK = threading.Lock()
_durable_store: DurableTaskStore | None = None
_durable_path: Path | None = None
_owner_handle = None  # this process's owner lock, held (flock) for its lifetime
_owner_path: str | None = None
_ADMIN_STATUSES = ("succeeded", "failed", "timeout", "cancelled", "interrupted")
INTERRUPTED_REASON = (
    "interrupted: the API process that owned this run ended before it finished; "
    "it was not resumed and will not be — start a new run explicitly"
)


def _resolve_store_path() -> Path:
    raw = _store_path_override or os.getenv(STORE_ENV) or _DEFAULT_STORE
    path = Path(raw)
    return path if path.is_absolute() else REPO_ROOT / path


def _release_durable() -> None:
    """Drop the store and this process's owner lock (tests; never on a live path)."""
    global _durable_store, _durable_path, _owner_handle, _owner_path
    with _DURABLE_LOCK:
        if _owner_handle is not None:
            with contextlib.suppress(OSError):
                _owner_handle.close()
        _durable_store = _durable_path = _owner_handle = _owner_path = None


def _durable() -> DurableTaskStore:
    """The run store, opened lazily; raises if it cannot be opened."""
    global _durable_store, _durable_path
    path = _resolve_store_path()
    if _durable_store is not None and _durable_path == path:
        return _durable_store
    if _durable_path is not None and _durable_path != path:
        # Only an explicit path change (tests) drops the old store and its owner
        # lock. A first open must never release a lock a just-written row names.
        _release_durable()
    with _DURABLE_LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        _durable_store, _durable_path = DurableTaskStore(str(path)), path
        return _durable_store


def _owner_lock() -> str:
    """Path of this process's owner lock, taken on first use and held until exit.

    A row names its owner's lock file. The kernel releases a ``flock`` when the
    holder dies, so "the lock can be taken" proves the owner is gone — unlike a
    pid, which a restarted container often reuses. ``Popen`` closes inherited
    descriptors, so a child never holds it.
    """
    global _owner_handle, _owner_path
    store_path = _resolve_store_path()
    with _DURABLE_LOCK:
        if _owner_path is not None and Path(_owner_path).parent.parent == store_path.parent:
            return _owner_path
        owners = store_path.parent / "admin_job_owners"
        owners.mkdir(parents=True, exist_ok=True)
        path = owners / f"{uuid.uuid4().hex}.lock"
        handle = path.open("a+b")
        if _fcntl is not None:
            _fcntl.flock(handle.fileno(), _fcntl.LOCK_EX | _fcntl.LOCK_NB)
        if _owner_handle is not None:
            with contextlib.suppress(OSError):
                _owner_handle.close()
        _owner_handle, _owner_path = handle, str(path)
        return _owner_path


def _owner_is_dead(lock_path: str | None) -> bool:
    if _fcntl is None or not lock_path:
        return False  # cannot prove it: never declare an orphan on a guess
    try:
        handle = open(lock_path, "rb")  # noqa: SIM115 - closed below
    except FileNotFoundError:
        return True  # only reconcile removes a lock file, after proving death
    except OSError:
        return False
    try:
        _fcntl.flock(handle.fileno(), _fcntl.LOCK_EX | _fcntl.LOCK_NB)
    except OSError:
        return False  # held: the owner is alive
    else:
        _fcntl.flock(handle.fileno(), _fcntl.LOCK_UN)
        return True
    finally:
        handle.close()


def _record_start(run: _Run, detail: dict) -> None:
    """Create the PENDING record. Raises: the caller refuses the start."""
    store = _durable()  # open first: opening never drops the owner lock
    params = {"job_id": run.job_id, "owner_lock": _owner_lock(), **detail}
    store.create_task(run.run_id, TaskSpec(name=run.job_id, steps=[], owner=run.actor, params=params))


def _record(fn_name: str, run_id: str, *args, **kwargs) -> None:
    """A best-effort durable write after the start. Never blocks the live path."""
    try:
        getattr(_durable(), fn_name)(run_id, *args, **kwargs)
    except Exception as exc:
        logger.error("admin job run %s: durable %s failed: %s", run_id, fn_name, exc)


def _record_finish(run: _Run) -> None:
    state = {"succeeded": SUCCEEDED, "cancelled": CANCELLED}.get(run.status, FAILED)
    reason = run.status if run.exit_code is None else f"{run.status}: exit_code={run.exit_code}"
    _record("transition", run.run_id, state, reason=reason)


def _group_exists(pgid: int) -> bool:
    try:
        os.killpg(pgid, 0)  # signal 0: existence check only, nothing is sent
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _spawned_pgid(store: DurableTaskStore, run_id: str) -> int | None:
    for entry in reversed(store.history(run_id)):
        if entry["event"] == "spawned" and entry["detail"].startswith("pgid="):
            with contextlib.suppress(ValueError):
                return int(entry["detail"][5:])
    return None


def _reconcile_orphans() -> list[str]:
    """Mark runs whose owning process is provably dead as interrupted.

    Returns the run ids it marked. Never starts, resumes or re-runs anything: an
    interrupted run ends in FAILED (or CANCELLED if it never left PENDING), and
    neither has a transition back to running.
    """
    try:
        store = _durable()
        mine = _owner_lock()
        rows = store.tasks_in_states((PENDING, RUNNING))
    except Exception as exc:
        logger.error("admin job orphan check could not read the run store: %s", exc)
        return []
    marked: list[str] = []
    for row in rows:
        try:
            lock_path = json.loads(row["params"]).get("owner_lock")
        except (TypeError, ValueError):
            continue
        if lock_path == mine or not _owner_is_dead(lock_path):
            continue
        run_id = row["task_id"]
        if row["state"] == PENDING and _spawned_pgid(store, run_id) is None:
            # No spawn was recorded. (A failed best-effort RUNNING write could in
            # principle hide one, so the reason does not claim more than that.)
            new, reason = (
                CANCELLED,
                (
                    "interrupted: the owning process ended before the run was recorded as started; "
                    "no child was recorded as spawned"
                ),
            )
        else:
            new, reason = FAILED, INTERRUPTED_REASON
            pgid = _spawned_pgid(store, run_id)
            if pgid is None:
                reason += " (no child was recorded as spawned)"
            elif _group_exists(pgid):
                reason += f" (process group {pgid} still exists — it may be this job's child; check before rerunning)"
            else:
                reason += f" (process group {pgid} is gone)"
        if row["state"] == PENDING and new == FAILED:
            new = CANCELLED  # PENDING -> FAILED is not a legal transition; the reason carries it
        try:
            store.transition(run_id, new, reason=reason)
        except (TaskRefused, KeyError):
            continue  # another worker reconciled it first
        except Exception as exc:
            logger.error("admin job run %s: could not record the interruption: %s", run_id, exc)
            continue
        marked.append(run_id)
        logger.error("admin job run %s (%s) was interrupted: %s", run_id, row["name"], reason)
        try:
            _audit(row["owner"], "admin_job.interrupted", {"job_id": row["name"], "run_id": run_id, "reason": reason})
        except Exception as exc:
            logger.error("admin job run %s: interruption audit raised: %s", run_id, exc)
    for run_id in marked:
        with contextlib.suppress(Exception):
            lock_path = json.loads(store.task(run_id)["params"]).get("owner_lock")
            if lock_path and lock_path != mine and _owner_is_dead(lock_path):
                with contextlib.suppress(FileNotFoundError):
                    os.unlink(lock_path)
    return marked


def _recorded_run(run_id: str) -> dict | None:
    """A run this process does not hold in memory, as the store records it."""
    try:
        row = _durable().task(run_id)
    except Exception:
        return None
    reason = row["reason"] or ""
    head = reason.split(":", 1)[0]
    if row["state"] in (PENDING, RUNNING):
        status = row["state"]
    elif head in _ADMIN_STATUSES:
        status = head
    else:
        status = row["state"]
    terminal = row["state"] not in (PENDING, RUNNING)
    return {
        "run_id": run_id,
        "job_id": row["name"],
        "status": status,
        "started_at": row["created_at"],
        "finished_at": row["updated_at"] if terminal else None,
        "exit_code": None,
        "output_tail": "",
        "draft_path": None,
        "reason": reason,
        "recorded": True,
    }


def _audit(user: TokenPayload | str, action: str, detail: dict) -> bool:
    """Write the audit row and report whether it was committed.

    `_log_superadmin_action` returned nothing, so every caller here treated a
    logger-only fallback as an audit record. Starting a process is exactly the
    kind of action that must not run unaudited.
    """
    return bool(_log_superadmin_action(user, action, detail))


def _audit_start(user: TokenPayload | str, *, run: _Run, detail: dict) -> bool:
    """Audit a run's start; a writer that raises counts as not acknowledged.

    The refusal path removes the run and the active marker, so an exception
    escaping here would leave a job marked active that never started — the
    next attempt would answer 409 for work that does not exist.
    """
    try:
        return bool(_audit(user, "admin_job.start", detail))
    except Exception as exc:
        logger.error("admin job start audit raised (%s): %s", run.job_id, exc)
        return False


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
    _record("log", run.run_id, "spawned", detail=f"pgid={proc.pid}")
    tail: collections.deque[str] = collections.deque()
    size = [0]

    def _reader() -> None:
        stdout = proc.stdout
        if stdout is None:
            return
        for raw in iter(lambda: stdout.read(4096), b""):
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
    _record_finish(run)
    _audit(
        run.actor,
        "admin_job.finish",
        {"job_id": run.job_id, "run_id": run.run_id, "status": run.status, "exit_code": run.exit_code},
    )


_spawn = _real_spawn


class StartBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    options: dict[str, str] | None = None
    #: Only for ``draft_improvement``. Free text is allowed because it is a
    #: prompt to a model, not code; the model's answer is never executed.
    prompt: str | None = None


def _get_run(run_id: str) -> _Run:
    run = _RUNS.get(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Unknown run")
    return run


@router.get("")
def list_jobs(user: TokenPayload = Depends(require_superadmin_2fa)) -> list[dict]:
    _reconcile_orphans()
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
    prompt = body.prompt if body else None
    if job_id == DRAFT_JOB_ID:
        if not prompt or not prompt.strip():
            raise HTTPException(status_code=422, detail="draft_improvement requires a non-empty 'prompt'")
        if len(prompt) > MAX_PROMPT_CHARS:
            raise HTTPException(status_code=422, detail="prompt too long")
        build_argv(job, body.options if body else None)  # rejects any option
        return _start_draft(prompt, user)
    if prompt is not None:
        raise HTTPException(status_code=422, detail="'prompt' is only accepted by draft_improvement")
    argv = build_argv(job, body.options if body else None)
    _reconcile_orphans()
    with _STATE_LOCK:
        if job_id in _ACTIVE:
            raise HTTPException(status_code=409, detail="Job already running")
        run = _Run(run_id=uuid.uuid4().hex, job_id=job_id, actor=user.sub)
        _RUNS[run.run_id] = run
        _ACTIVE[job_id] = run.run_id
    _record_start_or_refuse(run, {"argv": argv[1:]})
    if not _audit_start(user, run=run, detail={"job_id": job_id, "run_id": run.run_id, "argv": argv[1:]}):
        # Refuse rather than spawn: a job whose start nobody can prove is a job
        # the audit chain cannot describe. The run is removed, not left running.
        with _STATE_LOCK:
            _ACTIVE.pop(job_id, None)
            _RUNS.pop(run.run_id, None)
        _record("transition", run.run_id, CANCELLED, reason="not started: the start could not be audited")
        raise HTTPException(
            status_code=503,
            detail="the start of this job could not be audited; it was not started",
        )
    _record("transition", run.run_id, RUNNING, reason="started")
    try:
        _spawn(argv, child_env(job), job.timeout_s, run)
    except Exception as exc:
        with _STATE_LOCK:
            _ACTIVE.pop(job_id, None)
        run.status, run.finished_at, run.output_tail = "failed", datetime.now(timezone.utc), f"spawn failed: {exc}"
        _record("transition", run.run_id, FAILED, reason="failed: spawn failed")
        _audit(user, "admin_job.finish", {"job_id": job_id, "run_id": run.run_id, "status": "failed"})
    return {"run_id": run.run_id}


def _record_start_or_refuse(run: _Run, detail: dict) -> None:
    """Write the run's PENDING record before anything else, or refuse the start.

    Same rule as the audit row: a run whose start cannot be recorded would be
    invisible after a restart, which is the defect this record exists to stop.
    """
    try:
        _record_start(run, detail)
    except Exception as exc:
        logger.error("admin job %s: run record could not be written: %s", run.job_id, exc)
        with _STATE_LOCK:
            if _ACTIVE.get(run.job_id) == run.run_id:
                _ACTIVE.pop(run.job_id, None)
            _RUNS.pop(run.run_id, None)
        raise HTTPException(
            status_code=503,
            detail="the start of this job could not be recorded; it was not started",
        ) from exc


@router.get("/runs/{run_id}")
def get_run(run_id: str, user: TokenPayload = Depends(require_superadmin_2fa)) -> dict:
    run = _RUNS.get(run_id)
    if run is not None:
        return run.as_dict()
    # Not in this process's memory: from before a restart, or another worker's.
    _reconcile_orphans()
    recorded = _recorded_run(run_id)
    if recorded is None:
        raise HTTPException(status_code=404, detail="Unknown run")
    return recorded


@router.post("/runs/{run_id}/cancel")
def cancel_run(run_id: str, user: TokenPayload = Depends(require_superadmin_2fa)) -> dict:
    run = _get_run(run_id)
    with run.lock:
        if run.status == "running":
            run.cancel_requested = True
            if run.proc is not None:
                _kill_group(run.proc)
    acknowledged = _audit(user, "admin_job.cancel", {"job_id": run.job_id, "run_id": run_id})
    body = run.as_dict()
    # The cancel itself already happened; saying whether it was recorded is the
    # difference between a report and a claim.
    body["audit_acknowledged"] = acknowledged
    return body


# --- draft_improvement ---
#
# ADR 0022: the platform's AI may DRAFT a code change; a human does everything
# else. This section has no process, VCS or apply path, by construction — the
# model's text is written to a file and returned, and that is all.
# tests/unit/test_admin_draft_improvement.py asserts the absence of each.

DRAFT_JOB_ID = "draft_improvement"
DRAFTS_DIR = REPO_ROOT / "drafts"
MAX_PROMPT_CHARS = 8_000
_TREE_DIRS = ("api", "ai", "core", "risk", "execution", "ml", "brokers", "data_layer", "scripts")
_TREE_MAX = 400
_draft_async = True

_DRAFT_INSTRUCTIONS = (
    "You are proposing a code change to the HOPEFX repository for HUMAN REVIEW.\n"
    "Reply with a unified diff in a ```diff block, followed by a short rationale and the\n"
    "tests a reviewer should run. Your reply will be saved as text only; it will not be\n"
    "executed or applied. Do not include secrets.\n"
)


def _file_tree() -> str:
    """A bounded list of top-level Python file paths — names only, no contents."""
    paths: list[str] = []
    for top in _TREE_DIRS:
        base = REPO_ROOT / top
        if not base.is_dir():
            continue
        for f in sorted(base.rglob("*.py")):
            if "__pycache__" in f.parts:
                continue
            paths.append(str(f.relative_to(REPO_ROOT)))
            if len(paths) >= _TREE_MAX:
                return "\n".join(paths) + "\n... (truncated)"
    return "\n".join(paths)


def _build_draft_prompt(prompt: str) -> str:
    return f"{_DRAFT_INSTRUCTIONS}\nRepository files (paths only):\n{_file_tree()}\n\nRequest:\n{prompt.strip()}\n"


def _draft_ask(full_prompt: str) -> str:
    """One call through the gateway chain, like every other model call."""
    from ai.gateway.adapters import build_providers
    from ai.gateway.client import GatewayClient, ModelRequest

    client = GatewayClient(build_providers())
    return client.call_sync(
        ModelRequest(role="reasoning", prompt=full_prompt, require_durable_audit=False),
        operator="admin_jobs.draft",
    ).text


def _write_draft(run_id: str, prompt: str, text: str) -> Path:
    DRAFTS_DIR.mkdir(parents=True, exist_ok=True)
    path = DRAFTS_DIR / f"{run_id}.md"  # run_id is a uuid hex: no traversal
    header = (
        f"<!-- DRAFT — NOT APPLIED. AI-proposed text for human review only (ADR 0022). -->\n"
        f"# Draft {run_id}\n\n"
        f"Generated: {datetime.now(timezone.utc).isoformat()}\n\n"
        "**Status: NOT APPLIED.** Read it, then apply it yourself in a real session; tests, CI\n"
        "and review follow as for any change. Nothing on the platform applies it.\n\n"
        f"## Request\n\n{prompt.strip()}\n\n## Model output (verbatim, untrusted)\n\n"
    )
    path.write_text(header + text, encoding="utf-8")
    return path


def _run_draft(run: _Run, prompt: str) -> None:
    try:
        text = _draft_ask(_build_draft_prompt(prompt))
        path = _write_draft(run.run_id, prompt, text)
        with run.lock:
            run.draft_path = str(path)
            run.output_tail = text[-OUTPUT_TAIL_CHARS:]
            run.status, run.exit_code = "succeeded", 0
    except Exception as exc:  # surfaced to the operator, not swallowed
        logger.warning("draft_improvement %s failed: %s", run.run_id, exc)
        with run.lock:
            run.output_tail = f"draft failed: {type(exc).__name__}: {exc}"
            run.status, run.exit_code = "failed", 1
    run.finished_at = datetime.now(timezone.utc)
    _on_finish(run)


def _start_draft(prompt: str, user: TokenPayload) -> dict:
    with _STATE_LOCK:
        if DRAFT_JOB_ID in _ACTIVE:
            raise HTTPException(status_code=409, detail="Job already running")
        run = _Run(run_id=uuid.uuid4().hex, job_id=DRAFT_JOB_ID, actor=user.sub)
        _RUNS[run.run_id] = run
        _ACTIVE[DRAFT_JOB_ID] = run.run_id
    _record_start_or_refuse(run, {"prompt_chars": len(prompt)})
    if not _audit_start(
        user, run=run, detail={"job_id": DRAFT_JOB_ID, "run_id": run.run_id, "prompt_chars": len(prompt)}
    ):
        # Same rule as the script jobs: a draft is a model call billed to the
        # operator, and its start must be on the chain before it runs.
        with _STATE_LOCK:
            _ACTIVE.pop(DRAFT_JOB_ID, None)
            _RUNS.pop(run.run_id, None)
        _record("transition", run.run_id, CANCELLED, reason="not started: the start could not be audited")
        raise HTTPException(
            status_code=503,
            detail="the start of this job could not be audited; it was not started",
        )
    _record("transition", run.run_id, RUNNING, reason="started")
    if _draft_async:
        threading.Thread(target=_run_draft, args=(run, prompt), daemon=True, name=f"admin-draft-{run.run_id}").start()
    else:
        _run_draft(run, prompt)
    return {"run_id": run.run_id}
