# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""CA-06 input redaction candidate; durable audit wiring is pending."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from ai.capabilities.audit import InvocationAuditRecord

import pytest


def test_audit_inputs_never_retain_scalar_secrets_or_personal_data() -> None:
    from ai.capabilities.audit import redact_inputs

    arguments = {
        "email": "person@example.com",
        "token": "sensitive-token",
        "pin": 123456,
        "enabled": True,
        "empty": None,
    }
    redacted = redact_inputs(arguments, approved_fields=frozenset(arguments))
    serialized = json.dumps(redacted)
    for sensitive in ("person@example.com", "sensitive-token", "123456", "true"):
        assert sensitive not in serialized
    assert redacted["email"] == "[REDACTED]"
    assert redacted["empty"] is None


def test_unknown_keys_are_not_retained_as_a_secret_carrier() -> None:
    from ai.capabilities.audit import redact_inputs

    redacted = redact_inputs(
        {"secret-in-key": "secret-value", "section": "purpose"},
        approved_fields=frozenset({"section"}),
    )
    assert redacted == {"section": "[REDACTED]"}
    assert "secret-in-key" not in json.dumps(redacted)


def test_nested_inputs_are_redacted_without_mutating_the_request() -> None:
    from ai.capabilities.audit import redact_inputs

    # pragma: allowlist nextline secret -- intentionally fake regression fixture
    arguments: dict[str, list[dict[str, str] | str]] = {
        "items": [{"password": "sensitive-password"}, "sensitive-string"]
    }
    redacted = redact_inputs(arguments, approved_fields=frozenset({"items"}))
    assert redacted == {"items": [{}, "[REDACTED]"]}
    # Fake password fixture for the no-mutation regression.
    first_item = arguments["items"][0]
    assert isinstance(first_item, dict)
    assert first_item["password"] == "sensitive-password"  # pragma: allowlist secret


def test_invalid_input_refusal_never_echoes_the_invalid_value() -> None:
    from ai.capabilities.audit import redact_inputs

    class Secret:
        def __repr__(self):
            return "sensitive-object"

    try:
        redact_inputs({"field": Secret()}, approved_fields=frozenset({"field"}))
    except (TypeError, ValueError) as exc:
        assert "sensitive-object" not in str(exc)
    else:
        raise AssertionError("invalid audit input was accepted")


def test_audit_writer_requires_explicit_persistence_acknowledgement():
    from ai.capabilities.audit import AuditUnavailable, InvocationAuditWriter

    record = _record()
    for sink in (None, lambda entry: None, lambda entry: False):
        writer = InvocationAuditWriter(sink=sink)
        with pytest.raises(AuditUnavailable):
            writer.append(record)


def test_audit_writer_sends_a_copy_and_never_echoes_sink_error_details():
    from ai.capabilities.audit import AuditUnavailable, InvocationAuditWriter

    received = []

    def sink(entry):
        received.append(entry)
        entry["status"] = "changed-by-sink"
        return True

    record = _record()
    InvocationAuditWriter(sink=sink).append(record)
    assert received
    assert record.status == "refused"

    def broken_sink(entry):
        raise RuntimeError("database-url-with-sensitive-password")

    with pytest.raises(AuditUnavailable) as caught:
        InvocationAuditWriter(sink=broken_sink).append(record)
    assert "sensitive-password" not in str(caught.value)


def _record():
    now = datetime.now(UTC)
    return InvocationAuditRecord(
        invocation_id="invocation-1",
        adapter_id="reference.ahmia",
        adapter_version="1.0.0",
        operation="lookup",
        requester_id="operator-1",
        agent_id="agent-1",
        authorization="denied",
        status="refused",
        reason_code="policy_denied",
        started_at=now,
        finished_at=now,
        arguments={"token": "secret-token"},
        approved_fields=frozenset({"token"}),
    )
