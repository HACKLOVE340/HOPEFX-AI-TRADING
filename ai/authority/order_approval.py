# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The live-order approval: one single-use, expiring token bound to one exact order.

What was wrong (measured 2026-12-13)
-----------------------------------
``api/trading.py::_check_authority_ladder`` built a fresh ``AuthorityGate`` on every
call. Its token table was empty, ``OrderRequest`` had no field to carry a token, and
tokens issued by ``POST /api/nucleus/authority/approval`` live in a store only
``/authority/execute`` read. So every live order was refused: closed, but with no
legitimate way through, and a test that patched ``AuthorityGate.check`` hid it.

Wiring it naively would have been weak in two ways the gate never checked:

* the action string was ``place_order:<SYMBOL>``, so a token approved for one lot
  would have authorised any size, either side;
* a token records only the operator it is for, not who approved it, so a superadmin
  could approve their own live order. Owner directive 16 forbids self-approval at
  financial sites.

The rule here
-------------
A live order passes only with a token whose record, taken from the approval store
in one atomic step (so it can never be used twice), says all of:

* ``granted_level`` is ``restricted``;
* ``action`` is exactly :func:`order_approval_action` of this order: symbol, side
  and quantity;
* ``operator_id`` is the account placing the order;
* ``approver_id`` is present and is a different account (two people);
* ``expires_at`` is a finite time still in the future.

Anything else is refused, and the token is already spent: a refused token is never
left live to be tried again. This module decides; it moves no money and reads no
store of its own. The caller passes ``consume``, which must take the token out of
the store atomically and return its record or None.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from decimal import Decimal, InvalidOperation
from typing import Any

from ai.authority.ladder import AuthorityError, AuthorityLevel

ACTION_PREFIX = "place_order"


def _canonical_quantity(quantity: Any) -> str:
    """A quantity as one exact string, so 0.5, 0.50 and "0.5" name the same order."""
    try:
        value = Decimal(str(quantity))
    except (InvalidOperation, ValueError) as exc:
        raise AuthorityError(f"order quantity {quantity!r} is not a number") from exc
    if not value.is_finite() or value <= 0:
        raise AuthorityError(f"order quantity {quantity!r} is not a positive finite number")
    return format(value.normalize(), "f")


def order_approval_action(symbol: Any, side: Any, quantity: Any) -> str:
    """The exact action a live-order approval must name: ``place_order:XAUUSD:buy:0.5``.

    Symbol upper-cased with ``_`` and ``/`` removed, side ``buy`` or ``sell``,
    quantity as an exact decimal. An approver issues the token for this string; a
    token for any other symbol, side or size does not match.
    """
    sym = str(symbol or "").upper().replace("_", "").replace("/", "").strip()
    if not sym:
        raise AuthorityError("order has no symbol")
    s = str(getattr(side, "value", side) or "").strip().lower()
    if s not in ("buy", "sell"):
        raise AuthorityError(f"order side {side!r} is not buy or sell")
    return f"{ACTION_PREFIX}:{sym}:{s}:{_canonical_quantity(quantity)}"


def check_order_approval_record(
    record: dict[str, Any] | None,
    *,
    placer_id: str,
    symbol: Any,
    side: Any,
    quantity: Any,
    now: float | None = None,
) -> None:
    """Raise ``AuthorityError`` unless ``record`` approves exactly this order for ``placer_id``."""
    if record is None:
        raise AuthorityError("approval token not found, already used, expired, or issued for another account")
    if not isinstance(record, dict):
        raise AuthorityError("approval record is unreadable")
    now = time.time() if now is None else now

    if str(record.get("granted_level", "")) != str(AuthorityLevel.RESTRICTED):
        raise AuthorityError(f"approval grants {record.get('granted_level')!r}; a live order needs 'restricted'")

    want = order_approval_action(symbol, side, quantity)
    if record.get("action") != want:
        raise AuthorityError(f"approval is for {record.get('action')!r}, not this order ({want!r})")

    placer = str(placer_id or "")
    if not placer or record.get("operator_id") != placer:
        raise AuthorityError("approval was issued for a different account")

    approver = record.get("approver_id")
    if not isinstance(approver, str) or not approver.strip():
        raise AuthorityError(
            "approval does not record who approved it; a live order needs an approval from a second person"
        )
    if approver == placer:
        # Directive 16: no self-approval of live trading. The one exception is the
        # solo-owner rule in ADR 0079 (accepted 2026-12-13): the pinned owner account, with the
        # switch on, on an approval the ledger marked self_approved (fresh TOTP).
        # The switch and the pin are read again here, at spend time, so turning the
        # switch off also stops self-approvals already given.
        from ai.authority.solo_owner import refusal_message, self_approval_allowed

        if record.get("self_approved") is not True or not self_approval_allowed(placer):
            raise AuthorityError(f"an account cannot approve its own live order ({refusal_message()})")

    expires_at = record.get("expires_at")
    try:
        expiry = float(expires_at)
    except (TypeError, ValueError):
        raise AuthorityError("approval has no readable expiry") from None
    if not math.isfinite(expiry) or now >= expiry:
        raise AuthorityError("approval has expired")


def authorize_live_order(
    approval_token: Any,
    *,
    placer_id: str,
    symbol: Any,
    side: Any,
    quantity: Any,
    consume: Callable[[str], dict[str, Any] | None],
    now: float | None = None,
) -> dict[str, Any]:
    """Spend ``approval_token`` and return its record if it approves this exact order.

    The token is taken out of the store by ``consume`` before it is judged, so a
    token that fails any check is spent, never left to be retried, and two requests
    presenting the same token cannot both pass. Raises ``AuthorityError`` on any
    refusal, including when ``consume`` itself fails (the store could not decide).
    """
    token = approval_token if isinstance(approval_token, str) else ""
    token = token.strip()
    if not token:
        raise AuthorityError("a live order needs an approval token from a second person")
    try:
        record = consume(token)
    except Exception as exc:  # the store could not decide: refuse, never assume
        raise AuthorityError(f"the approval store could not be read ({type(exc).__name__})") from None
    check_order_approval_record(record, placer_id=placer_id, symbol=symbol, side=side, quantity=quantity, now=now)
    return record if record is not None else {}
