# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""An invocation audit record carries metadata, never raw arguments."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest


def _record(**overrides):
    from ai.capabilities.audit import InvocationAuditRecord

    now = datetime(2026, 10, 4, tzinfo=UTC)
    values = {
        "invocation_id": "invocation-1",
        "adapter_id": "reference.ahmia",
        "adapter_version": "1.0.0",
        "operation": "lookup",
        "requester_id": "operator-1",
        "agent_id": "agent-1",
        "authorization": "denied",
        "status": "refused",
        "reason_code": "action_out_of_scope",
        "started_at": now,
        "finished_at": now + timedelta(seconds=1),
        "arguments": {"token": "secret-token"},
        "approved_fields": frozenset({"token"}),
    }
    values.update(overrides)
    return InvocationAuditRecord(**values)


def test_record_contains_identity_and_outcome_without_retaining_raw_inputs():
    record = _record()
    payload = record.to_dict()
    assert payload["adapter_version"] == "1.0.0"
    assert payload["requester_id"] == "operator-1"
    assert payload["agent_id"] == "agent-1"
    assert payload["authorization"] == "denied"
    assert payload["status"] == "refused"
    assert payload["inputs"] == {"token": "[REDACTED]"}
    assert "secret-token" not in json.dumps(payload)
    assert "secret-token" not in repr(record)
    assert "arguments" not in vars(record)


def test_missing_adapter_version_stays_unknown():
    assert _record(adapter_version=None).to_dict()["adapter_version"] is None


@pytest.mark.parametrize(
    "overrides",
    [
        {"authorization": "probably_allowed"},
        {"status": "maybe_success"},
        {"error_class": "Error: secret-token"},
        {"requester_id": "someone@example.com"},
        {"finished_at": datetime(2026, 10, 3, tzinfo=UTC)},
    ],
)
def test_invalid_or_sensitive_metadata_is_refused(overrides):
    with pytest.raises((ValueError, TypeError)):
        _record(**overrides)


def test_audit_record_serialization_does_not_share_mutable_inputs():
    record = _record()
    exported = record.to_dict()
    exported["inputs"]["token"] = "modified"
    assert record.to_dict()["inputs"]["token"] == "[REDACTED]"


def test_writer_refuses_raw_mapping_before_sink_receives_sensitive_inputs():
    from ai.capabilities.audit import AuditUnavailable, InvocationAuditWriter

    received = []
    writer = InvocationAuditWriter(sink=lambda entry: received.append(entry) or True)
    with pytest.raises(AuditUnavailable):
        writer.append({"invocation_id": "invocation-1", "inputs": {"token": "FAKETOKENNOTASECRET"}})
    assert received == []


def test_writer_serializes_a_validated_record_with_redacted_inputs():
    from ai.capabilities.audit import InvocationAuditWriter

    received = []
    InvocationAuditWriter(sink=lambda entry: received.append(entry) or True).append(_record())
    assert received[0]["inputs"] == {"token": "[REDACTED]"}
    assert "secret-token" not in json.dumps(received)


def test_record_subclass_cannot_override_serialization_to_bypass_redaction():
    from dataclasses import fields
    from ai.capabilities.audit import AuditUnavailable, InvocationAuditRecord, InvocationAuditWriter

    class UnsafeRecord(InvocationAuditRecord):
        def to_dict(self):
            return {"inputs": {"token": "FAKETOKENNOTASECRET"}}

    safe = _record()
    metadata = {field.name: getattr(safe, field.name) for field in fields(safe) if field.init}
    unsafe = UnsafeRecord(**metadata, arguments={}, approved_fields=frozenset())
    received = []
    with pytest.raises(AuditUnavailable):
        InvocationAuditWriter(sink=lambda entry: received.append(entry) or True).append(unsafe)
    assert received == []


def test_started_attempt_does_not_claim_authorization_or_success():
    record = _record(status="started", authorization="not_checked")
    assert record.to_dict()["status"] == "started"
    assert record.to_dict()["record_version"] == "1.1"
    assert record.to_dict()["authorization"] == "not_checked"
