# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Risk-approval tokens that are bound to the order they approved (RISK-AUD-04 / OMS-AUD-06).

``RiskManager.size_order`` mints an independent random ``rat-`` token after an
order passes its risk gate. ``enforce_order_authorization`` used to accept ANY non-empty string,
so a token could approve a different symbol, the other side, a larger size, an
order minutes later, or a second order. Owner decision (2026-11-24):

* sizing REGISTERS each token it issues: symbol, side, approved quantity, issue time;
* every authorization check VERIFIES the token without using it up, because one
  order can pass more than one check (TradeExecutor, OMS, SmartRouter);
* the token is USED UP only at the broker send (SmartRouter before the first venue
  call, and the engine's direct-broker path);
* a token this process did not issue (for example after a restart) is unknown and
  refused in enforce mode;
* a token is valid for ``RISK_APPROVAL_TTL_S`` seconds (default 120).

The registry is in process memory. Like the rest of
``invariants.enforcement``, a finding blocks only in enforce mode.
"""

from __future__ import annotations

import math
import os
import threading
import time
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

__all__ = [
    "DEFAULT_TTL_S",
    "TTL_ENV",
    "check",
    "consume",
    "issue",
    "reset_for_testing",
    "ttl_seconds",
]

TTL_ENV = "RISK_APPROVAL_TTL_S"
DEFAULT_TTL_S = 120.0


@dataclass
class _Approval:
    symbol: str
    side: str
    quantity: Decimal
    issued_at: float
    used: bool = False


_lock = threading.Lock()
_registry: dict[str, _Approval] = {}
# Bound the memory held by tokens nobody sends: expired entries are pruned on issue.
_MAX_ENTRIES = 10_000


def _canonical_symbol(symbol: Any) -> str:
    # Alias or case equivalence is venue-specific and is not proven here.
    return symbol if isinstance(symbol, str) and symbol.strip() and symbol == symbol.strip() else ""


def _canonical_side(side: Any) -> str | None:
    from core.side import UnknownSideError, normalise_side

    try:
        return normalise_side(side)
    except UnknownSideError:
        return None


def _finite_positive(value: Any) -> Decimal | None:
    if isinstance(value, bool):
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return number if number.is_finite() and number > 0 else None


def ttl_seconds() -> float | None:
    """The configured validity limit, or None when the setting is unusable (refuse)."""
    raw = os.environ.get(TTL_ENV, "").strip()
    if not raw:
        return DEFAULT_TTL_S
    try:
        value = float(raw)
    except ValueError:
        return None
    return value if math.isfinite(value) and value > 0 else None


def issue(token: str, symbol: Any, side: Any, quantity: Any, *, now: float | None = None) -> bool:
    """Register a token minted by sizing. False (and nothing registered) if unbindable."""
    canonical_side = _canonical_side(side)
    qty = _finite_positive(quantity)
    sym = _canonical_symbol(symbol)
    if not token or canonical_side is None or qty is None or not sym:
        return False
    stamp = time.monotonic() if now is None else now
    with _lock:
        # A duplicate identifier must not refresh or rebind an existing approval,
        # especially after it has been spent. Keep spent entries until expiry.
        if str(token) in _registry:
            return False
        if len(_registry) >= _MAX_ENTRIES:
            ttl = ttl_seconds()
            if ttl is None:
                return False
            for key in [k for k, a in _registry.items() if stamp - a.issued_at > ttl]:
                del _registry[key]
            if len(_registry) >= _MAX_ENTRIES:
                return False
        _registry[str(token)] = _Approval(sym, canonical_side, qty, stamp)
    return True


def _verify(approval: _Approval | None, symbol: Any, side: Any, quantity: Any, now: float) -> str | None:
    if approval is None:
        return "unknown risk-approval token (not issued by this process, or issued before a restart)"
    if approval.used:
        return "risk-approval token already used for a sent order"
    ttl = ttl_seconds()
    if ttl is None:
        return f"{TTL_ENV} is not a usable number of seconds"
    age = now - approval.issued_at
    if age > ttl:
        return f"risk-approval token expired ({age:.0f}s old, limit {ttl:.0f}s)"
    if _canonical_symbol(symbol) != approval.symbol:
        return f"risk-approval token was issued for {approval.symbol}, not {_canonical_symbol(symbol) or symbol!r}"
    canonical_side = _canonical_side(side)
    if canonical_side != approval.side:
        return f"risk-approval token was issued for a {approval.side}, not {side!r}"
    qty = _finite_positive(quantity)
    if qty is None:
        return f"order quantity {quantity!r} cannot be checked against the approval"
    if qty > approval.quantity:
        return f"order quantity {qty} exceeds the approved {approval.quantity}"
    return None


def check(token: str, symbol: Any, side: Any, quantity: Any, *, now: float | None = None) -> str | None:
    """Verify without using up. None when the token approves this order, else the reason."""
    stamp = time.monotonic() if now is None else now
    with _lock:
        return _verify(_registry.get(str(token)), symbol, side, quantity, stamp)


def consume(token: str, symbol: Any, side: Any, quantity: Any, *, now: float | None = None) -> str | None:
    """Verify and use up, atomically. Call only at the broker send."""
    stamp = time.monotonic() if now is None else now
    with _lock:
        approval = _registry.get(str(token))
        reason = _verify(approval, symbol, side, quantity, stamp)
        if reason is None and approval is not None:
            approval.used = True
        return reason


def reset_for_testing() -> None:
    with _lock:
        _registry.clear()
