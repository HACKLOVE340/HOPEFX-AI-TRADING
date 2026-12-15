# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The live-order approval queue: ask for one exact live order, have a second person approve it.

Owner decision 2026-12-13 ("Build the queue"): a live order passes only with a
second person's approval for that exact order (``ai/authority/order_approval.py``),
and this queue is how that approval is asked for, given and spent. It copies the
dual-control shape of ``api/superadmin/trading_interventions.py``:

1. A trader **requests** approval for one exact order: symbol, side, quantity, and
   why. Nothing happens to anybody's money.
2. A **different** superadmin **approves** that request, with a TOTP code verified
   at that moment (the session's 2FA claim alone is not enough: it survives token
   refresh). Self-approval is refused, including for the owner: directive 16 does
   not apply to live trading.
3. The order route **spends** it once, by request id, when the same account places
   the same order. The approval never travels as a bearer token: it is bound to the
   placing account, needs that account's proved second factor on the order, and
   names the exact order, so a request id is useless to anyone else.

What this does NOT do: it does not enable live trading. On ``POST
/api/trading/orders`` the kill switch, the synthetic-data check and the live
deployment gates (Sharpe gate, model verification) all run before the approval is
looked at, so while those gates fail nothing reaches this code. And the queue
itself is off unless ``HOPEFX_LIVE_ORDER_APPROVALS=on``: off, every request,
decision and spend is refused, which is exactly the behaviour before it existed.

Automated engine orders do not pass through here (see the open risk in CLAUDE.md).
"""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

from ai.authority.ladder import AuthorityError
from ai.authority.order_approval import check_order_approval_record, order_approval_action
from ai.authority.solo_owner import refusal_message, self_approval_allowed
from persistence.live_order_approval_store import (
    DurableLiveOrderApprovalStore,
    LiveOrderApprovalConflict,
    LiveOrderApprovalStorageUnavailable,
)

#: How long an approval stays usable once granted. Short: an approval is a judgement
#: about now.
APPROVAL_TTL_SECONDS = 900.0
#: How long a request waits for a decision before it lapses.
REQUEST_TTL_SECONDS = 3_600.0
MAX_REASON_CHARS = 500
MAX_NOTE_CHARS = 500


class QueueRefusal(Exception):
    """A refusal that names the gate, so the caller knows what to fix."""

    def __init__(self, gate: str, message: str, *, status_code: int = 403) -> None:
        super().__init__(message)
        self.gate = gate
        self.message = message
        self.status_code = status_code


def queue_mode() -> str:
    """``on`` or ``off``. Anything other than an explicit ``on`` is off (fail closed)."""
    return "on" if os.getenv("HOPEFX_LIVE_ORDER_APPROVALS", "off").strip().lower() == "on" else "off"


def _require_on() -> None:
    if queue_mode() != "on":
        raise QueueRefusal(
            "queue_off",
            "live-order approvals are switched off on this deployment (HOPEFX_LIVE_ORDER_APPROVALS)",
            status_code=503,
        )


_store: DurableLiveOrderApprovalStore | None = None


def store() -> DurableLiveOrderApprovalStore:
    global _store
    if _store is None:
        _store = DurableLiveOrderApprovalStore.from_env()
    return _store


def set_store(value: DurableLiveOrderApprovalStore | None) -> None:
    """Tests and wiring: replace (or reset with None) the process store."""
    global _store
    _store = value


def _call(fn: Callable[[], Any]) -> Any:
    try:
        return fn()
    except LiveOrderApprovalConflict as exc:
        raise QueueRefusal("conflict", str(exc), status_code=409) from exc
    except LiveOrderApprovalStorageUnavailable as exc:
        raise QueueRefusal(
            "ledger_unavailable",
            f"the approval ledger could not be written, so nothing was recorded or decided ({exc})",
            status_code=503,
        ) from exc


def _text(value: Any, *, name: str, limit: int, required: bool) -> str:
    text = str(value or "").strip()
    if required and not text:
        raise QueueRefusal(f"{name}_required", f"a {name} is required", status_code=422)
    if len(text) > limit:
        raise QueueRefusal(f"{name}_too_long", f"the {name} is longer than {limit} characters", status_code=422)
    return text


def request_approval(*, requester: str, symbol: Any, side: Any, quantity: Any, reason: Any) -> dict[str, Any]:
    """Record a request for one exact live order. Authorises nothing on its own."""
    _require_on()
    requester = str(requester or "").strip()
    if not requester:
        raise QueueRefusal("no_identity", "the request has no authenticated account", status_code=401)
    try:
        action = order_approval_action(symbol, side, quantity)
    except AuthorityError as exc:
        raise QueueRefusal("invalid_order", str(exc), status_code=422) from exc
    _prefix, sym, s, qty = action.split(":", 3)
    why = _text(reason, name="reason", limit=MAX_REASON_CHARS, required=True)
    result: dict[str, Any] = _call(
        lambda: store().create(
            requested_by=requester,
            symbol=sym,
            side=s,
            quantity=qty,
            action=action,
            reason=why,
            request_ttl_seconds=REQUEST_TTL_SECONDS,
        )
    )
    return result


def approve(
    request_id: str,
    *,
    approver: str,
    note: Any = "",
    verify_second_factor: Callable[[], tuple[bool, str]],
) -> dict[str, Any]:
    """A second person approves one request.

    The cheap refusals (queue off, unknown request, not pending, self-approval) run
    BEFORE ``verify_second_factor``, so a request that cannot be approved never burns
    the approver's TOTP code. The two-person rule is checked again inside the write.
    """
    _require_on()
    approver = str(approver or "").strip()
    text = _text(note, name="note", limit=MAX_NOTE_CHARS, required=False)
    current = _call(lambda: store().get(request_id))
    if current is None:
        raise QueueRefusal("not_found", "approval request not found", status_code=404)
    if current["state"] != "requested":
        raise QueueRefusal(
            "not_awaiting_approval",
            f"this request is {current['state']!r}; only a request awaiting a decision can be approved",
            status_code=409,
        )
    if not approver:
        raise QueueRefusal("no_identity", "the approval has no authenticated account", status_code=401)
    self_approved = approver == current["requested_by"]
    if self_approved and not self_approval_allowed(approver):
        raise QueueRefusal(
            "self_approval",
            f"the account that asked for a live order cannot approve it: {refusal_message()}",
        )
    ok, message = verify_second_factor()
    if ok is not True:
        raise QueueRefusal("fresh_second_factor", f"approving a live order needs a fresh TOTP code ({message})")
    result: dict[str, Any] = _call(
        lambda: store().approve(
            request_id,
            approver=approver,
            ttl_seconds=APPROVAL_TTL_SECONDS,
            note=text,
            self_approved=self_approved,
        )
    )
    return result


def reject(request_id: str, *, actor: str, note: Any) -> dict[str, Any]:
    _require_on()
    text = _text(note, name="note", limit=MAX_NOTE_CHARS, required=True)
    result: dict[str, Any] = _call(lambda: store().reject(request_id, actor=str(actor or ""), note=text))
    return result


def cancel(request_id: str, *, actor: str) -> dict[str, Any]:
    _require_on()
    result: dict[str, Any] = _call(lambda: store().cancel(request_id, actor=str(actor or "")))
    return result


def list_requests(*, requested_by: str | None = None) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = _call(lambda: store().list(requested_by=requested_by))
    return result


def get_request(request_id: str) -> dict[str, Any] | None:
    result: dict[str, Any] | None = _call(lambda: store().get(request_id))
    return result


def spend_for_order(
    request_id: Any, *, placer_id: str, symbol: Any, side: Any, quantity: Any, now: float | None = None
) -> dict[str, Any]:
    """Spend an approved request for this exact order, or raise ``AuthorityError``.

    Called by the order route's authority gate. The request is spent in the same
    transaction that judges it, so a mismatched order uses it up and two requests
    presenting it cannot both pass. Every failure, including an unreadable ledger or
    a switched-off queue, is a refusal: never a pass.
    """
    rid = request_id.strip() if isinstance(request_id, str) else ""
    if not rid:
        raise AuthorityError("a live order needs an approved request from a second person")
    if queue_mode() != "on":
        raise AuthorityError("live-order approvals are switched off on this deployment")
    placer = str(placer_id or "")
    now = store().clock() if now is None else now
    try:
        presented = order_approval_action(symbol, side, quantity)
    except AuthorityError:
        presented = f"unreadable:{symbol}:{side}:{quantity}"

    def _check(record: dict[str, Any]) -> None:
        check_order_approval_record(record, placer_id=placer, symbol=symbol, side=side, quantity=quantity, now=now)

    try:
        record, refusal = store().spend(rid, placer=placer, presented_action=presented, check=_check)
    except LiveOrderApprovalConflict as exc:
        raise AuthorityError(str(exc)) from None
    except Exception as exc:  # the ledger could not decide: refuse, never assume
        raise AuthorityError(f"the approval ledger could not be read ({type(exc).__name__})") from None
    if refusal is not None:
        raise AuthorityError(refusal)
    return record
