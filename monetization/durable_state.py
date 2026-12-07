# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Subscription state that must survive a restart (T0-07, owner decision 2026-11-27).

Two records, nothing more (option A):

* Stripe webhook events (``stripe_webhook_events``): a claim is a LEASE until the
  event's effect is applied, then ``done``, so a replayed event is skipped after a
  restart or on another worker, and a worker killed mid-processing cannot leave the
  event "processed" with nothing applied;
* a trial end date (``users.trial_ends_at``), so a trial expires and is granted once.

``User.plan`` stays the plan authority (MO:A25 item 1). The trial only ever adds the
trial plan while its end date is in the future.

Idempotency is enforced by the table's primary key. The read in ``_load_event`` is
the normal path and gives a clean answer; the constraint is the backstop that makes
two concurrent deliveries safe rather than merely unlikely (the wallet ledger's
``uq_wallet_txn_user_reference`` is the precedent). Taking over an expired lease is
one conditional UPDATE keyed on the lease observed, so two workers cannot both win.

The trade this makes (owner decision 2026-12-06, lease-based claim): an event whose
worker died mid-processing is applied AGAIN after the lease, so handlers can run
more than once for one event; before, they ran at most once and a kill lost the paid
action. Replaying is only as safe as the handler is idempotent.
"""

from __future__ import annotations

import logging
import os
from datetime import UTC, datetime, timedelta
from enum import Enum
from typing import Any, NamedTuple

logger = logging.getLogger(__name__)

TRIAL_PLAN = "starter"

STATE_CLAIMED = "claimed"
STATE_DONE = "done"
DEFAULT_LEASE_SECONDS = 300


class ClaimOutcome(str, Enum):
    CLAIMED = "claimed"
    DUPLICATE = "duplicate"
    IN_PROGRESS = "in_progress"


class ClaimResult(NamedTuple):
    """The outcome of a claim plus the token that fences it.

    ``token`` is set only for ``CLAIMED``. ``complete_stripe_event`` and
    ``release_stripe_event`` act only on a row still carrying that token, so a worker
    whose lease expired and was taken over can neither finish nor delete the new
    owner's claim.
    """

    outcome: ClaimOutcome
    token: str | None = None


class WebhookLedgerUnavailable(RuntimeError):
    """The processed-event record could not be read or written: do not process."""


class WebhookEventInProgress(WebhookLedgerUnavailable):
    """Another worker holds a live lease on this event: answer 5xx so Stripe redelivers."""


def _session() -> Any:
    from database.connection import SessionLocal

    return SessionLocal()


def _now() -> datetime:
    return datetime.now(UTC)


def _lease_seconds() -> int:
    """How long a claim is held before a retry may take it over (default 300 s)."""
    raw = os.environ.get("STRIPE_WEBHOOK_LEASE_SECONDS", "")
    try:
        value = int(raw) if raw.strip() else DEFAULT_LEASE_SECONDS
    except ValueError:
        logger.error("STRIPE_WEBHOOK_LEASE_SECONDS=%r is not an integer; using %s", raw, DEFAULT_LEASE_SECONDS)
        return DEFAULT_LEASE_SECONDS
    return max(1, value)


def _load_event(session: Any, consumer: str, event_id: str) -> Any:
    from database.user_models import StripeWebhookEvent

    return (
        session.query(StripeWebhookEvent)
        .filter(StripeWebhookEvent.consumer == consumer, StripeWebhookEvent.event_id == event_id)
        .first()
    )


def _try_takeover(
    session: Any, consumer: str, event_id: str, observed_lease: Any, new_lease: datetime, new_token: str | None = None
) -> bool:
    """Take over a claim whose lease expired, in ONE conditional UPDATE.

    The WHERE clause names the lease this worker observed, so when two workers both
    see the same expired lease only the first UPDATE matches; the second matches no
    row and loses. Returns True only for the winner.
    """
    from database.user_models import StripeWebhookEvent

    updated = (
        session.query(StripeWebhookEvent)
        .filter(
            StripeWebhookEvent.consumer == consumer,
            StripeWebhookEvent.event_id == event_id,
            StripeWebhookEvent.state == STATE_CLAIMED,
            StripeWebhookEvent.lease_expires_at == observed_lease,
        )
        .update(
            {"lease_expires_at": new_lease, "processed_at": _now(), "claim_token": new_token},
            synchronize_session=False,
        )
    )
    session.commit()
    return updated == 1


def claim_stripe_event(
    event_id: str, event_type: str, *, consumer: str, lease_seconds: int | None = None
) -> ClaimResult:
    """Claim ``event_id`` for ``consumer`` under a lease.

    * ``CLAIMED``: this caller owns the event and must apply it, then call
      ``complete_stripe_event`` (or ``release_stripe_event`` if applying raised),
      passing the returned ``token``.
    * ``DUPLICATE``: its effect was already applied (state ``done``): answer 2xx.
    * ``IN_PROGRESS``: another worker holds a live lease: answer 5xx so Stripe
      redelivers. If that worker died, the lease expires and the redelivery takes
      the claim over; it is never left "processed" with nothing applied.

    A claim that cannot be read or written raises ``WebhookLedgerUnavailable``: an
    event whose state cannot be recorded is not processed.
    """
    import uuid

    from sqlalchemy.exc import IntegrityError

    from database.user_models import StripeWebhookEvent

    try:
        session = _session()
    except Exception as exc:
        raise WebhookLedgerUnavailable(f"no database session: {exc}") from exc
    try:
        now = _now()
        lease = timedelta(seconds=lease_seconds if lease_seconds is not None else _lease_seconds())
        token = uuid.uuid4().hex
        row = _load_event(session, consumer, event_id)
        if row is None:
            session.add(
                StripeWebhookEvent(
                    consumer=consumer,
                    event_id=event_id,
                    event_type=(event_type or "")[:100],
                    processed_at=now,
                    state=STATE_CLAIMED,
                    lease_expires_at=now + lease,
                    claim_token=token,
                )
            )
            try:
                session.commit()
                return ClaimResult(ClaimOutcome.CLAIMED, token)
            except IntegrityError:
                # Another worker inserted first: the primary key let exactly one in.
                session.rollback()
                logger.info("stripe.webhook.claim lost the insert race consumer=%s event_id=%s", consumer, event_id)
                row = _load_event(session, consumer, event_id)
                if row is None:
                    raise
        if row.state != STATE_CLAIMED:
            return ClaimResult(ClaimOutcome.DUPLICATE)
        observed = row.lease_expires_at
        if observed is not None and _aware(observed) > now:
            return ClaimResult(ClaimOutcome.IN_PROGRESS)
        if _try_takeover(session, consumer, event_id, observed, now + lease, token):
            logger.warning(
                "stripe.webhook.claim took over an expired lease consumer=%s event_id=%s", consumer, event_id
            )
            return ClaimResult(ClaimOutcome.CLAIMED, token)
        return ClaimResult(ClaimOutcome.IN_PROGRESS)
    except Exception as exc:
        session.rollback()
        raise WebhookLedgerUnavailable(str(exc)) from exc
    finally:
        session.close()


def complete_stripe_event(event_id: str, *, consumer: str, token: str | None) -> bool:
    """Mark a claimed event ``done`` once its effect has been applied.

    Never raises. If it cannot be written the event stays ``claimed``; its lease
    expires and Stripe's redelivery applies it again, which is the at-least-once
    side of this design (it is logged at ERROR so the window is visible).
    """
    from database.user_models import StripeWebhookEvent

    try:
        session = _session()
    except Exception as exc:
        logger.error("stripe.webhook.complete failed (no session) consumer=%s event_id=%s: %s", consumer, event_id, exc)
        return False
    try:
        updated = (
            session.query(StripeWebhookEvent)
            .filter(
                StripeWebhookEvent.consumer == consumer,
                StripeWebhookEvent.event_id == event_id,
                StripeWebhookEvent.state == STATE_CLAIMED,
                StripeWebhookEvent.claim_token == token,
            )
            .update(
                {"state": STATE_DONE, "lease_expires_at": None, "claim_token": None, "processed_at": _now()},
                synchronize_session=False,
            )
        )
        session.commit()
        return updated == 1
    except Exception as exc:
        session.rollback()
        logger.error("stripe.webhook.complete failed consumer=%s event_id=%s: %s", consumer, event_id, exc)
        return False
    finally:
        session.close()


def release_stripe_event(event_id: str, *, consumer: str, token: str | None) -> None:
    """Undo a claim whose processing raised, so Stripe's retry is processed.

    Only a ``claimed`` row still carrying THIS caller's token is deleted: an event
    whose effect was already applied (``done``), or one a later worker took over after
    this caller's lease expired, is never released. A release that cannot be written is logged at
    ERROR; the lease then expires and the retry takes the claim over.
    """
    from database.user_models import StripeWebhookEvent

    try:
        session = _session()
    except Exception as exc:
        logger.error("stripe.webhook.release failed (no session) consumer=%s event_id=%s: %s", consumer, event_id, exc)
        return
    try:
        session.query(StripeWebhookEvent).filter(
            StripeWebhookEvent.consumer == consumer,
            StripeWebhookEvent.event_id == event_id,
            StripeWebhookEvent.state == STATE_CLAIMED,
            StripeWebhookEvent.claim_token == token,
        ).delete(synchronize_session=False)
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
