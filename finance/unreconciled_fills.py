"""Durable store for broker-confirmed fills with unknown execution prices.

This module is the option-C persistence layer. It deliberately does not cache a
clear result: every new order path must consult the shared database, and callers
must fail closed when that read fails.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any


def _canonical_symbol(symbol: object) -> str:
    """Canonical FX/commodity symbol without importing the risk gate layer."""
    return str(symbol).replace("/", "").replace("_", "").replace("-", "").upper()


class UnreconciledFillBlocked(RuntimeError):
    """New entries on this canonical symbol are held until fill reconciliation."""


class UnreconciledFillStoreUnavailable(RuntimeError):
    """The shared safety store could not be read; new entries must fail closed."""


def _session_factory():
    from database.connection import SessionLocal

    return SessionLocal


def record_unreconciled_fill(
    *, account_id: str, order_ref: str, symbol: str, side: str, quantity: Any, commission: Any = None
) -> None:
    """Durably record an unresolved fill; an unavailable store is an error, never success."""
    from database.models import UnreconciledFill

    canonical = _canonical_symbol(symbol)
    if not canonical or not str(order_ref).strip() or not str(account_id).strip():
        raise ValueError("account_id, order_ref and a canonical symbol are required")
    if str(side).lower() not in {"buy", "sell"}:
        raise ValueError("side must be buy or sell")
    factory = _session_factory()
    session = factory()
    try:
        existing = (
            session.query(UnreconciledFill)
            .filter_by(account_id=str(account_id), order_ref=str(order_ref))
            .one_or_none()
        )
        if existing is not None:
            if existing.symbol_canonical != canonical or existing.quantity != str(quantity):
                raise ValueError("idempotency key reused with different fill data")
            return
        session.add(
            UnreconciledFill(
                account_id=str(account_id),
                order_ref=str(order_ref),
                symbol_raw=str(symbol),
                symbol_canonical=canonical,
                side=str(side).lower(),
                quantity=str(quantity),
                commission=None if commission is None else str(commission),
            )
        )
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def unreconciled_fill_ids(symbol: str) -> list[str]:
    """Read unresolved fill refs for the canonical symbol; errors propagate to fail-closed callers."""
    from database.models import UnreconciledFill

    canonical = _canonical_symbol(symbol)
    session = _session_factory()()
    try:
        rows = (
            session.query(UnreconciledFill.order_ref)
            .filter(
                UnreconciledFill.symbol_canonical == canonical,
                UnreconciledFill.resolved_at.is_(None),
            )
            .all()
        )
        return sorted({str(row[0]) for row in rows})
    finally:
        session.close()


def unreconciled_fills(*, include_resolved: bool = False) -> list[dict[str, Any]]:
    """Return recovery records for the list/reconcile routes, including audit fields."""
    from database.models import UnreconciledFill

    session = _session_factory()()
    try:
        query = session.query(UnreconciledFill)
        if not include_resolved:
            query = query.filter(UnreconciledFill.resolved_at.is_(None))
        return [
            {
                "order_ref": row.order_ref,
                "account_id": row.account_id,
                "symbol": row.symbol_raw,
                "symbol_canonical": row.symbol_canonical,
                "side": row.side,
                "quantity": row.quantity,
                "commission": row.commission,
                "recorded_at": row.recorded_at,
                "resolved_at": row.resolved_at,
                "resolved_by": row.resolved_by,
                "resolution_source": row.resolution_source,
            }
            for row in query.order_by(UnreconciledFill.recorded_at, UnreconciledFill.id).all()
        ]
    finally:
        session.close()


def ensure_symbol_unblocked(symbol: str) -> None:
    """Fail closed if the shared store is unavailable or holds unresolved executions."""
    try:
        ids = unreconciled_fill_ids(symbol)
    except Exception as exc:
        raise UnreconciledFillStoreUnavailable("durable unreconciled-fill store is unavailable") from exc
    if ids:
        raise UnreconciledFillBlocked(f"{symbol} has unresolved broker-confirmed fills: {', '.join(ids)}")


def resolve_unreconciled_fill(
    *, account_id: str, order_ref: str, actor: str, source: str, confirmed_price: Any
) -> None:
    """Audited release; call only after the broker price is validated and accounting succeeds."""
    from database.models import UnreconciledFill

    try:
        price = Decimal(str(confirmed_price))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("confirmed_price must be finite and positive") from exc
    if not price.is_finite() or price <= 0 or not actor.strip() or not source.strip():
        raise ValueError("confirmed_price, actor and source must be valid")
    session = _session_factory()()
    try:
        row = (
            session.query(UnreconciledFill)
            .filter_by(account_id=account_id, order_ref=order_ref)
            .with_for_update()
            .one()
        )
        if row.resolved_at is None:
            row.resolved_at = datetime.now(timezone.utc)
            row.resolved_by = actor.strip()
            row.resolution_source = source.strip()
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
