# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Subscription state that must survive a restart (T0-07, owner decision 2026-11-27).

Two records, nothing more (option A):

* processed Stripe webhook event ids (``stripe_webhook_events``), so a replayed
  event is skipped after a restart or on another worker;
* a trial end date (``users.trial_ends_at``), so a trial expires and is granted once.

``User.plan`` stays the plan authority (MO:A25 item 1). The trial only ever adds the
trial plan while its end date is in the future.

Idempotency is enforced by the table's primary key. The read in
``_already_recorded`` is the normal path and gives a clean answer; the constraint is
the backstop that makes two concurrent deliveries safe rather than merely unlikely
(the wallet ledger's ``uq_wallet_txn_user_reference`` is the precedent).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

logger = logging.getLogger(__name__)

TRIAL_PLAN = "starter"


class WebhookLedgerUnavailable(RuntimeError):
    """The processed-event record could not be read or written: do not process."""


def _session() -> Any:
    from database.connection import SessionLocal

    return SessionLocal()


def _already_recorded(session: Any, consumer: str, event_id: str) -> bool:
    from database.user_models import StripeWebhookEvent

    return (
        session.query(StripeWebhookEvent)
        .filter(StripeWebhookEvent.consumer == consumer, StripeWebhookEvent.event_id == event_id)
        .first()
        is not None
    )


def record_stripe_event(event_id: str, event_type: str, *, consumer: str) -> bool:
    """Record that ``consumer`` processes ``event_id``.

    Returns True when the event is new (process it) and False when it was already
    recorded (skip it). Raises ``WebhookLedgerUnavailable`` when the record cannot
    be read or written: an event whose processing cannot be recorded is not
    processed, so a later delivery cannot repeat its effect.
    """
    from sqlalchemy.exc import IntegrityError

    from database.user_models import StripeWebhookEvent

    try:
        session = _session()
    except Exception as exc:
        raise WebhookLedgerUnavailable(f"no database session: {exc}") from exc
    try:
        if _already_recorded(session, consumer, event_id):
            return False
        session.add(
            StripeWebhookEvent(
                consumer=consumer,
                event_id=event_id,
                event_type=(event_type or "")[:100],
                processed_at=datetime.now(UTC),
            )
        )
        session.commit()
        return True
    except IntegrityError:
        session.rollback()
        logger.info("stripe.webhook.duplicate (constraint) consumer=%s event_id=%s", consumer, event_id)
        return False
    except Exception as exc:
        session.rollback()
        raise WebhookLedgerUnavailable(str(exc)) from exc
    finally:
        session.close()


def release_stripe_event(event_id: str, *, consumer: str) -> None:
    """Undo ``record_stripe_event`` for a delivery whose processing failed.

    The id is claimed before processing so two concurrent deliveries cannot both
    act. If processing then raises, the claim is released so Stripe's retry is
    processed instead of being skipped as a duplicate forever. A release that
    cannot be written is logged at ERROR: the retry will then read "duplicate",
    and the event must be replayed by hand.
    """
    from database.user_models import StripeWebhookEvent

    try:
        session = _session()
    except Exception as exc:
        logger.error("stripe.webhook.release failed (no session) consumer=%s event_id=%s: %s", consumer, event_id, exc)
        return
    try:
        session.query(StripeWebhookEvent).filter(
            StripeWebhookEvent.consumer == consumer, StripeWebhookEvent.event_id == event_id
        ).delete()
        session.commit()
    except Exception as exc:
        session.rollback()
        logger.error("stripe.webhook.release failed consumer=%s event_id=%s: %s", consumer, event_id, exc)
    finally:
        session.close()


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def trial_is_active(trial_ends_at: datetime | None, now: datetime | None = None) -> bool:
    """True only for a recorded end date that is still in the future."""
    if trial_ends_at is None:
        return False
    return (now or datetime.now(UTC)) < _aware(trial_ends_at)


def start_trial(user_id: str, days: int) -> tuple[str, datetime | None]:
    """Start the one trial ``user_id`` may have.

    Returns ``("started", end)``, ``("already_used", end)`` when a trial was ever
    recorded (a set end date is never cleared), ``("no_user", None)`` or
    ``("unavailable", None)`` when the database cannot be read or written.
    """
    from database.user_models import User

    try:
        session = _session()
    except Exception as exc:
        logger.error("trial: no database session for %s: %s", user_id, exc)
        return "unavailable", None
    try:
        row = session.query(User).filter(User.id == user_id).first()
        if row is None:
            return "no_user", None
        if row.trial_ends_at is not None:
            return "already_used", _aware(row.trial_ends_at)
        end = datetime.now(UTC) + timedelta(days=days)
        row.trial_ends_at = end
        session.commit()
        return "started", end
    except Exception as exc:
        session.rollback()
        logger.error("trial: could not record the trial for %s: %s", user_id, exc)
        return "unavailable", None
    finally:
        session.close()
