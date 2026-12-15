# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The standing-limits ledger: what each engine may trade live by itself, and who agreed.

A person's live order needs a second person's approval for that exact order
(``persistence/live_order_approval_store.py``). An engine trades too often for that,
so it trades inside **standing limits** instead: per strategy, a cap on one order's
size, on the open position per symbol, and on the day's loss, for a set of symbols,
until an expiry. With no limit in force the engine's live orders are refused.

``proposed``   an admin proposed limits for one strategy. They allow nothing yet.
``approved``   a **different** admin approved them, with a fresh TOTP. They are in
               force until they expire, are revoked, or a later approved proposal
               for the same strategy replaces them.
``rejected``   a second admin declined the proposal, with the reason.
``withdrawn``  the proposer withdrew it before a decision.
``revoked``    any admin ended limits that were in force. Nothing more is needed:
               revoking only takes permission away.

Durability rules are the approval ledger's: SQLite, one connection per operation,
``:memory:`` refused, events append-only, state derived from the latest event, every
transition inside ``BEGIN IMMEDIATE``. Partial unique indexes make a second decision
or a second revocation of one proposal a constraint error. The two-person rule is
checked inside the write as well as by the caller. Expiry is derived from the
approval time, not written: time passing is not an event.

Values are kept as decimal strings and compared as ``Decimal``; this module never
turns a limit into a float.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

STATES = ("proposed", "approved", "rejected", "withdrawn", "revoked")


class EngineLimitStorageUnavailable(RuntimeError):
    """The ledger could not be read or written. Callers refuse; they never assume."""


class EngineLimitConflict(RuntimeError):
    """The proposal is not in a state that allows this transition (or the actor may not make it)."""


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, UTC).isoformat()


class DurableEngineLimitStore:
    """SQLite-backed standing-limit proposals and their append-only events."""

    def __init__(
        self,
        path: str | os.PathLike[str],
        *,
        timeout_seconds: float = 5.0,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if not isinstance(path, (str, os.PathLike)) or not str(path).strip():
            raise ValueError("engine limit store path is required")
        if str(path) == ":memory:":
            raise ValueError("engine standing limits must be durable, not process-local memory")
        if timeout_seconds <= 0:
            raise ValueError("timeout must be positive")
        self.path = Path(path).expanduser()
        self.timeout_seconds = timeout_seconds
        self.clock = clock
        self._ensure_schema()

    @classmethod
    def from_env(cls, *, clock: Callable[[], float] = time.time) -> DurableEngineLimitStore:
        path = os.getenv("HOPEFX_ENGINE_LIMIT_STORE", "data/engine_limits.sqlite3")
        return cls(path, clock=clock)

    # ── plumbing ───────────────────────────────────────────────────────────

    def _connect(self) -> sqlite3.Connection:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(self.path), timeout=self.timeout_seconds, isolation_level=None)
            conn.row_factory = sqlite3.Row
            return conn
        except (OSError, sqlite3.Error) as exc:
            raise EngineLimitStorageUnavailable(f"engine limit store unavailable: {exc}") from exc

    def _ensure_schema(self) -> None:
        conn = self._connect()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS engine_limit_proposals (
                    id TEXT PRIMARY KEY,
                    strategy TEXT NOT NULL,
                    symbols TEXT NOT NULL,
                    max_order_quantity TEXT NOT NULL,
                    max_open_quantity TEXT NOT NULL,
                    max_daily_loss TEXT NOT NULL,
                    ttl_seconds REAL NOT NULL,
                    proposed_by TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    proposed_at REAL NOT NULL,
                    proposal_expires_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS engine_limit_events (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    proposal_id TEXT NOT NULL REFERENCES engine_limit_proposals(id),
                    state TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    at REAL NOT NULL,
                    detail TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS ix_el_events_proposal ON engine_limit_events(proposal_id, seq);
                CREATE INDEX IF NOT EXISTS ix_el_proposals_strategy ON engine_limit_proposals(strategy, proposed_at);
                CREATE UNIQUE INDEX IF NOT EXISTS ux_el_one_decision
                    ON engine_limit_events(proposal_id) WHERE state IN ('approved', 'rejected', 'withdrawn');
                CREATE UNIQUE INDEX IF NOT EXISTS ux_el_one_revoke
                    ON engine_limit_events(proposal_id) WHERE state = 'revoked';
                """
            )
        except sqlite3.Error as exc:
            raise EngineLimitStorageUnavailable(f"engine limit schema could not be created: {exc}") from exc
        finally:
            conn.close()

    def _transaction(self, fn: Callable[[sqlite3.Connection], Any]) -> Any:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                result = fn(conn)
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            conn.execute("COMMIT")
            return result
        except sqlite3.Error as exc:
            raise EngineLimitStorageUnavailable(f"engine limit write failed: {exc}") from exc
        finally:
            conn.close()

    def _read(self, fn: Callable[[sqlite3.Connection], Any]) -> Any:
        conn = self._connect()
        try:
            return fn(conn)
        except sqlite3.Error as exc:
            raise EngineLimitStorageUnavailable(f"engine limit read failed: {exc}") from exc
        finally:
            conn.close()

    @staticmethod
    def _append(conn: sqlite3.Connection, proposal_id: str, state: str, actor: str, at: float, **detail: Any) -> None:
        if state not in STATES:
            raise ValueError(f"unknown state {state!r}")
        conn.execute(
            "INSERT INTO engine_limit_events (proposal_id, state, actor, at, detail) VALUES (?, ?, ?, ?, ?)",
            (proposal_id, state, actor, at, json.dumps(detail, sort_keys=True, default=str)),
        )

    @staticmethod
    def _row(conn: sqlite3.Connection, proposal_id: str) -> sqlite3.Row | None:
        row: sqlite3.Row | None = conn.execute(
            "SELECT * FROM engine_limit_proposals WHERE id = ?", (proposal_id,)
        ).fetchone()
        return row

    @staticmethod
    def _events(conn: sqlite3.Connection, proposal_id: str) -> list[dict[str, Any]]:
        rows = conn.execute(
            "SELECT seq, state, actor, at, detail FROM engine_limit_events WHERE proposal_id = ? ORDER BY seq",
            (proposal_id,),
        ).fetchall()
        return [
            {
                "seq": r["seq"],
                "state": r["state"],
                "actor": r["actor"],
                "at": r["at"],
                "at_iso": _iso(r["at"]),
                "detail": json.loads(r["detail"]),
            }
            for r in rows
        ]

    def _view(self, conn: sqlite3.Connection, row: sqlite3.Row, now: float) -> dict[str, Any]:
        events = self._events(conn, row["id"])
        latest = events[-1] if events else None
        state = latest["state"] if latest else "proposed"
        approved = next((e for e in events if e["state"] == "approved"), None)
        decided = next((e for e in events if e["state"] in ("approved", "rejected", "withdrawn")), None)
        expires_at = float(approved["at"]) + float(row["ttl_seconds"]) if approved else None
        effective = state
        if state == "approved" and expires_at is not None and now >= expires_at:
            effective = "expired"
        if state == "proposed" and now >= float(row["proposal_expires_at"]):
            effective = "expired"
        return {
            "id": row["id"],
            "strategy": row["strategy"],
            "symbols": json.loads(row["symbols"]),
            "max_order_quantity": row["max_order_quantity"],
            "max_open_quantity": row["max_open_quantity"],
            "max_daily_loss": row["max_daily_loss"],
            "ttl_seconds": row["ttl_seconds"],
            "proposed_by": row["proposed_by"],
            "reason": row["reason"],
            "proposed_at": row["proposed_at"],
            "proposal_expires_at": row["proposal_expires_at"],
            "state": effective,
            "recorded_state": state,
            "approved_by": approved["actor"] if approved else None,
            "self_approved": bool(approved["detail"].get("self_approved")) if approved else False,
            "approved_at": approved["at"] if approved else None,
            "decided_by": decided["actor"] if decided else None,
            "expires_at": expires_at,
            "events": events,
        }

    # ── transitions ────────────────────────────────────────────────────────

    def propose(
        self,
        *,
        strategy: str,
        symbols: list[str],
        max_order_quantity: Decimal,
        max_open_quantity: Decimal,
        max_daily_loss: Decimal,
        ttl_seconds: float,
        proposed_by: str,
        reason: str,
        proposal_ttl_seconds: float,
    ) -> dict[str, Any]:
        if not str(proposed_by or "").strip():
            raise ValueError("proposed_by is required")
        proposal_id = uuid.uuid4().hex
        now = self.clock()

        def _do(conn: sqlite3.Connection) -> dict[str, Any]:
            conn.execute(
                "INSERT INTO engine_limit_proposals (id, strategy, symbols, max_order_quantity, max_open_quantity, "
                "max_daily_loss, ttl_seconds, proposed_by, reason, proposed_at, proposal_expires_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    proposal_id,
                    strategy,
                    json.dumps(sorted(symbols)),
                    str(max_order_quantity),
                    str(max_open_quantity),
                    str(max_daily_loss),
                    float(ttl_seconds),
                    proposed_by,
                    reason,
                    now,
                    now + proposal_ttl_seconds,
                ),
            )
            self._append(conn, proposal_id, "proposed", proposed_by, now, reason=reason)
            row = self._row(conn, proposal_id)
            assert row is not None
            return self._view(conn, row, now)

        result: dict[str, Any] = self._transaction(_do)
        return result

    def _existing(self, conn: sqlite3.Connection, proposal_id: str) -> sqlite3.Row:
        row = self._row(conn, proposal_id)
        if row is None:
            raise EngineLimitConflict("limit proposal not found")
        return row

    def approve(
        self, proposal_id: str, *, approver: str, note: str = "", self_approved: bool = False
    ) -> dict[str, Any]:
        """Approve proposed limits. *self_approved* is the policy's solo-owner decision.

        The ledger still refuses a proposer approving their own limits unless the
        caller says so explicitly, and then marks the event ``self_approved``.
        """
        now = self.clock()

        def _do(conn: sqlite3.Connection) -> dict[str, Any]:
            row = self._existing(conn, proposal_id)
            view = self._view(conn, row, now)
            if view["state"] != "proposed":
                raise EngineLimitConflict(
                    f"this proposal is {view['state']!r}; only a proposal awaiting a decision can be approved"
                )
            # The two-person rule is re-checked inside the write, not only by the caller.
            if not str(approver or "").strip():
                raise EngineLimitConflict("an approval needs an authenticated account")
            is_self = approver == row["proposed_by"]
            if is_self and self_approved is not True:
                raise EngineLimitConflict("the admin who proposed engine limits cannot approve them")
            self._append(
                conn,
                proposal_id,
                "approved",
                approver,
                now,
                note=note,
                fresh_second_factor=True,
                self_approved=is_self,
            )
            return self._view(conn, row, now)

        result: dict[str, Any] = self._transaction(_do)
        return result

    def reject(self, proposal_id: str, *, actor: str, note: str) -> dict[str, Any]:
        now = self.clock()

        def _do(conn: sqlite3.Connection) -> dict[str, Any]:
            row = self._existing(conn, proposal_id)
            view = self._view(conn, row, now)
            if view["recorded_state"] != "proposed":
                raise EngineLimitConflict(f"this proposal is {view['state']!r} and can no longer be rejected")
            if actor == row["proposed_by"]:
                raise EngineLimitConflict("the proposer withdraws a proposal; it does not reject its own")
            self._append(conn, proposal_id, "rejected", actor, now, note=note)
            return self._view(conn, row, now)

        result: dict[str, Any] = self._transaction(_do)
        return result

    def withdraw(self, proposal_id: str, *, actor: str) -> dict[str, Any]:
        now = self.clock()

        def _do(conn: sqlite3.Connection) -> dict[str, Any]:
            row = self._existing(conn, proposal_id)
            if actor != row["proposed_by"]:
                raise EngineLimitConflict("only the admin who proposed limits can withdraw them")
            view = self._view(conn, row, now)
            if view["recorded_state"] != "proposed":
                raise EngineLimitConflict(f"this proposal is {view['state']!r} and can no longer be withdrawn")
            self._append(conn, proposal_id, "withdrawn", actor, now)
            return self._view(conn, row, now)

        result: dict[str, Any] = self._transaction(_do)
        return result

    def revoke(self, proposal_id: str, *, actor: str, reason: str) -> dict[str, Any]:
        now = self.clock()

        def _do(conn: sqlite3.Connection) -> dict[str, Any]:
            row = self._existing(conn, proposal_id)
            view = self._view(conn, row, now)
            if view["recorded_state"] != "approved":
                raise EngineLimitConflict(f"this proposal is {view['state']!r}; only approved limits can be revoked")
            if not str(actor or "").strip():
                raise EngineLimitConflict("a revocation needs an authenticated account")
            self._append(conn, proposal_id, "revoked", actor, now, reason=reason)
            return self._view(conn, row, now)

        result: dict[str, Any] = self._transaction(_do)
        return result

    # ── reads ──────────────────────────────────────────────────────────────

    def get(self, proposal_id: str) -> dict[str, Any] | None:
        def _do(conn: sqlite3.Connection) -> dict[str, Any] | None:
            row = self._row(conn, proposal_id)
            return self._view(conn, row, self.clock()) if row is not None else None

        result: dict[str, Any] | None = self._read(_do)
        return result

    def list(self, *, strategy: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        def _do(conn: sqlite3.Connection) -> list[dict[str, Any]]:
            if strategy is None:
                rows = conn.execute(
                    "SELECT * FROM engine_limit_proposals ORDER BY proposed_at DESC LIMIT ?", (limit,)
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM engine_limit_proposals WHERE strategy = ? ORDER BY proposed_at DESC LIMIT ?",
                    (strategy, limit),
                ).fetchall()
            now = self.clock()
            return [self._view(conn, r, now) for r in rows]

        result: list[dict[str, Any]] = self._read(_do)
        return result

    def active(self, strategy: str) -> dict[str, Any] | None:
        """The limits in force for *strategy*: the most recently approved, unrevoked, unexpired proposal.

        A later approval replaces an earlier one. If the newest approval has been
        revoked or has expired, no limit is in force: an older approval does not
        come back, because a revocation means "stop", not "go back to the last one".
        """

        def _do(conn: sqlite3.Connection) -> dict[str, Any] | None:
            rows = conn.execute(
                "SELECT p.* FROM engine_limit_proposals p JOIN engine_limit_events e ON e.proposal_id = p.id "
                "WHERE p.strategy = ? AND e.state = 'approved' ORDER BY e.at DESC, e.seq DESC LIMIT 1",
                (strategy,),
            ).fetchall()
            if not rows:
                return None
            view = self._view(conn, rows[0], self.clock())
            return view if view["state"] == "approved" else None

        result: dict[str, Any] | None = self._read(_do)
        return result
