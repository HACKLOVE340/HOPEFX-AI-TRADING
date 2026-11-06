"""Broker results require acknowledged, redacted attempt and outcome audits."""

from __future__ import annotations

import json

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from ai.capabilities.audit import InvocationAuditWriter
from ai.capabilities.broker import BrokerRefused
from ai.capabilities.contracts import InvokeRequest
from compliance.compliance_manager import ComplianceManager
from database.models import AuditLogEntry
from tests.unit.test_capability_adapter_broker import DenyPolicy, _broker, _context


def invoke(broker, writer, arguments=None):
    return broker.invoke_audited_enveloped(
        "reference.ahmia",
        InvokeRequest(operation="lookup", arguments=arguments or {"section": "purpose"}),
        context=_context(),
        agent_id="agent-1",
        audit_writer=writer,
    )


def test_absent_audit_sink_refuses_before_any_provider_callback():
    broker, adapter = _broker()
    with pytest.raises(BrokerRefused, match="audit_unavailable"):
        invoke(broker, InvocationAuditWriter())
    assert adapter.health_calls == adapter.invoke_calls == 0


def test_attempt_is_durable_before_provider_and_outcome_is_durable_before_return(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'broker-audit.sqlite'}")
    AuditLogEntry.__table__.create(engine)
    factory = sessionmaker(engine)
    writer = InvocationAuditWriter.from_compliance(ComplianceManager(factory))
    broker, adapter = _broker()
    actual_health = adapter.health

    def health(request):
        with factory() as session:
            payload = json.loads(session.scalar(select(AuditLogEntry)).data_json)
            assert payload["status"] == "started"
            assert payload["authorization"] == "not_checked"
        return actual_health(request)

    adapter.health = health
    try:
        assert invoke(broker, writer, {"section": "PRIVATEVALUE"}).ok is True
        with factory() as session:
            rows = session.scalars(select(AuditLogEntry).order_by(AuditLogEntry.id)).all()
            payloads = [json.loads(row.data_json) for row in rows]
            assert [row.sequence_number for row in rows] == [1, 2]
            assert [payload["status"] for payload in payloads] == ["started", "success"]
            assert payloads[1]["authorization"] == "allowed"
            assert payloads[0]["invocation_id"] == payloads[1]["invocation_id"]
            assert all("PRIVATEVALUE" not in row.data_json for row in rows)
    finally:
        engine.dispose()


def test_policy_refusal_is_audited_without_provider_work():
    rows = []
    writer = InvocationAuditWriter(sink=lambda entry: rows.append(entry) or True)
    broker, adapter = _broker(policy=DenyPolicy())
    with pytest.raises(BrokerRefused, match="policy_denied"):
        invoke(broker, writer)
    assert adapter.health_calls == adapter.invoke_calls == 0
    assert rows[-1]["authorization"] == "denied"
    assert rows[-1]["status"] == "refused"
    assert rows[-1]["reason_code"] == "policy_denied"


def test_outcome_audit_failure_withholds_result_and_reports_possible_execution():
    calls = []

    def sink(entry):
        calls.append(entry)
        return len(calls) == 1

    broker, adapter = _broker()
    with pytest.raises(BrokerRefused, match="audit_unavailable") as error:
        invoke(broker, InvocationAuditWriter(sink=sink))
    assert adapter.invoke_calls == 1
    assert "may have" in str(error.value)
    assert calls[-1]["status"] == "success"


def test_schema_refusal_discards_unreviewed_keys_and_values():
    rows = []
    broker, adapter = _broker()
    with pytest.raises(BrokerRefused, match="schema_invalid"):
        invoke(
            broker,
            InvocationAuditWriter(sink=lambda entry: rows.append(entry) or True),
            {"section": "PRIVATEVALUE", "unreviewed_fixture": "PRIVATEVALUE"},
        )
    assert adapter.health_calls == adapter.invoke_calls == 0
    assert "unreviewed_fixture" not in json.dumps(rows)
    assert "PRIVATEVALUE" not in json.dumps(rows)
    assert rows[-1]["authorization"] == "not_checked"


def test_health_error_records_allowed_authorization_and_scrubbed_reason():
    rows = []
    broker, adapter = _broker()

    def fail(request):
        raise RuntimeError("PRIVATEVALUE")

    adapter.health = fail
    with pytest.raises(BrokerRefused, match="health_error"):
        invoke(broker, InvocationAuditWriter(sink=lambda entry: rows.append(entry) or True))
    assert rows[-1]["authorization"] == "allowed"
    assert rows[-1]["status"] == "refused"
    assert "PRIVATEVALUE" not in json.dumps(rows)


def test_invalid_audit_clock_refuses_before_provider_work():
    broker, adapter = _broker(clock=lambda: None)
    with pytest.raises(BrokerRefused, match="audit_unavailable"):
        invoke(broker, InvocationAuditWriter(sink=lambda entry: True))
    assert adapter.health_calls == adapter.invoke_calls == 0


def test_policy_exception_has_error_authorization_without_retaining_exception_text():
    rows = []

    class BrokenPolicy:
        def review(self, context, description, request):
            raise RuntimeError("PRIVATEVALUE")

    broker, adapter = _broker(policy=BrokenPolicy())
    with pytest.raises(BrokerRefused, match="policy_error"):
        invoke(broker, InvocationAuditWriter(sink=lambda entry: rows.append(entry) or True))
    assert rows[-1]["authorization"] == "error"
    assert "PRIVATEVALUE" not in json.dumps(rows)
    assert adapter.health_calls == adapter.invoke_calls == 0


def test_unknown_adapter_audits_unknown_version_and_discards_all_argument_keys():
    rows = []
    broker, adapter = _broker()
    with pytest.raises(BrokerRefused, match="unknown_adapter"):
        broker.invoke_audited_enveloped(
            "reference.missing",
            InvokeRequest(operation="lookup", arguments={"unreviewed_fixture": "PRIVATEVALUE"}),
            context=_context(),
            agent_id="agent-1",
            audit_writer=InvocationAuditWriter(sink=lambda entry: rows.append(entry) or True),
        )
    assert rows[-1]["adapter_version"] is None
    assert rows[-1]["inputs"] == {}
    assert "unreviewed_fixture" not in json.dumps(rows)
    assert "PRIVATEVALUE" not in json.dumps(rows)
    assert adapter.health_calls == adapter.invoke_calls == 0


def test_unexpected_broker_failure_records_the_actual_safe_error_class():
    rows = []

    class InvalidPolicy:
        def review(self, context, description, request):
            return None

    broker, adapter = _broker(policy=InvalidPolicy())
    with pytest.raises(BrokerRefused, match="broker_error"):
        invoke(broker, InvocationAuditWriter(sink=lambda entry: rows.append(entry) or True))
    assert rows[-1]["status"] == "failed"
    assert rows[-1]["error_class"] == "AttributeError"
    assert adapter.health_calls == adapter.invoke_calls == 0


def test_unscoped_binding_cannot_equal_any_real_scope():
    """An unscoped invocation must not share an authority binding with a scoped one.

    The sentinel is used only when no scope is active. If the scope pattern could
    produce it, an unscoped call and a call under a real scope of that name would
    bind the same authority.
    """
    import re

    from ai.capabilities.broker import UNSCOPED_BINDING
    from ai.capabilities.broker import BrokerContext

    scope_pattern = re.compile(r"[A-Za-z][A-Za-z0-9_.:-]{0,127}")
    assert scope_pattern.fullmatch(UNSCOPED_BINDING) is None
    assert BrokerContext(requester="r", context_id="c", allowed_actions=frozenset()).active_scope == ""
