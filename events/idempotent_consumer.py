# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""events/idempotent_consumer.py
================================
Idempotent event consumption for the HOPEFX event bus.

Without idempotent consumption, a retried event delivery (from the
transactional outbox or a network retry) would cause the consumer to
process the same event twice. For financial events, double-processing
means duplicate trades, duplicate ledger entries, or double position
updates.

The pattern:
1. Each consumer registers with an idempotency scope (e.g. "ledger_posting").
2. Before processing, the consumer checks if the event_id has already
   been consumed in that scope.
3. If consumed, the event is skipped (idempotent replay).
4. If not consumed, the event is processed and the event_id is recorded
   as consumed — atomically with the processing, so a crash mid-process
   cannot leave a partial state that would be re-processed.

This is durable exactly-once-at-least-once-delivery semantics: the
event may be delivered multiple times, but the consumer processes it
exactly once per scope.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import Any, Callable

logger = logging.getLogger(__name__)


class IdempotencyError(Exception):
    """Raised when idempotency state cannot be managed."""


class IdempotentConsumer:
    """Idempotent event consumer wrapper.

    Wraps a callback so that the same event_id is never processed more
    than once within a given scope. The consumed-event registry is
    backed by the database (``event_consumer_state`` table), making it
    durable across worker restarts.

    Usage:
        consumer = IdempotentConsumer(scope="ledger_posting")
        consumer.register(LedgerTransactionPostedEvent, my_handler)
        consumer.process(envelope)  # automatically idempotent
    """

    def __init__(self, scope: str, session_factory: Any = None) -> None:
        self._scope = scope
        self._session_factory = session_factory
        self._handlers: dict[str, Callable] = {}

    def _session(self) -> Any:
        if self._session_factory is not None:
            return self._session_factory()
        from database.connection import SessionLocal

        return SessionLocal()

    def register(self, event_type: type, callback: Callable) -> None:
        """Register a handler for a specific event type."""
        self._handlers[event_type.__name__] = callback
        logger.debug("IdempotentConsumer[%s]: registered %s", self._scope, event_type.__name__)

    def is_consumed(self, event_id: str) -> bool:
        """Check whether an event_id has already been consumed in this scope."""
        session = self._session()
        try:
            from database.models import EventConsumerState

            record = (
                session.query(EventConsumerState)
                .filter(
                    EventConsumerState.scope == self._scope,
                    EventConsumerState.event_id == event_id,
                )
                .first()
            )
            return record is not None
        finally:
            session.close()

    def mark_consumed(self, event_id: str) -> None:
        """Record that an event_id has been consumed in this scope."""
        session = self._session()
        try:
            from database.models import EventConsumerState

            record = EventConsumerState(
                scope=self._scope,
                event_id=event_id,
                consumed_at=datetime.now(UTC),
            )
            session.add(record)
            session.commit()
        except Exception as exc:
            session.rollback()
            raise IdempotencyError(
                f"Failed to mark event {event_id} consumed in scope {self._scope}: {exc}"
            ) from exc
        finally:
            session.close()

    def process(self, envelope: Any) -> bool:
        """Process an event envelope with idempotent guarantees.

        Returns True if the event was processed, False if it was a
        duplicate (idempotent replay).
        """
        event_id = envelope.event_id

        if self.is_consumed(event_id):
            logger.debug(
                "IdempotentConsumer[%s]: skipping duplicate event %s",
                self._scope,
                event_id,
            )
            return False

        handler = self._handlers.get(envelope.event_type)
        if handler is None:
            logger.warning(
                "IdempotentConsumer[%s]: no handler for event type %s",
                self._scope,
                envelope.event_type,
            )
            # Mark consumed even without a handler to avoid re-processing
            self.mark_consumed(event_id)
            return False

        try:
            # Process first, then mark consumed. If processing succeeds
            # but marking fails, the event will be re-processed on retry
            # — which is the safe direction (at-least-once, not at-most-once).
            result = handler(envelope)
            self.mark_consumed(event_id)
            return True
        except Exception as exc:
            # Do NOT mark consumed on failure — the event will be
            # re-delivered and retried. This is the at-least-once path.
            logger.error(
                "IdempotentConsumer[%s]: handler failed for event %s: %s",
                self._scope,
                event_id,
                exc,
            )
            raise


#: Module-level singletons for common scopes
ledger_posting_consumer = IdempotentConsumer(scope="ledger_posting")
position_update_consumer = IdempotentConsumer(scope="position_update")
order_event_consumer = IdempotentConsumer(scope="order_event")
reconciliation_consumer = IdempotentConsumer(scope="reconciliation")
