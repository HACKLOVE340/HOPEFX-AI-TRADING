"""A claimed Stripe event is a LEASE, not a permanent "processed" mark.

``record_stripe_event`` used to commit the event as processed BEFORE the caller
applied it. A worker killed after that commit and before the purchase or
subscription update never reached ``release_stripe_event``, so Stripe's retry read
"duplicate" and the paid action was lost for good (Greptile P1 on PR 420).

The claim now carries ``state`` and ``lease_expires_at``:

* ``claim_stripe_event`` inserts a ``claimed`` row with a lease, and takes over a
  claim whose lease has expired with ONE conditional UPDATE, so two workers cannot
  both take it.
* A live lease held by someone else is ``IN_PROGRESS`` (the caller answers 5xx so
  Stripe retries later); a ``done`` row is ``DUPLICATE`` (answer 200).
* ``complete_stripe_event`` marks the row ``done`` after the effect is applied.

Rows written before the columns existed read as ``done``.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database.user_models import StripeWebhookEvent, User
from monetization import durable_state
from monetization.durable_state import ClaimOutcome
from monetization.subscription import SubscriptionManager

_TABLES = ("users", "stripe_webhook_events")


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(durable_state, "_now", c)
    return c


@pytest.fixture
def db(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    md = User.metadata
    md.create_all(engine, tables=[md.tables[t] for t in _TABLES])
    factory = sessionmaker(bind=engine)
    import database.connection as conn

    monkeypatch.setattr(conn, "SessionLocal", factory)
    monkeypatch.setenv("STRIPE_WEBHOOK_LEASE_SECONDS", "60")
    return SimpleNamespace(engine=engine, factory=factory)


def _claim_full(event_id="evt_1", consumer="t"):
    return durable_state.claim_stripe_event(event_id, "checkout.session.completed", consumer=consumer)


def _claim(event_id="evt_1", consumer="t"):
    return _claim_full(event_id, consumer).outcome


def _row(db, event_id="evt_1", consumer="t"):
    s = db.factory()
    try:
        r = s.query(StripeWebhookEvent).filter_by(consumer=consumer, event_id=event_id).first()
        return None if r is None else (r.state, r.lease_expires_at)
    finally:
        s.close()


# -- the state machine ---------------------------------------------------------


def test_a_first_claim_is_granted_and_a_live_lease_is_in_progress(db, clock):
    assert _claim() is ClaimOutcome.CLAIMED
    assert _claim() is ClaimOutcome.IN_PROGRESS  # same lease still running: do not run it twice
    assert _row(db)[0] == "claimed"


def test_an_abandoned_claim_is_taken_over_once_its_lease_expires(db, clock):
    """The defect: a worker died after the claim; the retry must be processed."""
    assert _claim() is ClaimOutcome.CLAIMED
    clock.advance(59)
    assert _claim() is ClaimOutcome.IN_PROGRESS
    clock.advance(2)  # 61 s > the 60 s lease
    assert _claim() is ClaimOutcome.CLAIMED, "an abandoned claim was never recovered: the paid action is lost"
    assert _claim() is ClaimOutcome.IN_PROGRESS  # the takeover took a fresh lease


def test_a_completed_event_is_a_duplicate_forever(db, clock):
    tok = _claim_full().token
    assert durable_state.complete_stripe_event("evt_1", consumer="t", token=tok) is True
    clock.advance(10_000)
    assert _claim() is ClaimOutcome.DUPLICATE
    assert _row(db) == ("done", None)


def test_complete_is_refused_for_an_event_that_was_never_claimed(db, clock):
    assert durable_state.complete_stripe_event("evt_ghost", consumer="t", token="x") is False


def test_a_row_written_before_the_lease_columns_reads_as_done(db, clock):
    s = db.factory()
    s.add(StripeWebhookEvent(consumer="t", event_id="evt_old", event_type="x", processed_at=clock()))
    s.commit()
    s.close()
    assert _row(db, "evt_old")[0] == "done"
    assert _claim("evt_old") is ClaimOutcome.DUPLICATE


def test_two_takeovers_of_one_expired_lease_cannot_both_win(db, clock):
    """The takeover is one conditional UPDATE keyed on the lease it observed."""
    assert _claim() is ClaimOutcome.CLAIMED
    s = db.factory()
    observed = s.query(StripeWebhookEvent).first().lease_expires_at
    clock.advance(61)  # the lease has expired, as it must be for any takeover
    new_lease = clock() + timedelta(seconds=60)
    first = durable_state._try_takeover(s, "t", "evt_1", observed, new_lease)
    second = durable_state._try_takeover(s, "t", "evt_1", observed, new_lease + timedelta(seconds=5))
    s.close()
    assert (first, second) == (True, False)


def test_the_database_constraint_still_refuses_a_second_claim(db, clock, monkeypatch):
    """Both workers read 'no row', both insert: the primary key lets exactly one in."""
    assert _claim() is ClaimOutcome.CLAIMED
    real = durable_state._load_event
    calls = {"n": 0}

    def blind_first_read(session, consumer, event_id):
        calls["n"] += 1
        return None if calls["n"] == 1 else real(session, consumer, event_id)

    monkeypatch.setattr(durable_state, "_load_event", blind_first_read)
    assert _claim() is not ClaimOutcome.CLAIMED
    with db.engine.connect() as c:
        assert c.execute(text("SELECT COUNT(*) FROM stripe_webhook_events WHERE event_id='evt_1'")).scalar() == 1


def test_release_removes_a_claim_but_never_a_completed_row(db, clock):
    tok = _claim_full().token
    durable_state.release_stripe_event("evt_1", consumer="t", token=tok)
    assert _row(db) is None
    tok = _claim_full().token
    assert durable_state.complete_stripe_event("evt_1", consumer="t", token=tok) is True
    durable_state.release_stripe_event("evt_1", consumer="t", token=tok)
    assert _row(db) is not None, "release deleted an event whose effect had already been applied"


def test_complete_never_raises_when_the_database_is_gone(db, clock, monkeypatch):
    import database.connection as conn

    def broken():
        raise RuntimeError("database down")

    monkeypatch.setattr(conn, "SessionLocal", broken)
    assert durable_state.complete_stripe_event("evt_1", consumer="t", token="x") is False


def test_a_worker_whose_lease_expired_cannot_release_or_complete_the_new_owners_claim(db, clock):
    """Greptile P1: A overruns its lease, B takes over, then A raises and releases.

    Without a claim token A's cleanup deleted B's live row, so a third delivery could
    run the same payment action while B was still working.
    """
    a = _claim_full()
    assert a.outcome is ClaimOutcome.CLAIMED
    clock.advance(61)
    b = _claim_full()
    assert b.outcome is ClaimOutcome.CLAIMED and b.token != a.token

    durable_state.release_stripe_event("evt_1", consumer="t", token=a.token)  # A's stale cleanup
    assert _row(db) is not None, "A's release deleted B's live claim"
    assert _claim() is ClaimOutcome.IN_PROGRESS, "a third delivery could now run the payment action twice"

    assert durable_state.complete_stripe_event("evt_1", consumer="t", token=a.token) is False
    assert _row(db)[0] == "claimed", "A marked B's event done while B was still working"

    assert durable_state.complete_stripe_event("evt_1", consumer="t", token=b.token) is True
    assert _row(db)[0] == "done"


def test_a_missing_token_never_matches_a_live_claim(db, clock):
    assert _claim_full().token
    durable_state.release_stripe_event("evt_1", consumer="t", token=None)
    assert _row(db) is not None
    assert durable_state.complete_stripe_event("evt_1", consumer="t", token=None) is False


# -- through the real callers ---------------------------------------------------


def _checkout(event_id, user_id="u1"):
    return {
        "id": event_id,
        "type": "checkout.session.completed",
        "data": {
            "object": {"metadata": {"user_id": user_id, "tier": "professional"}, "subscription": "s", "customer": "c"}
        },
    }


@pytest.fixture
def fake_stripe(monkeypatch):
    from monetization import subscription as sub_mod

    fake = SimpleNamespace(
        error=SimpleNamespace(SignatureVerificationError=type("SigErr", (Exception,), {})),
        Webhook=SimpleNamespace(construct_event=lambda payload, sig, secret: json.loads(payload)),
    )
    monkeypatch.setattr(sub_mod, "_stripe", fake, raising=False)
    monkeypatch.setattr(sub_mod, "STRIPE_AVAILABLE", True, raising=False)
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_test")  # pragma: allowlist secret
    return lambda event: json.dumps(event).encode()


def test_manager_retry_after_a_killed_worker_is_processed_after_the_lease(db, clock, fake_stripe, monkeypatch):
    payload = fake_stripe(_checkout("evt_kill2"))
    real = SubscriptionManager._process_stripe_event
    state = {"kill": True}

    def maybe_killed(self, event):
        if state["kill"]:
            raise SystemExit("killed")
        return real(self, event)

    monkeypatch.setattr(SubscriptionManager, "_process_stripe_event", maybe_killed)
    with pytest.raises(SystemExit):
        SubscriptionManager().handle_stripe_webhook(payload, "sig")

    state["kill"] = False
    with pytest.raises(durable_state.WebhookEventInProgress):
        SubscriptionManager().handle_stripe_webhook(payload, "sig")  # lease still live: ask Stripe to retry

    clock.advance(61)
    retry = SubscriptionManager().handle_stripe_webhook(payload, "sig")
    assert retry["status"] == "processed", "the paid action was lost after the worker was killed"
    assert SubscriptionManager().handle_stripe_webhook(payload, "sig")["status"] == "duplicate"


def test_the_monetization_endpoint_asks_for_redelivery_while_a_lease_is_live(db, clock, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from api import monetization as mon

    calls: list[str] = []
    monkeypatch.setattr(mon.stripe_integration, "verify_webhook_signature", lambda body, sig: True)
    monkeypatch.setattr(mon.stripe_integration, "handle_webhook", lambda t, d: calls.append(t) or {"status": "success"})
    app = FastAPI()
    app.include_router(mon.router)
    client = TestClient(app)
    body = json.dumps(_checkout("evt_ep_1"))
    headers = {"stripe-signature": "t=1,v1=x", "content-type": "application/json"}

    # A claim another worker holds (and may be about to finish, or may have died).
    assert durable_state.claim_stripe_event(
        "evt_ep_1", "checkout.session.completed", consumer="monetization_webhook"
    ).token
    live = client.post("/api/monetization/webhook/stripe", content=body, headers=headers)
    assert live.status_code == 503, "a live lease was answered 2xx, so Stripe would never retry a dead worker's event"
    assert calls == []

    clock.advance(61)  # the other worker is gone
    taken = client.post("/api/monetization/webhook/stripe", content=body, headers=headers)
    assert taken.status_code == 200 and calls == ["checkout.session.completed"]
    again = client.post("/api/monetization/webhook/stripe", content=body, headers=headers)
    assert again.status_code == 200 and again.json()["result"]["status"] == "duplicate"
    assert calls == ["checkout.session.completed"]
