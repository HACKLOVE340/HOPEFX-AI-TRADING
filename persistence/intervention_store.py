# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The operator intervention ledger: who asked to touch whose book (F-75).

``api/superadmin/trading_oversight.py`` is read-only on purpose, and its own
docstring says so: closing another user's position "is a separate decision with
different consequences, and it is not smuggled in here." This is that decision,
made somewhere else and written down.

An intervention is a *request* by one operator, an *approval* by a different
one, and an *execution* that spends that approval exactly once. The ledger
records all three, append-only, because the question asked afterwards is "who
authorized this and on what evidence" and a row that can be updated cannot
answer it.

Same durability rules as the operative action journal (F-52): SQLite, one
connection per operation, ``:memory:`` refused in the constructor so "durable"
cannot be claimed by a process-local database, and states derived by replaying
events rather than by trusting a mutable status column.

States and what each one means:

``requested``  an operator asked. Nothing has happened to anybody's money.
``approved``   a **second** operator authorized this exact intervention.
``refused``    it was declined, or a gate refused it, and the reason is recorded.
``executed``   the broker accepted the close *and* the platform read the book
               back and the position was gone.
``unknown``    the broker was asked and the outcome could not be read back.
               Never ``executed``: an acknowledgement is not an outcome.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from infrastructure.logging import get_logger

logger = get_logger(__name__)

#: States an intervention can be in. The terminal ones are exactly the states
#: where nothing further will be attempted without a new request.
#:
#: ``executing`` is in flight: the approval has been spent and the broker is
#: being asked. An intervention left there means the process stopped mid-attempt
#: and the physical outcome is unmeasured — which is why it is reconciled to
#: ``unknown`` with a reason naming the restart, never left looking in-progress
#: and never resolved to ``executed``.
PENDING_STATES = frozenset({"requested", "approved"})
IN_FLIGHT_STATES = frozenset({"executing"})
TERMINAL_STATES = frozenset({"refused", "executed", "unknown"})
ALL_STATES = PENDING_STATES | IN_FLIGHT_STATES | TERMINAL_STATES


class InterventionStorageUnavailable(RuntimeError):
    """The ledger could not be read or written, so the intervention must not proceed."""


_SCHEMA = """
CREATE TABLE IF NOT EXISTS intervention_events (
    seq             INTEGER PRIMARY KEY AUTOINCREMENT,
    intervention_id TEXT    NOT NULL,
    recorded_at     TEXT    NOT NULL,
    state           TEXT    NOT NULL,
    actor           TEXT    NOT NULL,
    detail          TEXT    NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_intervention_events_id
    ON intervention_events (intervention_id, seq);
"""


class DurableInterventionStore:
    """Append-only ledger of operator interventions.

    Every write is one row. There is no update path: correcting the record means
    appending a row that says so, which is what a reviewer wants to see anyway.
    """

    def __init__(self, path: str | os.PathLike[str], *, timeout_seconds: float = 5.0) -> None:
        if not isinstance(path, (str, os.PathLike)) or not str(path).strip():
            raise ValueError("intervention ledger path is required")
        if str(path) == ":memory:":
            raise ValueError("the intervention ledger must be durable, not process-local memory")
        if timeout_seconds <= 0:
            raise ValueError("intervention ledger timeout must be positive")
        self.path = Path(path).expanduser()
        self.timeout_seconds = timeout_seconds
        self._lock = threading.Lock()
        self._ensure_schema()

    # ── Construction ─────────────────────────────────────────────────────────

    @classmethod
    def from_env(cls) -> DurableInterventionStore:
        """Build the configured ledger; the default is a local durable data file."""
        path = os.getenv("HOPEFX_INTERVENTION_LEDGER", "data/operator_interventions.sqlite3")
        return cls(path)

    def _connect(self) -> sqlite3.Connection:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(str(self.path), timeout=self.timeout_seconds)
        except (OSError, sqlite3.Error) as exc:
            raise InterventionStorageUnavailable(f"intervention ledger is not writable: {exc}") from exc
        connection.execute("PRAGMA journal_mode=WAL")
        return connection

    def _ensure_schema(self) -> None:
        try:
            with self._connect() as connection:
                connection.executescript(_SCHEMA)
        except (OSError, sqlite3.Error) as exc:
            raise InterventionStorageUnavailable(f"intervention ledger schema failed: {exc}") from exc

    # ── Writes ───────────────────────────────────────────────────────────────

    def append(
        self,
        *,
        intervention_id: str,
        state: str,
        actor: str,
        detail: Mapping[str, Any] | None = None,
    ) -> int:
        """Append one event. Returns its sequence number, or raises."""
        if not intervention_id.strip():
            raise ValueError("intervention_id is required")
        if state not in ALL_STATES:
            raise ValueError(f"unknown intervention state {state!r}")
        encoded = json.dumps(dict(detail or {}), sort_keys=True, default=str)
        recorded_at = datetime.now(UTC).isoformat()
        try:
            with self._lock, self._connect() as connection:
                cursor = connection.execute(
                    "INSERT INTO intervention_events "
                    "(intervention_id, recorded_at, state, actor, detail) VALUES (?, ?, ?, ?, ?)",
                    (intervention_id, recorded_at, state, actor, encoded),
                )
                connection.commit()
                return int(cursor.lastrowid or 0)
        except (OSError, sqlite3.Error) as exc:
            raise InterventionStorageUnavailable(f"intervention event was not written: {exc}") from exc

    # ── Reads ────────────────────────────────────────────────────────────────

    def history(self, intervention_id: str) -> list[dict[str, Any]]:
        """Every event for one intervention, oldest first."""
        try:
            with self._connect() as connection:
                rows = connection.execute(
                    "SELECT seq, recorded_at, state, actor, detail FROM intervention_events "
                    "WHERE intervention_id = ? ORDER BY seq",
                    (intervention_id,),
                ).fetchall()
        except (OSError, sqlite3.Error) as exc:
            raise InterventionStorageUnavailable(f"intervention history unreadable: {exc}") from exc
        return [
            {
                "seq": row[0],
                "recorded_at": row[1],
                "state": row[2],
                "actor": row[3],
                "detail": json.loads(row[4] or "{}"),
            }
            for row in rows
        ]

    def latest(self, intervention_id: str) -> dict[str, Any] | None:
        """The current state of one intervention, derived from its events."""
        events = self.history(intervention_id)
        if not events:
            return None
        last = events[-1]
        return {
            "intervention_id": intervention_id,
            "state": last["state"],
            "since": last["recorded_at"],
            "actor": last["actor"],
            "detail": last["detail"],
            "event_count": len(events),
            "requested_by": events[0]["actor"],
            "requested_at": events[0]["recorded_at"],
        }

    def pending(self) -> list[dict[str, Any]]:
        """Everything not terminal — the operator's queue.

        Includes an intervention left ``executing``, because an operator looking
        at this queue is the person who needs to know that one was interrupted.
        """
        try:
            with self._connect() as connection:
                ids = [
                    row[0]
                    for row in connection.execute(
                        "SELECT DISTINCT intervention_id FROM intervention_events ORDER BY seq DESC"
                    ).fetchall()
                ]
        except (OSError, sqlite3.Error) as exc:
            raise InterventionStorageUnavailable(f"intervention queue unreadable: {exc}") from exc
        out: list[dict[str, Any]] = []
        for intervention_id in ids:
            latest = self.latest(intervention_id)
            if latest is not None and latest["state"] not in TERMINAL_STATES:
                out.append(latest)
        return out

    def reconcile_after_restart(self) -> list[dict[str, Any]]:
        """Write back every intervention left in flight when the process stopped.

        Returns the interventions it reconciled (empty when there are none). Each
        one becomes ``unknown``: the broker may have been asked, may never have
        been reached, and no read-back survives to say which. Idempotent — after
        the first pass nothing is in flight, so the next pass writes nothing.
        """
        reconciled: list[dict[str, Any]] = []
        for item in self.pending():
            if item["state"] not in IN_FLIGHT_STATES:
                continue
            self.append(
                intervention_id=item["intervention_id"],
                state="unknown",
                actor="restart_reconciliation",
                detail={
                    "reason": (
                        "the process restarted while this intervention was executing "
                        f"(last recorded state {item['state']!r} at {item['since']}); the physical "
                        "outcome is unmeasured"
                    ),
                    "requires_operator_review": True,
                },
            )
            reconciled.append(self.latest(item["intervention_id"]) or item)
        return reconciled

    def count(self) -> int:
        """How many events the ledger holds."""
        try:
            with self._connect() as connection:
                return int(connection.execute("SELECT COUNT(*) FROM intervention_events").fetchone()[0])
        except (OSError, sqlite3.Error) as exc:
            raise InterventionStorageUnavailable(f"intervention count unreadable: {exc}") from exc
