# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The live-order approval ledger: who asked to place which live order, and who agreed.

A live order needs a second person's approval for that exact order
(``ai/authority/order_approval.py``). This ledger is how that approval is asked for
and given, in the same shape as the operator intervention ledger
(``persistence/intervention_store.py``):

``requested``  a trader asked for one exact order (symbol, side, quantity). Nothing
               has happened to anybody's money.
``approved``   a **different** account approved that exact request. It expires.
``rejected``   a second person declined it, with the reason recorded.
``cancelled``  the requester withdrew it before it was spent.
``spent``      the order route presented it. It is spent whether the order matched
               or not, and the event records which, so it can never be tried twice.

Durability rules are the intervention ledger's: SQLite, one connection per
operation, ``:memory:`` refused, events append-only, state derived from the latest
event. Every transition runs inside ``BEGIN IMMEDIATE``, so two workers on the same
file cannot both spend one approval; a partial unique index on ``spent`` makes a
second spend a constraint error even if that rule were ever broken.

This module decides nothing about who may approve what beyond the two rules that
must hold in the same transaction as the write (the approver is not the requester;
only a pending request can be decided). The policy lives in
``ai/authority/live_order_queue.py``.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

STATES = ("requested", "approved", "rejected", "cancelled", "spent")
PENDING_STATES = frozenset({"requested", "approved"})
TERMINAL_STATES = frozenset({"rejected", "cancelled", "spent"})


class LiveOrderApprovalStorageUnavailable(RuntimeError):
    """The ledger could not be read or written. Callers refuse; they never assume."""


class LiveOrderApprovalConflict(RuntimeError):
    """The request is not in a state that allows this transition (or the actor may not make it)."""


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, UTC).isoformat()


class DurableLiveOrderApprovalStore:
    """SQLite-backed live-order approval requests and their append-only events."""

    def __init__(
        self,
        path: str | os.PathLike[str],
        *,
        timeout_seconds: float = 5.0,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if not isinstance(path, (str, os.PathLike)) or not str(path).strip():
            raise ValueError("live-order approval store path is required")
        if str(path) == ":memory:":
            raise ValueError("live-order approvals must be durable, not process-local memory")
        if timeout_seconds <= 0:
            raise ValueError("timeout must be positive")
        self.path = Path(path).expanduser()
        self.timeout_seconds = timeout_seconds
        self.clock = clock
        self._ensure_schema()

    @classmethod
    def from_env(cls, *, clock: Callable[[], float] = time.time) -> DurableLiveOrderApprovalStore:
        path = os.getenv("HOPEFX_LIVE_ORDER_APPROVAL_STORE", "data/live_order_approvals.sqlite3")
        return cls(path, clock=clock)

    # ── plumbing ───────────────────────────────────────────────────────────

    def _connect(self) -> sqlite3.Connection:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(self.path), timeout=self.timeout_seconds, isolation_level=None)
            conn.row_factory = sqlite3.Row
            return conn
        except (OSError, sqlite3.Error) as exc:
            raise LiveOrderApprovalStorageUnavailable(f"live-order approval store unavailable: {exc}") from exc

    def _ensure_schema(self) -> None:
        conn = self._connect()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS live_order_approval_requests (
                    id TEXT PRIMARY KEY,
                    requested_by TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    side TEXT NOT NULL,
                    quantity TEXT NOT NULL,
                    action TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    requested_at REAL NOT NULL,
                    request_expires_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS live_order_approval_events (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    request_id TEXT NOT NULL REFERENCES live_order_approval_requests(id),
                    state TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    at REAL NOT NULL,
                    detail TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS ix_loa_events_request ON live_order_approval_events(request_id, seq);
                CREATE UNIQUE INDEX IF NOT EXISTS ux_loa_one_decision
                    ON live_order_approval_events(request_id) WHERE state IN ('approved', 'rejected');
                CREATE UNIQUE INDEX IF NOT EXISTS ux_loa_one_spend
                    ON live_order_approval_events(request_id) WHERE state = 'spent';
                """
            )
        except sqlite3.Error as exc:
            raise LiveOrderApprovalStorageUnavailable(
                f"live-order approval schema could not be created: {exc}"
            ) from exc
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
            raise LiveOrderApprovalStorageUnavailable(f"live-order approval write failed: {exc}") from exc
        finally:
            conn.close()

    @staticmethod
    def _append(conn: sqlite3.Connection, request_id: str, state: str, actor: str, at: float, **detail: Any) -> None:
        if state not in STATES:
            raise ValueError(f"unknown state {state!r}")
        conn.execute(
            "INSERT INTO live_order_approval_events (request_id, state, actor, at, detail) VALUES (?, ?, ?, ?, ?)",
            (request_id, state, actor, at, json.dumps(detail, sort_keys=True, default=str)),
        )

    @staticmethod
    def _row(conn: sqlite3.Connection, request_id: str) -> sqlite3.Row | None:
        row: sqlite3.Row | None = conn.execute(
            "SELECT * FROM live_order_approval_requests WHERE id = ?", (request_id,)
        ).fetchone()
        return row

    @staticmethod
    def _events(conn: sqlite3.Connection, request_id: str) -> list[dict[str, Any]]:
        rows = conn.execute(
            "SELECT seq, state, actor, at, detail FROM live_order_approval_events WHERE request_id = ? ORDER BY seq",
            (request_id,),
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
        state = latest["state"] if latest else "requested"
        approved = next((e for e in events if e["state"] == "approved"), None)
        decided = next((e for e in events if e["state"] in ("approved", "rejected")), None)
        expires_at = approved["detail"].get("expires_at") if approved else None
        # Expiry is derived, not written: time passing is not an event. A reader sees
        # "expired" and the spend path refuses it; the ledger keeps the true last act.
        effective = state
        if state == "approved" and expires_at is not None and now >= float(expires_at):
            effective = "expired"
        if state == "requested" and now >= float(row["request_expires_at"]):
            effective = "expired"
        return {
            "id": row["id"],
            "requested_by": row["requested_by"],
            "symbol": row["symbol"],
            "side": row["side"],
            "quantity": row["quantity"],
            "action": row["action"],
            "reason": row["reason"],
            "requested_at": row["requested_at"],
            "request_expires_at": row["request_expires_at"],
            "state": effective,
            "recorded_state": state,
            "decided_by": decided["actor"] if decided else None,
            "decided_at": decided["at"] if decided else None,
            "approval_expires_at": expires_at,
            "self_approved": bool(approved["detail"].get("self_approved")) if approved else False,
            "events": events,
        }

    # ── transitions ────────────────────────────────────────────────────────

    def create(
        self,
        *,
        requested_by: str,
        symbol: str,
        side: str,
        quantity: str,
        action: str,
        reason: str,
        request_ttl_seconds: float,
    ) -> dict[str, Any]:
        if not str(requested_by or "").strip():
            raise ValueError("requested_by is required")
        request_id = uuid.uuid4().hex
        now = self.clock()

        def _do(conn: sqlite3.Connection) -> dict[str, Any]:
            conn.execute(
                "INSERT INTO live_order_approval_requests "
                "(id, requested_by, symbol, side, quantity, action, reason, requested_at, request_expires_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (request_id, requested_by, symbol, side, quantity, action, reason, now, now + request_ttl_seconds),
            )
            self._append(conn, request_id, "requested", requested_by, now, action=action, reason=reason)
            row = self._row(conn, request_id)
            assert row is not None
            return self._view(conn, row, now)

        result: dict[str, Any] = self._transaction(_do)
        return result

    def _pending_row(self, conn: sqlite3.Connection, request_id: str) -> sqlite3.Row:
        row = self._row(conn, request_id)
        if row is None:
            raise LiveOrderApprovalConflict("approval request not found")
        return row

    def approve(
        self, request_id: str, *, approver: str, ttl_seconds: float, note: str = "", self_approved: bool = False
    ) -> dict[str, Any]:
        """Approve one request. *self_approved* is the policy's solo-owner decision (ADR 0079, proposed).

        Without it the requester can never approve their own request; with it the
        event is marked ``self_approved`` so the record, the spend and any review can
        tell it from a two-person approval.
        """
        now = self.clock()

        def _do(conn: sqlite3.Connection) -> dict[str, Any]:
            row = self._pending_row(conn, request_id)
            view = self._view(conn, row, now)
            if view["state"] != "requested":
                raise LiveOrderApprovalConflict(
                    f"this request is {view['state']!r}; only a request awaiting a decision can be approved"
                )
            # The two-person rule is re-checked inside the write, not only by the caller.
            if not str(approver or "").strip():
                raise LiveOrderApprovalConflict("an approval needs an authenticated account")
            is_self = approver == row["requested_by"]
            if is_self and self_approved is not True:
                raise LiveOrderApprovalConflict("the account that asked for a live order cannot approve it")
            self._append(
                conn,
                request_id,
                "approved",
                approver,
                now,
                approved_by=approver,
                expires_at=now + ttl_seconds,
                note=note,
                fresh_second_factor=True,
                self_approved=is_self,
            )
            return self._view(conn, row, now)

        result: dict[str, Any] = self._transaction(_do)
        return result

    def reject(self, request_id: str, *, actor: str, note: str) -> dict[str, Any]:
        now = self.clock()

        def _do(conn: sqlite3.Connection) -> dict[str, Any]:
            row = self._pending_row(conn, request_id)
            view = self._view(conn, row, now)
            if view["recorded_state"] != "requested":
                raise LiveOrderApprovalConflict(
                    f"this request is {view['state']!r}; only a request awaiting a decision can be rejected"
                )
            if actor == row["requested_by"]:
                raise LiveOrderApprovalConflict("the requester withdraws a request with cancel, not reject")
            self._append(conn, request_id, "rejected", actor, now, rejected_by=actor, note=note)
            return self._view(conn, row, now)

        result: dict[str, Any] = self._transaction(_do)
        return result

    def cancel(self, request_id: str, *, actor: str) -> dict[str, Any]:
        now = self.clock()

        def _do(conn: sqlite3.Connection) -> dict[str, Any]:
            row = self._pending_row(conn, request_id)
            if actor != row["requested_by"]:
                raise LiveOrderApprovalConflict("only the account that asked can cancel its request")
            view = self._view(conn, row, now)
            if view["recorded_state"] not in PENDING_STATES:
                raise LiveOrderApprovalConflict(f"this request is {view['state']!r} and can no longer be cancelled")
            self._append(conn, request_id, "cancelled", actor, now)
            return self._view(conn, row, now)

        result: dict[str, Any] = self._transaction(_do)
        return result

    def spend(
        self,
        request_id: str,
        *,
        placer: str,
        presented_action: str,
        check: Callable[[dict[str, Any]], None],
    ) -> tuple[dict[str, Any], str | None]:
        """Spend an approved request once. Returns ``(record, refusal)``.

        ``record`` carries the fields ``check_order_approval_record`` reads. ``check``
        runs inside the transaction; whatever it decides, the request is ``spent`` and
        the event records the outcome. ``refusal`` is None when ``check`` passed, else
        its message. Raises ``LiveOrderApprovalConflict`` when the request is not
        ``approved`` (unknown, pending, rejected, cancelled or already spent): nothing
        is written then, because there was nothing to spend.
        """
        now = self.clock()

        def _do(conn: sqlite3.Connection) -> tuple[dict[str, Any], str | None]:
            row = self._pending_row(conn, request_id)
            view = self._view(conn, row, now)
            if view["recorded_state"] != "approved":
                raise LiveOrderApprovalConflict(
                    f"this approval is {view['state']!r}; only an approved, unspent request can be used"
                )
            record = {
                "granted_level": "restricted",
                "action": row["action"],
                "operator_id": row["requested_by"],
                "approver_id": view["decided_by"],
                "expires_at": view["approval_expires_at"],
                "request_id": row["id"],
                "self_approved": view["self_approved"],
            }
            refusal: str | None = None
            try:
                check(record)
            except Exception as exc:  # the check's own refusal, kept as the outcome
                refusal = str(exc) or type(exc).__name__
            self._append(
                conn,
                request_id,
                "spent",
                placer,
                now,
                placer=placer,
                presented_action=presented_action,
                outcome="refused" if refusal else "accepted",
                refusal=refusal,
            )
            return record, refusal

        result: tuple[dict[str, Any], str | None] = self._transaction(_do)
        return result

    # ── reads ──────────────────────────────────────────────────────────────

    def get(self, request_id: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = self._row(conn, request_id)
            return self._view(conn, row, self.clock()) if row is not None else None
        except sqlite3.Error as exc:
            raise LiveOrderApprovalStorageUnavailable(f"live-order approval read failed: {exc}") from exc
        finally:
            conn.close()

    def list(self, *, requested_by: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            if requested_by is None:
                rows = conn.execute(
                    "SELECT * FROM live_order_approval_requests ORDER BY requested_at DESC LIMIT ?", (limit,)
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM live_order_approval_requests WHERE requested_by = ? "
                    "ORDER BY requested_at DESC LIMIT ?",
                    (requested_by, limit),
                ).fetchall()
            now = self.clock()
            return [self._view(conn, r, now) for r in rows]
        except sqlite3.Error as exc:
            raise LiveOrderApprovalStorageUnavailable(f"live-order approval read failed: {exc}") from exc
        finally:
            conn.close()
