# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Many AI generations at once, each one independent and bounded.

Owner requirement, 2026-09-06: the AI Core screen must generate several things
simultaneously, stay interactive while it does, and say what is happening. Every
model call was one request, one answer, one blocked panel.

## Why a dedicated pool rather than `asyncio.to_thread`

`app.py` installs a 64-worker default executor, and `to_thread` uses it — but so
does yfinance and every other blocking call in the process. Ten concurrent model
calls at the 60-second default timeout would occupy ten of those workers for a
minute each, and the first symptom would be market data going quiet. AI
concurrency must not become somebody else's outage, so it gets its own bounded
pool.

## Why threads rather than a native async gateway

The gateway is synchronous end to end, and `async-python-patterns` is explicit
that a call path should be fully one or the other. Converting it — and every
vendor adapter — to `httpx.AsyncClient` is a large change with real regression
risk on the path that routes, budgets and audits every model call, in exchange
for thread-pool efficiency that a dedicated bounded pool already provides at
this scale. Threads here, natively async when streaming needs it, and nothing
half-converted in between.

## What each job guarantees

* **Isolation.** A raise, a refusal, a budget denial or a timeout is that job's
  outcome and nothing else's. Panels are independent by construction.
* **A deadline.** A job that overruns is marked `timed_out` rather than held
  open. The worker thread cannot be killed — Python has no safe way — so the
  ceiling is honest about that: the result is discarded, and admission is
  released only when the physical worker returns.
* **Backpressure.** The queue has a ceiling. An unbounded one is a memory leak
  with a user interface attached.
* **Progress.** A job reports what it is doing while it does it, because a
  panel showing a spinner communicates nothing.
"""

from __future__ import annotations

import asyncio
import os
import logging
import math
import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from ai.jobs.store import (
    INTERRUPTED,
    JobCancellationRequested,
    JobOwnershipLost,
    JobRecord,
    JobStore,
    interrupted,
)

logger = logging.getLogger(__name__)

#: Jobs in flight at once, by default.
#:
#: Keep the cost-conscious default; operators may explicitly provision up to
#: 24 workers. Each admitted call still passes the gateway budget controls.
DEFAULT_MAX_CONCURRENT = 4
MAX_CONFIGURED_CONCURRENT = 24


def configured_max_concurrent() -> int:
    """Read the operator's bounded capacity; invalid configuration stays safe."""
    raw = os.getenv("HOPEFX_AI_MAX_CONCURRENT", str(DEFAULT_MAX_CONCURRENT))
    try:
        value = int(raw)
    except ValueError:
        logger.warning("invalid HOPEFX_AI_MAX_CONCURRENT; using %s", DEFAULT_MAX_CONCURRENT)
        return DEFAULT_MAX_CONCURRENT
    if not 1 <= value <= MAX_CONFIGURED_CONCURRENT:
        logger.warning("HOPEFX_AI_MAX_CONCURRENT outside 1..24; using %s", DEFAULT_MAX_CONCURRENT)
        return DEFAULT_MAX_CONCURRENT
    return value


#: Jobs waiting for a slot. Past this, submit refuses rather than queues.
DEFAULT_MAX_QUEUED = 16

DEFAULT_JOB_TIMEOUT_S = 120.0
MAX_CORRELATION_ID_LENGTH = 256

#: Finished jobs kept before the oldest are dropped.
#:
#: `_jobs` never shrank, which is two problems wearing one coat: memory that
#: grows for the life of the process, and every operator prompt plus every model
#: answer retained indefinitely in it. A leak needs something to leak.
#:
#: 64 is comfortably more than a screen shows and more than a session's history
#: is worth scrolling. Only TERMINAL jobs are candidates — evicting live work
#: would lose an answer somebody is waiting for and has paid for.
MAX_RETAINED_JOBS = 64

#: How often a streaming job may push a frame while text is arriving.
#:
#: One notification per delta is one WebSocket frame per delta. A fast model
#: emits hundreds a second, per panel, across four panels — a push channel that
#: becomes its own outage. 120ms is about eight updates a second, which reads as
#: continuous to a person and is two orders of magnitude below the raw rate.
#:
#: This throttles OUTPUT only. State transitions and status notes are rare and
#: always pushed, and the terminal state always flushes, so the last words of an
#: answer are never the ones dropped.
OUTPUT_FRAME_INTERVAL_S = 0.12

#: queued -> running -> one of the three terminal states.
#: `interrupted` is set only by recovery, never by this process — see
#: `ai/jobs/store.py`. It is terminal because nothing is going to move it:
#: the worker that would have finished it does not exist any more.
TERMINAL_STATES = frozenset({"succeeded", "failed", "cancelled", "timed_out", INTERRUPTED})


def _remember_task(job: Job) -> None:
    """Tell §5's conversation context that this job exists.

    Wrapped, because "is the backtest done?" being answerable is worth less than
    the backtest running. A context store that cannot be written to degrades the
    conversation; it must not be able to refuse work.
    """
    try:
        from ai.core import context

        context.note_task(job.operator, task_id=job.id, summary=job.prompt.strip()[:120])
    except Exception:
        logger.exception("ai.jobs: could not record %s in the conversation context", job.id)


def _forget_task(job: Job) -> None:
    """Move it out of the active list, keeping it referable.

    "How did it go?" arrives after the work finishes, so the outcome goes with
    it rather than the task simply disappearing.
    """
    try:
        from ai.core import context

        outcome = job.error.strip() if job.error else job.state
        context.finish_task(job.operator, task_id=job.id, outcome=outcome[:160])
    except Exception:
        logger.exception("ai.jobs: could not close %s in the conversation context", job.id)


class QueueFull(RuntimeError):
    """The runner is at its queue ceiling. Backpressure, not an error condition."""


class JobPersistenceUnavailable(RuntimeError):
    """A job requested durable persistence but the store did not acknowledge it."""


@dataclass
class Job:
    id: str
    prompt: str
    operator: str
    correlation_id: str = ""
    state: str = "queued"
    result: Any = None
    error: str = ""
    progress: list[str] = field(default_factory=list)
    submitted_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    started_at: str = ""
    finished_at: str = ""
    elapsed_s: float = 0.0
    #: Monotonic instant this job stops being worth waiting for. Set when it
    #: starts running; `_reap` promotes it to `timed_out` once passed.
    deadline: float = 0.0
    timeout_s: float = DEFAULT_JOB_TIMEOUT_S
    #: Bumped on every observable change. The screen receives this job twice —
    #: pushed over `ai_jobs` and polled over REST — and needs to tell a late
    #: frame from a new one. Without it a job that already succeeded flickers
    #: back to `running` when a delayed push lands after a poll.
    rev: int = 0
    #: The answer as it arrives. Separate from `progress`, which is a list of
    #: status notes — appending every delta there would turn a status log into
    #: a transcript rendered as bullet points.
    partial: str = ""
    owner_id: str = ""

    def as_dict(self) -> dict[str, Any]:
        """What the screen renders. The prompt is included; the result is not
        truncated here — the caller decides what a panel shows."""
        return {
            "id": self.id,
            "correlation_id": self.correlation_id,
            "prompt": self.prompt,
            "state": self.state,
            "result": self.result,
            "error": self.error,
            "progress": list(self.progress),
            "submitted_at": self.submitted_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "elapsed_s": round(self.elapsed_s, 3),
            "rev": self.rev,
            "partial": self.partial,
        }


class JobRunner:
    """A bounded pool of concurrent AI jobs."""

    def __init__(
        self,
        *,
        max_concurrent: int = DEFAULT_MAX_CONCURRENT,
        max_queued: int = DEFAULT_MAX_QUEUED,
        store: JobStore | None = None,
        require_durable: bool = False,
    ) -> None:
        self.max_concurrent = max(1, int(max_concurrent))
        self.max_queued = max(1, int(max_queued))
        # §14's durability half. None is the honest default: without a store
        # every job here dies with the process, and a runner that claimed
        # otherwise would promise something a restart disproves.
        self._store = store
        self.require_durable = bool(require_durable or getattr(store, "shared", False))
        if self.require_durable and store is None:
            raise JobPersistenceUnavailable("durable job execution requires an installed job store.")
        self.durable = store is not None
        self.durability_reason = (
            ""
            if store is not None
            else (
                "no job store is installed, so a job and its result do not survive a restart of this "
                "process; long-running work should be resubmitted after a deploy"
            )
        )
        self._jobs: dict[str, Job] = {}
        self._futures: dict[str, Future] = {}
        self._cancelled: set[str] = set()
        # Guards `_jobs`, `_futures` and `_cancelled`. Worker threads mutate job
        # state while the event loop reads it for the screen, so this is a real
        # race rather than a theoretical one.
        self._lock = threading.RLock()
        self.executor = ThreadPoolExecutor(
            max_workers=self.max_concurrent,
            thread_name_prefix="hopefx-ai-job",
        )
        # §14's priority queue, consulted ONLY when the pool is saturated.
        #
        # `ThreadPoolExecutor` is strictly FIFO, and it is the live path for
        # every panel on the AI Core screen. Replacing it would put a scheduler
        # in front of code that works; instead the queue sits beside it and
        # engages exactly where priority can matter -- when there is contention.
        # Uncontended submission is unchanged, which is what the existing tests
        # exercise.
        #
        # Imported here rather than at module scope: ai/jobs/priority.py imports
        # QueueFull from this module, and a top-level import would be a cycle.
        from ai.jobs.priority import AgeingPriorityQueue

        self._admission = AgeingPriorityQueue(max_queued=self.max_queued)
        self._running = 0
        self._owner_id = uuid.uuid4().hex
        self._owner_started = False
        self._heartbeat: threading.Thread | None = None
        self._heartbeat_stop = threading.Event()
        self._closed = False
        self._leased_store = store is not None and callable(getattr(store, "start_owner", None))

    def _ensure_owner(self) -> None:
        """Acquire a new identity only when no old nonterminal work remains."""
        if self._closed:
            raise RuntimeError("the job runner is shut down")
        if not self._leased_store:
            return
        try:
            if self._owner_started and not self._store.renew_owner(self._owner_id):  # type: ignore[union-attr]
                self._lose_ownership("the worker lease expired before admission")
                self._owner_id = uuid.uuid4().hex
                self._owner_started = False
            if not self._owner_started:
                if not self._store.start_owner(self._owner_id):  # type: ignore[union-attr]
                    raise JobPersistenceUnavailable("could not acquire the worker lease")
                self._owner_started = True
        except JobPersistenceUnavailable:
            raise
        except Exception as exc:
            raise JobPersistenceUnavailable("shared worker liveness is unavailable") from exc

    def _start_heartbeat(self) -> None:
        # One maintenance thread per active runner, never one per job. Stop
        # when idle; a subsequent submission restarts it under the same lock.
        with self._lock:
            if not self._leased_store or self._closed or self._heartbeat is not None:
                return
            self._heartbeat = threading.Thread(target=self._maintain_owner, name="hopefx-ai-owner", daemon=True)
            self._heartbeat.start()

    def _maintain_owner(self) -> None:
        while not self._heartbeat_stop.wait(1.0):
            with self._lock:
                active = [job for job in self._jobs.values() if job.state not in TERMINAL_STATES]
                if not active or self._closed:
                    self._heartbeat = None
                    return
                try:
                    if not self._store.renew_owner(self._owner_id):  # type: ignore[union-attr]
                        self._lose_ownership("the worker lease expired")
                        self._heartbeat = None
                        return
                    for job in active:
                        if self._store.cancel_requested(job.operator, job.id):  # type: ignore[union-attr]
                            self.cancel(job.id, operator=job.operator)
                    self._reap()
                except Exception:
                    # Do not certify a stale owner or resurrect an expired
                    # lease. Record publication rechecks the lease atomically.
                    logger.exception("ai.jobs: shared owner maintenance is unavailable")

    def _lose_ownership(self, reason: str) -> None:
        for job in self._jobs.values():
            if job.state in TERMINAL_STATES:
                continue
            self._admission.remove(job.id)
            job.state = INTERRUPTED
            job.result = None
            job.error = reason + "; this worker cannot accept a late result"
            job.finished_at = datetime.now(UTC).isoformat()
            job.rev += 1
            _forget_task(job)

    @staticmethod
    def _record(job: Job) -> JobRecord:
        return JobRecord(
            id=job.id,
            operator=job.operator,
            prompt=job.prompt,
            state=job.state,
            correlation_id=job.correlation_id,
            result=job.result,
            error=job.error,
            progress=list(job.progress),
            partial=job.partial,
            submitted_at=job.submitted_at,
            finished_at=job.finished_at,
            owner_id=job.owner_id,
            rev=job.rev,
            started_at=job.started_at,
            elapsed_s=job.elapsed_s,
        )

    def _stored_state(self, record: JobRecord) -> JobRecord:
        if record.state in TERMINAL_STATES:
            return record
        if record.owner_id and self._leased_store:
            try:
                if self._store.owner_alive(record.owner_id):  # type: ignore[union-attr]
                    return record
            except Exception as exc:
                # An unavailable heartbeat is unknown, not evidence of death.
                raise JobPersistenceUnavailable("shared job liveness is unavailable") from exc
        return interrupted(record)

    # -- submitting ------------------------------------------------------------

    def submit(
        self,
        *,
        prompt: str,
        work: Callable[[Callable[[str], None]], Any],
        operator: str,
        timeout_s: float = DEFAULT_JOB_TIMEOUT_S,
        on_change: Callable[[Job], None] | None = None,
        priority: str = "secondary",
        correlation_id_value: str | None = None,
    ) -> str:
        """Queue a job and return its id.

        `work` is handed a `report(note)` callable so it can say what it is
        doing while it does it.

        `priority` is one of §8's tiers. It only decides anything when the pool
        is saturated: with a free worker the job starts immediately, exactly as
        before. Waiting jobs are ordered by priority MINUS how long they have
        waited, so the bottom tier cannot be starved by a stream of critical
        work — see `ai/jobs/priority.py`.
        """
        if not prompt or not prompt.strip():
            raise ValueError("a job needs a prompt")
        if not isinstance(operator, str) or not operator.strip():
            raise ValueError("a job needs an operator")
        if (
            not isinstance(timeout_s, (int, float))
            or isinstance(timeout_s, bool)
            or not math.isfinite(timeout_s)
            or timeout_s <= 0
        ):
            raise ValueError("timeout_s must be a positive finite number")
        from ai.hub.contracts import PRIORITIES

        if priority not in PRIORITIES:
            raise ValueError(f"unknown priority {priority!r}; expected one of {', '.join(PRIORITIES)}")
        if correlation_id_value is not None:
            if not isinstance(correlation_id_value, str):
                raise TypeError("correlation_id_value must be a string when supplied")
            if len(correlation_id_value) > MAX_CORRELATION_ID_LENGTH:
                raise ValueError("correlation_id_value exceeds the 256-character event contract")

        with self._lock:
            self._ensure_owner()
            from core.request_correlation import correlation_id

            inherited_correlation = (correlation_id_value or "").strip() or correlation_id()
            job = Job(
                id=str(uuid.uuid4()),
                prompt=prompt,
                operator=operator,
                correlation_id=inherited_correlation,
                owner_id=self._owner_id if self._leased_store else "",
            )
            start_now = self._running < self.max_concurrent
            if start_now:
                self._running += 1
            else:
                # Raises QueueFull at the ceiling, before the job is recorded --
                # a refused submission must not leave a job nobody will run.
                self._admission.push(
                    job.id,
                    priority=priority,
                    operator=operator,
                    payload=(work, timeout_s, on_change),
                )
            self._jobs[job.id] = job
            # Record admission before any worker can finish or start publishing
            # running state. A restart must not erase submitted work.
            try:
                acknowledged = self._persist(job, require_durable=self.require_durable)
                if self.require_durable and not acknowledged:
                    raise JobPersistenceUnavailable("worker ownership was lost before admission was recorded")
            except Exception:
                self._jobs.pop(job.id, None)
                if start_now:
                    self._running -= 1
                else:
                    self._admission.remove(job.id)
                raise

        # §5: the conversation should know this is running. Outside the lock and
        # swallowed on failure — a context store that cannot be written to must
        # not stop work from being queued.
        _remember_task(job)
        self._start_heartbeat()

        if start_now:
            self._start(job, work, timeout_s, on_change)
        return job.id

    def submit_isolated(
        self,
        *,
        prompt: str,
        contract: Any,
        timeout_s: float | None = None,
        on_change: Callable[[Job], None] | None = None,
        priority: str = "secondary",
    ) -> str:
        """Queue a job that runs behind §24's process boundary.

        The caller `run_isolated` did not have. Phase I1 built the boundary and
        wired it to nothing, which is `hopefx-dead-controls` in the work that
        was closing a row about isolation — and the registry could not catch it,
        because `verify()` resolves an evidence locator and has no opinion about
        whether anything imports it.

        The contract's operator wins over anything passed here: an isolated
        result belongs to the operator named in the contract that produced it,
        which is the scoping a P0 was fixed for.

        Ordinary `submit` is untouched. Isolation stays opt-in — silently moving
        live trading work across a process boundary to close a row would change
        the failure modes of the thing the row describes.
        """
        from ai.jobs.isolation import run_isolated

        def work(report: Callable[[str], None]) -> Any:
            outcome = run_isolated(contract, report=report)
            if outcome.state != "succeeded":
                # Raised, so the job fails as a job. An isolated task that died
                # must not be reported as a job that returned nothing.
                raise RuntimeError(outcome.error or f"the isolated task {outcome.state}")
            return outcome.result

        return self.submit(
            prompt=prompt,
            work=work,
            operator=contract.operator,
            timeout_s=timeout_s if timeout_s is not None else contract.timeout_s + 30.0,
            on_change=on_change,
            priority=priority,
        )

    def _start(
        self,
        job: Job,
        work: Callable[[Callable[[str], None]], Any],
        timeout_s: float,
        on_change: Callable[[Job], None] | None,
    ) -> None:
        """Hand one job to the pool. The caller has already taken its slot."""
        future = self.executor.submit(self._run_with_correlation, job, work, timeout_s, on_change)
        with self._lock:
            self._futures[job.id] = future

    def _dispatch_next(self) -> None:
        """Give the freed slot to the highest-effective-priority waiter.

        Called when a job ends. If nothing is waiting the slot is released, so a
        later submission takes the immediate path rather than queueing behind an
        empty queue.
        """
        with self._lock:
            item = self._admission.pop()
            if item is None:
                self._running = max(0, self._running - 1)
                return
            job = self._jobs.get(item.id)
            if job is None or job.state != "queued":
                # Cancelled or evicted while waiting. The slot stays taken for
                # this pass and the next end releases it; recursing here would
                # hold the lock across an unbounded chain.
                self._running = max(0, self._running - 1)
                return
        work, timeout_s, on_change = item.payload
        self._start(job, work, timeout_s, on_change)

    # -- running ---------------------------------------------------------------

    def _run_with_correlation(
        self,
        job: Job,
        work: Callable[[Callable[[str], None]], Any],
        timeout_s: float,
        on_change: Callable[[Job], None] | None,
    ) -> None:
        """Restore the submitting request across the dedicated worker pool."""
        from core.request_correlation import request_id

        token = request_id.set(job.correlation_id)
        try:
            self._run(job, work, timeout_s, on_change)
        finally:
            request_id.reset(token)
            # One physical worker completion releases exactly one admission
            # slot, including results discarded after a read-path timeout.
            self._dispatch_next()

    def _run(
        self,
        job: Job,
        work: Callable[[Callable[[str], None]], Any],
        timeout_s: float,
        on_change: Callable[[Job], None] | None,
    ) -> None:
        """The worker body. Runs on the dedicated pool, never on the loop."""
        with self._lock:
            if job.state in TERMINAL_STATES:
                return
            if job.id in self._cancelled:
                self._finish(job, "cancelled", on_change=on_change)
                return
            job.state = "running"
            job.started_at = datetime.now(UTC).isoformat()
            started = time.monotonic()
            job.timeout_s = timeout_s
            job.deadline = started + timeout_s
            self._notify(job, on_change)
            # A queued cancellation or an expired owner must refuse before
            # entering work, including when detected by the shared write.
            if job.state in TERMINAL_STATES:
                return

        last_output_frame = [0.0]

        def report(note: str, *, kind: str = "note") -> None:
            with self._lock:
                publish_report(note, kind=kind)

        def publish_report(note: str, *, kind: str = "note") -> None:
            """Say what the job is doing, or hand back a piece of the answer.

            `kind="output"` accumulates into `job.partial` and is throttled;
            everything else is a status note and is pushed immediately, because
            notes are rare and each one is a real change of what the job is
            doing.
            """
            if job.state in TERMINAL_STATES or job.id in self._cancelled:
                return
            if kind == "output":
                job.partial += str(note)
                now = time.monotonic()
                if now - last_output_frame[0] < OUTPUT_FRAME_INTERVAL_S:
                    # Coalesced. `_finish` always notifies, so the text held
                    # back here reaches the screen with the terminal state.
                    return
                last_output_frame[0] = now
                self._notify(job, on_change)
                return
            job.progress.append(str(note))
            self._notify(job, on_change)

        try:
            result = work(report)
        except Exception as exc:
            job.elapsed_s = time.monotonic() - started
            if job.state == "timed_out":
                return
            if job.id in self._cancelled:
                self._finish(job, "cancelled", on_change=on_change)
                return
            # The message, never the traceback: a job's error is rendered in a
            # panel, and a stack trace there is both useless to an operator and
            # a way to leak internals into a browser. The full trace goes to the
            # log, where it belongs.
            logger.exception("ai.jobs: job %s failed", job.id)
            self._finish(job, "failed", on_change=on_change, error=f"{type(exc).__name__}: {exc}")
            return

        job.elapsed_s = time.monotonic() - started
        if job.state == "timed_out":
            # A reader already reaped it. Its result is discarded, which is the
            # whole point of the deadline.
            return
        if job.id in self._cancelled:
            self._finish(job, "cancelled", on_change=on_change)
            return
        if job.elapsed_s > timeout_s:
            # Honest about what this can and cannot do. A Python thread cannot
            # be killed from outside, so the work has already finished by the
            # time we notice; what the deadline buys is that the result is
            # discarded and the caller is told, rather than a panel silently
            # showing an answer computed long after anyone cared.
            self._finish(
                job,
                "timed_out",
                on_change=on_change,
                error=f"exceeded its {timeout_s:.0f}s deadline",
            )
            return

        self._finish(job, "succeeded", on_change=on_change, result=result)

    def _finish(
        self,
        job: Job,
        state: str,
        *,
        on_change: Callable[[Job], None] | None,
        result: Any = None,
        error: str | None = None,
    ) -> None:
        # Read-path reaping, cancellation, result acceptance and publication
        # share one lock. A pre-lock state check cannot settle this race.
        with self._lock:
            if job.state in TERMINAL_STATES:
                return
            if job.id in self._cancelled:
                state, error = "cancelled", None
            elif job.deadline and time.monotonic() > job.deadline:
                state, error = (
                    "timed_out",
                    f"exceeded its {job.timeout_s:.0f}s deadline",
                )
            job.result = result if state == "succeeded" else None
            if error is not None:
                job.error = error
            job.state = state
            job.finished_at = datetime.now(UTC).isoformat()
            self._notify(job, on_change)
            # Shared cancellation/ownership checks can change the outcome.
            # Conversation context must remember that accepted outcome.
            _forget_task(job)
        # Admission is released by the worker's finally block, even when a
        # previously reaped timeout has no new terminal transition to publish.

    def _persist(self, job: Job, *, require_durable: bool = False) -> bool:
        """Record this job, optionally failing closed when persistence is required.

        A durability layer that failed work it was only supposed to WRITE DOWN
        would be worse than having none: the operator loses the answer AND the
        record of having asked. So every failure here is logged and swallowed.
        """
        store = self._store
        if store is None:
            if require_durable:
                raise JobPersistenceUnavailable("job persistence is unavailable.")
            return False
        try:
            acknowledged = store.write(
                self._record(job),
            )
        except JobCancellationRequested:
            # The cancellation marker is checked in the same transaction as
            # result publication: a last-millisecond request cannot be lost.
            self._cancelled.add(job.id)
            self._admission.remove(job.id)
            job.state = "cancelled"
            job.result = None
            job.finished_at = datetime.now(UTC).isoformat()
            job.rev += 1
            _forget_task(job)
            return self._persist(job, require_durable=require_durable)
        except JobOwnershipLost as exc:
            job.state = INTERRUPTED
            job.result = None
            job.error = str(exc) + "; this worker cannot accept a late result"
            job.finished_at = datetime.now(UTC).isoformat()
            job.rev += 1
            _forget_task(job)
            return False
        except Exception as exc:
            logger.exception(
                "ai.jobs: could not record job %s; the work itself is unaffected",
                job.id,
            )
            if require_durable:
                raise JobPersistenceUnavailable(f"job {job.id} could not be durably recorded.") from exc
            return False
        if acknowledged is not True:
            logger.error("ai.jobs: durable write was not acknowledged for %s", job.id)
            if require_durable:
                raise JobPersistenceUnavailable(f"job {job.id} durable write was not acknowledged.")
            return False
        return True

    def recover(self, operator: str) -> list[JobRecord]:
        """One operator's jobs, including those from a process that has gone.

        **Memory wins for anything this process knows about.** The store is
        written after each transition, so it is behind by design; a reader that
        preferred it would report `interrupted` for a job that succeeded in the
        very process doing the reading.

        **The operator is the key, not a filter.** `ai/jobs/runner.py` is where
        a P0 leak was found — one operator's prompt and the model's answer
        reaching another's screen — and a recovery that read everything and
        filtered afterwards would rebuild it.
        """
        if not operator or not operator.strip():
            return []

        live: dict[str, JobRecord] = {}
        with self._lock:
            for job in self._jobs.values():
                if job.operator != operator:
                    continue
                live[job.id] = self._record(job)

        out = list(live.values())
        for record in self._read_stored_for(operator):
            if record.id in live:
                continue
            out.append(self._stored_state(record))
        return out

    def _read_stored_for(self, operator: str) -> list[JobRecord]:
        """Read one operator's records and reject mismatched store contents."""
        store = self._store
        if store is None:
            return []
        try:
            stored = store.read_for(operator)
        except Exception as exc:
            # A store outage must not hide work this process actually knows.
            logger.exception("ai.jobs: could not read stored jobs for this operator")
            if self.require_durable:
                raise JobPersistenceUnavailable("job persistence read is unavailable.") from exc
            return []
        out: list[JobRecord] = []
        for record in stored:
            if not isinstance(record, JobRecord) or record.operator != operator:
                logger.warning(
                    "ai.jobs: refusing a malformed or miskeyed stored job for %s",
                    operator,
                )
                continue
            out.append(record)
        return out

    def _notify(self, job: Job, on_change: Callable[[Job], None] | None) -> None:
        with self._lock:
            self._notify_locked(job, on_change)

    def _notify_locked(self, job: Job, on_change: Callable[[Job], None] | None) -> None:
        # Bump BEFORE the listener check: `rev` orders what the screen sees, and
        # the poll sees every change whether or not a publisher is installed.
        # Each job is mutated by exactly one worker thread, so a plain increment
        # is sound here; `_reap` is the one other writer and it bumps too.
        job.rev += 1
        try:
            self._persist(job, require_durable=self.require_durable)
        except JobPersistenceUnavailable:
            # A strict runner must not leave a job in a non-terminal state when
            # the store disappears between admission and its first transition.
            # The failed state cannot itself be durably recorded, but it is the
            # truthful local state and prevents a dead worker from being shown
            # as running forever.  Do not call _persist again: the same outage
            # would only mask the original state transition.
            job.state = "failed"
            job.result = None
            job.error = "job persistence became unavailable before this transition was acknowledged"
            job.finished_at = datetime.now(UTC).isoformat()
            job.rev += 1
            _forget_task(job)
            logger.error(
                "ai.jobs: job %s failed closed because persistence is unavailable",
                job.id,
            )
        if on_change is None:
            return
        try:
            on_change(job)
        except Exception:
            # A broken listener must never fail the job it is watching.
            logger.exception("ai.jobs: on_change listener raised for %s", job.id)

    # -- reading ---------------------------------------------------------------

    def _reap(self) -> None:
        """Promote overdue running jobs to `timed_out`.

        Called from every read path rather than by a reaper thread. A worker
        thread cannot be killed from outside, so the work carries on either way
        — but the STATE has to tell the truth at the deadline, not whenever the
        work happens to return. A panel reading "running" ten minutes past a
        two-minute ceiling is the screen lying about what it is doing.

        Lazy rather than scheduled because the only thing that cares is a
        reader, and a background thread per job would cost more than the
        problem is worth.
        """
        now = time.monotonic()
        for job in self._jobs.values():
            if job.state == "running" and job.deadline and now > job.deadline:
                job.state = "timed_out"
                job.error = f"exceeded its {job.timeout_s:.0f}s deadline"
                job.finished_at = datetime.now(UTC).isoformat()
                job.elapsed_s = job.timeout_s
                # This transition happens on a READ path and notifies nobody, so
                # the poll is the only way it reaches the screen. It has to
                # outrank the last pushed frame or a panel shows `running`
                # forever.
                job.rev += 1
                self._persist(job, require_durable=self.require_durable)
                _forget_task(job)
                logger.warning(
                    "ai.jobs: job %s passed its %.0fs deadline; the worker thread cannot be "
                    "killed, so its result will be discarded when it returns",
                    job.id,
                    job.timeout_s,
                )

    def get(self, job_id: str, *, operator: str | None = None) -> Job:
        """One job. With `operator`, only if it is theirs.

        A missing job and another operator's job raise the same `KeyError` on
        purpose: distinguishing them turns this into an oracle for guessing
        which job ids exist.
        """
        with self._lock:
            self._reap()
            job = self._jobs[job_id]
            if operator is not None and job.operator != operator:
                raise KeyError(job_id)
            return job

    def cancel(self, job_id: str, *, operator: str | None = None) -> bool:
        """Ask a job to stop. True if it was known and this caller owns it.

        A queued job never starts. A running one is marked and its result
        discarded when it returns — see the note in `_run` about threads.

        **`operator` is what stops one admin stopping another's work.** Without
        it, any caller holding a job id could cancel any job in the process:
        measured, `bob` cancelled `alice`'s running generation. A refusal
        returns exactly what a missing job returns, so this cannot be used to
        discover which ids exist.
        """
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                if self._leased_store and operator and operator.strip():
                    try:
                        return self._store.request_cancel(operator, job_id)  # type: ignore[union-attr]
                    except Exception as exc:
                        raise JobPersistenceUnavailable("shared cancellation is unavailable") from exc
                return False
            if operator is not None and job.operator != operator:
                return False
            if job.state in TERMINAL_STATES:
                return False
            if job.owner_id and self._leased_store:
                try:
                    if not self._store.request_cancel(job.operator, job_id):  # type: ignore[union-attr]
                        return False
                except Exception as exc:
                    raise JobPersistenceUnavailable("shared cancellation is unavailable") from exc
            self._cancelled.add(job_id)
            future = self._futures.get(job_id)
            queued = self._admission.remove(job_id)
            if queued:
                job.state = "cancelled"
                job.finished_at = datetime.now(UTC).isoformat()
                _forget_task(job)
                self._notify(job, None)

        if future is not None and future.cancel():
            self._finish(job, "cancelled", on_change=None)
            # A cancelled future never enters the worker's finally block.
            self._dispatch_next()
        return True

    async def wait_for(self, job_ids: list[str], *, timeout: float = 60.0) -> None:
        """Wait until every named job reaches a terminal state.

        Polls rather than awaiting the futures directly: a cancelled queued job
        has no future left to await, and its state is still the answer.
        """
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with self._lock:
                self._reap()
                pending = [i for i in job_ids if self._jobs.get(i) and self._jobs[i].state not in TERMINAL_STATES]
            if not pending:
                return
            await asyncio.sleep(0.01)
        raise TimeoutError(f"jobs still running after {timeout}s: {pending}")

    def _evict(self) -> None:
        """Drop the oldest terminal jobs past the retention ceiling.

        Called under the lock from the same read paths as `_reap`, for the same
        reason: a reader is the only thing that cares, and a background thread
        per runner would cost more than the problem is worth.

        Insertion order is submission order — `dict` preserves it — so the
        oldest candidates come first without needing a sort.
        """
        finished = [jid for jid, job in self._jobs.items() if job.state in TERMINAL_STATES]
        excess = len(self._jobs) - MAX_RETAINED_JOBS
        for job_id in finished[: max(0, excess)]:
            self._jobs.pop(job_id, None)
            self._futures.pop(job_id, None)
            self._cancelled.discard(job_id)

    def snapshot(self, *, operator: str | None = None) -> dict[str, Any]:
        """What the screen renders. Scoped to `operator` unless asked otherwise.

        **Scoped by default.** This returned every job in the process, so on a
        two-admin deployment one admin's AI Core screen showed the other's
        prompts and the model's answers. Authentication is not authorisation,
        and a screen renders whatever the API hands it.

        `operator=None` is the unscoped platform view — a superadmin overview,
        the health surface. It has to be asked for, never defaulted to.

        The counts describe what the caller can see. A queue depth that included
        other people's work would make "why is mine waiting" unanswerable, and
        would leak how busy somebody else is.
        """
        # The store has only per-operator reads. A platform-wide snapshot stays
        # a view of this process; it cannot enumerate other operators' keys.
        stored = self._read_stored_for(operator) if operator is not None and operator.strip() else []
        with self._lock:
            self._reap()
            self._evict()
            mine = [j for j in self._jobs.values() if operator is None or j.operator == operator]
            jobs = [j.as_dict() for j in mine]
            known = {j.id for j in mine}
            for record in stored:
                if record.id in known:
                    continue
                # A queued/running record belongs to a worker that died with
                # the previous process. Keep it visible, but convert it to the
                # same terminal interrupted truth used by recover(); hiding it
                # makes restarted work indistinguishable from work that was
                # never submitted.
                recovered = self._stored_state(record)
                known.add(recovered.id)
                jobs.append(
                    {
                        "id": recovered.id,
                        "correlation_id": recovered.correlation_id,
                        "prompt": recovered.prompt,
                        "state": recovered.state,
                        "result": recovered.result,
                        "error": recovered.error,
                        "progress": list(recovered.progress),
                        "submitted_at": recovered.submitted_at,
                        "started_at": recovered.started_at,
                        "finished_at": recovered.finished_at,
                        "elapsed_s": round(recovered.elapsed_s, 3),
                        "rev": recovered.rev,
                        "partial": recovered.partial,
                    }
                )
            running = sum(1 for j in jobs if j["state"] == "running")
            queued = sum(1 for j in jobs if j["state"] == "queued")
            admission = self._admission.snapshot(operator=operator)
        return {
            "jobs": jobs,
            "running": running,
            "queued": queued,
            # The admission queue's own depth and, more usefully, the longest
            # wait on it. Depth alone hides starvation: three waiting jobs could
            # be three seconds old or three hours old.
            "waiting": admission["waiting"],
            "longest_wait_s": admission["longest_wait_s"],
            "waiting_by_priority": admission["by_priority"],
            "max_concurrent": self.max_concurrent,
            "max_queued": self.max_queued,
            "capacity_scope": "this_process",
            "job_counts_scope": "visible_jobs",
            "waiting_scope": "this_process",
        }

    def shutdown(self) -> None:
        with self._lock:
            self._closed = True
            self._heartbeat_stop.set()
            if self._leased_store and self._owner_started:
                try:
                    self._store.release_owner(self._owner_id)  # type: ignore[union-attr]
                except Exception:
                    logger.exception("ai.jobs: owner release failed; lease will expire")
                self._lose_ownership("the owning runner shut down")
        self.executor.shutdown(wait=False, cancel_futures=True)


#: The process-wide runner, installed at startup.
_RUNNER: JobRunner | None = None


def get_runner() -> JobRunner:
    """The process-wide runner, with a durable store when one is reachable.

    §14. Built here rather than at a startup factory so every entry point — the
    API, the engine, a script — gets the same answer, and so a deployment with
    Redis does not depend on remembering to wire it in one of three places.
    `build_from_env` returns None when there is no Redis, and the runner then
    reports `durable = False` with the reason instead of quietly losing work.
    """
    global _RUNNER
    if _RUNNER is None:
        from ai.jobs.store import build_from_env

        require_shared = os.getenv("HOPEFX_AI_REQUIRE_SHARED_JOBS", "").strip().lower() in {
            "1",
            "true",
            "yes",
        }
        _RUNNER = JobRunner(
            max_concurrent=configured_max_concurrent(),
            store=build_from_env(),
            require_durable=require_shared,
        )
    return _RUNNER


def set_runner(runner: JobRunner | None) -> None:
    global _RUNNER
    _RUNNER = runner


def reset_for_testing() -> None:
    global _RUNNER
    if _RUNNER is not None:
        _RUNNER.shutdown()
    _RUNNER = None


__all__ = [
    "DEFAULT_JOB_TIMEOUT_S",
    "DEFAULT_MAX_CONCURRENT",
    "DEFAULT_MAX_QUEUED",
    "TERMINAL_STATES",
    "Job",
    "JobPersistenceUnavailable",
    "JobRunner",
    "QueueFull",
    "get_runner",
    "reset_for_testing",
    "set_runner",
]
