"""T0-07 (owner decision 2026-11-27, option A): processed Stripe webhook event
ids and a trial end date are durable.

Before this, ``SubscriptionManager._processed_webhook_events`` was a process-memory
dict, so after a restart (or on a second worker) a replayed
``checkout.session.completed`` extended ``end_date`` for free; and a trial lived only
in memory, so it neither survived a restart nor expired. ``User.plan`` stays the
plan authority (MO:A25 item 1); the trial is an overlay that only ever grants the
trial plan while its end date is in the future.

A "restart" here is a fresh ``SubscriptionManager``: nothing in process memory
carries over, only the database does.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database.user_models import User
from monetization import subscription as sub_mod
from monetization.subscription import SubscriptionManager, SubscriptionTier

_TABLES = ("users", "stripe_webhook_events")


@pytest.fixture
def db(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    md = User.metadata
    User.metadata.create_all(engine, tables=[md.tables[t] for t in _TABLES if t in md.tables])
    factory = sessionmaker(bind=engine)
    import database.connection as conn

    monkeypatch.setattr(conn, "SessionLocal", factory)

    def add_user(user_id: str, plan: str = "free") -> None:
        s = factory()
        try:
            s.add(User(id=user_id, username=user_id, email=f"{user_id}@example.test", hashed_password="x", plan=plan))
            s.commit()
        finally:
            s.close()

    def trial_end(user_id: str):
        s = factory()
        try:
            row = s.query(User).filter(User.id == user_id).first()
            return getattr(row, "trial_ends_at", None)
        finally:
            s.close()

    def set_trial_end(user_id: str, when: datetime) -> None:
        s = factory()
        try:
            row = s.query(User).filter(User.id == user_id).first()
            row.trial_ends_at = when
            s.commit()
        finally:
            s.close()

    return SimpleNamespace(engine=engine, add_user=add_user, trial_end=trial_end, set_trial_end=set_trial_end)


class _SigError(Exception):
    pass


@pytest.fixture
def fake_stripe(monkeypatch):
    """Signature verification is not under test: construct_event returns the event."""
    events: dict[bytes, dict] = {}

    def construct_event(payload, sig, secret):
        return events[payload]

    fake = SimpleNamespace(
        Webhook=SimpleNamespace(construct_event=construct_event),
        error=SimpleNamespace(SignatureVerificationError=_SigError),
    )
    monkeypatch.setattr(sub_mod, "_STRIPE_AVAILABLE", True)
    monkeypatch.setattr(sub_mod, "_stripe", fake, raising=False)

    def register(event: dict) -> bytes:
        key = event["id"].encode()
        events[key] = event
        return key

    return register


def _checkout(event_id: str, user_id: str) -> dict:
    return {
        "id": event_id,
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "metadata": {"user_id": user_id, "tier": "professional"},
                "subscription": "sub_1",
                "customer": "cus_1",
            }
        },
    }


# ── webhook replay guard ─────────────────────────────────────────────────────


def test_a_replayed_checkout_after_a_restart_does_not_extend_end_date(db, fake_stripe):
    payload = fake_stripe(_checkout("evt_replay_1", "u1"))
    first = SubscriptionManager().handle_stripe_webhook(payload, "sig")
    assert first["status"] == "processed"

    restarted = SubscriptionManager()  # nothing carried over in memory
    sub = restarted.create_subscription("u1", SubscriptionTier.PROFESSIONAL, duration_days=5)
    end_before = sub.end_date

    replay = restarted.handle_stripe_webhook(payload, "sig")

    assert replay["status"] == "duplicate"
    assert sub.end_date == end_before, "a replay after a restart extended end_date for free"


def test_the_database_constraint_refuses_a_duplicate_without_the_python_check(db, monkeypatch):
    from monetization import durable_state
    from monetization.durable_state import ClaimOutcome

    assert (
        durable_state.claim_stripe_event("evt_c1", "checkout.session.completed", consumer="t").outcome
        is ClaimOutcome.CLAIMED
    )

    real = durable_state._load_event
    seen = {"n": 0}

    def blind_first_read(session, consumer, event_id):  # the Python check says "no row"
        seen["n"] += 1
        return None if seen["n"] == 1 else real(session, consumer, event_id)

    monkeypatch.setattr(durable_state, "_load_event", blind_first_read)
    assert (
        durable_state.claim_stripe_event("evt_c1", "checkout.session.completed", consumer="t").outcome
        is not ClaimOutcome.CLAIMED
    )
    with db.engine.connect() as c:
        n = c.execute(text("SELECT COUNT(*) FROM stripe_webhook_events WHERE event_id='evt_c1'")).scalar()
    assert n == 1


def test_an_unrecordable_event_is_not_processed(db, fake_stripe, monkeypatch):
    import database.connection as conn

    def broken():
        raise RuntimeError("database down")

    monkeypatch.setattr(conn, "SessionLocal", broken)
    mgr = SubscriptionManager()
    sub = mgr.create_subscription("u1", SubscriptionTier.PROFESSIONAL, duration_days=5)
    end_before = sub.end_date

    with pytest.raises(RuntimeError):
        mgr.handle_stripe_webhook(fake_stripe(_checkout("evt_down", "u1")), "sig")
    assert sub.end_date == end_before


# ── trial end date ───────────────────────────────────────────────────────────


def _allowed(user_id: str, minimum: str) -> bool:
    try:
        sub_mod._resolve_plan_and_raise(SimpleNamespace(sub=user_id, role="trader"), minimum)
    except HTTPException as exc:
        assert exc.status_code == 403
        return False
    return True


def _grant(monkeypatch, user_id: str) -> dict:
    from api import billing

    monkeypatch.setattr(billing, "_get_subscription_manager", lambda: SubscriptionManager())
    return asyncio.run(billing.grant_free_trial(user_id))


def test_a_trial_is_durable_and_stops_granting_access_once_it_expires(db, monkeypatch):
    db.add_user("u2")
    _grant(monkeypatch, "u2")

    end = db.trial_end("u2")
    assert end is not None, "the trial end date was not persisted"
    end = end if end.tzinfo else end.replace(tzinfo=UTC)
    assert abs((end - datetime.now(UTC)) - timedelta(days=14)) < timedelta(minutes=5)

    # After a restart only the database remains; the trial still grants Starter.
    assert _allowed("u2", "starter")
    assert not _allowed("u2", "professional")

    db.set_trial_end("u2", datetime.now(UTC) - timedelta(seconds=1))
    assert not _allowed("u2", "starter"), "an expired trial still granted access"


def test_a_second_trial_after_a_restart_is_refused(db, monkeypatch):
    db.add_user("u3")
    _grant(monkeypatch, "u3")
    first_end = db.trial_end("u3")

    again = _grant(monkeypatch, "u3")  # a fresh manager: memory knows nothing

    assert again["trial"] is False
    assert db.trial_end("u3") == first_end


def test_a_paid_plan_is_unaffected_by_no_trial_or_an_expired_trial(db):
    db.add_user("u4", plan="professional")
    assert _allowed("u4", "professional")
    db.set_trial_end("u4", datetime.now(UTC) - timedelta(days=1))
    assert _allowed("u4", "professional")


# ── the other Stripe endpoint ────────────────────────────────────────────────


def test_the_monetization_endpoint_skips_a_replay_and_refuses_when_unrecordable(db, monkeypatch):
    import json

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from api import monetization as mon
    import database.connection as conn

    calls: list[str] = []
    monkeypatch.setattr(mon.stripe_integration, "verify_webhook_signature", lambda body, sig: True)
    monkeypatch.setattr(mon.stripe_integration, "handle_webhook", lambda t, d: calls.append(t) or {"status": "success"})
    app = FastAPI()
    app.include_router(mon.router)
    client = TestClient(app)
    body = json.dumps(_checkout("evt_mon_1", "u5"))
    headers = {"stripe-signature": "t=1,v1=x", "content-type": "application/json"}

    assert client.post("/api/monetization/webhook/stripe", content=body, headers=headers).status_code == 200
    second = client.post("/api/monetization/webhook/stripe", content=body, headers=headers)
    assert second.status_code == 200 and second.json()["result"]["status"] == "duplicate"
    assert calls == ["checkout.session.completed"], "a replay reached the handler"

    def broken():
        raise RuntimeError("database down")

    monkeypatch.setattr(conn, "SessionLocal", broken)
    other = json.dumps(_checkout("evt_mon_2", "u5"))
    assert client.post("/api/monetization/webhook/stripe", content=other, headers=headers).status_code == 503
    assert calls == ["checkout.session.completed"]


# ── a failed delivery must not be marked processed ───────────────────────────


def test_a_delivery_that_fails_while_processing_is_processed_on_retry(db, fake_stripe):
    bad = _checkout("evt_retry_1", "u6")
    bad["data"]["object"]["metadata"]["tier"] = "no-such-tier"  # raises inside processing
    payload = fake_stripe(bad)
    with pytest.raises(ValueError):
        SubscriptionManager().handle_stripe_webhook(payload, "sig")

    bad["data"]["object"]["metadata"]["tier"] = "professional"  # the retry can now succeed
    retry = SubscriptionManager().handle_stripe_webhook(payload, "sig")
    assert retry["status"] == "processed", "a failed delivery was recorded as processed and its retry skipped"


def test_the_monetization_endpoint_retries_a_delivery_whose_handler_failed(db, monkeypatch):
    import json

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from api import monetization as mon

    attempts: list[int] = []

    def flaky(event_type, data):
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("transient")
        return {"status": "success"}

    monkeypatch.setattr(mon.stripe_integration, "verify_webhook_signature", lambda body, sig: True)
    monkeypatch.setattr(mon.stripe_integration, "handle_webhook", flaky)
    app = FastAPI()
    app.include_router(mon.router)
    client = TestClient(app, raise_server_exceptions=False)
    body = json.dumps(_checkout("evt_mon_retry", "u7"))
    headers = {"stripe-signature": "t=1,v1=x", "content-type": "application/json"}

    assert client.post("/api/monetization/webhook/stripe", content=body, headers=headers).status_code == 500
    second = client.post("/api/monetization/webhook/stripe", content=body, headers=headers)
    assert second.status_code == 200 and second.json()["result"]["status"] == "success"
    assert len(attempts) == 2


def test_start_trial_reports_no_user_and_an_unavailable_database(db, monkeypatch):
    from monetization import durable_state
    import database.connection as conn

    assert durable_state.start_trial("nobody", 14) == ("no_user", None)

    def broken():
        raise RuntimeError("database down")

    monkeypatch.setattr(conn, "SessionLocal", broken)
    assert durable_state.start_trial("u9", 14) == ("unavailable", None)
    durable_state.release_stripe_event("evt_x", consumer="t", token="x")  # logs, never raises
