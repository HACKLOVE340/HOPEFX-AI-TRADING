"""The audit head has to come from the store, not from this process's counter.

`sink_health()` reported `process_sequence`, a counter that resets with the
process. A reader who took it for the audit head would conclude, after a restart,
that the trail was short — and that a record which is missing had never been
written. The dossier called the counters what they are; this adds the number the
compliance store actually holds, and reports `None` with the reason when it cannot
be read, because an unreadable head is not a head of zero.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from ai.gateway import audit
from database.models import AuditLogEntry

pytestmark = pytest.mark.unit


@pytest.fixture()
def audit_log(monkeypatch):
    """A real `audit_log` table, wired where `_read_durable_head` looks."""
    engine = create_engine("sqlite:///:memory:", future=True)
    AuditLogEntry.__table__.create(engine)
    factory = sessionmaker(bind=engine, future=True, expire_on_commit=False)
    monkeypatch.setattr("database.connection.SessionLocal", factory, raising=False)
    yield factory
    audit.reset_for_testing() if hasattr(audit, "reset_for_testing") else None


def _insert(factory, sequences: list[int]) -> None:
    with factory() as session:
        for sequence in sequences:
            session.add(
                AuditLogEntry(
                    sequence_number=sequence,
                    level="INFO",
                    category="SYSTEM",
                    actor="pytest",
                    action="test.write",
                    hash_chain="0" * 64,
                )
            )
        session.commit()


def test_the_head_is_the_highest_committed_sequence(audit_log):
    _insert(audit_log, [1, 2, 7])

    health = audit.sink_health()
    assert health["durable_head"] == 7
    assert health["durable_head_error"] == ""


def test_an_empty_log_is_a_head_of_zero_not_an_absence(audit_log):
    """Zero rows is a measured zero: the table exists and holds nothing."""
    health = audit.sink_health()
    assert health["durable_head"] == 0
    assert health["durable_head_error"] == ""


def test_an_unreadable_store_is_none_not_zero(monkeypatch):
    class _Broken:
        def __call__(self, *_args, **_kwargs):
            raise RuntimeError("database is down")

    monkeypatch.setattr("database.connection.SessionLocal", _Broken(), raising=False)

    health = audit.sink_health()
    assert health["durable_head"] is None, "an unreadable head was reported as a number"
    assert "database is down" in health["durable_head_error"]


def test_the_process_counter_and_the_durable_head_are_reported_separately(audit_log):
    """A restart resets one and must not touch the other."""
    _insert(audit_log, [1, 2, 3])
    before = audit.sink_health()

    # What a restart does to this module: the counters go back to zero.
    audit._WRITE_ATTEMPTS = 0

    after = audit.sink_health()
    assert after["process_sequence"] == 0
    assert after["durable_head"] == before["durable_head"] == 3
