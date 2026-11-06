# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The pre-trade decision ledger: why an order was permitted or refused (F-77).

The gates that decide whether an order may reach a broker already run —
``_apply_risk_checks()`` in ``api/trading.py`` calls the standard ``RiskManager``
check and then the CVaR gate. What did not exist was any way to read that
decision back. A permitted order wrote ``logger.debug`` and a refused one raised
its 403 in that single response, so afterwards a permitted order and a refused
order left the same shape of record: an order row, or nothing at all. "Why was
this order allowed?" had no answer, which is a compliance problem before it is a
UI one — and it is why the drill-down built for WP-07 step 3 stops at a hop
marked *not recorded*.

This ledger answers it. Same durability rules as the operative action journal
(F-52) and the intervention ledger (F-75): SQLite, one connection per operation,
WAL, ``:memory:`` refused in the constructor so "durable" cannot be claimed by a
process-local database.

Two tables, and the split matters:

``risk_decisions``  append-only. One row per gate run: the request it was made
                    for, the gates that ran, what each one decided, why, a hash
                    of the request inputs, and when. Nothing updates these rows.
                    Correcting a decision means recording another one.
``risk_decision_links``  insert-once. Maps an ``order_id`` to the decision that
                    permitted it. A second link for the same order is refused
                    rather than overwriting, because the question "which
                    decision permitted this order" has to have one answer.

What the ``inputs_hash`` covers, exactly: the submitted request fields
(``symbol``, ``side``, ``quantity``, ``order_type``, ``stop_loss``,
``take_profit``, ``limit_price``). It does **not** cover account state or market
data, and the stored row says so — a hash that quietly claimed to cover the
inputs that mattered would be worse than none. Re-deriving it is possible from
the order record; the ledger does not pretend to have hashed more than it did.

A refusal is recorded too, and that is the point. The refused order does not
exist as an order (nothing reached the broker), so the decision carries an id of
its own and the response that refuses the order names it — otherwise the record
would exist and be unreachable.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import uuid
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from infrastructure.logging import get_logger

logger = get_logger(__name__)

#: Decisions a gate can reach. A closed set: anything else is a bug in the
#: caller, not a new state.
GATE_DECISIONS = frozenset({"permit", "warn", "refuse"})

#: The outcome of a whole gate run. ``refused`` is terminal for that attempt —
#: nothing was sent. ``permitted`` means every gate permitted, which is not the
#: same as "the order reached the broker": routing can still fail, and that
#: failure belongs to the broker call, not to this record.
OUTCOMES = frozenset({"permitted", "refused"})

#: The request fields the inputs hash covers. Stated as a tuple so the claim is
#: checkable rather than described.
HASHED_INPUT_FIELDS = ("symbol", "side", "quantity", "order_type", "stop_loss", "take_profit", "limit_price")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS risk_decisions (
    decision_id   TEXT PRIMARY KEY,
    user_ref      TEXT NOT NULL,
    order_id      TEXT,
    symbol        TEXT NOT NULL,
    side          TEXT NOT NULL,
    quantity      REAL,
    order_type    TEXT,
    outcome       TEXT NOT NULL,
    refused_by    TEXT,
    gates         TEXT NOT NULL,
    inputs_hash   TEXT NOT NULL,
    inputs_cover  TEXT NOT NULL,
    request_ref   TEXT,
    decided_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_risk_decisions_order ON risk_decisions(order_id);
CREATE INDEX IF NOT EXISTS idx_risk_decisions_user ON risk_decisions(user_ref, decided_at DESC);

CREATE TABLE IF NOT EXISTS risk_decision_links (
    order_id     TEXT PRIMARY KEY,
    decision_id  TEXT NOT NULL,
    linked_at    TEXT NOT NULL
);
"""


class RiskDecisionStorageUnavailable(RuntimeError):
    """The ledger could not be read or written. Never silently degraded."""


def new_decision_id() -> str:
    """An id the caller can quote even when the order was refused."""
    return f"rd_{uuid.uuid4().hex[:16]}"


def inputs_hash(order: Mapping[str, Any]) -> str:
    """Hash the request fields this ledger covers, and only those.

    Deterministic: the same request hashes the same, so a stored hash can be
    re-derived from the order record and compared.
    """
    payload = {field: order.get(field) for field in HASHED_INPUT_FIELDS}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def inputs_cover_statement() -> str:
    """What the hash covers, in the row itself rather than in a docstring."""
    return (
        "sha256 over the submitted request fields "
        + ", ".join(HASHED_INPUT_FIELDS)
        + " — not account state and not market data; those are inputs to the gates, "
        "not to this hash"
    )


class PreTradeDecisionLedger:
    """Append-only decisions, one per gate run, with a one-way link to the order."""

    def __init__(self, path: str | os.PathLike[str], *, timeout_seconds: float = 5.0) -> None:
        if not isinstance(path, (str, os.PathLike)) or not str(path).strip():
            raise ValueError("risk decision ledger path is required")
        if str(path) == ":memory:":
            raise ValueError("the risk decision ledger must be durable, not process-local memory")
        if timeout_seconds <= 0:
            raise ValueError("risk decision ledger timeout must be positive")
        self.path = Path(path).expanduser()
        self.timeout_seconds = timeout_seconds
        self._lock = threading.Lock()
        self._ensure_schema()

    # ── Construction ─────────────────────────────────────────────────────────

    @classmethod
    def from_env(cls) -> PreTradeDecisionLedger:
        path = os.getenv("HOPEFX_RISK_DECISIONS", "data/risk_decisions.sqlite3")
        return cls(path)

    def _connect(self) -> sqlite3.Connection:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(str(self.path), timeout=self.timeout_seconds)
        except (OSError, sqlite3.Error) as exc:
            raise RiskDecisionStorageUnavailable(f"risk decision ledger is not writable: {exc}") from exc
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        return connection

    def _ensure_schema(self) -> None:
        try:
            with self._connect() as connection:
                connection.executescript(_SCHEMA)
        except (OSError, sqlite3.Error) as exc:
            raise RiskDecisionStorageUnavailable(f"risk decision ledger schema failed: {exc}") from exc

    # ── Writes ───────────────────────────────────────────────────────────────

    def record(
        self,
        *,
        user_ref: str,
        order: Mapping[str, Any],
        gates: Sequence[Mapping[str, Any]],
        outcome: str,
        refused_by: str | None = None,
        order_id: str | None = None,
        request_ref: str | None = None,
    ) -> dict[str, Any]:
        """Append one gate run. Returns the stored row, read back."""
        if outcome not in OUTCOMES:
            raise ValueError(f"unknown outcome {outcome!r}")
        if not user_ref.strip():
            raise ValueError("user_ref is required")
        cleaned = self._validate_gates(gates)
        if outcome == "refused" and not refused_by:
            raise ValueError("a refusal must name the gate that refused it")
        if outcome == "permitted" and refused_by:
            raise ValueError("a permitted decision cannot name a refusing gate")

        decision_id = new_decision_id()
        decided_at = datetime.now(UTC).isoformat()
        row = {
            "decision_id": decision_id,
            "user_ref": user_ref,
            "order_id": order_id,
            "symbol": str(order.get("symbol") or ""),
            "side": str(order.get("side") or ""),
            "quantity": order.get("quantity"),
            "order_type": order.get("order_type"),
            "outcome": outcome,
            "refused_by": refused_by,
            "gates": json.dumps(cleaned, sort_keys=True),
            "inputs_hash": inputs_hash(order),
            "inputs_cover": inputs_cover_statement(),
            "request_ref": request_ref,
            "decided_at": decided_at,
        }
        try:
            with self._lock, self._connect() as connection:
                connection.execute(
                    "INSERT INTO risk_decisions (decision_id, user_ref, order_id, symbol, side, quantity,"
                    " order_type, outcome, refused_by, gates, inputs_hash, inputs_cover, request_ref, decided_at)"
                    " VALUES (:decision_id, :user_ref, :order_id, :symbol, :side, :quantity, :order_type,"
                    " :outcome, :refused_by, :gates, :inputs_hash, :inputs_cover, :request_ref, :decided_at)",
                    row,
                )
        except (OSError, sqlite3.Error) as exc:
            raise RiskDecisionStorageUnavailable(f"risk decision could not be written: {exc}") from exc
        stored = self.decision(decision_id)
        if stored is None:  # pragma: no cover — a write that cannot be read back is not a write
            raise RiskDecisionStorageUnavailable("the decision was written but could not be read back")
        return stored

    @staticmethod
    def _validate_gates(gates: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
        if not gates:
            raise ValueError("a decision must record at least one gate")
        cleaned: list[dict[str, Any]] = []
        for gate in gates:
            name = str(gate.get("gate") or "").strip()
            decision = str(gate.get("decision") or "").strip()
            if not name:
                raise ValueError("every gate record needs a name")
            if decision not in GATE_DECISIONS:
                raise ValueError(f"unknown gate decision {decision!r} for gate {name!r}")
            cleaned.append({"gate": name, "decision": decision, "reason": str(gate.get("reason") or "").strip()})
        return cleaned

    def link_order(self, decision_id: str, order_id: str) -> bool:
        """Bind an order to the decision that permitted it. Insert-once.

        Returns ``True`` when this call created the link and ``False`` when the
        order already had one — a second decision must not quietly replace the
        first, because "which decision permitted this order" has one answer.
        """
        if not decision_id.strip() or not order_id.strip():
            raise ValueError("both a decision id and an order id are required")
        try:
            with self._lock, self._connect() as connection:
                existing = connection.execute(
                    "SELECT decision_id FROM risk_decision_links WHERE order_id = ?", (order_id,)
                ).fetchone()
                if existing is not None:
                    logger.warning(
                        "order %s is already linked to decision %s; %s was not linked",
                        order_id,
                        existing["decision_id"],
                        decision_id,
                    )
                    return False
                connection.execute(
                    "INSERT INTO risk_decision_links (order_id, decision_id, linked_at) VALUES (?, ?, ?)",
                    (order_id, decision_id, datetime.now(UTC).isoformat()),
                )
        except (OSError, sqlite3.Error) as exc:
            raise RiskDecisionStorageUnavailable(f"decision link could not be written: {exc}") from exc
        return True

    # ── Reads ────────────────────────────────────────────────────────────────

    def decision(self, decision_id: str) -> dict[str, Any] | None:
        """One decision by id, or None when the id is unknown."""
        try:
            with self._connect() as connection:
                row = connection.execute(
                    "SELECT * FROM risk_decisions WHERE decision_id = ?", (decision_id,)
                ).fetchone()
        except (OSError, sqlite3.Error) as exc:
            raise RiskDecisionStorageUnavailable(f"risk decision ledger could not be read: {exc}") from exc
        return _decode(row) if row is not None else None

    def decision_for_order(self, order_id: str) -> dict[str, Any] | None:
        """The decision that permitted this order, or None when none is linked."""
        try:
            with self._connect() as connection:
                row = connection.execute(
                    "SELECT d.* FROM risk_decision_links l JOIN risk_decisions d ON d.decision_id = l.decision_id"
                    " WHERE l.order_id = ?",
                    (order_id,),
                ).fetchone()
        except (OSError, sqlite3.Error) as exc:
            raise RiskDecisionStorageUnavailable(f"risk decision ledger could not be read: {exc}") from exc
        return _decode(row) if row is not None else None

    def decisions_for_user(self, user_ref: str, limit: int = 50) -> list[dict[str, Any]]:
        try:
            with self._connect() as connection:
                rows = connection.execute(
                    "SELECT * FROM risk_decisions WHERE user_ref = ? ORDER BY decided_at DESC LIMIT ?",
                    (user_ref, max(1, min(int(limit), 200))),
                ).fetchall()
        except (OSError, sqlite3.Error) as exc:
            raise RiskDecisionStorageUnavailable(f"risk decision ledger could not be read: {exc}") from exc
        return [_decode(row) for row in rows]

    def count(self) -> int:
        try:
            with self._connect() as connection:
                return int(connection.execute("SELECT COUNT(*) FROM risk_decisions").fetchone()[0])
        except (OSError, sqlite3.Error) as exc:
            raise RiskDecisionStorageUnavailable(f"risk decision ledger could not be read: {exc}") from exc

    def link_count(self) -> int:
        try:
            with self._connect() as connection:
                return int(connection.execute("SELECT COUNT(*) FROM risk_decision_links").fetchone()[0])
        except (OSError, sqlite3.Error) as exc:
            raise RiskDecisionStorageUnavailable(f"risk decision ledger could not be read: {exc}") from exc


def _decode(row: sqlite3.Row) -> dict[str, Any]:
    record = dict(row)
    record["gates"] = json.loads(record["gates"])
    return record
