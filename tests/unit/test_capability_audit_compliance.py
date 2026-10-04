"""Only committed capability audit writes are acknowledged as durable."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from ai.capabilities.audit import AuditUnavailable, InvocationAuditRecord, InvocationAuditWriter
from compliance.compliance_manager import ComplianceManager
from database.models import AuditLogEntry


def record():
    return InvocationAuditRecord(
        invocation_id="invocation-1",
        adapter_id="reviewed.lookup",
        adapter_version="1.0.0",
        operation="read",
        requester_id="operator-1",
        agent_id="agent-1",
        authorization="allowed",
        status="success",
        reason_code="completed",
        started_at=datetime(2026, 10, 4, tzinfo=UTC),
        finished_at=datetime(2026, 10, 4, tzinfo=UTC),
        arguments={"token": "sensitive-test-token", "email": "person@example.com"},
        approved_fields=frozenset({"token", "email"}),
    ).to_dict()


@pytest.fixture
def db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'audit.sqlite'}")
    AuditLogEntry.__table__.create(engine)
    factory = sessionmaker(engine)
    yield engine, factory
    engine.dispose()


def test_writer_acknowledges_only_after_record_is_readable_in_another_session(db):
    _, factory = db
    manager = ComplianceManager(factory)
    InvocationAuditWriter.from_compliance(manager).append(record())
    with factory() as session:
        row = session.scalar(select(AuditLogEntry))
        assert row.category == "AI_CAPABILITY"
        assert row.actor == "operator-1"
        assert row.action == "capability_invocation"
        payload = json.loads(row.data_json)
        assert payload["invocation_id"] == "invocation-1"
        assert payload["inputs"] == {"token": "[REDACTED]", "email": "[REDACTED]"}
        assert "sensitive-test-token" not in row.data_json
        assert "person@example.com" not in row.data_json


def test_no_database_never_counts_an_in_memory_entry_as_durable():
    writer = InvocationAuditWriter.from_compliance(ComplianceManager())
    with pytest.raises(AuditUnavailable):
        writer.append(record())


def test_commit_failure_is_refused_and_the_database_stays_empty(db, caplog):
    engine, factory = db

    class FailedCommit(Session):
        def commit(self):
            raise RuntimeError("database-password-must-not-be-logged")

    writer = InvocationAuditWriter.from_compliance(ComplianceManager(sessionmaker(engine, class_=FailedCommit)))
    with pytest.raises(AuditUnavailable) as error:
        writer.append(record())
    with factory() as session:
        assert session.scalar(select(AuditLogEntry)) is None
    assert "database-password" not in str(error.value)
    assert "database-password" not in caplog.text


def test_connection_failure_cannot_acknowledge_a_write():
    def unavailable():
        raise OSError("connection unavailable")

    writer = InvocationAuditWriter.from_compliance(ComplianceManager(unavailable))
    with pytest.raises(AuditUnavailable):
        writer.append(record())


def test_capability_records_share_the_existing_sequence_with_gateway_records(db):
    _, factory = db
    manager = ComplianceManager(factory)
    manager.log_ai_call({"operator": "operator-1", "prompt_sha256": "test"})
    InvocationAuditWriter.from_compliance(manager).append(record())
    with factory() as session:
        rows = session.scalars(select(AuditLogEntry).order_by(AuditLogEntry.id)).all()
        assert [row.sequence_number for row in rows] == [1, 2]
        assert [row.category for row in rows] == ["AI_GATEWAY", "AI_CAPABILITY"]
        assert rows[0].hash_chain != rows[1].hash_chain


def test_startup_factory_binds_the_acknowledged_compliance_writer(db):
    from core.startup_factories import init_capability_audit_writer

    _, factory = db
    writer = asyncio.run(init_capability_audit_writer(SimpleNamespace(compliance_manager=ComplianceManager(factory))))
    writer.append(record())
    with factory() as session:
        assert session.scalar(select(AuditLogEntry)).category == "AI_CAPABILITY"


def test_startup_without_compliance_has_no_usable_sink():
    from core.startup_factories import init_capability_audit_writer

    writer = asyncio.run(init_capability_audit_writer(SimpleNamespace(compliance_manager=None)))
    with pytest.raises(AuditUnavailable):
        writer.append(record())


def test_registered_startup_path_exposes_the_writer_on_application_state(db):
    from core.startup_factories import build_component_registry

    _, factory = db
    manager = ComplianceManager(factory)

    async def existing_compliance(state):
        return manager

    registry = build_component_registry(None, {})
    # Run the actual registered capability subgraph, with the already-built
    # compliance manager replacing unrelated database/bootstrap work.
    registry._components = {
        name: component
        for name, component in registry._components.items()
        if name in {"compliance_manager", "capability_audit_writer"}
    }
    registry._components["compliance_manager"].factory = existing_compliance
    registry._components["compliance_manager"].deps = []
    state = SimpleNamespace()
    asyncio.run(registry.start_all(state))
    state.capability_audit_writer.append(record())
    with factory() as session:
        assert session.scalar(select(AuditLogEntry)).category == "AI_CAPABILITY"


def test_failed_write_does_not_consume_sequence_or_change_chain_head(db):
    engine, factory = db

    class FailOnce(Session):
        fail_next = True

        def commit(self):
            if type(self).fail_next:
                type(self).fail_next = False
                raise RuntimeError("injected commit refusal")
            return super().commit()

    manager = ComplianceManager(sessionmaker(engine, class_=FailOnce))
    writer = InvocationAuditWriter.from_compliance(manager)
    with pytest.raises(AuditUnavailable):
        writer.append(record())
    assert manager._audit_log == []
    assert manager._sequence == 0
    assert manager._last_hash == "0" * 64
    writer.append(record())
    with factory() as session:
        rows = session.scalars(select(AuditLogEntry)).all()
        assert [row.sequence_number for row in rows] == [1]
        assert manager._last_hash == rows[0].hash_chain


def test_concurrent_calls_on_one_manager_serialize_through_commit(db):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event, Lock

    engine, factory = db
    first_entered, second_attempted, second_entered, release_first = (Event() for _ in range(4))
    entrance_lock = Lock()
    entrances = 0

    class ControlledSession(Session):
        def __enter__(self):
            nonlocal entrances
            with entrance_lock:
                entrances += 1
                number = entrances
            if number == 1:
                first_entered.set()
                assert release_first.wait(5), "first write was not released"
            else:
                second_entered.set()
            return super().__enter__()

    writer = InvocationAuditWriter.from_compliance(ComplianceManager(sessionmaker(engine, class_=ControlledSession)))

    def second_write():
        second_attempted.set()
        writer.append({**record(), "invocation_id": "invocation-2"})

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(writer.append, record())
        try:
            assert first_entered.wait(5)
            second = pool.submit(second_write)
            assert second_attempted.wait(5)
            overlapped = second_entered.wait(0.2)
        finally:
            release_first.set()
        first.result(timeout=5)
        second.result(timeout=5)
    assert not overlapped, "second database write entered before the first committed"
    with factory() as session:
        rows = session.scalars(select(AuditLogEntry).order_by(AuditLogEntry.id)).all()
        assert [row.sequence_number for row in rows] == [1, 2]
        assert len({row.hash_chain for row in rows}) == 2


def test_cleanup_failure_after_commit_refuses_but_preserves_persisted_head(db):
    engine, factory = db

    class FailCleanupOnce(Session):
        fail_next = True

        def __exit__(self, *args):
            super().__exit__(*args)
            if type(self).fail_next:
                type(self).fail_next = False
                raise RuntimeError("injected cleanup failure")

    manager = ComplianceManager(sessionmaker(engine, class_=FailCleanupOnce))
    writer = InvocationAuditWriter.from_compliance(manager)
    with pytest.raises(AuditUnavailable):
        writer.append(record())
    # A refused acknowledgement does not imply that commit was rolled back.
    with factory() as session:
        committed = session.scalar(select(AuditLogEntry))
        assert committed.sequence_number == 1
        assert manager._last_hash == committed.hash_chain
    writer.append({**record(), "invocation_id": "invocation-2"})
    with factory() as session:
        rows = session.scalars(select(AuditLogEntry).order_by(AuditLogEntry.id)).all()
        assert [row.sequence_number for row in rows] == [1, 2]
        assert manager._last_hash == rows[-1].hash_chain
