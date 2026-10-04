"""Legacy audit attempts survive database failures without joining the durable chain."""

from __future__ import annotations

from contextlib import contextmanager

import pytest
from database.models import AuditLogEntry
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker

from compliance.compliance_manager import ComplianceManager


@pytest.fixture
def db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'audit-fallback.sqlite'}")
    AuditLogEntry.__table__.create(engine)
    factory = sessionmaker(engine)
    yield engine, factory
    engine.dispose()


def assert_unconfirmed(entry, category):
    assert entry["category"] == category
    assert entry["persistence"] == "unconfirmed"
    assert entry["sequence_number"] is None
    assert entry["hash_chain"] is None


def test_trade_add_failure_is_retained_outside_the_durable_chain(db):
    engine, factory = db

    class AddFailure(Session):
        def add(self, instance, _warn=True):
            raise RuntimeError("injected audit add failure")

    manager = ComplianceManager(sessionmaker(engine, class_=AddFailure))
    manager.log_trade("operator-1", {"symbol": "XAUUSD"})

    with factory() as session:
        assert session.scalar(select(AuditLogEntry)) is None
    rows = manager.get_audit_log()
    assert len(rows) == 1
    assert_unconfirmed(rows[0], "ORDER")
    assert manager._sequence == 0
    assert manager._last_hash == "0" * 64


def test_gateway_commit_failure_is_retained_outside_the_durable_chain(db):
    engine, factory = db

    class CommitFailure(Session):
        def commit(self):
            raise RuntimeError("injected audit commit failure")

    manager = ComplianceManager(sessionmaker(engine, class_=CommitFailure))
    manager.log_ai_call({"operator": "operator-1", "prompt_sha256": "abc"})

    with factory() as session:
        assert session.scalar(select(AuditLogEntry)) is None
    rows = manager.get_audit_log()
    assert len(rows) == 1
    assert_unconfirmed(rows[0], "AI_GATEWAY")


def test_kyc_connection_failure_retains_the_audit_attempt(db):
    engine, _ = db

    engine.dispose()

    @event.listens_for(engine, "do_connect")
    def fail_connection(dialect, connection_record, connection_arguments, connection_parameters):
        raise OSError("injected SQLite connection failure")

    manager = ComplianceManager(sessionmaker(engine))
    submitted = manager.submit_kyc("user-1", "passport")

    assert submitted["status"] == "pending"
    rows = manager.get_audit_log()
    assert len(rows) == 1
    assert_unconfirmed(rows[0], "KYC")


def test_capability_failure_is_not_retained_as_a_legacy_attempt(db):
    engine, _ = db

    class CommitFailure(Session):
        def commit(self):
            raise RuntimeError("injected capability commit failure")

    manager = ComplianceManager(sessionmaker(engine, class_=CommitFailure))
    assert manager.log_capability_invocation({"requester_id": "operator-1"}) is False
    assert manager.get_audit_log() == []


def test_failed_attempt_does_not_advance_the_next_durable_sequence(db):
    engine, factory = db

    class FailCommitOnce(Session):
        fail_next = True

        def commit(self):
            if type(self).fail_next:
                type(self).fail_next = False
                raise RuntimeError("injected first commit failure")
            return super().commit()

    manager = ComplianceManager(sessionmaker(engine, class_=FailCommitOnce))
    manager.log_ai_call({"operator": "operator-1"})
    manager.log_trade("operator-1", {"symbol": "XAUUSD"})

    with factory() as session:
        durable = session.scalars(select(AuditLogEntry)).all()
        assert [row.sequence_number for row in durable] == [1]
        assert [row.category for row in durable] == ["ORDER"]
    rows = manager.get_audit_log()
    assert [row["category"] for row in rows] == ["AI_GATEWAY", "ORDER"]
    assert_unconfirmed(rows[0], "AI_GATEWAY")
    assert rows[1]["sequence_number"] == 1
    assert rows[1]["hash_chain"] is not None
    assert [row["category"] for row in manager.get_audit_log(limit=1)] == ["ORDER"]


def test_healthy_and_fallback_reads_honor_limit_with_unconfirmed_attempts(db):
    engine, _ = db

    class AddFailure(Session):
        def add(self, instance, _warn=True):
            raise RuntimeError("injected audit add failure")

    manager = ComplianceManager(sessionmaker(engine, class_=AddFailure))
    for symbol in ("XAUUSD", "EURUSD", "GBPUSD"):
        manager.log_trade("operator-1", {"symbol": symbol})
    assert [row["data"]["symbol"] for row in manager.get_audit_log(limit=2)] == [
        "EURUSD",
        "GBPUSD",
    ]

    def unavailable():
        raise OSError("injected fallback read failure")

    manager.set_session_factory(unavailable)
    assert [row["data"]["symbol"] for row in manager.get_audit_log(limit=1)] == ["GBPUSD"]


def test_cleanup_failure_after_known_commit_does_not_add_an_unconfirmed_duplicate(db):
    _, factory = db

    @contextmanager
    def cleanup_failure_factory():
        with factory() as session:
            yield session
        raise OSError("injected cleanup failure")

    manager = ComplianceManager(cleanup_failure_factory)
    manager.log_trade("operator-1", {"symbol": "XAUUSD"})

    rows = manager.get_audit_log()
    assert len(rows) == 1
    assert rows[0]["category"] == "ORDER"
    assert rows[0]["sequence_number"] == 1
    assert "persistence" not in rows[0]


def test_lost_commit_response_is_retained_as_possibly_duplicate_unconfirmed_attempt(db):
    engine, factory = db

    class LostCommitResponse(Session):
        def commit(self):
            super().commit()
            raise OSError("injected lost commit response")

    manager = ComplianceManager(sessionmaker(engine, class_=LostCommitResponse))
    manager.log_ai_call({"operator": "operator-1"})

    with factory() as session:
        assert session.scalar(select(AuditLogEntry)).category == "AI_GATEWAY"
    rows = manager.get_audit_log()
    assert len(rows) == 2
    assert rows[0]["sequence_number"] == 1
    assert_unconfirmed(rows[1], "AI_GATEWAY")


def test_memory_only_history_survives_the_first_database_commit(db):
    _, factory = db
    manager = ComplianceManager()
    manager.log_ai_call({"operator": "operator-1"})
    manager.submit_kyc("user-1", "passport")
    manager.log_trade("operator-1", {"symbol": "XAUUSD", "source": "memory"})
    assert len(manager.get_audit_log()) == 3
    manager.set_session_factory(factory)
    manager.log_trade("operator-1", {"symbol": "XAUUSD", "source": "database"})
    rows = manager.get_audit_log()
    assert [row["category"] for row in rows] == ["AI_GATEWAY", "KYC", "ORDER", "ORDER"]
    for row in rows[:3]:
        assert row["persistence"] == "memory_only"
        assert row["sequence_number"] is None
        assert row["hash_chain"] is None
    with factory() as session:
        stored = session.scalars(select(AuditLogEntry)).all()
        assert [row.sequence_number for row in stored] == [1]
    assert rows[-1]["sequence_number"] == 1


def test_wiring_storage_keeps_memory_history_visible_before_any_commit(db):
    _, factory = db
    manager = ComplianceManager()
    manager.log_ai_call({"operator": "operator-1"})
    manager.set_session_factory(factory)
    rows = manager.get_audit_log()
    assert len(rows) == 1
    assert rows[0]["category"] == "AI_GATEWAY"
    assert rows[0]["persistence"] == "memory_only"
    assert rows[0]["sequence_number"] is None
    with factory() as session:
        assert session.scalar(select(AuditLogEntry)) is None
