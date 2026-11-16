#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""One governed task, recorded as evidence rather than as a log line.

Why this exists
===============
`ai/agent/loop.py:_remember` already persists each run through
`ai.memory.store`, and that store is durable in a deployed process. What it
records is a *trace*: the steps, whether the agent was approved, which tools
were refused. What it does not record is the thing stage 5 asks for — an
answerable account of one complete task:

    which agent, approved by whom, under what bounds,
    which tools it chose, what each returned,
    where the data behind each answer came from,
    and what the combined provenance of the result is.

`ai/gateway/audit.py` records model calls (who, which vendor, what it cost) but
knows nothing about tools or governance decisions. Neither surface answers the
question on its own, and there was no route that exposed either.

The finding that made this concrete
-----------------------------------
A live `/api/brain/chat` turn returned *zero* tools and a fluent answer about
gold that was not grounded in any lookup. The audit trail was durable and
recorded the model call perfectly — and the resulting evidence set contained no
tool call, no observation and no governance decision, because the loop never ran.
A task that produced no evidence looked exactly like one that produced evidence
and chose to summarise it.

What this module records
========================
An append-only, hash-chained journal of governed tasks, keyed by a decision id
that is also recorded in the gateway audit trail's `correlation_id`. That is the
join: one id links the model call, the agent run, the tool calls and the
provenance of the data they touched.

**A run with no successful tool call is recorded as `no_evidence`, not as
`completed`.** That distinction is the whole point — it is the difference between
"I did the task" and "I said something plausible".

Nothing here promotes a model, enables trading, or executes a tool. It records
what already happened.
"""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any, Iterable, Mapping

logger = logging.getLogger(__name__)

#: Where a governed task ended up. Deliberately not a boolean.
OUTCOMES = (
    "completed",  # at least one tool succeeded and every observation came back
    "no_evidence",  # the run finished without a single successful observation
    "refused",  # governance stopped it before any tool ran
    "failed",  # tools ran and the run did not finish
    "unavailable",  # the journal could not be written
)

_SCHEMA = "hopefx.governed_task/1"
_LIMIT = 200


@dataclass
class Observation:
    """One tool result, with where its data came from."""

    tool: str
    available: bool
    provenance_class: str = "unknown"
    counts_as_live_price: bool = False
    source: str = "unknown"
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass
class GovernedTask:
    """The account of one governed task."""

    task_id: str
    correlation_id: str
    department: str
    goal: str
    operator: str
    agent_id: str | None = None
    agent_version: str | None = None
    approved_by: str | None = None
    bounds: dict[str, Any] = field(default_factory=dict)
    tools_requested: list[str] = field(default_factory=list)
    tools_called: list[str] = field(default_factory=list)
    refusals: list[dict[str, Any]] = field(default_factory=list)
    observations: list[Observation] = field(default_factory=list)
    stopped_reason: str = ""
    outcome: str = "no_evidence"
    started_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    finished_at: str | None = None
    #: Chain: each entry's hash covers the previous entry's hash.
    prev_hash: str | None = None
    entry_hash: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)

    def provenance_summary(self) -> dict[str, Any]:
        """What the answer as a whole rests on."""
        from ai.live_provenance import combine

        classes = [o.provenance_class for o in self.observations if o.available]
        combined = combine(classes) if classes else "unknown"
        return {
            "observations": len(self.observations),
            "available": sum(1 for o in self.observations if o.available),
            "unavailable": sum(1 for o in self.observations if not o.available),
            "combined_class": combined,
            "counts_as_live_price": combined == "real",
            "contains_synthetic": "synthetic" in classes,
        }

    def has_evidence(self) -> bool:
        return any(o.available for o in self.observations)


def classify_run(task: GovernedTask) -> str:
    """The outcome, from what actually happened rather than what was reported.

    A run that stopped for governance reasons is `refused`; a run that ran tools
    and got nothing usable back is `no_evidence`. Only a run whose tools returned
    something is `completed`. `run.completed` on the loop is deliberately not
    consulted: a loop that returns "completed" after zero successful calls is
    reporting that its planner finished, which is not the same claim.
    """
    if task.stopped_reason in {"agent_not_approved", "agent_tool_not_permitted"}:
        return "refused"
    if task.has_evidence():
        return "completed"
    if task.tools_called:
        return "no_evidence"
    return "no_evidence"


def _hash(previous: str | None, payload: Mapping[str, Any]) -> str:
    body = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(f"{previous or ''}{body}".encode()).hexdigest()


class GovernedTaskJournal:
    """Append-only hash-chained journal of governed tasks."""

    def __init__(self) -> None:
        self._entries: list[dict[str, Any]] = []
        self._last_hash: str | None = None
        self._backend: Any = None
        self._load_failed = False

    # ── durable backend ────────────────────────────────────────────────────

    def set_backend(self, backend: Any) -> None:
        """Install the reader/writer that survives a restart.

        Expected interface: ``read(limit) -> list[dict]`` and
        ``append(entry: dict) -> bool``, matching the shape
        ``api.state_store.SafePlatformState`` already offers.
        """
        self._backend = backend

    def backend_is_durable(self) -> bool:
        return self._backend is not None

    # ── write ──────────────────────────────────────────────────────────────

    def append(self, task: GovernedTask) -> GovernedTask:
        task.outcome = classify_run(task)
        task.finished_at = task.finished_at or datetime.now(UTC).isoformat()
        # prev_hash is part of what the hash covers, so it must be set before the
        # payload is serialised -- setting it afterwards made every entry hash
        # over `prev_hash: null` and the chain failed to verify at entry 2.
        task.prev_hash = self._last_hash
        payload = task.as_dict()
        payload.pop("entry_hash", None)
        task.entry_hash = _hash(task.prev_hash, payload)
        record = task.as_dict()
        self._entries.append(record)
        if len(self._entries) > _LIMIT:
            self._entries = self._entries[-_LIMIT:]
        self._last_hash = task.entry_hash
        self._persist(record)
        return task

    def _persist(self, record: Mapping[str, Any]) -> bool:
        if self._backend is None:
            return False
        try:
            acknowledged = self._backend.append(dict(record))
            if acknowledged is not True:
                logger.error(
                    "governed task %s was NOT durably recorded (backend declined)",
                    record.get("task_id"),
                )
                return False
            return True
        except Exception as exc:  # noqa: BLE001 - a journal failure must not fail the task
            logger.error(
                "governed task %s was NOT durably recorded: %s", record.get("task_id"), exc
            )
            return False

    # ── read ───────────────────────────────────────────────────────────────

    def recent(self, limit: int = 50) -> list[dict[str, Any]]:
        return list(self._entries[-max(0, limit) :])

    def by_id(self, task_id: str) -> dict[str, Any] | None:
        return next((e for e in self._entries if e.get("task_id") == task_id), None)

    def verify_chain(self) -> dict[str, Any]:
        """Recompute the chain. A rewritten entry is detectable."""
        previous: str | None = None
        for index, entry in enumerate(self._entries):
            body = {k: v for k, v in entry.items() if k != "entry_hash"}
            expected = _hash(previous, body)
            if expected != entry.get("entry_hash"):
                return {"intact": False, "broken_at": index, "task_id": entry.get("task_id")}
            previous = entry.get("entry_hash")
        return {"intact": True, "entries": len(self._entries)}

    def stats(self) -> dict[str, Any]:
        counts: dict[str, int] = {}
        for entry in self._entries:
            outcome = str(entry.get("outcome") or "unknown")
            counts[outcome] = counts.get(outcome, 0) + 1
        return {
            "durable": self.backend_is_durable(),
            "entries": len(self._entries),
            "outcomes": counts,
            "limit": _LIMIT,
            "chain": self.verify_chain(),
        }

    def reset_for_testing(self) -> None:
        self._entries.clear()
        self._last_hash = None
        self._backend = None
        self._load_failed = False


_JOURNAL: GovernedTaskJournal | None = None


def get_journal() -> GovernedTaskJournal:
    global _JOURNAL
    if _JOURNAL is None:
        _JOURNAL = GovernedTaskJournal()
    return _JOURNAL


def from_loop_run(
    run: Any,
    *,
    correlation_id: str | None = None,
    agent_spec: Any = None,
    approved_by: str | None = None,
    bounds: Mapping[str, Any] | None = None,
    observations: Iterable[Observation] = (),
) -> GovernedTask:
    """Build a GovernedTask from an `ai.agent.loop.LoopRun`.

    The loop is not changed: this reads the run it already produces, so the
    evidence path cannot drift from the execution path.
    """
    steps = getattr(run, "steps", ())
    refusals = [
        {"phase": getattr(s, "phase", ""), "detail": getattr(s, "detail", "")}
        for s in steps
        if getattr(s, "phase", "") == "govern"
        and "refused" in str(getattr(s, "detail", "")).lower()
    ]
    requested = [
        str(getattr(s, "detail", "")).split("called ")[-1]
        for s in steps
        if getattr(s, "phase", "") == "execute"
    ]
    return GovernedTask(
        task_id=str(uuid.uuid4()),
        correlation_id=correlation_id or str(uuid.uuid4()),
        department=str(getattr(run, "department", "")),
        goal=str(getattr(run, "goal", "")),
        operator=str(getattr(run, "operator", "") or "owner"),
        agent_id=getattr(agent_spec, "agent_id", None),
        agent_version=str(getattr(agent_spec, "version", "") or "") or None,
        approved_by=approved_by,
        bounds=dict(bounds or {}),
        tools_requested=requested,
        tools_called=list(getattr(run, "tools_called", ()) or ()),
        refusals=refusals,
        observations=list(observations),
        stopped_reason=str(getattr(run, "stopped_reason", "")),
    )
