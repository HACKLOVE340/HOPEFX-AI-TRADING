"""Standing limits for the engine's live orders: the policy.

The engines trade too often for a second person to approve each order, so a live
engine order is checked against **standing limits** instead
(``persistence/engine_limit_store.py``). One admin proposes limits for one
strategy; a different admin approves them with a TOTP code verified at that moment.
They cover a set of symbols, cap one order's size, the open position per symbol and
the day's loss, and expire. With no limits in force, every live engine order is
refused.

Directive 16 (``docs/ai/OWNER_DIRECTIVES.md``): owner self-approval does not apply
to live trading, so the proposer cannot approve their own limits. The owner asked on
2026-12-13 for a solo-owner rule instead (ADR 0075, proposed): the pinned owner
account may approve its own limits with a fresh TOTP, marked ``self_approved``. That
path exists only behind ``ai/authority/solo_owner.py``, which is off until the owner
accepts the ADR and sets ``HOPEFX_SOLO_OWNER_APPROVALS=on``.

Revoking needs only the 2FA session: it only takes permission away.

``check`` is what the engine gate calls (``core/live_order_gate.py``). Every input
it cannot read is a refusal, never a pass.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from collections.abc import Callable
from typing import Any, Final

from persistence.engine_limit_store import (
    DurableEngineLimitStore,
    EngineLimitConflict,
    EngineLimitStorageUnavailable,
)

from .live_order_queue import QueueRefusal, queue_mode
from .solo_owner import refusal_message, self_approval_allowed

#: Longest a set of limits may stay in force before someone must approve again.
MAX_TTL_HOURS: Final = 168
#: How long a proposal waits for a second admin before it lapses.
PROPOSAL_TTL_SECONDS: Final = 24 * 3600
MAX_REASON_CHARS: Final = 500
MAX_SYMBOLS: Final = 20

_STRATEGY_RE: Final = re.compile(r"^[a-z][a-z0-9_.:-]{1,63}$")
_SYMBOL_RE: Final = re.compile(r"^[A-Z0-9]{3,12}$")

_store: DurableEngineLimitStore | None = None


def store() -> DurableEngineLimitStore:
    global _store
    if _store is None:
        _store = DurableEngineLimitStore.from_env()
    return _store


def set_store(value: DurableEngineLimitStore | None) -> None:
    """Tests and wiring: replace (or reset with None) the process store."""
    global _store
    _store = value


def _require_on() -> None:
    if queue_mode() != "on":
        raise QueueRefusal(
            "queue_off",
            "live-order approvals are switched off on this deployment (HOPEFX_LIVE_ORDER_APPROVALS)",
            status_code=503,
        )


def _call(fn: Callable[[], Any]) -> Any:
    try:
        return fn()
    except EngineLimitConflict as exc:
        raise QueueRefusal("conflict", str(exc), status_code=409) from exc
    except EngineLimitStorageUnavailable as exc:
        raise QueueRefusal(
            "ledger_unavailable",
            f"the engine limit ledger could not be written, so nothing was recorded or decided ({exc})",
            status_code=503,
        ) from exc


def _decimal(value: Any, *, name: str, allow_zero: bool) -> Decimal:
    if isinstance(value, float):
        value = repr(value)
    try:
        amount = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        raise QueueRefusal(f"{name}_invalid", f"{name} must be a number", status_code=422) from None
    if not amount.is_finite() or amount < 0 or (amount == 0 and not allow_zero):
        raise QueueRefusal(f"{name}_invalid", f"{name} must be a positive number", status_code=422)
    return amount


def normalise_strategy(value: Any) -> str:
    text = str(value or "").strip().lower()
    if not _STRATEGY_RE.match(text):
        raise QueueRefusal(
            "strategy_invalid",
            "strategy must be 2 to 64 characters: lower-case letters, digits, '_', '.', ':' or '-'",
            status_code=422,
        )
    return text


def normalise_symbol(value: Any) -> str:
    return str(value or "").strip().upper().replace("/", "").replace("_", "").replace("-", "")


def propose(
    *,
    proposer: str,
    strategy: Any,
    symbols: Any,
    max_order_quantity: Any,
    max_open_quantity: Any,
    max_daily_loss: Any,
    ttl_hours: Any,
    reason: Any,
) -> dict[str, Any]:
    """Record proposed limits. They allow nothing until a second admin approves them."""
    _require_on()
    proposer = str(proposer or "").strip()
    if not proposer:
        raise QueueRefusal("no_identity", "the proposal has no authenticated account", status_code=401)
    name = normalise_strategy(strategy)
    raw = symbols if isinstance(symbols, (list, tuple)) else str(symbols or "").split(",")
    syms = sorted({normalise_symbol(s) for s in raw if str(s).strip()})
    if not syms or len(syms) > MAX_SYMBOLS or not all(_SYMBOL_RE.match(s) for s in syms):
        raise QueueRefusal(
            "symbols_invalid", f"name 1 to {MAX_SYMBOLS} symbols such as XAUUSD or EURUSD", status_code=422
        )
    order_cap = _decimal(max_order_quantity, name="max_order_quantity", allow_zero=False)
    open_cap = _decimal(max_open_quantity, name="max_open_quantity", allow_zero=False)
    loss_cap = _decimal(max_daily_loss, name="max_daily_loss", allow_zero=False)
    if order_cap > open_cap:
        raise QueueRefusal(
            "caps_inconsistent", "one order cannot be larger than the open position cap", status_code=422
        )
    try:
        hours = int(ttl_hours)
    except (TypeError, ValueError):
        raise QueueRefusal("ttl_invalid", "ttl_hours must be a whole number of hours", status_code=422) from None
    if hours < 1 or hours > MAX_TTL_HOURS:
        raise QueueRefusal("ttl_invalid", f"ttl_hours must be between 1 and {MAX_TTL_HOURS}", status_code=422)
    why = str(reason or "").strip()
    if not why or len(why) > MAX_REASON_CHARS:
        raise QueueRefusal(
            "reason_invalid", f"a reason of 1 to {MAX_REASON_CHARS} characters is required", status_code=422
        )
    result: dict[str, Any] = _call(
        lambda: store().propose(
            strategy=name,
            symbols=syms,
            max_order_quantity=order_cap,
            max_open_quantity=open_cap,
            max_daily_loss=loss_cap,
            ttl_seconds=hours * 3600,
            proposed_by=proposer,
            reason=why,
            proposal_ttl_seconds=PROPOSAL_TTL_SECONDS,
        )
    )
    return result


def approve(
    proposal_id: str,
    *,
    approver: str,
    note: Any = "",
    verify_second_factor: Callable[[], tuple[bool, str]],
) -> dict[str, Any]:
    """A second admin approves proposed limits.

    The cheap refusals (switch off, unknown proposal, not pending, self-approval) run
    BEFORE ``verify_second_factor``, so a proposal that cannot be approved never burns
    the approver's TOTP code. The two-person rule is checked again inside the write.
    """
    _require_on()
    approver = str(approver or "").strip()
    text = str(note or "").strip()[:MAX_REASON_CHARS]
    current = _call(lambda: store().get(proposal_id))
    if current is None:
        raise QueueRefusal("not_found", "limit proposal not found", status_code=404)
    if current["state"] != "proposed":
        raise QueueRefusal(
            "not_awaiting_approval",
            f"this proposal is {current['state']!r}; only a proposal awaiting a decision can be approved",
            status_code=409,
        )
    if not approver:
        raise QueueRefusal("no_identity", "the approval has no authenticated account", status_code=401)
    self_approved = approver == current["proposed_by"]
    if self_approved and not self_approval_allowed(approver):
        raise QueueRefusal(
            "self_approval", f"the admin who proposed engine limits cannot approve them: {refusal_message()}"
        )
    ok, message = verify_second_factor()
    if ok is not True:
        raise QueueRefusal("fresh_second_factor", f"approving engine limits needs a fresh TOTP code ({message})")
    result: dict[str, Any] = _call(
        lambda: store().approve(proposal_id, approver=approver, note=text, self_approved=self_approved)
    )
    return result


def reject(proposal_id: str, *, actor: str, note: Any) -> dict[str, Any]:
    _require_on()
    text = str(note or "").strip()
    if not text or len(text) > MAX_REASON_CHARS:
        raise QueueRefusal("note_invalid", "a reason is required to reject limits", status_code=422)
    result: dict[str, Any] = _call(lambda: store().reject(proposal_id, actor=str(actor or ""), note=text))
    return result


def withdraw(proposal_id: str, *, actor: str) -> dict[str, Any]:
    _require_on()
    result: dict[str, Any] = _call(lambda: store().withdraw(proposal_id, actor=str(actor or "")))
    return result


def revoke(proposal_id: str, *, actor: str, reason: Any) -> dict[str, Any]:
    """End limits that are in force. Works with the switch off too: taking permission away is always allowed."""
    text = str(reason or "").strip()
    if not text or len(text) > MAX_REASON_CHARS:
        raise QueueRefusal("reason_invalid", "a reason is required to revoke limits", status_code=422)
    result: dict[str, Any] = _call(lambda: store().revoke(proposal_id, actor=str(actor or ""), reason=text))
    return result


def list_proposals(*, strategy: str | None = None) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = _call(lambda: store().list(strategy=strategy))
    return result


def get_proposal(proposal_id: str) -> dict[str, Any] | None:
    result: dict[str, Any] | None = _call(lambda: store().get(proposal_id))
    return result


def _measured(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        amount = Decimal(repr(value)) if isinstance(value, float) else Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return amount if amount.is_finite() else None


def check(
    *,
    strategy: Any,
    symbol: Any,
    quantity: Any,
    open_quantity: Any,
    daily_pnl: Any,
) -> str | None:
    """``None`` if this live engine order fits the limits in force, else the refusal.

    *open_quantity* is the absolute open position on *symbol* at the venue now, and
    *daily_pnl* is today's profit and loss in account currency (negative is a loss).
    Both are measured by the caller; ``None`` means "could not measure" and refuses.
    The new position is taken as ``open_quantity + quantity``: a reducing order is
    treated as if it added, which can only refuse more, never less.
    """
    try:
        name = normalise_strategy(strategy)
    except QueueRefusal:
        return "engine_limit:strategy_unknown"
    try:
        limits = store().active(name)
    except Exception as exc:  # the ledger could not answer: refuse, never assume
        return f"engine_limit:ledger_unavailable:{type(exc).__name__}"
    if limits is None:
        return f"engine_limit:none_in_force:{name}"
    sym = normalise_symbol(symbol)
    if sym not in limits["symbols"]:
        return f"engine_limit:symbol_not_covered:{sym}"
    qty = _measured(quantity)
    if qty is None or qty <= 0:
        return "engine_limit:quantity_unreadable"
    if qty > Decimal(limits["max_order_quantity"]):
        return f"engine_limit:order_too_large:{qty}>{limits['max_order_quantity']}"
    held = _measured(open_quantity)
    if held is None:
        return "engine_limit:open_position_unmeasured"
    if abs(held) + qty > Decimal(limits["max_open_quantity"]):
        return f"engine_limit:open_position_cap:{abs(held) + qty}>{limits['max_open_quantity']}"
    pnl = _measured(daily_pnl)
    if pnl is None:
        return "engine_limit:daily_loss_unmeasured"
    if pnl < 0 and -pnl >= Decimal(limits["max_daily_loss"]):
        return f"engine_limit:daily_loss_cap:{-pnl}>={limits['max_daily_loss']}"
    return None
