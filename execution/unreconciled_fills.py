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
