from __future__ import annotations

from typing import Any

import pytest

from ai.capabilities.audit import InvocationAuditWriter
from ai.capabilities.broker import BrokerRefused
from ai.capabilities.contracts import InvokeRequest
from ai.capabilities.status import ExecutionClass

from tests.unit.test_capability_execution_classes import _broker, _context


def test_high_impact_invocation_is_audited_before_the_fail_closed_refusal() -> None:
    broker, adapter = _broker(ExecutionClass.HIGH_IMPACT)
    request = InvokeRequest(operation="lookup", arguments={"section": "purpose"})
    context = _context(confirmed=True, scope="lab:gold-sim", unattended=False)
    records: list[dict[str, Any]] = []

    def sink(entry: dict[str, Any]) -> bool:
        records.append(entry)
        return True

    writer = InvocationAuditWriter(sink=sink)

    with pytest.raises(BrokerRefused, match="high_impact_unavailable"):
        broker.invoke_audited_enveloped(
            "reference.ahmia",
            request,
            context=context,
            agent_id="agent-1",
            audit_writer=writer,
        )

    assert adapter.health_calls == adapter.invoke_calls == 0
    assert [record["status"] for record in records] == ["started", "refused"]
    assert records[0]["authorization"] == "not_checked"
    assert records[1]["authorization"] == "denied"
    assert records[0]["binding_hash"]
    assert records[0]["binding_hash"] == records[1]["binding_hash"]


def test_high_impact_compatibility_path_cannot_bypass_audit() -> None:
    broker, adapter = _broker(ExecutionClass.HIGH_IMPACT)
    with pytest.raises(BrokerRefused, match="high_impact_unavailable"):
        broker.invoke(
            "reference.ahmia",
            InvokeRequest(operation="lookup", arguments={"section": "purpose"}),
            context=_context(confirmed=True, scope="lab:gold-sim", unattended=False),
        )
    assert adapter.health_calls == adapter.invoke_calls == 0
