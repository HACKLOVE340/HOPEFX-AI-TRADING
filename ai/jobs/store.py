# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Where a job goes so it can outlive the process that ran it. §14.

`JobRunner` keeps jobs in an in-process dict, which is right for the live path
and wrong for the thing §14 actually asks for: an hour-long research job dies
with the process and its result is not recoverable. The scheduling half — any
deadline at `background` priority, an ageing queue so neither tier starves the
other — landed in Phase B and was honest about this gap in its own note.

The precedent is `ai/gateway/budget_store.py`, and it is the same lesson twice:
spend lived in a module global, every restart reset the month to zero, and at
`API_WORKERS=4` each worker kept its own dict so the ceiling in the settings
form silently meant four times what it said.

## A different reader does not imply a dead worker

Records carry their owning runner's unique identity and revision. One shared
30-second lease covers that runner; maintenance renews it every second while
work is active. Another API worker preserves queued/running state while that
lease exists. An expired owner or a legacy record with no verified live owner
is shown as interrupted. A failed liveness query is unavailable, never proof of
death. Expired leases cannot be renewed, and late result writes are refused.

Cancellation is operator-scoped and durable for the record retention window.
WATCH/MULTI atomically checks cancellation, owner liveness and revision before
writing a transition. This backend uses a direct Redis endpoint, not a Redis
Cluster transaction spanning slots. There is no automatic job replay or
takeover, and a running Python thread still cannot be forcibly stopped.

## The store is never the source of truth for a live job

It is behind by design — written after each transition, not during. So
`JobRunner.recover` prefers what this process is actually running, and consults
the store only for jobs it has never heard of. A reader that preferred the
store would show `interrupted` for a job that succeeded in the very process
doing the reading.

## Operator is part of the key, not a filter applied afterwards

`ai/jobs/runner.py` is where a P0 was found: one operator's prompt and the
model's answer could reach another operator's screen, because the scoping was
applied at the read and anything that forgot to apply it leaked everything. So
a record is stored under its operator, and a recovery that forgets the operator
finds nothing rather than finding everybody.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Final, Protocol
from redis_url import redis_url_with_password

logger = logging.getLogger(__name__)

#: What a job becomes when it is found in a store after the process that was
#: running it has gone. Terminal, and distinct from `failed`: the work did not
#: fail, nobody ever saw whether it would have.
INTERRUPTED: Final = "interrupted"

#: Outcomes that mean the job reached an end somebody observed. Mirrors
#: `runner.TERMINAL_STATES` and is defined here so this module does not import
#: the runner it is injected into.
_OBSERVED_TERMINAL: Final[frozenset[str]] = frozenset({"succeeded", "failed", "cancelled", "timed_out"})
OWNER_LEASE_S: Final = 30


class JobOwnershipLost(RuntimeError):
    """A worker whose lease expired cannot publish an accepted result."""


class JobCancellationRequested(RuntimeError):
    """A shared cancellation won the race with a worker transition."""


_INTERRUPTED_REASON: Final = (
    "the owning process has no verified live lease; it may have stopped or restarted; "
    "no acceptable completion was recorded"
)


@dataclass
class JobRecord:
    """The part of a job worth keeping across a restart.

    Deliberately not the whole `Job`. `deadline` is a monotonic instant that
    means nothing in another process, and the `on_change` callback and future
    are not serialisable at all — a record that carried them would look
    complete and be unusable.
    """

    id: str
    operator: str
    prompt: str
    state: str
    correlation_id: str = ""
    result: Any = None
    error: str = ""
    progress: list[str] = field(default_factory=list)
    partial: str = ""
    submitted_at: str = ""
    finished_at: str = ""
    owner_id: str = ""
    rev: int = 0
    started_at: str = ""
    elapsed_s: float = 0.0

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "correlation_id": self.correlation_id,
            "operator": self.operator,
            "prompt": self.prompt,
            "state": self.state,
            "result": self.result,
            "error": self.error,
            "progress": list(self.progress),
            "partial": self.partial,
            "submitted_at": self.submitted_at,
            "finished_at": self.finished_at,
            "owner_id": self.owner_id,
            "rev": self.rev,
            "started_at": self.started_at,
            "elapsed_s": self.elapsed_s,
        }

    @classmethod
    def from_dict(cls, payload: Any) -> JobRecord:
        """Rebuild a record, or raise.

        Raises rather than returning a half-formed record with empty strings in
        it: a record whose id is `""` would be stored, listed and shown as a
        job that cannot be opened. `read_for` catches this per record, so one
        bad entry costs its own recovery and not the other nine.
        """
        if not isinstance(payload, dict):
            raise ValueError(f"a job record must be a mapping, got {type(payload).__name__}")
        for required in ("id", "operator", "prompt", "state"):
            value = payload.get(required)
            if not isinstance(value, str) or not value:
                raise ValueError(f"a job record needs a non-empty {required}")
        progress = payload.get("progress") or []
        if not isinstance(progress, list):
            progress = []
        correlation_id = payload.get("correlation_id")
        if not isinstance(correlation_id, str):
            correlation_id = ""
        return cls(
            id=payload["id"],
            operator=payload["operator"],
            prompt=payload["prompt"],
            state=payload["state"],
            correlation_id=correlation_id,
            result=payload.get("result"),
            error=payload.get("error") or "",
            progress=[str(p) for p in progress],
            partial=payload.get("partial") or "",
            submitted_at=payload.get("submitted_at") or "",
            finished_at=payload.get("finished_at") or "",
            owner_id=payload.get("owner_id") or "",
            rev=int(payload.get("rev") or 0),
            started_at=payload.get("started_at") or "",
            elapsed_s=float(payload.get("elapsed_s") or 0.0),
        )


def recovered_state(record: JobRecord) -> str:
    """What a stored job's state means now that its process has gone.

    Terminal states are returned unchanged — those outcomes were observed.
    Everything else becomes `interrupted`. See the module docstring for why
    `running` and `queued` both land there.
    """
    return record.state if record.state in _OBSERVED_TERMINAL else INTERRUPTED


def interrupted(record: JobRecord) -> JobRecord:
    """`record` as it should be shown after a restart, reason included."""
    state = recovered_state(record)
    if state == record.state:
        return record
    return JobRecord(
        id=record.id,
        operator=record.operator,
        prompt=record.prompt,
        state=state,
        correlation_id=record.correlation_id,
        result=record.result,
        # Never blank. An interrupted job with no reason is indistinguishable
        # from a bug in the recovery path.
        error=record.error or _INTERRUPTED_REASON,
        progress=list(record.progress),
        partial=record.partial,
        submitted_at=record.submitted_at,
        finished_at=record.finished_at,
        owner_id=record.owner_id,
        rev=record.rev + 1,
        started_at=record.started_at,
        elapsed_s=record.elapsed_s,
    )


class JobStore(Protocol):
    """Somewhere a job record survives the process."""

    def write(self, record: JobRecord) -> bool: ...

    def read_for(self, operator: str) -> list[JobRecord]: ...

    def start_owner(self, owner_id: str) -> bool: ...

    def renew_owner(self, owner_id: str) -> bool: ...

    def owner_alive(self, owner_id: str) -> bool: ...

    def release_owner(self, owner_id: str) -> None: ...

    def request_cancel(self, operator: str, job_id: str) -> bool: ...

    def cancel_requested(self, operator: str, job_id: str) -> bool: ...


class InMemoryJobStore:
    """A store that does not actually outlive anything.

    Useful in tests and as the shape a real backend implements. It is NOT
    installed as a default: a runner handed this would report `durable = True`
    and be wrong, which is the failure this whole module exists to prevent, so
    `JobRunner` treats it as durable only because a test asked for it
    explicitly — production wiring passes a Redis-backed one or none at all.
    """

    def __init__(self) -> None:
        self._by_operator: dict[str, dict[str, Any]] = {}
        self._extra: dict[str, list[Any]] = {}
        self._lock = threading.RLock()
        self._owners: dict[str, float] = {}
        self._cancellations: set[tuple[str, str]] = set()

    def write(self, record: JobRecord) -> bool:
        with self._lock:
            if record.owner_id and not self.owner_alive(record.owner_id):
                raise JobOwnershipLost("the worker lease expired")
            if self.cancel_requested(record.operator, record.id) and record.state not in {
                "cancelled",
                "timed_out",
                INTERRUPTED,
            }:
                raise JobCancellationRequested("cancellation was requested")
            self._by_operator.setdefault(record.operator, {})[record.id] = record.as_dict()
        return True

    def start_owner(self, owner_id: str) -> bool:
        with self._lock:
            if self.owner_alive(owner_id):
                return False
            self._owners[owner_id] = time.monotonic() + OWNER_LEASE_S
            return True

    def renew_owner(self, owner_id: str) -> bool:
        with self._lock:
            if not self.owner_alive(owner_id):
                return False
            self._owners[owner_id] = time.monotonic() + OWNER_LEASE_S
            return True

    def owner_alive(self, owner_id: str) -> bool:
        with self._lock:
            return self._owners.get(owner_id, 0) > time.monotonic()

    def release_owner(self, owner_id: str) -> None:
        with self._lock:
            self._owners.pop(owner_id, None)

    def request_cancel(self, operator: str, job_id: str) -> bool:
        with self._lock:
            payload = self._by_operator.get(operator, {}).get(job_id)
            if payload is None:
                return False
            record = JobRecord.from_dict(payload)
            if record.operator != operator or record.state in _OBSERVED_TERMINAL | {INTERRUPTED}:
                return False
            if not record.owner_id or not self.owner_alive(record.owner_id):
                return False
            self._cancellations.add((operator, job_id))
            return True

    def cancel_requested(self, operator: str, job_id: str) -> bool:
        with self._lock:
            return (operator, job_id) in self._cancellations

    def put_raw(self, operator: str, payload: Any) -> None:
        """Store something that is not a valid record, to prove one bad entry
        does not cost the others."""
        self._extra.setdefault(operator, []).append(payload)

    def read_for(self, operator: str) -> list[JobRecord]:
        out: list[JobRecord] = []
        for payload in list(self._by_operator.get(operator, {}).values()) + list(self._extra.get(operator, [])):
            try:
                out.append(JobRecord.from_dict(payload))
            except Exception as exc:
                logger.warning(
                    "ai.jobs.store: skipping a malformed record for %s: %s",
                    operator,
                    exc,
                )
        return out


#: One hash per operator. The operator is in the KEY, so a read that forgot it
#: addresses nothing rather than addressing everybody — see the module
#: docstring and the P0 it refers to.
_KEY = "hopefx:ai:jobs:{operator}"

#: Long enough that an operator can come back the next morning for an overnight
#: research job, short enough that a store nobody prunes does not grow for ever.
_TTL_S = 7 * 24 * 3600
_OWNER_KEY = "hopefx:ai:job-owner:{owner_id}"
_CANCEL_KEY = "hopefx:ai:job-cancel:{operator}:{job_id}"
_REVISION_KEY = "hopefx:ai:job-revision:{operator}:{job_id}"


class RedisJobStore:
    """`JobStore` over a synchronous Redis client.

    Constructed with an already-connected client rather than building one, for
    the same reason `RedisBudgetStore` is: `cache/redis_client.py` stays the
    single place that knows how to reach Redis with TLS and a password.

    Synchronous because the runner's worker threads are what call it — the same
    threads that already run the model call. Reaching for the async client here
    would mean driving a loop from inside a thread standing in for one.
    """

    shared = True

    def __init__(self, client: Any) -> None:
        self._client = client

    def write(self, record: JobRecord) -> bool:
        from redis.exceptions import WatchError

        key = _KEY.format(operator=record.operator)
        owner_key = _OWNER_KEY.format(owner_id=record.owner_id)
        cancel_key = _CANCEL_KEY.format(operator=record.operator, job_id=record.id)
        revision_key = _REVISION_KEY.format(operator=record.operator, job_id=record.id)
        for _ in range(8):
            with self._client.pipeline() as pipe:
                try:
                    pipe.watch(revision_key, owner_key, cancel_key)
                    if record.owner_id and not pipe.exists(owner_key):
                        raise JobOwnershipLost("the worker lease expired")
                    if pipe.exists(cancel_key) and record.state not in {
                        "cancelled",
                        "timed_out",
                        INTERRUPTED,
                    }:
                        raise JobCancellationRequested("cancellation was requested")
                    previous = pipe.hget(key, record.id)
                    if previous:
                        previous_record = JobRecord.from_dict(json.loads(previous))
                        if previous_record.owner_id and previous_record.owner_id != record.owner_id:
                            raise JobOwnershipLost("another worker owns this record")
                        if record.rev < previous_record.rev:
                            raise JobOwnershipLost("a newer revision is already recorded")
                    pipe.multi()
                    pipe.hset(key, record.id, json.dumps(record.as_dict(), default=str))
                    pipe.expire(key, _TTL_S)
                    pipe.set(revision_key, record.rev, ex=_TTL_S)
                    pipe.execute()
                    return True
                except WatchError:
                    continue
        raise RuntimeError("job persistence remained contended after eight attempts")

    def start_owner(self, owner_id: str) -> bool:
        return bool(self._client.set(_OWNER_KEY.format(owner_id=owner_id), "alive", nx=True, ex=OWNER_LEASE_S))

    def renew_owner(self, owner_id: str) -> bool:
        # XX is essential: an expired lease may never be resurrected by a
        # paused process, which could otherwise accept an orphan's late result.
        return bool(self._client.set(_OWNER_KEY.format(owner_id=owner_id), "alive", xx=True, ex=OWNER_LEASE_S))

    def owner_alive(self, owner_id: str) -> bool:
        return bool(self._client.exists(_OWNER_KEY.format(owner_id=owner_id)))

    def release_owner(self, owner_id: str) -> None:
        self._client.delete(_OWNER_KEY.format(owner_id=owner_id))

    def cancel_requested(self, operator: str, job_id: str) -> bool:
        return bool(self._client.exists(_CANCEL_KEY.format(operator=operator, job_id=job_id)))

    def request_cancel(self, operator: str, job_id: str) -> bool:
        """Atomically authorize a scoped cancellation against the latest record."""
        from redis.exceptions import WatchError

        if not operator or not operator.strip():
            return False
        key = _KEY.format(operator=operator)
        cancel_key = _CANCEL_KEY.format(operator=operator, job_id=job_id)
        revision_key = _REVISION_KEY.format(operator=operator, job_id=job_id)
        for _ in range(8):
            with self._client.pipeline() as pipe:
                try:
                    pipe.watch(revision_key)
                    raw = pipe.hget(key, job_id)
                    if not raw:
                        return False
                    record = JobRecord.from_dict(json.loads(raw))
                    if record.operator != operator or record.state in _OBSERVED_TERMINAL | {INTERRUPTED}:
                        return False
                    if not record.owner_id:
                        return False
                    owner_key = _OWNER_KEY.format(owner_id=record.owner_id)
                    pipe.watch(owner_key)
                    if not pipe.exists(owner_key):
                        return False
                    pipe.multi()
                    pipe.set(cancel_key, "requested", ex=_TTL_S)
                    pipe.execute()
                    return True
                except WatchError:
                    continue
        raise RuntimeError("cancellation remained contended after eight attempts")

    def read_for(self, operator: str) -> list[JobRecord]:
        raw = self._client.hgetall(_KEY.format(operator=operator)) or {}
        out: list[JobRecord] = []
        for value in raw.values():
            try:
                out.append(JobRecord.from_dict(json.loads(value)))
            except Exception as exc:
                logger.warning(
                    "ai.jobs.store: skipping a malformed record for %s: %s",
                    operator,
                    exc,
                )
        return out


def build_from_env() -> RedisJobStore | None:
    """A store from this deployment's Redis, or None when there is none.

    None is a legitimate answer and the caller REPORTS it rather than treating
    it as an error: a dev box with no Redis runs exactly as it did before, with
    jobs that do not survive a restart and a runner that says so.

    Deliberately the same shape as `ai/gateway/budget_store.py:build_from_env`,
    including the ping. A store that cannot be reached should decline to
    install rather than install and then fail on every job for the life of the
    process — and, worse here, leave `durable` reporting True while nothing is
    being written.
    """
    import os

    url = (os.getenv("REDIS_URL") or "").strip()
    if not url:
        return None
    try:
        from redis.client import Redis

        from cache.redis_client import _enforce_tls, inject_redis_password

        url = _enforce_tls(url)
        url = inject_redis_password(url, os.getenv("REDIS_PASSWORD"))
        client = Redis.from_url(
            redis_url_with_password(url), socket_timeout=2.0, socket_connect_timeout=2.0, decode_responses=True
        )
        client.ping()
        return RedisJobStore(client)
    except Exception as exc:
        logger.error(
            "ai.jobs.store: could not build the shared Redis job store (%s); "
            "long-running jobs will not survive a restart until this is resolved",
            exc,
        )
        return None


__all__ = [
    "INTERRUPTED",
    "InMemoryJobStore",
    "JobRecord",
    "JobStore",
    "RedisJobStore",
    "build_from_env",
    "interrupted",
    "recovered_state",
]
