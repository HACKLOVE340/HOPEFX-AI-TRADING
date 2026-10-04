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
