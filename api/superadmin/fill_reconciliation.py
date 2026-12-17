# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""api/superadmin/fill_reconciliation.py — clear an unknown-price fill (RECONCILE-UNKNOWN-FILL-HAS-NO-ROUTE).

Owner policy 2026-11-20: a broker-confirmed fill that arrives with no price is
tracked as an unknown-price position, raises a CRITICAL alert and blocks new
orders on its symbol (``[UNRECONCILED_FILL]`` in
``TradeExecutor.execute_signal``) until somebody attaches the price the broker
actually executed at. ``TradeExecutor.reconcile_unknown_fill`` does that; until
this module, nothing outside a shell on the engine host could call it.

Two routes, both behind ``require_superadmin_2fa`` (superadmin role and a token
issued after a proved second factor):

* ``GET  /api/superadmin/trading/unknown-fills`` lists the unknown-price
  positions and the symbols they block. An empty list is a measured empty; a
  tracker that cannot be read is a 503, never an empty list.
* ``POST /api/superadmin/trading/unknown-fills/reconcile`` attaches the price.

What the POST refuses, and why each refusal leaves the block in place:

* a body naming an ``actor``: the actor is the authenticated principal, never a
  field the caller types (``extra="forbid"`` makes it a 422);
* a ``source`` outside the enumerated documents, or a free-text one;
* a price that is not a positive, finite decimal;
* an unknown id (404) and a fill whose price is already known (409). The second
  is decided inside the service with no ``await`` between the read and the
  write, so of two concurrent reconciles exactly one attaches a price;
* a price further from the instrument's last mark than the configured band
  (``UNKNOWN_FILL_RECONCILE_MAX_DEVIATION_PCT``, percent, default 5), and a
  missing mark: with nothing to compare against, plausibility is unmeasured,
  and an unmeasured check refuses (409 ``mark_unavailable``);
* a misconfigured band (non-numeric, not positive, or above 50): 503, not a
  silent fall back to the default;
* an audit chain that will not accept the request row: 503 before anything
  changes, because this action's justification is the record of who did it.

The symbol block is not lifted here. It is derived from
``PositionTracker.unreconciled_fills()``, so it lifts for a symbol exactly when
the last unknown-price position on that symbol has a price.
"""

from __future__ import annotations

import logging
import math
import os
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator

from api.auth import TokenPayload

from ._shared import AuditUnavailable, _log_superadmin_action, require_superadmin_2fa, require_superadmin_audit

router = APIRouter()
logger = logging.getLogger(__name__)

#: The broker documents a confirmed price may be taken from. Free text is refused:
#: an audit row that says "source: trust me" is not a source.
ReconcileSource = Literal["broker_statement", "venue_fill_report", "manual_owner_attestation"]

#: Percent distance from the last mark a confirmed price may sit at.
BAND_ENV = "UNKNOWN_FILL_RECONCILE_MAX_DEVIATION_PCT"
DEFAULT_BAND_PCT = Decimal("5")
#: A band wider than this is not a plausibility check; refuse the configuration.
MAX_BAND_PCT = Decimal("50")


class ReconcileUnknownFillBody(BaseModel):
    """The request. There is deliberately no ``actor`` field."""

    model_config = ConfigDict(extra="forbid")

    position_id: str = Field(..., min_length=1, max_length=128)
    confirmed_price: Decimal = Field(..., gt=0, max_digits=24, decimal_places=10, allow_inf_nan=False)
    source: ReconcileSource
    reason: str = Field(..., min_length=10, max_length=500)

    @field_validator("position_id", "reason")
    @classmethod
    def _strip(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("must not be blank")
        return stripped

    @field_validator("confirmed_price", mode="before")
    @classmethod
    def _decimal_from_text(cls, value: Any) -> Any:
        # A JSON number reaches us as a float; go through its repr so 2351.1 is
        # Decimal("2351.1"), not the binary expansion of the float.
        if isinstance(value, bool):
            raise ValueError("a price is a number, not a boolean")
        if isinstance(value, float):
            if not math.isfinite(value):
                raise ValueError("a price must be finite")
            return Decimal(repr(value))
        return value


def _refuse(code: int, error: str, message: str, **extra: Any) -> HTTPException:
    return HTTPException(status_code=code, detail={"error": error, "message": message, **extra})


def _executor() -> Any:
    from core.app_state import app_state

    executor = getattr(app_state, "trade_executor", None)
    tracker = getattr(executor, "position_tracker", None) if executor is not None else None
    if executor is None or tracker is None or not callable(getattr(tracker, "unreconciled_fills", None)):
        raise _refuse(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "executor_unavailable",
            "The trade executor or its position tracker is not running, so unknown-price fills cannot be "
            "read or reconciled on this process.",
        )
    return executor


def band_pct() -> Decimal:
    """The configured band, or a 503 naming the variable when it is not usable."""
    raw = (os.getenv(BAND_ENV) or "").strip()
    if not raw:
        return DEFAULT_BAND_PCT
    try:
        value = Decimal(raw)
    except InvalidOperation:
        value = Decimal("NaN")
    if not value.is_finite() or value <= 0 or value > MAX_BAND_PCT:
        raise _refuse(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "band_misconfigured",
            f"{BAND_ENV}={raw!r} is not a percentage in (0, {MAX_BAND_PCT}]; reconciliation is refused "
            "rather than checked against a band nobody chose.",
        )
    return value


def _last_mark(symbol: str, position: Any) -> tuple[Decimal | None, str]:
    """The instrument's last observed price, and where it came from.

    The price engine's last fresh tick first (it returns None for a stale one);
    then a mark the tracker recorded on the position itself. Never the order's
    reference price: that is a price nobody executed at.
    """
    candidates: list[tuple[Any, str]] = []
    try:
        from core.app_state import app_state

        engine = getattr(app_state, "price_engine", None)
        tick = engine.get_last_price(symbol) if engine is not None else None
        if tick is not None:
            candidates.append((getattr(tick, "mid", None), "price_engine"))
    except Exception as exc:  # an unreadable feed is an absent mark, decided below
        logger.warning("unknown-fill reconcile: price engine read for %s failed: %s", symbol, exc)
    candidates.append((getattr(position, "current_price", None), "position_mark"))
    for value, origin in candidates:
        if value is None or isinstance(value, bool):
            continue
        try:
            mark = Decimal(str(value))
        except InvalidOperation:
            continue
        if mark.is_finite() and mark > 0:
            return mark, origin
    return None, "none"


def _position_view(position: Any) -> dict[str, Any]:
    opened = getattr(position, "opened_at", None)
    return {
        "position_id": str(getattr(position, "id", "")),
        "symbol": str(getattr(position, "symbol", "")),
        "side": getattr(position, "side", None),
        "quantity": getattr(position, "quantity", None),
        "commission": getattr(position, "commission", None),
        "commission_unconfirmed": bool(getattr(position, "commission_unconfirmed", False)),
        "opened_at": opened.isoformat() if hasattr(opened, "isoformat") else None,
    }


@router.get("/trading/unknown-fills")
async def list_unknown_fills(user: TokenPayload = Depends(require_superadmin_2fa)) -> dict[str, Any]:
    """Unknown-price positions and the symbols they block. A failed read is an error, not an empty list."""
    executor = _executor()
    tracker = executor.position_tracker
    try:
        await executor.restore_unreconciled_fills()
        by_symbol = tracker.unreconciled_fills()
        if not isinstance(by_symbol, dict):
            raise TypeError(f"unreconciled_fills() returned {type(by_symbol).__name__}, not a mapping")
        positions = []
        for symbol in sorted(by_symbol):
            for position_id in by_symbol[symbol]:
                position = tracker.get_position(position_id)
                if position is None:
                    raise LookupError(f"{position_id} is listed as unreconciled but is not in the tracker")
                positions.append(_position_view(position))
    except Exception as exc:
        raise _refuse(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "read_failed",
            f"The unknown-price fills could not be read ({type(exc).__name__}); this is not an empty list.",
        ) from exc
    return {
        "measured": True,
        "positions": positions,
        "blocked_symbols": sorted(by_symbol),
        "band_pct": str(band_pct()),
    }


@router.post("/trading/unknown-fills/reconcile")
async def reconcile_unknown_fill(
    body: ReconcileUnknownFillBody,
    user: TokenPayload = Depends(require_superadmin_2fa),
) -> dict[str, Any]:
    """Attach the broker-confirmed price to an unknown-price fill, audited, at most once."""
    from execution.trade_executor import UnknownFillAlreadyReconciled, UnknownFillNotFound

    executor = _executor()
    actor = str(user.sub)
    refusal_detail = {
        "position_id": body.position_id,
        "confirmed_price": str(body.confirmed_price),
        "source": body.source,
        "reason": body.reason,
    }

    def refused(code: int, error: str, message: str, **extra: Any) -> HTTPException:
        _log_superadmin_action(user, "unknown_fill.reconcile.refused", {**refusal_detail, "refusal": error, **extra})
        return _refuse(code, error, message, **extra)

    band = band_pct()
    try:
        await executor.restore_unreconciled_fills()
    except Exception as exc:
        raise refused(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "recovery_store_unavailable",
            f"Durable unknown-price fills could not be restored ({type(exc).__name__}); no reconciliation was attempted.",
        ) from exc
    position = executor.position_tracker.get_position(body.position_id)
    if position is None:
        raise refused(status.HTTP_404_NOT_FOUND, "unknown_position", f"{body.position_id} is not a tracked position.")
    if not getattr(position, "price_unknown", False):
        raise refused(
            status.HTTP_409_CONFLICT,
            "already_reconciled",
            f"{body.position_id} already has a known price; nothing was changed.",
        )
    symbol = str(position.symbol)
    mark, mark_source = _last_mark(symbol, position)
    if mark is None:
        raise refused(
            status.HTTP_409_CONFLICT,
            "mark_unavailable",
            f"No current mark for {symbol}, so the confirmed price cannot be checked for plausibility; "
            "the fill stays unreconciled and the symbol stays blocked.",
        )
    deviation_pct = abs(body.confirmed_price - mark) / mark * Decimal(100)
    if deviation_pct > band:
        raise refused(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "implausible_price",
            f"{body.confirmed_price} is {deviation_pct.quantize(Decimal('0.01'))}% from the last mark {mark} "
            f"({mark_source}); the band is {band}%. The fill stays unreconciled and the symbol stays blocked.",
            mark=str(mark),
            mark_source=mark_source,
            band_pct=str(band),
        )

    old_state = {**_position_view(position), "price_unknown": True, "entry_price": None}
    try:
        require_superadmin_audit(
            user,
            "unknown_fill.reconcile.requested",
            {
                **refusal_detail,
                "old_state": old_state,
                "mark": str(mark),
                "mark_source": mark_source,
                "band_pct": str(band),
            },
        )
    except AuditUnavailable as exc:
        raise _refuse(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "audit_unavailable",
            "The audit chain did not accept the request row, so nothing was changed.",
        ) from exc

    try:
        result = await executor.reconcile_unknown_fill(
            body.position_id,
            confirmed_price=float(body.confirmed_price),
            actor=actor,
            source=f"{body.source}: {body.reason}",
        )
    except UnknownFillNotFound:
        raise refused(status.HTTP_404_NOT_FOUND, "unknown_position", f"{body.position_id} is not tracked.") from None
    except UnknownFillAlreadyReconciled:
        raise refused(
            status.HTTP_409_CONFLICT,
            "already_reconciled",
            f"{body.position_id} was reconciled by another request; nothing was changed by this one.",
        ) from None

    remaining = executor.position_tracker.unreconciled_fills().get(symbol, [])
    completed = {
        **refusal_detail,
        "symbol": symbol,
        "old_state": old_state,
        "new_price": result.get("confirmed_price"),
        "accounting_state": result.get("accounting_state"),
        "accounting_error": result.get("accounting_error"),
        "symbol_still_blocked_by": list(remaining),
    }
    audit_recorded = _log_superadmin_action(user, "unknown_fill.reconcile.completed", completed)
    return {
        **result,
        "actor": actor,
        "source": body.source,
        "reason": body.reason,
        "mark": str(mark),
        "mark_source": mark_source,
        "band_pct": str(band),
        "symbol_blocked": bool(remaining),
        "symbol_still_blocked_by": list(remaining),
        "audit_recorded": bool(audit_recorded),
    }
