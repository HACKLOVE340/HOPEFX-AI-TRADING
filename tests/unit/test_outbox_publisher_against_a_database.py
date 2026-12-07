# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The transactional outbox, exercised against a real (SQLite) ``event_outbox`` table.

The other outbox tests drive ``OutboxPublisher`` through ``MagicMock`` sessions, which cannot
tell a correct claim/retry/dead-letter sequence from a wrong one. These tests use the real
``EventOutbox`` model and assert what is stored: status, attempt count, claim columns, error
text, and the envelope that reaches the publisher.

Pinned behaviour worth knowing (not changed here):

* A failed publish leaves the record in ``retry`` with its claim still set. ``publish_pending``
  only selects ``pending`` rows, so the only way a failed record is attempted again is
  ``reclaim_stale_claims`` releasing it. The dead-letter count is therefore reached by
  alternating the two.
* With no ``event_publisher`` configured (the module singleton ``outbox_publisher`` has none),
  ``publish_pending`` marks every record ``published`` although nothing was delivered.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.models import EventOutbox
from finance import outbox as outbox_module
from finance.outbox import OutboxError, OutboxPublisher


@pytest.fixture
def factory():
    engine = create_engine("sqlite://")
    EventOutbox.__table__.create(engine)
    maker = sessionmaker(bind=engine, expire_on_commit=False)
    yield maker
    engine.dispose()


def _write(publisher: OutboxPublisher, maker, event_type: str = "ledger_transaction_posted", agg: str = "txn-1", **kw):
    session = maker()
    try:
        event_id = publisher.write_event(session, event_type, agg, {"amount": "10.50"}, **kw)
        session.commit()
    finally:
        session.close()
    return event_id


def _row(maker, event_id: str) -> EventOutbox:
    session = maker()
    try:
        return session.query(EventOutbox).filter(EventOutbox.event_id == event_id).one()
    finally:
        session.close()


# ── write_event ─────────────────────────────────────────────────────────────


def test_write_event_stores_a_pending_record_holding_the_whole_envelope(factory):
    publisher = OutboxPublisher(session_factory=factory)
    event_id = _write(publisher, factory)

    row = _row(factory, event_id)
    assert (row.status, row.attempt_count) == ("pending", 0)
    assert (row.event_type, row.aggregate_id) == ("ledger_transaction_posted", "txn-1")
    assert row.published_at is None and row.claimed_by is None

    envelope = json.loads(row.payload_json)
    assert envelope["event_id"] == event_id
    assert envelope["payload"] == {"amount": "10.50"}  # carried as the string it was given, not a float
    assert envelope["schema_version"] == 1 and envelope["aggregate_version"] == 1
    assert envelope["producer"] == "hopefx"
    # With no correlation id the event is its own correlation root; no causation is invented.
    assert envelope["correlation_id"] == event_id and envelope["causation_id"] == ""
    assert envelope["trace_id"] == hashlib.sha256(event_id.encode()).hexdigest()[:16]


def test_write_event_keeps_caller_supplied_correlation_causation_and_producer(factory):
    publisher = OutboxPublisher(session_factory=factory)
    event_id = _write(publisher, factory, correlation_id="corr-9", causation_id="cause-3", producer="risk")

    envelope = json.loads(_row(factory, event_id).payload_json)
    assert (envelope["correlation_id"], envelope["causation_id"], envelope["producer"]) == ("corr-9", "cause-3", "risk")


def test_write_event_is_rolled_back_with_the_business_transaction(factory):
    publisher = OutboxPublisher(session_factory=factory)
    session = factory()
    publisher.write_event(session, "x", "agg", {})
    session.rollback()
    session.close()

    check = factory()
    try:
        assert check.query(EventOutbox).count() == 0
    finally:
        check.close()


def test_write_event_wraps_a_session_failure_in_outbox_error(factory):
    class _BrokenSession:
        def add(self, _record):
            raise RuntimeError("disk full")

    with pytest.raises(OutboxError, match="Failed to write outbox event: disk full"):
        OutboxPublisher(session_factory=factory).write_event(_BrokenSession(), "x", "agg", {})


def test_the_default_session_comes_from_the_database_connection_module(factory, monkeypatch):
    from database import connection

    monkeypatch.setattr(connection, "SessionLocal", factory)
    publisher = OutboxPublisher()  # no session_factory
    session = publisher._session()
    try:
        assert session.bind is factory.kw["bind"]
    finally:
        session.close()


# ── publish_pending ─────────────────────────────────────────────────────────


def test_publish_pending_delivers_each_envelope_and_marks_it_published(factory):
    delivered = []
    publisher = OutboxPublisher(session_factory=factory, event_publisher=delivered.append)
    first = _write(publisher, factory, agg="a")
    second = _write(publisher, factory, agg="b")

    summary = publisher.publish_pending()

    assert (summary["published"], summary["failed"], summary["dead_lettered"], summary["total_processed"]) == (
        2,
        0,
        0,
        2,
    )
    assert summary["worker_id"].startswith("outbox-worker-")
    assert {e["event_id"] for e in delivered} == {first, second}
    for event_id in (first, second):
        row = _row(factory, event_id)
        assert row.status == "published" and row.attempt_count == 1
        assert row.published_at is not None
        assert row.claimed_by is None and row.claimed_at is None  # the claim is released on success


def test_publish_pending_does_not_redeliver_a_published_record(factory):
    delivered = []
    publisher = OutboxPublisher(session_factory=factory, event_publisher=delivered.append)
    _write(publisher, factory)
    publisher.publish_pending()

    again = publisher.publish_pending()

    assert again["total_processed"] == 0 and len(delivered) == 1


def test_publish_pending_respects_the_limit_oldest_first(factory):
    delivered = []
    publisher = OutboxPublisher(session_factory=factory, event_publisher=delivered.append)
    ids = [_write(publisher, factory, agg=f"agg-{n}") for n in range(3)]
    # Make creation order unambiguous regardless of clock resolution.
    session = factory()
    base = datetime(2026, 1, 1, tzinfo=UTC)
    for n, event_id in enumerate(ids):
        session.query(EventOutbox).filter(EventOutbox.event_id == event_id).update(
            {"created_at": base + timedelta(minutes=n)}
        )
    session.commit()
    session.close()

    summary = publisher.publish_pending(limit=2)

    assert summary["total_processed"] == 2
    assert [e["event_id"] for e in delivered] == ids[:2]
    assert _row(factory, ids[2]).status == "pending"


def test_a_failed_publish_stays_claimed_in_retry_with_the_error_recorded(factory):
    def _refuse(_envelope):
        raise ConnectionError("bus down")

    publisher = OutboxPublisher(session_factory=factory, event_publisher=_refuse)
    event_id = _write(publisher, factory)

    summary = publisher.publish_pending()

    assert (summary["published"], summary["failed"], summary["dead_lettered"]) == (0, 1, 0)
    row = _row(factory, event_id)
    assert (row.status, row.attempt_count) == ("retry", 1)
    assert json.loads(row.error_json) == {"error": "bus down"}
    assert row.claimed_by == summary["worker_id"] and row.claimed_at is not None
    # A record in `retry` is not selected again by publish_pending: only reclaiming releases it.
    assert publisher.publish_pending()["total_processed"] == 0


def test_a_record_that_keeps_failing_is_dead_lettered_on_the_fifth_attempt(factory):
    def _refuse(_envelope):
        raise ConnectionError("bus down")

    publisher = OutboxPublisher(session_factory=factory, event_publisher=_refuse)
    event_id = _write(publisher, factory)

    for attempt in range(1, outbox_module._MAX_PUBLISH_ATTEMPTS):
        assert publisher.publish_pending()["failed"] == 1
        assert publisher.reclaim_stale_claims(ttl_seconds=0) == 1
        assert _row(factory, event_id).attempt_count == attempt

    last = publisher.publish_pending()

    assert (last["failed"], last["dead_lettered"]) == (0, 1)
    row = _row(factory, event_id)
    assert (row.status, row.attempt_count) == ("dead_letter", outbox_module._MAX_PUBLISH_ATTEMPTS)
    assert json.loads(row.error_json) == {"error": "bus down"}
    assert row.claimed_by is None and row.claimed_at is None
    # Dead-lettered records are never reclaimed or republished by themselves.
    assert publisher.reclaim_stale_claims(ttl_seconds=0) == 0
    assert publisher.publish_pending()["total_processed"] == 0


def test_without_an_event_publisher_records_are_marked_published_though_nothing_was_delivered(factory):
    # Pins current behaviour of the module singleton's configuration (event_publisher=None).
    assert outbox_module.outbox_publisher._event_publisher is None
    publisher = OutboxPublisher(session_factory=factory)
    event_id = _write(publisher, factory)

    summary = publisher.publish_pending()

    assert summary["published"] == 1
    assert _row(factory, event_id).status == "published"


def test_publish_pending_wraps_a_storage_failure_and_rolls_back(factory):
    calls = []

    class _BrokenSession:
        def query(self, *_a, **_k):
            raise RuntimeError("connection lost")

        def rollback(self):
            calls.append("rollback")

        def close(self):
            calls.append("close")

    publisher = OutboxPublisher(session_factory=_BrokenSession)

    with pytest.raises(OutboxError, match="Failed to publish pending events: connection lost"):
        publisher.publish_pending()
    assert calls == ["rollback", "close"]


# ── reclaim_stale_claims ────────────────────────────────────────────────────


def test_reclaim_releases_only_claims_older_than_the_ttl(factory):
    publisher = OutboxPublisher(session_factory=factory, event_publisher=lambda _e: (_ for _ in ()).throw(OSError("x")))
    stale = _write(publisher, factory, agg="stale")
    fresh = _write(publisher, factory, agg="fresh")
    publisher.publish_pending()  # both now `retry`, claimed just now
    session = factory()
    session.query(EventOutbox).filter(EventOutbox.event_id == stale).update(
        {"claimed_at": datetime.now(UTC) - timedelta(seconds=600)}
    )
    session.commit()
    session.close()

    assert publisher.reclaim_stale_claims(ttl_seconds=120) == 1

    released = _row(factory, stale)
    assert (released.status, released.claimed_by, released.claimed_at) == ("pending", None, None)
    assert released.attempt_count == 1  # the failed attempt is still on record
    assert _row(factory, fresh).status == "retry"


def test_reclaim_wraps_a_storage_failure_and_rolls_back():
    calls = []

    class _BrokenSession:
        def query(self, *_a, **_k):
            raise RuntimeError("connection lost")

        def rollback(self):
            calls.append("rollback")

        def close(self):
            calls.append("close")

    with pytest.raises(OutboxError, match="Failed to reclaim stale claims: connection lost"):
        OutboxPublisher(session_factory=_BrokenSession).reclaim_stale_claims()
    assert calls == ["rollback", "close"]


# ── dead letters ────────────────────────────────────────────────────────────


def _dead_letter(publisher: OutboxPublisher, maker, event_id: str) -> None:
    session = maker()
    session.query(EventOutbox).filter(EventOutbox.event_id == event_id).update(
        {"status": "dead_letter", "attempt_count": 5, "error_json": json.dumps({"error": "boom"})}
    )
    session.commit()
    session.close()


def test_get_dead_letters_lists_only_dead_letters_newest_first_with_decoded_fields(factory):
    publisher = OutboxPublisher(session_factory=factory)
    old = _write(publisher, factory, agg="old")
    new = _write(publisher, factory, agg="new")
    live = _write(publisher, factory, agg="live")
    session = factory()
    base = datetime(2026, 1, 1, tzinfo=UTC)
    session.query(EventOutbox).filter(EventOutbox.event_id == old).update({"created_at": base})
    session.query(EventOutbox).filter(EventOutbox.event_id == new).update({"created_at": base + timedelta(hours=1)})
    session.commit()
    session.close()
    _dead_letter(publisher, factory, old)
    _dead_letter(publisher, factory, new)

    letters = publisher.get_dead_letters()

    assert [d["event_id"] for d in letters] == [new, old]
    assert live not in {d["event_id"] for d in letters}
    first = letters[0]
    assert first["error"] == {"error": "boom"} and first["attempt_count"] == 5
    assert first["aggregate_id"] == "new" and first["payload"]["event_id"] == new
    assert [d["event_id"] for d in publisher.get_dead_letters(limit=1)] == [new]


def test_a_dead_letter_without_an_error_reports_none(factory):
    publisher = OutboxPublisher(session_factory=factory)
    event_id = _write(publisher, factory)
    session = factory()
    session.query(EventOutbox).filter(EventOutbox.event_id == event_id).update({"status": "dead_letter"})
    session.commit()
    session.close()

    assert publisher.get_dead_letters()[0]["error"] is None


def test_retry_dead_letter_resets_it_to_pending_and_it_is_delivered(factory):
    delivered = []
    publisher = OutboxPublisher(session_factory=factory, event_publisher=delivered.append)
    event_id = _write(publisher, factory)
    _dead_letter(publisher, factory, event_id)

    assert publisher.retry_dead_letter(event_id) is True

    row = _row(factory, event_id)
    assert (row.status, row.attempt_count, row.error_json) == ("pending", 0, None)
    assert publisher.publish_pending()["published"] == 1
    assert [e["event_id"] for e in delivered] == [event_id]


def test_retry_dead_letter_refuses_an_unknown_id_and_a_record_that_is_not_dead(factory):
    publisher = OutboxPublisher(session_factory=factory)
    live = _write(publisher, factory)

    assert publisher.retry_dead_letter("no-such-event") is False
    assert publisher.retry_dead_letter(live) is False
    assert _row(factory, live).status == "pending"  # untouched


def test_retry_dead_letter_wraps_a_storage_failure_and_rolls_back():
    calls = []

    class _BrokenSession:
        def query(self, *_a, **_k):
            raise RuntimeError("connection lost")

        def rollback(self):
            calls.append("rollback")

        def close(self):
            calls.append("close")

    with pytest.raises(OutboxError, match="Failed to retry dead letter: connection lost"):
        OutboxPublisher(session_factory=_BrokenSession).retry_dead_letter("evt")
    assert calls == ["rollback", "close"]
