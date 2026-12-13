"""Execution-facing facade for the finance-owned unresolved-fill store.

Database access and durable record semantics live in ``finance``. This facade
keeps the execution call sites and provides a patchable read seam for tests,
without making execution import the database layer.
"""

from __future__ import annotations

from typing import Any

from finance import unreconciled_fills as _store

UnreconciledFillBlocked = _store.UnreconciledFillBlocked
UnreconciledFillStoreUnavailable = _store.UnreconciledFillStoreUnavailable


def record_unreconciled_fill(**kwargs: Any) -> None:
    return _store.record_unreconciled_fill(**kwargs)


def unreconciled_fill_ids(symbol: str) -> list[str]:
    return _store.unreconciled_fill_ids(symbol)


def unreconciled_fills(*, include_resolved: bool = False) -> list[dict[str, Any]]:
    return _store.unreconciled_fills(include_resolved=include_resolved)


def ensure_symbol_unblocked(symbol: str) -> None:
    """Fail closed if the shared store is unavailable or has unresolved fills."""
    try:
        ids = unreconciled_fill_ids(symbol)
    except Exception as exc:
        raise UnreconciledFillStoreUnavailable("durable unreconciled-fill store is unavailable") from exc
    if ids:
        raise UnreconciledFillBlocked(f"{symbol} has unresolved broker-confirmed fills: {', '.join(ids)}")


def resolve_unreconciled_fill(**kwargs: Any) -> None:
    return _store.resolve_unreconciled_fill(**kwargs)


#: Order metadata keys that *ask* for the exit exemption. Asking is not proof:
#: the exemption is granted only when :func:`reduction_is_proven` confirms the
#: order against the venue's actual position (PR #442 review).
EXIT_REQUEST_KEYS: tuple[str, ...] = ("reduce_only", "protective_exit")


def exit_requested(metadata: Any, keys: tuple[str, ...] = EXIT_REQUEST_KEYS) -> bool:
    """True when the order's metadata asks to be treated as a risk-reducing exit."""
    if not isinstance(metadata, dict):
        return False
    return any(bool(metadata.get(key)) for key in keys)


def _field(position: Any, *names: str) -> Any:
    for name in names:
        value = position.get(name) if isinstance(position, dict) else getattr(position, name, None)
        if value is not None:
            return value
    return None


def _signed_quantity(position: Any) -> float:
    """Signed size of one venue position; raises when it cannot be read."""
    import math

    from core.side import normalise_side

    raw = _field(position, "quantity", "units", "size", "qty")
    qty = float(raw)  # TypeError/ValueError on None or garbage -> caller fails closed
    if not math.isfinite(qty):
        raise ValueError(f"position size {raw!r} is not finite")
    side = _field(position, "side", "direction")
    if side is None:
        # No side field: the venue reports a signed net quantity.
        return qty
    return abs(qty) if normalise_side(side) == "BUY" else -abs(qty)


def reduction_is_proven(*, symbol: str, side: Any, quantity: Any, positions: Any) -> bool:
    """True only when the venue's positions prove the order reduces exposure.

    The order must be on the opposite side of the venue's net position in the
    same canonical symbol, and no larger than that position, so it cannot open,
    add to or reverse exposure. Anything unreadable -- the order's side or
    size, or any position row for this symbol -- is not proof.
    """
    import math

    from core.side import normalise_side
    from execution.order_gate import canonical_symbol

    try:
        order_side = normalise_side(side)
        order_qty = float(quantity)
        if not math.isfinite(order_qty) or order_qty <= 0:
            return False
        key = canonical_symbol(symbol)
        if not key or positions is None:
            return False
        net = 0.0
        for position in positions:
            if canonical_symbol(_field(position, "symbol", "instrument")) != key:
                continue
            net += _signed_quantity(position)
    except Exception:
        return False
    if net == 0.0 or (order_side == "BUY") == (net > 0):
        return False
    return order_qty <= abs(net) * (1 + 1e-9)


async def ensure_entry_allowed(
    *,
    symbol: str,
    side: Any,
    quantity: Any,
    metadata: Any,
    read_positions: Any = None,
    exit_keys: tuple[str, ...] = EXIT_REQUEST_KEYS,
) -> bool:
    """Apply the barrier; return True when a proven exit was exempted.

    A clear symbol passes as before. On a frozen symbol (or an unreadable
    store) an order that asks for the exit exemption passes only when
    ``read_positions()`` returns the venue's actual positions and they prove
    the order is a quantity-bounded reduction. Every other order -- including
    a flagged order that would open, add or reverse -- raises the barrier's
    error, so callers keep refusing exactly as for an entry.
    """
    try:
        ensure_symbol_unblocked(symbol)
        return False
    except (UnreconciledFillBlocked, UnreconciledFillStoreUnavailable) as barrier:
        if not exit_requested(metadata, exit_keys) or read_positions is None:
            raise
        try:
            positions = await read_positions()
        except Exception as exc:
            raise type(barrier)(f"{barrier}; exit exemption refused: venue position unreadable ({exc})") from exc
        if reduction_is_proven(symbol=symbol, side=side, quantity=quantity, positions=positions):
            return True
        raise type(barrier)(
            f"{barrier}; exit exemption refused: the venue position does not prove {side} {quantity} reduces exposure"
        ) from None
