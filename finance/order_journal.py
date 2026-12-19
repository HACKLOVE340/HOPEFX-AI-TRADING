"""Durable SQL record of order intents and fills, on the existing ``orders`` table.

EXEC-004 / EXEC-004e / EXEC-007. The execution engine's only post-fill record
was a Redis key with a 7-day TTL written best effort, and the REST order
route's write-ahead intent was a spawned task that could still be pending -- or
fail silently -- when the broker was called.

This is NOT a new store. It writes ``database.models.Order`` -- the ``orders``
table that migrations already create (``order_id`` and ``client_order_id``
UNIQUE, ``status``, ``filled_quantity``, ``average_fill_price``,
``broker_order_id``, ``user_id``) and that, before this module, nothing in
production wrote. No table, column or migration is added. It sits beside the
Redis order-intent journal (``position_manager._redis_store``, read by
``TradeExecutor._refuse_if_unresolved_intent``), which is unchanged: Redis
policy is out of scope, and that journal's "unresolved intent" semantics are
preserved.

* ``record_intent`` -- one row per client/request id (``order_id`` =
  ``client_order_id`` = the id), ``status="pending"``, committed BEFORE the
  broker is asked. A second write of the same id refuses submission and requires
  reconciliation, even if the claimed order fields match.
* ``record_fill`` -- sets ``filled_quantity`` / ``average_fill_price`` /
  ``broker_order_id`` / ``status`` on that row. ``filled_quantity`` is the
  order's cumulative fill as the broker reported it, so a replay writes the
  same values again: never a second row, never a doubled quantity.

Callers decide what a failure means: before submission it refuses the order
(nothing was sent); after a fill it is logged CRITICAL and latched.

Session: ``database.connection.SessionLocal`` (the platform database). Tests
set ``HOPEFX_EXECUTION_JOURNAL_URL`` to a private SQLite URL, for which the
``orders`` table alone is created; for the platform database the schema is the
migrations' job and is never created here.
"""

from __future__ import annotations

import os
import threading
from datetime import UTC, datetime
from typing import Any

__all__ = ["ExecutionJournal", "JournalIntentAlreadyRecorded", "JournalUnavailable", "get_execution_journal"]

_STATUS = {
    "filled": "filled",
    "partial": "partially_filled",
    "partially_filled": "partially_filled",
    "submitted": "open",
    "rejected": "rejected",
    "cancelled": "cancelled",
    "unknown": "unknown",
}


class JournalUnavailable(RuntimeError):
    """The journal could not durably record what it was asked to."""


class JournalIntentAlreadyRecorded(JournalUnavailable):
    """The id has a durable history; its prior outcome needs reconciliation."""


def _side(value: Any) -> Any:
    from core.side import normalise_side
    from database.models import OrderSide

    return OrderSide.BUY if normalise_side(value) == "BUY" else OrderSide.SELL


def _order_type(value: Any) -> Any:
    from database.models import OrderType

    raw = str(getattr(value, "value", value) or "market").strip().lower()
    try:
        return OrderType(raw)
    except ValueError:
        return OrderType.MARKET


class ExecutionJournal:
    def __init__(self, session_factory: Any = None) -> None:
        self._session_factory = session_factory

    def _session(self) -> Any:
        try:
            if self._session_factory is not None:
                return self._session_factory()
            from database.connection import SessionLocal

            return SessionLocal()
        except Exception as exc:
            raise JournalUnavailable(f"orders table unreachable: {type(exc).__name__}: {exc}") from exc

    def _run(self, fn: Any) -> Any:
        session = self._session()
        try:
            out = fn(session)
            session.commit()
            return out
        except JournalUnavailable:
            session.rollback()
            raise
        except Exception as exc:
            session.rollback()
            raise JournalUnavailable(f"orders write failed: {type(exc).__name__}: {exc}") from exc
        finally:
            session.close()

    # ── writes ────────────────────────────────────────────────────────────
    def record_intent(
        self,
        intent_id: str,
        *,
        source: str,
        symbol: str | None = None,
        side: Any = None,
        quantity: Any = None,
        order_type: Any = None,
        price: Any = None,
        user_id: str | None = None,
        **_extra: Any,
    ) -> None:
        if not intent_id:
            raise JournalUnavailable("an intent needs an id")
        from database.models import Order

        def _do(session: Any) -> None:
            if session.query(Order).filter(Order.client_order_id == str(intent_id)).first() is not None:
                raise JournalIntentAlreadyRecorded(
                    f"intent {intent_id} already recorded; reconcile before another submission"
                )
            try:
                qty = float(quantity)
                order_side = _side(side)
            except Exception as exc:  # an intent we cannot describe is not recorded as something else
                raise JournalUnavailable(f"intent {intent_id} has no recordable side/quantity: {exc}") from exc
            session.add(
                Order(
                    order_id=str(intent_id),
                    client_order_id=str(intent_id),
                    user_id=user_id,
                    symbol=str(symbol or ""),
                    side=order_side,
                    order_type=_order_type(order_type),
                    quantity=qty,
                    price=float(price) if price not in (None, "") else None,
                    status="pending",
                    broker=source[:50],
                )
            )

        self._run(_do)

    def mark_intent(self, intent_id: str, state: str) -> None:
        from database.models import Order

        def _do(session: Any) -> None:
            row = session.query(Order).filter(Order.client_order_id == str(intent_id)).first()
            if row is None:
                raise JournalUnavailable(f"no recorded intent {intent_id}")
            row.status = _STATUS.get(str(state).lower(), str(state).lower())[:20]

        self._run(_do)

    def record_fill(
        self,
        order_id: str,
        *,
        intent_id: str,
        symbol: str | None,
        side: Any,
        quantity: float,
        price: float,
        status: str = "filled",
        commission: Any = None,
        **_extra: Any,
    ) -> bool:
        """Record the broker's cumulative fill on the intent's row. True if it changed."""
        from database.models import Order

        def _do(session: Any) -> bool:
            row = session.query(Order).filter(Order.client_order_id == str(intent_id)).first()
            if row is None:
                raise JournalUnavailable(f"fill {order_id} for unrecorded intent {intent_id}")
            new = (float(quantity), float(price), str(order_id))
            old = (row.filled_quantity, row.average_fill_price, row.broker_order_id)
            if old == new:
                return False
            row.filled_quantity, row.average_fill_price, row.broker_order_id = new
            row.status = _STATUS.get(str(status).lower(), "unknown")[:20]
            row.is_filled = row.status == "filled"
            if commission not in (None, ""):
                row.commission = float(commission)
            if row.submitted_at is None:
                row.submitted_at = datetime.now(UTC)
            if row.is_filled:
                row.filled_at = datetime.now(UTC)
            return True

        return bool(self._run(_do))

    # ── reads ─────────────────────────────────────────────────────────────
    def intent(self, intent_id: str) -> dict[str, Any] | None:
        from database.models import Order

        def _do(session: Any) -> dict[str, Any] | None:
            row = session.query(Order).filter(Order.client_order_id == str(intent_id)).first()
            if row is None:
                return None
            return {"intent_id": row.client_order_id, "state": row.status, "symbol": row.symbol}

        return self._run(_do)

    def fills_for(self, intent_id: str) -> list[dict[str, Any]]:
        from database.models import Order

        def _do(session: Any) -> list[dict[str, Any]]:
            row = session.query(Order).filter(Order.client_order_id == str(intent_id)).first()
            if row is None or not row.filled_quantity:
                return []
            return [
                {
                    "order_id": row.broker_order_id,
                    "symbol": row.symbol,
                    "quantity": float(row.filled_quantity),
                    "price": float(row.average_fill_price),
                    "status": row.status,
                }
            ]

        return self._run(_do)


def _private_session_factory(url: str) -> Any:
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from database.dsn import sync_database_url
    from database.models import Base, Order

    # A bare postgresql:// URL selects psycopg 3 on SQLAlchemy 2.1, which the
    # image does not install; map it to the installed psycopg2 driver.
    engine = create_engine(sync_database_url(url))
    Base.metadata.create_all(engine, tables=[Order.__table__])
    return sessionmaker(bind=engine, expire_on_commit=False)


_singleton: ExecutionJournal | None = None
_singleton_key: str | None = None
_singleton_lock = threading.Lock()


def get_execution_journal() -> ExecutionJournal:
    global _singleton, _singleton_key
    url = os.getenv("HOPEFX_EXECUTION_JOURNAL_URL", "").strip()
    with _singleton_lock:
        if _singleton is None or _singleton_key != url:
            _singleton = ExecutionJournal(_private_session_factory(url) if url else None)
            _singleton_key = url
        return _singleton
