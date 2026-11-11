"""Read a broker's cancel-order result without trusting truthiness (HFX-OMS-016/017).

``BrokerBase.cancel_order`` is declared ``-> bool`` where ``True`` means the
venue confirmed the cancellation. Real adapters drift from that: MT5 returns a
result dict (``{"success": ..., "retcode": ...}``) and some paths return
``None``. A caller that does ``result or {"status": "cancelled"}`` turns a
refusal (``False``) into a fabricated success, and a bare ``if result:`` turns
``1`` or ``"ok"`` into one.

Only an explicit confirmation is ``CONFIRMED``. An explicit refusal is
``NOT_CANCELLED``. Everything else — ``None``, an empty dict, an unknown status
string, a number — is ``UNKNOWN``: the order may or may not still be working,
and the caller must say so rather than guess.
"""

from __future__ import annotations

from enum import Enum
from typing import Any

__all__ = [
    "CLOSE_CONFIRMED",
    "CLOSE_REFUSED",
    "MODIFY_CONFIRMED",
    "MODIFY_REFUSED",
    "CancelOutcome",
    "interpret_broker_ack",
    "interpret_cancel_result",
]

_CONFIRMED_STATUSES = frozenset({"cancelled", "canceled"})
_REFUSED_STATUSES = frozenset({"rejected", "failed", "error", "not_cancelled", "filled"})

# The same rule read for the other order/position actions that used to return
# ``result or {"status": "ok"}`` (HFX-OMS-011/015, POS-012/013, CLOSE-001).
# ``"filled"`` confirms a close but refuses a cancel, so each action names its
# own status words; the reading rule itself is shared.
MODIFY_CONFIRMED = frozenset({"ok", "modified", "success"})
MODIFY_REFUSED = frozenset({"rejected", "failed", "error", "not_modified"})
CLOSE_CONFIRMED = frozenset({"ok", "closed", "partially_closed", "filled", "success"})
CLOSE_REFUSED = frozenset({"rejected", "failed", "error", "not_closed"})


class CancelOutcome(str, Enum):
    """What the broker actually told us about a cancel request."""

    CONFIRMED = "cancelled"
    NOT_CANCELLED = "not_cancelled"
    UNKNOWN = "unknown"
    # Alias of NOT_CANCELLED for non-cancel actions (modify, close): the broker
    # explicitly refused. ``CancelOutcome.REFUSED is CancelOutcome.NOT_CANCELLED``.
    REFUSED = "not_cancelled"  # noqa: PIE796 — deliberate alias, one vocabulary


def interpret_cancel_result(raw: Any) -> CancelOutcome:
    """Classify a broker's ``cancel_order`` return value."""
    return interpret_broker_ack(raw, _CONFIRMED_STATUSES, _REFUSED_STATUSES)


def interpret_broker_ack(
    raw: Any,
    confirmed_statuses: frozenset[str],
    refused_statuses: frozenset[str],
) -> CancelOutcome:
    """Classify a broker's answer to an order/position action.

    ``True`` / ``{"success": True}`` / a confirmed status word is CONFIRMED;
    ``False`` / ``{"success": False}`` / a refused status word is REFUSED;
    anything else — ``None``, ``{}``, an unknown status, a number — is UNKNOWN.
    """
    # ``is`` checks, not truthiness: 1, "ok" and [] must never read as success.
    if raw is True:
        return CancelOutcome.CONFIRMED
    if raw is False:
        return CancelOutcome.NOT_CANCELLED
    if isinstance(raw, dict):
        success = raw.get("success")
        if success is True:
            return CancelOutcome.CONFIRMED
        if success is False:
            return CancelOutcome.NOT_CANCELLED
        status = raw.get("status")
        if isinstance(status, str):
            normalised = status.strip().lower()
            if normalised in confirmed_statuses:
                return CancelOutcome.CONFIRMED
            if normalised in refused_statuses:
                return CancelOutcome.NOT_CANCELLED
    return CancelOutcome.UNKNOWN
