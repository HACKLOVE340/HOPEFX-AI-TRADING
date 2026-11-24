# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Durable, resumable multi-step tasks. Owner spec §4.12.

`ai/jobs/runner.py` runs one prompt as one unit, keeps live state in memory and
deliberately never replays a job (see `ai/jobs/store.py`). That is right for a
chat-sized job and wrong for a long task made of steps: if the process dies at
step 7 of 10 the first six must not run again, and step 7 must not run twice if
it already reached its side effect. This module adds that, beside the runner
rather than inside it, because the runner's "no automatic replay" rule is a
decision about prompt jobs that this module does not change.

Model
-----
* A ``TaskSpec`` is an ordered set of ``StepSpec`` with ``depends_on`` edges;
  steps run in a dependency-respecting topological order (ties by declared
  order). A cycle or an unknown dependency is refused at submit.
* Every step has an idempotency key (default ``<task_id>:<step name>``). A step
  whose key is recorded as completed is never executed again — by this runner,
  by a new runner on the same store, or by a second task that reuses the key.
* State machine: pending -> running -> (checkpointed -> running)* ->
  succeeded | failed | cancelled | escalated. Terminal states never change.
* Failures are classified. ``TransientStepError`` (and ``TimeoutError`` /
  ``ConnectionError``) are retried with exponential backoff up to
  ``RetryPolicy.max_attempts``; everything else is ``permanent`` and fails the
  task at once.
* Budgets: ``max_duration_s`` (wall clock across restarts, measured from the
  persisted start) and ``max_cost`` (sum of the cost each step reports). A
  breach does not fail or retry the task: it moves it to ``escalated`` with the
  reason, for a human. ``resolve_escalation`` is the human's way out.
* Cancellation is durable: a cancelled task runs no further step.
* Every transition and attempt is appended to ``task_history``.

Storage is stdlib ``sqlite3`` in a file the caller chooses — no ORM table and so
no Alembic migration. It is not wired into trading. `api/admin_jobs.py` uses the
STORE (not the runner) as a durable record of admin job runs: an interrupted
run there is marked failed and never resumed, so the runner's resume path is
deliberately not used for it.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Final

PENDING: Final = "pending"
RUNNING: Final = "running"
CHECKPOINTED: Final = "checkpointed"
SUCCEEDED: Final = "succeeded"
FAILED: Final = "failed"
CANCELLED: Final = "cancelled"
ESCALATED: Final = "escalated"

TERMINAL: Final[frozenset[str]] = frozenset({SUCCEEDED, FAILED, CANCELLED})
STATES: Final[frozenset[str]] = frozenset({PENDING, RUNNING, CHECKPOINTED, SUCCEEDED, FAILED, CANCELLED, ESCALATED})

_ALLOWED: Final[dict[str, frozenset[str]]] = {
    PENDING: frozenset({RUNNING, CANCELLED, ESCALATED}),
    RUNNING: frozenset({CHECKPOINTED, SUCCEEDED, FAILED, CANCELLED, ESCALATED}),
    CHECKPOINTED: frozenset({RUNNING, CANCELLED, ESCALATED, SUCCEEDED}),
    # A human may release an escalation (back to checkpointed) or end it.
    ESCALATED: frozenset({CHECKPOINTED, CANCELLED, FAILED}),
    SUCCEEDED: frozenset(),
    FAILED: frozenset(),
    CANCELLED: frozenset(),
}

TRANSIENT: Final = "transient"
PERMANENT: Final = "permanent"


class TransientStepError(RuntimeError):
    """A step failure worth retrying (timeouts, unavailable dependencies)."""


class PermanentStepError(RuntimeError):
    """A step failure retrying cannot fix."""


class TaskRefused(ValueError):
    """The task definition or the requested transition is not allowed."""


def classify_failure(exc: BaseException) -> str:
    if isinstance(exc, PermanentStepError):
        return PERMANENT
    if isinstance(exc, (TransientStepError, TimeoutError, ConnectionError)):
        return TRANSIENT
    return PERMANENT


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 3
    base_delay_s: float = 0.5
    max_delay_s: float = 30.0

    def delay(self, attempt: int) -> float:
        return min(self.max_delay_s, self.base_delay_s * (2 ** max(0, attempt - 1)))


@dataclass(frozen=True)
class StepContext:
    task_id: str
    step: str
    attempt: int
    outputs: Mapping[str, Any]
    params: Mapping[str, Any]


@dataclass(frozen=True)
class StepResult:
    """What a step returns: a JSON-serialisable output and the cost it consumed."""

    output: Any = None
    cost: float = 0.0


@dataclass(frozen=True)
class StepSpec:
    name: str
    fn: Callable[[StepContext], StepResult | Any]
    depends_on: tuple[str, ...] = ()
    idempotency_key: str = ""


@dataclass
class TaskSpec:
    name: str
    steps: list[StepSpec]
    owner: str
    params: dict[str, Any] = field(default_factory=dict)
    retry: RetryPolicy = field(default_factory=RetryPolicy)
    max_duration_s: float | None = None
    max_cost: float | None = None


def order_steps(steps: list[StepSpec]) -> list[StepSpec]:
    """Topological order, stable by declaration. Refuses cycles and unknown deps."""
    by_name: dict[str, StepSpec] = {}
    for s in steps:
        if not s.name or s.name in by_name:
            raise TaskRefused(f"duplicate or empty step name: {s.name!r}")
        by_name[s.name] = s
    for s in steps:
        for d in s.depends_on:
            if d not in by_name:
                raise TaskRefused(f"step {s.name!r} depends on unknown step {d!r}")
    done: list[StepSpec] = []
    placed: set[str] = set()
    remaining = list(steps)
    while remaining:
        ready = [s for s in remaining if all(d in placed for d in s.depends_on)]
        if not ready:
            raise TaskRefused("dependency cycle among: " + ", ".join(s.name for s in remaining))
        nxt = ready[0]
        done.append(nxt)
        placed.add(nxt.name)
        remaining.remove(nxt)
    return done


def _now() -> str:
    return datetime.now(UTC).isoformat()


_SCHEMA = """
CREATE TABLE IF NOT EXISTS durable_tasks (
  task_id TEXT PRIMARY KEY, name TEXT NOT NULL, owner TEXT NOT NULL,
  state TEXT NOT NULL, params TEXT NOT NULL, started_wall REAL,
  cost_used REAL NOT NULL DEFAULT 0, reason TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS durable_steps (
  idempotency_key TEXT PRIMARY KEY, task_id TEXT NOT NULL, step TEXT NOT NULL,
  output TEXT NOT NULL, cost REAL NOT NULL, completed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS task_history (
  seq INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL, at TEXT NOT NULL,
  event TEXT NOT NULL, step TEXT NOT NULL DEFAULT '', detail TEXT NOT NULL DEFAULT ''
);
"""


class DurableTaskStore:
    """SQLite persistence. One file may be shared by successive runner instances."""

    def __init__(self, path: str) -> None:
        self._path = path
        self._lock = threading.Lock()
        with self._conn() as c:
            c.executescript(_SCHEMA)

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._path, timeout=10, isolation_level=None)
        conn.row_factory = sqlite3.Row
        return conn

    def create_task(self, task_id: str, spec: TaskSpec) -> None:
        now = _now()
        with self._lock, self._conn() as c:
            c.execute(
                "INSERT INTO durable_tasks(task_id,name,owner,state,params,created_at,updated_at)"
                " VALUES (?,?,?,?,?,?,?)",
                (task_id, spec.name, spec.owner, PENDING, json.dumps(spec.params), now, now),
            )
            c.execute(
                "INSERT INTO task_history(task_id,at,event) VALUES (?,?,?)",
                (task_id, now, "created"),
            )

    def task(self, task_id: str) -> dict[str, Any]:
        with self._conn() as c:
            row = c.execute("SELECT * FROM durable_tasks WHERE task_id=?", (task_id,)).fetchone()
        if row is None:
            raise KeyError(task_id)
        return dict(row)

    def tasks_in_states(self, states: Iterable[str]) -> list[dict[str, Any]]:
        """Read-only: every task currently in one of *states*, oldest first."""
        wanted = tuple(states)
        unknown = [s for s in wanted if s not in STATES]
        if unknown:
            raise TaskRefused(f"unknown state(s) {unknown!r}")
        if not wanted:
            return []
        marks = ",".join("?" for _ in wanted)
        with self._conn() as c:
            rows = c.execute(
                f"SELECT * FROM durable_tasks WHERE state IN ({marks}) ORDER BY created_at, task_id",  # nosec B608 - placeholders only
                wanted,
            ).fetchall()
        return [dict(r) for r in rows]

    def transition(self, task_id: str, new: str, *, reason: str = "", step: str = "") -> None:
        if new not in STATES:
            raise TaskRefused(f"unknown state {new!r}")
        with self._lock, self._conn() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT state FROM durable_tasks WHERE task_id=?", (task_id,)).fetchone()
            if row is None:
                c.execute("ROLLBACK")
                raise KeyError(task_id)
            cur = row["state"]
            if new not in _ALLOWED[cur]:
                c.execute("ROLLBACK")
                raise TaskRefused(f"illegal transition {cur} -> {new}")
            now = _now()
            c.execute(
                "UPDATE durable_tasks SET state=?, reason=?, updated_at=? WHERE task_id=?",
                (new, reason, now, task_id),
            )
            c.execute(
                "INSERT INTO task_history(task_id,at,event,step,detail) VALUES (?,?,?,?,?)",
                (task_id, now, f"state:{cur}->{new}", step, reason),
            )
            c.execute("COMMIT")

    def mark_started(self, task_id: str, now: float) -> None:
        with self._lock, self._conn() as c:
            c.execute(
                "UPDATE durable_tasks SET started_wall=COALESCE(started_wall, ?) WHERE task_id=?",
                (now, task_id),
            )

    def completed_step(self, key: str) -> dict[str, Any] | None:
        with self._conn() as c:
            row = c.execute("SELECT * FROM durable_steps WHERE idempotency_key=?", (key,)).fetchone()
        return dict(row) if row else None

    def record_step(self, task_id: str, step: str, key: str, output: Any, cost: float) -> bool:
        """Checkpoint a completed step. Returns False if the key was already recorded."""
        now = _now()
        with self._lock, self._conn() as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                c.execute(
                    "INSERT INTO durable_steps(idempotency_key,task_id,step,output,cost,completed_at)"
                    " VALUES (?,?,?,?,?,?)",
                    (key, task_id, step, json.dumps(output), float(cost), now),
                )
            except sqlite3.IntegrityError:
                c.execute("ROLLBACK")
                return False
            c.execute(
                "UPDATE durable_tasks SET cost_used=cost_used+?, updated_at=? WHERE task_id=?",
                (float(cost), now, task_id),
            )
            c.execute(
                "INSERT INTO task_history(task_id,at,event,step,detail) VALUES (?,?,?,?,?)",
                (task_id, now, "step_completed", step, key),
            )
            c.execute("COMMIT")
        return True

    def log(self, task_id: str, event: str, *, step: str = "", detail: str = "") -> None:
        with self._lock, self._conn() as c:
            c.execute(
                "INSERT INTO task_history(task_id,at,event,step,detail) VALUES (?,?,?,?,?)",
                (task_id, _now(), event, step, detail[:2000]),
            )

    def history(self, task_id: str) -> list[dict[str, Any]]:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM task_history WHERE task_id=? ORDER BY seq", (task_id,)).fetchall()
        return [dict(r) for r in rows]


@dataclass(frozen=True)
class TaskOutcome:
    task_id: str
    state: str
    reason: str
    outputs: dict[str, Any]


class DurableTaskRunner:
    """Runs a TaskSpec step by step against a DurableTaskStore.

    ``sleep`` and ``clock`` are injectable so tests neither wait nor depend on
    the wall clock. Re-instantiating the runner on the same store and calling
    ``run`` again resumes: completed idempotency keys are skipped.
    """

    def __init__(
        self,
        store: DurableTaskStore,
        *,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._store = store
        self._sleep = sleep
        self._clock = clock

    def submit(self, spec: TaskSpec, *, task_id: str | None = None) -> str:
        order_steps(spec.steps)  # refuse bad graphs before anything is stored
        if not spec.owner:
            raise TaskRefused("a task needs an owner to escalate to")
        tid = task_id or uuid.uuid4().hex
        self._store.create_task(tid, spec)
        return tid

    def cancel(self, task_id: str, *, by: str, reason: str = "") -> None:
        self._store.transition(task_id, CANCELLED, reason=f"cancelled by {by}: {reason}".strip())

    def resolve_escalation(self, task_id: str, *, by: str, resume: bool, reason: str = "") -> None:
        """A human decision on an escalated task: release it to run again, or fail it."""
        self._store.transition(
            task_id,
            CHECKPOINTED if resume else FAILED,
            reason=f"escalation resolved by {by}: {reason}".strip(),
        )

    def _key(self, task_id: str, step: StepSpec) -> str:
        return step.idempotency_key or f"{task_id}:{step.name}"

    def _breach(self, task_id: str, spec: TaskSpec) -> str:
        rec = self._store.task(task_id)
        started = rec["started_wall"]
        if (
            spec.max_duration_s is not None
            and started is not None
            and self._clock() - float(started) > spec.max_duration_s
        ):
            return f"max duration {spec.max_duration_s}s exceeded"
        if spec.max_cost is not None and float(rec["cost_used"]) > spec.max_cost:
            return f"resource budget {spec.max_cost} exceeded (used {rec['cost_used']})"
        return ""

    def run(self, task_id: str, spec: TaskSpec) -> TaskOutcome:
        steps = order_steps(spec.steps)
        rec = self._store.task(task_id)
        if rec["state"] in TERMINAL or rec["state"] == ESCALATED:
            return self._outcome(task_id, steps)
        if rec["state"] == RUNNING:
            # The previous runner died mid-step. Completed keys are skipped
            # below; the interrupted step had no checkpoint, so it runs again.
            self._store.log(task_id, "resumed_after_interrupt")
        else:
            self._store.transition(task_id, RUNNING, reason="run/resume")
        self._store.mark_started(task_id, self._clock())
        outputs: dict[str, Any] = {}
        for step in steps:
            key = self._key(task_id, step)
            done = self._store.completed_step(key)
            if done is not None:
                outputs[step.name] = json.loads(done["output"])
                self._store.log(task_id, "step_skipped_idempotent", step=step.name, detail=key)
                continue
            state = self._store.task(task_id)["state"]
            if state == CANCELLED:
                return self._outcome(task_id, steps)
            reason = self._breach(task_id, spec)
            if reason:
                self._store.transition(task_id, ESCALATED, reason=reason, step=step.name)
                return self._outcome(task_id, steps)
            result = self._attempt(task_id, spec, step, outputs)
            if result is None:
                return self._outcome(task_id, steps)
            self._store.record_step(task_id, step.name, key, result.output, result.cost)
            outputs[step.name] = result.output
            if self._store.task(task_id)["state"] == CANCELLED:
                return self._outcome(task_id, steps)
            self._store.transition(task_id, CHECKPOINTED, step=step.name)
            reason = self._breach(task_id, spec)
            if reason:
                self._store.transition(task_id, ESCALATED, reason=reason, step=step.name)
                return self._outcome(task_id, steps)
            self._store.transition(task_id, RUNNING, step=step.name)
        self._store.transition(task_id, SUCCEEDED)
        return self._outcome(task_id, steps)

    def _attempt(self, task_id: str, spec: TaskSpec, step: StepSpec, outputs: dict[str, Any]) -> StepResult | None:
        attempt = 0
        while True:
            attempt += 1
            ctx = StepContext(task_id, step.name, attempt, dict(outputs), dict(spec.params))
            self._store.log(task_id, "step_attempt", step=step.name, detail=str(attempt))
            try:
                raw = step.fn(ctx)
            except Exception as exc:
                kind = classify_failure(exc)
                self._store.log(task_id, f"step_failed_{kind}", step=step.name, detail=f"{type(exc).__name__}: {exc}")
                if kind == PERMANENT or attempt >= spec.retry.max_attempts:
                    why = "permanent failure" if kind == PERMANENT else "retries exhausted"
                    self._store.transition(task_id, FAILED, reason=f"{step.name}: {why}: {exc}", step=step.name)
                    return None
                if self._store.task(task_id)["state"] == CANCELLED:
                    return None
                self._sleep(spec.retry.delay(attempt))
                continue
            return raw if isinstance(raw, StepResult) else StepResult(output=raw)

    def _outcome(self, task_id: str, steps: list[StepSpec]) -> TaskOutcome:
        rec = self._store.task(task_id)
        outs: dict[str, Any] = {}
        for s in steps:
            done = self._store.completed_step(self._key(task_id, s))
            if done is not None:
                outs[s.name] = json.loads(done["output"])
        return TaskOutcome(task_id, rec["state"], rec["reason"], outs)
