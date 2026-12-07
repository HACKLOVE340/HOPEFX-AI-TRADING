"""A TOTP step is single-use across API workers, not once per worker process.

Greptile P2 on PR 420: ``auth/totp_replay.py`` kept its ledger in a process-local
dict, so a code accepted by one uvicorn worker was accepted again by another.
The ledger now also records each (user, step) in the database, whose primary key
is the guard, so every worker shares it. A worker is simulated here by clearing
the in-process dict while keeping the database.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from auth import totp_replay
from database.user_models import TotpUsedStep


@pytest.fixture
def shared_db(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    TotpUsedStep.__table__.create(engine)
    factory = sessionmaker(bind=engine)
    import database.connection as conn

    monkeypatch.setattr(conn, "SessionLocal", factory)
    totp_replay.reset_for_tests()
    yield factory
    totp_replay.reset_for_tests()


def _another_worker() -> None:
    """A second worker process has an empty in-process dict but the same database."""
    with totp_replay._lock:
        totp_replay._claimed.clear()


def test_a_step_used_on_one_worker_is_refused_on_another(shared_db):
    assert totp_replay.claim("u1", 100, 100) is True
    _another_worker()
    assert totp_replay.claim("u1", 100, 100) is False, "the same code was accepted by a second worker"


def test_the_ledger_is_still_per_user_and_per_step(shared_db):
    assert totp_replay.claim("u1", 100, 100) is True
    _another_worker()
    assert totp_replay.claim("u2", 100, 100) is True
    assert totp_replay.claim("u1", 101, 101) is True


def test_a_database_that_cannot_record_the_step_refuses_the_code(shared_db, monkeypatch):
    """A security control that cannot record its decision must not accept (fail closed)."""
    import database.connection as conn

    def broken():
        raise RuntimeError("database down")

    monkeypatch.setattr(conn, "SessionLocal", broken)
    assert totp_replay.claim("u1", 100, 100) is False


def test_old_steps_are_pruned_from_the_database(shared_db):
    assert totp_replay.claim("u1", 100, 100) is True
    assert totp_replay.claim("u1", 200, 200) is True
    s = shared_db()
    try:
        steps = sorted(r.step for r in s.query(TotpUsedStep).all())
    finally:
        s.close()
    assert steps == [200]


def test_a_failed_database_write_does_not_burn_a_valid_code(shared_db, monkeypatch):
    """Greptile P2: the step was cached as spent before the database accepted it, so a
    brief database error made every retry of the same still-valid code fail even after
    the database recovered."""
    import database.connection as conn

    good = conn.SessionLocal

    def broken():
        raise RuntimeError("database down")

    monkeypatch.setattr(conn, "SessionLocal", broken)
    assert totp_replay.claim("u1", 100, 100) is False  # refused while the database is down
    monkeypatch.setattr(conn, "SessionLocal", good)
    assert totp_replay.claim("u1", 100, 100) is True, "a valid code stayed refused after the database recovered"
    assert totp_replay.claim("u1", 100, 100) is False  # and is single-use once recorded
