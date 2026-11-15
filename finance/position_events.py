# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""finance/position_events.py
===========================
Position event log domain service.

Every position change — open, close, adjust, corporate action — is
recorded as an event. This makes position quantities explainable by
recorded executions and explicit adjustments (Invariant D).
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

logger = logging.getLogger(__name__)


class PositionEventError(Exception):
    """Raised when a position event operation fails."""


class PositionEventService:
    """Persist and query position change events."""

    def __init__(self, session_factory: Any = None) -> None:
        self._session_factory = session_factory

    def _session(self) -> Any:
        if self._session_factory is not None:
            return self._session_factory()
        from database.connection import SessionLocal

        return SessionLocal()

    @staticmethod
    def _to_decimal(value: Any) -> Decimal:
        if isinstance(value, Decimal):
            return value
        if isinstance(value, (int, str)):
            return Decimal(value)
        if isinstance(value, float):
            return Decimal(str(value))
        return Decimal(0)

    def record_event(
        self,
        *,
        account_id: str,
        instrument: str,
        event_type: str,
        quantity_change: Any,
        entry_price: Any = None,
        reference: str | None = None,
        occurred_at: datetime | None = None,
    ) -> dict[str, Any]:
        """Record a position change event.

        Parameters
        ----------
        account_id
            The account that holds the position.
        instrument
            The trading instrument (e.g. "XAUUSD").
        event_type
            'open', 'close', 'adjust', or 'corporate_action'.
        quantity_change
            Signed quantity change: positive for opens/adjustments,
            negative for closes.
        entry_price
            Entry price for open events.
        reference
            Order ID, execution ID, or other reference.
        occurred_at
            When the event occurred (defaults to now).
        """
        if event_type not in ("open", "close", "adjust", "corporate_action"):
            raise PositionEventError(f"Invalid event_type: {event_type!r}")

        session = self._session()
        try:
            from database.models import PositionEvent

            event_id = str(uuid.uuid4())
            event = PositionEvent(
                event_id=event_id,
                account_id=account_id,
                instrument=instrument,
                event_type=event_type,
                quantity_change=self._to_decimal(quantity_change),
                entry_price=self._to_decimal(entry_price) if entry_price is not None else None,
                reference=reference,
                occurred_at=occurred_at or datetime.now(UTC),
            )
            session.add(event)
            session.commit()

            return {
                "event_id": event_id,
                "account_id": account_id,
                "instrument": instrument,
                "event_type": event_type,
                "quantity_change": str(event.quantity_change),
                "reference": reference,
                "occurred_at": event.occurred_at.isoformat(),
            }
        except PositionEventError:
            raise
        except Exception as exc:
            session.rollback()
            raise PositionEventError(f"Failed to record position event: {exc}") from exc
        finally:
            session.close()

    def get_account_events(
        self, account_id: str, instrument: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        """Retrieve position events for an account, newest first."""
        session = self._session()
        try:
            from database.models import PositionEvent

            query = session.query(PositionEvent).filter(PositionEvent.account_id == account_id)
            if instrument:
                query = query.filter(PositionEvent.instrument == instrument)
            events = query.order_by(PositionEvent.occurred_at.desc()).limit(limit).all()

            return [
                {
                    "event_id": e.event_id,
                    "account_id": e.account_id,
                    "instrument": e.instrument,
                    "event_type": e.event_type,
                    "quantity_change": str(e.quantity_change),
                    "entry_price": str(e.entry_price) if e.entry_price is not None else None,
                    "reference": e.reference,
                    "occurred_at": e.occurred_at.isoformat(),
                }
                for e in events
            ]
        finally:
            session.close()

    def verify_position_consistency(
        self, account_id: str, instrument: str, expected_quantity: Any
    ) -> dict[str, Any]:
        """Verify that recorded events explain the expected position quantity.

        Invariant D: Position quantities must be explainable by recorded
        executions, corporate/contract events, and explicit adjustments.

        Unlike ``get_account_events`` (which caps at a limit for display),
        this method fetches the **full unbounded history** of position
        events for the account+instrument. A capped sample would
        silently ignore events beyond the limit and produce a wrong
        computed quantity, defeating the verification.

        Returns a dict with the computed quantity from events, the
        expected quantity, whether they match, and the event count.
        """
        session = self._session()
        try:
            from database.models import PositionEvent

            # No limit — full history is required for correct verification.
            events = (
                session.query(PositionEvent)
                .filter(
                    PositionEvent.account_id == account_id,
                    PositionEvent.instrument == instrument,
                )
                .order_by(PositionEvent.occurred_at.asc())
                .all()
            )
        finally:
            session.close()

        computed = Decimal(0)
        for e in events:
            computed += self._to_decimal(e.quantity_change)

        expected = self._to_decimal(expected_quantity)
        matches = computed == expected

        return {
            "account_id": account_id,
            "instrument": instrument,
            "computed_quantity": str(computed),
            "expected_quantity": str(expected),
            "matches": matches,
            "event_count": len(events),
            "difference": str(computed - expected),
        }


#: Module-level singleton
position_event_service = PositionEventService()
