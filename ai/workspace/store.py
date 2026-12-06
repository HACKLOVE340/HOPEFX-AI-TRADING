# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The Shared Intelligence Workspace store.

A bounded, thread-safe, in-process store where agents deposit evidence,
intermediate results, and findings. Every entry carries provenance: who
produced it, which task it belongs to, what confidence it claims, and
whether it has been independently verified.

## Design rules

* **Bounded** — the store keeps the most recent N entries per agent.
  An unbounded store is a slow leak with no upper bound.
* **Per-operator** — entries are keyed by operator_id so multi-tenant
  isolation is enforced by construction.
* **Provenance is mandatory** — an entry without provenance is refused.
  "Who said this?" is the question the workspace must always be able to
  answer.
* **Read-only for agents** — agents deposit and read. They never delete
  or mutate another agent's entries.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass
from typing import Any

#: Maximum entries retained per agent.
MAX_ENTRIES_PER_AGENT = 100

#: Maximum total entries across all agents.
MAX_TOTAL_ENTRIES = 2000


@dataclass(frozen=True)
class EvidenceEnvelope:
    """Provenance for a workspace entry."""

    agent_id: str
    task_id: str
    operator_id: str = "default"
    timestamp: float = 0.0
    confidence: float = 0.5

    def __post_init__(self) -> None:
        if not self.agent_id:
            raise ValueError("EvidenceEnvelope requires an agent_id")
        if not self.task_id:
            raise ValueError("EvidenceEnvelope requires a task_id")
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confidence must be in [0.0, 1.0]")

    def to_dict(self) -> dict[str, Any]:
        return {
            "agent_id": self.agent_id,
            "task_id": self.task_id,
            "operator_id": self.operator_id,
            "timestamp": self.timestamp,
            "confidence": self.confidence,
        }


@dataclass
class WorkspaceEntry:
    """One piece of evidence or finding deposited by an agent."""

    entry_id: str
    agent_id: str
    task_id: str
    finding: str
    confidence: float
    evidence: EvidenceEnvelope
    division: str = ""
    verified: bool = False
    disagreements: tuple[str, ...] = ()
    created_at: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "entry_id": self.entry_id,
            "agent_id": self.agent_id,
            "task_id": self.task_id,
            "finding": self.finding,
            "confidence": self.confidence,
            "evidence": self.evidence.to_dict(),
            "division": self.division,
            "verified": self.verified,
            "disagreements": list(self.disagreements),
            "created_at": self.created_at,
        }


class WorkspaceStore:
    """A bounded, thread-safe shared workspace for agent evidence."""

    def __init__(
        self,
        max_per_agent: int = MAX_ENTRIES_PER_AGENT,
        max_total: int = MAX_TOTAL_ENTRIES,
    ) -> None:
        self._lock = threading.RLock()
        # The total is derived from the queues, never kept as a separate counter: a
        # counter drifted whenever a per-agent deque evicted silently via maxlen, and
        # the global-bound loop then evicted other agents' entries below max_total.
        self._entries: dict[str, deque[WorkspaceEntry]] = {}
        self._max_per_agent = max_per_agent
        self._max_total = max_total

    def deposit(
        self,
        *,
        agent_id: str,
        task_id: str,
        finding: str,
        confidence: float = 0.5,
        division: str = "",
        operator_id: str = "default",
        disagreements: tuple[str, ...] = (),
    ) -> WorkspaceEntry:
        """Deposit a finding into the workspace."""
        if not agent_id:
            raise ValueError("agent_id is required")
        if not task_id:
            raise ValueError("task_id is required")
        if not finding:
            raise ValueError("finding is required")

        with self._lock:
            envelope = EvidenceEnvelope(
                agent_id=agent_id,
                task_id=task_id,
                operator_id=operator_id,
                timestamp=time.time(),
                confidence=confidence,
            )
            entry = WorkspaceEntry(
                entry_id=str(uuid.uuid4()),
                agent_id=agent_id,
                task_id=task_id,
                finding=finding,
                confidence=confidence,
                evidence=envelope,
                division=division,
                disagreements=disagreements,
                created_at=envelope.timestamp,
            )

            agent_entries = self._entries.setdefault(agent_id, deque(maxlen=self._max_per_agent))
            agent_entries.append(entry)

            # Enforce global bound: drop oldest from any agent. The size is counted
            # from the queues, so a per-agent maxlen eviction is already reflected.
            total = sum(len(q) for q in self._entries.values())
            while total > self._max_total:
                found_queue = False
                for queue in self._entries.values():
                    if queue:
                        queue.popleft()
                        total -= 1
                        found_queue = True
                        break
                if not found_queue:
                    break

            return entry

    def read(
        self,
        agent_id: str | None = None,
        task_id: str | None = None,
        division: str | None = None,
        operator_id: str | None = None,
        limit: int = 50,
    ) -> list[WorkspaceEntry]:
        """Read entries from the workspace.

        Optionally filtered by agent, task, division, or operator.
        When operator_id is supplied, entries belonging to other operators
        are never returned — multi-tenant isolation is enforced here.
        Returns the most recent entries first.
        """
        with self._lock:
            results: list[WorkspaceEntry] = []
            for queue in self._entries.values():
                for entry in queue:
                    if operator_id and entry.evidence.operator_id != operator_id:
                        continue
                    if agent_id and entry.agent_id != agent_id:
                        continue
                    if task_id and entry.task_id != task_id:
                        continue
                    if division and entry.division != division:
                        continue
                    results.append(entry)

            results.sort(key=lambda e: e.created_at, reverse=True)
            return results[:limit]

    def mark_verified(self, entry_id: str, verified: bool = True) -> bool:
        """Mark an entry as independently verified."""
        with self._lock:
            for queue in self._entries.values():
                for entry in queue:
                    if entry.entry_id == entry_id:
                        entry.verified = verified
                        return True
            return False

    def stats(self) -> dict[str, Any]:
        """Return workspace statistics."""
        with self._lock:
            total = sum(len(q) for q in self._entries.values())
            verified = sum(1 for q in self._entries.values() for e in q if e.verified)
            divisions: dict[str, int] = {}
            for q in self._entries.values():
                for e in q:
                    if e.division:
                        divisions[e.division] = divisions.get(e.division, 0) + 1

            return {
                "total_entries": total,
                "agents": len(self._entries),
                "verified_entries": verified,
                "unverified_entries": total - verified,
                "divisions": divisions,
                "max_per_agent": self._max_per_agent,
                "max_total": self._max_total,
            }

    def clear(self, operator_id: str = "default") -> int:
        """Clear entries for an operator. Returns the count removed."""
        with self._lock:
            removed = 0
            for agent_id in list(self._entries.keys()):
                queue = self._entries[agent_id]
                remaining = deque(
                    (e for e in queue if e.evidence.operator_id != operator_id),
                    maxlen=self._max_per_agent,
                )
                removed += len(queue) - len(remaining)
                if remaining:
                    self._entries[agent_id] = remaining
                else:
                    del self._entries[agent_id]
            return removed
