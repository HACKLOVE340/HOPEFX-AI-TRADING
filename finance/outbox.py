# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""finance/outbox.py
===================
Transactional outbox pattern for the event system.

The transactional outbox ensures that events are published *after* the
database commit that created them succeeds. Without it, a DB commit
followed by a failed event publish leaves the event lost — the
database has a state change that no consumer knows about.

The pattern:
1. Write the business state change AND the outbox event record in the
   **same database transaction**.
2. A separate publisher process reads unpublished outbox records and
   delivers them to the event bus.
3. The publisher marks records as published only after the bus
   acknowledges delivery.
4. Failed deliveries are retried; permanently failed records go to the
   dead-letter queue.

This is durable delivery plus idempotent processing — not a claim of
magical exactly-once semantics.
"""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

logger = logging.getLogger(__name__)

# A record that has failed this many publish attempts moves to the dead-letter queue.
_MAX_PUBLISH_ATTEMPTS = 5


class OutboxError(Exception):
    """Raised when an outbox operation fails."""


class OutboxPublisher:
    """Transactional outbox publisher.

    Records events in the same transaction as business state changes,
    then publishes them asynchronously with retry and DLQ handling.
    """

    def __init__(self, session_factory: Any = None, event_publisher: Any = None) -> None:
        self._session_factory = session_factory
        self._event_publisher = event_publisher

    def _session(self) -> Any:
        if self._session_factory is not None:
            return self._session_factory()
        from database.connection import SessionLocal

        return SessionLocal()

    @staticmethod
    def _envelope(
        event_type: str,
        aggregate_id: str,
        payload: dict[str, Any],
        *,
        correlation_id: str | None = None,
        causation_id: str | None = None,
        producer: str = "hopefx",
    ) -> dict[str, Any]:
        """Build a canonical event envelope matching events/typed_events.py."""
        event_id = str(uuid.uuid4())
        now = datetime.now(UTC).isoformat()
        return {
            "event_id": event_id,
            "event_type": event_type,
            "schema_version": 1,
            "occurred_at": now,
            "recorded_at": now,
            "aggregate_id": aggregate_id,
            "aggregate_version": 1,
            "correlation_id": correlation_id or event_id,
            "causation_id": causation_id or "",
            "producer": producer,
            "trace_id": hashlib.sha256(event_id.encode()).hexdigest()[:16],
            "payload": payload,
            "metadata": {},
        }

    def write_event(
        self,
        session: Any,
        event_type: str,
        aggregate_id: str,
        payload: dict[str, Any],
        *,
        correlation_id: str | None = None,
        causation_id: str | None = None,
        producer: str = "hopefx",
    ) -> str:
        """Write an event to the outbox within an existing transaction.

        This MUST be called within the same session/transaction as the
        business state change. If the transaction rolls back, the event
        is rolled back too — the event and the state change are atomic.

        Returns the event_id.
        """
        try:
            from database.models import Base

            # Use a dynamic table if the model exists, otherwise store
            # as a JSON blob in a generic outbox table.
            envelope = self._envelope(
                event_type,
                aggregate_id,
                payload,
                correlation_id=correlation_id,
                causation_id=causation_id,
                producer=producer,
            )

            # Check if the outbox table has been registered
            if "event_outbox" in Base.metadata.tables:
                from database.models import EventOutbox

                record = EventOutbox(
                    event_id=envelope["event_id"],
                    event_type=event_type,
                    aggregate_id=aggregate_id,
                    payload_json=json.dumps(envelope),
                    status="pending",
                    attempt_count=0,
                )
                session.add(record)
            else:
                # Fallback: store in the event_store via the events module
                from events.event_store import store_event

                store_event(session, envelope)

            return envelope["event_id"]
        except Exception as exc:
            logger.error("Outbox: failed to write event %s: %s", event_type, exc)
            raise OutboxError(f"Failed to write outbox event: {exc}") from exc

    def publish_pending(self, limit: int = 100) -> dict[str, Any]:
        """Publish all pending outbox events with atomic cross-worker claiming.

        Uses SELECT ... FOR UPDATE SKIP LOCKED (PostgreSQL) to atomically
        claim pending records. Each record is marked with a claimant ID
        and timestamp before processing. If a worker crashes mid-publish,
        a caller can invoke ``reclaim_stale_claims`` to release claims
        that exceeded the TTL, allowing other workers to pick them up.

        Returns a summary of published, failed, and dead-lettered counts.
        """
        worker_id = f"outbox-worker-{uuid.uuid4().hex[:8]}"
        session = self._session()
        try:
            from database.models import EventOutbox

            # Atomic claim: lock pending rows, skipping any already locked
            # by another worker. SKIP LOCKED is PostgreSQL-specific;
            # SQLite (used in tests) ignores the clause gracefully.
            pending = (
                session.query(EventOutbox)
                .filter(EventOutbox.status == "pending")
                .order_by(EventOutbox.created_at)
                .limit(limit)
                .with_for_update(skip_locked=True)
                .all()
            )

            published = 0
            failed = 0
            dead_lettered = 0
            now = datetime.now(UTC)

            for record in pending:
                # Mark claimed by this worker
                record.status = "retry"
                record.claimed_by = worker_id
                record.claimed_at = now
                session.flush()

                try:
                    envelope = json.loads(record.payload_json)
                    if self._event_publisher is not None:
                        self._event_publisher(envelope)
                    record.status = "published"
                    record.published_at = datetime.now(UTC)
                    record.claimed_by = None
                    record.claimed_at = None
                    record.attempt_count += 1
                    published += 1
                except Exception as exc:
                    record.attempt_count += 1
                    if record.attempt_count >= _MAX_PUBLISH_ATTEMPTS:
                        record.status = "dead_letter"
                        record.error_json = json.dumps({"error": str(exc)})
                        record.claimed_by = None
                        record.claimed_at = None
                        dead_lettered += 1
                    else:
                        # Stay in "retry" — another worker can pick it up
                        # after the claim TTL expires via reclaim_stale_claims
                        record.error_json = json.dumps({"error": str(exc)})
                        failed += 1
                    logger.warning(
                        "Outbox: event %s failed (attempt %d): %s",
                        record.event_id,
                        record.attempt_count,
                        exc,
                    )

            session.commit()
            return {
                "published": published,
                "failed": failed,
                "dead_lettered": dead_lettered,
                "total_processed": len(pending),
                "worker_id": worker_id,
            }
        except Exception as exc:
            session.rollback()
            raise OutboxError(f"Failed to publish pending events: {exc}") from exc
        finally:
            session.close()

    def reclaim_stale_claims(self, ttl_seconds: int = 120) -> int:
        """Release claims that have exceeded the TTL.

        If a worker crashes mid-publish, its claimed records stay in
        "retry" status forever. This method resets them back to "pending"
        so other workers can retry them. Returns the count reclaimed.
        """
        from datetime import timedelta

        session = self._session()
        try:
            from database.models import EventOutbox

            cutoff = datetime.now(UTC) - timedelta(seconds=ttl_seconds)
            stale = (
                session.query(EventOutbox)
                .filter(
                    EventOutbox.status == "retry",
                    EventOutbox.claimed_at < cutoff,
                )
                .all()
            )

            for record in stale:
                record.status = "pending"
                record.claimed_by = None
                record.claimed_at = None

            session.commit()
            return len(stale)
        except Exception as exc:
            session.rollback()
            raise OutboxError(f"Failed to reclaim stale claims: {exc}") from exc
        finally:
            session.close()

    def get_dead_letters(self, limit: int = 50) -> list[dict[str, Any]]:
        """Retrieve dead-lettered events for manual review."""
        session = self._session()
        try:
            from database.models import EventOutbox

            records = (
                session.query(EventOutbox)
                .filter(EventOutbox.status == "dead_letter")
                .order_by(EventOutbox.created_at.desc())
                .limit(limit)
                .all()
            )
            return [
                {
                    "event_id": r.event_id,
                    "event_type": r.event_type,
                    "aggregate_id": r.aggregate_id,
                    "attempt_count": r.attempt_count,
                    "error": json.loads(r.error_json) if r.error_json else None,
                    "payload": json.loads(r.payload_json),
                }
                for r in records
            ]
        finally:
            session.close()

    def retry_dead_letter(self, event_id: str) -> bool:
        """Reset a dead-lettered event back to pending for retry."""
        session = self._session()
        try:
            from database.models import EventOutbox

            record = session.query(EventOutbox).filter(EventOutbox.event_id == event_id).first()
            if not record:
                return False
            if record.status != "dead_letter":
                return False

            record.status = "pending"
            record.attempt_count = 0
            record.error_json = None
            session.commit()
            return True
        except Exception as exc:
            session.rollback()
            raise OutboxError(f"Failed to retry dead letter: {exc}") from exc
        finally:
            session.close()


#: Module-level singleton
outbox_publisher = OutboxPublisher()
