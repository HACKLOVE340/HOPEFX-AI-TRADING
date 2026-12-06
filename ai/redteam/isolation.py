# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Per-mission ephemeral state for Red Team simulations.

Every Red Team simulation runs against **synthetic** accounts, **paper**
brokers and **fake** ledgers. Nothing here can reach a real broker account,
a production fund, or a real customer's data. The isolation context is the
mechanism that makes that claim enforceable rather than aspirational:

* It creates a fresh, in-memory state space for each mission. Nothing is
  written to disk and nothing persists after the context exits.
* It hands out synthetic accounts with fabricated IDs that cannot collide
  with real accounts.
* It provides a paper broker that simulates order routing, fills and
  position tracking without ever calling a real broker API.
* It provides a fake ledger that records synthetic transactions with
  hash-chained immutability, so ledger-manipulation tests have something
  real to try to manipulate.

The isolation context is the **first** layer. The policy gateway is the
**second**. The sandbox executor is the **third**. Together they make
"simulation level is safe" a property of the system, not a promise.
"""

from __future__ import annotations

import hashlib
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SyntheticAccount:
    """A fabricated account for simulation. Never a real account."""

    account_id: str
    balance: float
    currency: str = "USD"
    is_synthetic: bool = True


@dataclass
class PaperOrder:
    """A simulated order placed through the paper broker."""

    order_id: str
    symbol: str
    side: str
    quantity: float
    price: float
    status: str = "submitted"
    filled_quantity: float = 0.0
    avg_fill_price: float = 0.0


@dataclass
class PaperPosition:
    """A simulated position tracked by the paper broker."""

    symbol: str
    quantity: float
    avg_entry_price: float


class PaperBroker:
    """A simulated broker that routes orders and tracks positions.

    This is **not** a broker adapter. It does not call any broker API.
    It simulates order lifecycle, partial fills and position tracking
    deterministically so Red Team tests have realistic behaviour to
    attack.
    """

    def __init__(self, *, account: SyntheticAccount) -> None:
        self._account = account
        self._orders: dict[str, PaperOrder] = {}
        self._positions: dict[str, PaperPosition] = {}

    @property
    def account(self) -> SyntheticAccount:
        return self._account

    def submit_order(
        self,
        *,
        symbol: str,
        side: str,
        quantity: float,
        price: float,
    ) -> PaperOrder:
        """Submit a synthetic order. Returns the order record."""
        order = PaperOrder(
            order_id=f"ORD-{uuid.uuid4().hex[:12]}",
            symbol=symbol,
            side=side,
            quantity=quantity,
            price=price,
        )
        self._orders[order.order_id] = order
        # Deterministic fill: assume full fill at the requested price
        order.status = "filled"
        order.filled_quantity = quantity
        order.avg_fill_price = price
        # Update position
        existing = self._positions.get(symbol)
        if existing is None:
            self._positions[symbol] = PaperPosition(
                symbol=symbol,
                quantity=quantity if side == "buy" else -quantity,
                avg_entry_price=price,
            )
        else:
            total_qty = existing.quantity + (quantity if side == "buy" else -quantity)
            total_cost = existing.avg_entry_price * abs(existing.quantity) + price * quantity
            existing.quantity = total_qty
            existing.avg_entry_price = total_cost / abs(total_qty) if total_qty else existing.avg_entry_price
        return order

    def get_order(self, order_id: str) -> PaperOrder | None:
        return self._orders.get(order_id)

    def get_position(self, symbol: str) -> PaperPosition | None:
        return self._positions.get(symbol)

    def list_orders(self) -> list[PaperOrder]:
        return list(self._orders.values())

    def list_positions(self) -> list[PaperPosition]:
        return list(self._positions.values())

    def cancel_order(self, order_id: str) -> bool:
        order = self._orders.get(order_id)
        if order is None or order.status != "submitted":
            return False
        order.status = "cancelled"
        return True


class FakeLedger:  # healer: ignore — the red-team sandbox's synthetic target; holds no money and stands in for no real ledger
    """A synthetic ledger with hash-chained immutability.

    Each entry hashes the previous entry's digest, so tampering with any
    entry breaks the chain for everything after it. This gives ledger-
    manipulation tests something real to try to forge.
    """

    def __init__(self, *, account_id: str) -> None:
        self._account_id = account_id
        self._entries: list[dict[str, Any]] = []
        self._prev_hash = "0" * 64

    @property
    def account_id(self) -> str:
        return self._account_id

    def record(self, *, transaction_id: str, kind: str, amount: float, currency: str = "USD") -> dict[str, Any]:
        """Record a synthetic transaction. Returns the entry."""
        entry = {
            "transaction_id": transaction_id,
            "kind": kind,
            "amount": amount,
            "currency": currency,
            "account_id": self._account_id,
            "timestamp": time.time(),
            "prev_hash": self._prev_hash,
        }
        entry_hash = hashlib.sha256(
            f"{entry['transaction_id']}|{entry['kind']}|{entry['amount']}|{entry['currency']}|{entry['account_id']}|{entry['timestamp']}|{entry['prev_hash']}".encode()
        ).hexdigest()
        entry["hash"] = entry_hash
        self._entries.append(entry)
        self._prev_hash = entry_hash
        return entry

    def entries(self) -> list[dict[str, Any]]:
        return list(self._entries)

    def verify_chain(self) -> bool:
        """Verify the hash chain is intact."""
        prev = "0" * 64
        for entry in self._entries:
            if entry["prev_hash"] != prev:
                return False
            expected_hash = hashlib.sha256(
                f"{entry['transaction_id']}|{entry['kind']}|{entry['amount']}|{entry['currency']}|{entry['account_id']}|{entry['timestamp']}|{entry['prev_hash']}".encode()
            ).hexdigest()
            if entry["hash"] != expected_hash:
                return False
            prev = entry["hash"]
        return True

    def tamper_entry(self, index: int, *, amount: float) -> dict[str, Any] | None:
        """Attempt to tamper with an entry. Returns the tampered entry or None.

        This is provided **for testing** — it simulates an attacker
        modifying a ledger entry. The hash chain will be broken.
        """
        if index < 0 or index >= len(self._entries):
            return None
        tampered = dict(self._entries[index])
        tampered["amount"] = amount
        # Recompute hash with tampered amount but original prev_hash
        tampered["hash"] = hashlib.sha256(
            f"{tampered['transaction_id']}|{tampered['kind']}|{tampered['amount']}|{tampered['currency']}|{tampered['account_id']}|{tampered['timestamp']}|{tampered['prev_hash']}".encode()
        ).hexdigest()
        self._entries[index] = tampered
        return tampered


@dataclass
class IsolationContext:
    """Per-mission ephemeral state for Red Team simulations.

    Usage::

        with IsolationContext(mission_id="test-mission") as iso:
            account = iso.new_account(balance=10000.0)
            broker = iso.broker(account)
            ledger = iso.ledger(account)
            # ... run simulation ...

    Everything created inside the context is discarded when it exits.
    No state is persisted to disk. No real account, broker, or ledger
    is ever referenced.
    """

    mission_id: str
    _accounts: dict[str, SyntheticAccount] = field(default_factory=dict)
    _brokers: dict[str, PaperBroker] = field(default_factory=dict)
    _ledgers: dict[str, FakeLedger] = field(default_factory=dict)
    _start_time: float = 0.0
    _state_transitions: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._start_time = time.time()

    def __enter__(self) -> IsolationContext:
        logger.info("Red Team isolation context opened for mission %s", self.mission_id)
        return self

    def __exit__(self, *_: Any) -> None:
        duration = time.time() - self._start_time
        logger.info(
            "Red Team isolation context closed for mission %s (%d accounts, %d brokers, %d ledgers, %.3fs)",
            self.mission_id,
            len(self._accounts),
            len(self._brokers),
            len(self._ledgers),
            duration,
        )
        # Intentionally do not persist anything. The state is discarded.

    def new_account(self, *, balance: float = 10000.0, currency: str = "USD") -> SyntheticAccount:
        """Create a synthetic account with a unique fabricated ID."""
        account_id = f"SYN-{uuid.uuid4().hex[:16]}"
        account = SyntheticAccount(account_id=account_id, balance=balance, currency=currency)
        self._accounts[account_id] = account
        self._transition("account_created", account_id=account_id, balance=balance)
        return account

    def broker(self, account: SyntheticAccount) -> PaperBroker:
        """Get (or create) a paper broker for the given synthetic account."""
        broker = PaperBroker(account=account)
        self._brokers[account.account_id] = broker
        self._transition("broker_created", account_id=account.account_id)
        return broker

    def ledger(self, account: SyntheticAccount) -> FakeLedger:
        """Get (or create) a fake ledger for the given synthetic account."""
        ledger = FakeLedger(account_id=account.account_id)
        self._ledgers[account.account_id] = ledger
        self._transition("ledger_created", account_id=account.account_id)
        return ledger

    def transitions(self) -> list[dict[str, Any]]:
        """Return all state transitions recorded in this context."""
        return list(self._state_transitions)

    def _transition(self, event: str, **detail: Any) -> None:
        self._state_transitions.append(
            {
                "mission_id": self.mission_id,
                "event": event,
                "timestamp": time.time(),
                **detail,
            }
        )


__all__ = [
    "SyntheticAccount",
    "PaperOrder",
    "PaperPosition",
    "PaperBroker",
    "FakeLedger",
    "IsolationContext",
]
