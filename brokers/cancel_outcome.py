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

__all__ = ["CancelOutcome", "interpret_cancel_result"]

_CONFIRMED_STATUSES = frozenset({"cancelled", "canceled"})
_REFUSED_STATUSES = frozenset({"rejected", "failed", "error", "not_cancelled", "filled"})


class CancelOutcome(str, Enum):
    """What the broker actually told us about a cancel request."""

    CONFIRMED = "cancelled"
    NOT_CANCELLED = "not_cancelled"
    UNKNOWN = "unknown"


def interpret_cancel_result(raw: Any) -> CancelOutcome:
    """Classify a broker's ``cancel_order`` return value."""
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
            if normalised in _CONFIRMED_STATUSES:
                return CancelOutcome.CONFIRMED
            if normalised in _REFUSED_STATUSES:
                return CancelOutcome.NOT_CANCELLED
    return CancelOutcome.UNKNOWN
