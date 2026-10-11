# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Conservative input redaction and acknowledged compliance persistence.

Approved field names must come from a reviewed operation schema, never model
input. All scalar values are withheld, including numeric or boolean secrets.
Unknown keys are discarded because a key can itself carry sensitive data.
This module delegates storage to the existing compliance writer and creates no
independent hash chain. The audited broker path records attempts and outcomes.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import InitVar, dataclass, field
from datetime import datetime
from typing import Any, Protocol

from ai.capabilities.contracts import (
    FrozenJSON,
    _freeze_mapping,
    _require_adapter_version,
    _require_identifier,
)
from ai.capabilities.results import _plain, _time


@dataclass(frozen=True)
class InvocationAuditRecord:
    """Safe invocation metadata constructed outside model/provider output.

    Raw arguments exist only as constructor input. Redaction runs before the
    record retains values, and serialization always makes a fresh JSON copy.
    """

    invocation_id: str
    adapter_id: str
    adapter_version: str | None
    operation: str
    requester_id: str
    agent_id: str
    authorization: str
    status: str
    reason_code: str
    started_at: datetime
    finished_at: datetime
    arguments: InitVar[Mapping[str, Any]]
    approved_fields: InitVar[frozenset[str]]
    error_class: str | None = None
    binding_hash: str | None = None
    inputs: Mapping[str, FrozenJSON] = field(init=False)

    def __post_init__(self, arguments: Mapping[str, Any], approved_fields: frozenset[str]) -> None:
        try:
            for value in (self.invocation_id, self.requester_id, self.agent_id):
                if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", value):
                    raise ValueError("invalid opaque identity")
            _require_identifier(self.adapter_id, label="adapter_id")
            _require_identifier(self.operation, label="operation")
            _require_identifier(self.reason_code, label="reason_code")
            if self.adapter_version is not None:
                _require_adapter_version(self.adapter_version)
            if self.authorization not in {"allowed", "denied", "not_checked", "error"}:
                raise ValueError("invalid authorization outcome")
            if self.status not in {"started", "success", "refused", "failed"}:
                raise ValueError("invalid invocation status")
            if self.status == "success" and self.authorization != "allowed":
                raise ValueError("success requires allowed authorization")
            if self.error_class is not None and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,127}", self.error_class):
                raise ValueError("invalid error class")
            if self.binding_hash is not None and not re.fullmatch(r"[a-f0-9]{64}", self.binding_hash):
                raise ValueError("invalid invocation binding hash")
            if self.started_at is None or self.finished_at is None:
                raise ValueError("explicit timestamps required")
            _time(self.started_at, "started_at")
            _time(self.finished_at, "finished_at")
            if self.finished_at < self.started_at:
                raise ValueError("invalid timestamp ordering")
        except (ValueError, TypeError):
            raise ValueError("Invalid invocation audit metadata.") from None
        object.__setattr__(
            self,
            "inputs",
            _freeze_mapping(
                redact_inputs(arguments, approved_fields=approved_fields),
                path="redacted inputs",
            ),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "record_version": "1.1",
            "invocation_id": self.invocation_id,
            "adapter_id": self.adapter_id,
            "adapter_version": self.adapter_version,
            "operation": self.operation,
            "requester_id": self.requester_id,
            "agent_id": self.agent_id,
            "authorization": self.authorization,
            "status": self.status,
            "reason_code": self.reason_code,
            "started_at": self.started_at.isoformat(),
            "finished_at": self.finished_at.isoformat(),
            "inputs": _plain(self.inputs),
            "error_class": self.error_class,
            "binding_hash": self.binding_hash,
        }


class AuditUnavailable(RuntimeError):
    """An audit sink did not acknowledge durable persistence."""


class ComplianceAuditSink(Protocol):
    def log_capability_invocation(self, entry: dict[str, Any]) -> bool: ...


class InvocationAuditWriter:
    """Append-only interface to one trusted, acknowledged compliance writer.

    The sink is injected by server startup, not an agent. It must return
    literal True only after persistence completes. Legacy best-effort writers
    returning None do not satisfy this contract. InvocationAuditRecord supplies
    validated records for the audited broker entry point. Raw mappings are
    refused before they reach the sink.
    """

    def __init__(self, *, sink: Callable[[dict[str, Any]], bool] | None = None) -> None:
        self._sink = sink

    @classmethod
    def from_compliance(cls, manager: ComplianceAuditSink | None) -> InvocationAuditWriter:
        """Bind the platform's one audit writer; an absent manager fails closed."""
        return cls(sink=manager.log_capability_invocation if manager is not None else None)

    def append(self, record: InvocationAuditRecord) -> None:
        if type(record) is not InvocationAuditRecord:
            raise AuditUnavailable("A validated invocation audit record is required.")
        if self._sink is None:
            raise AuditUnavailable("No acknowledged durable audit sink is installed.")
        try:
            copied = record.to_dict()
            acknowledged = self._sink(copied)
        except Exception:  # Scrub arbitrary sink failures before exposure.
            raise AuditUnavailable("Durable audit append failed.") from None
        if acknowledged is not True:
            raise AuditUnavailable("Durable audit append was not acknowledged.")


def redact_inputs(arguments: Mapping[str, Any], *, approved_fields: frozenset[str] = frozenset()) -> dict[str, Any]:
    """Retain only reviewed names and container shape, withhold scalar data."""
    try:
        approved = frozenset(approved_fields)
        for name in approved:
            _require_identifier(name, label="approved field")
        frozen = _freeze_mapping(arguments, path="audit inputs")
    except (TypeError, ValueError):
        # Validation paths can contain untrusted mapping keys. Do not copy
        # those paths or the exception text into an audit/loggable refusal.
        raise ValueError("Audit input is not valid structured data.") from None

    def redact(value: Any) -> Any:
        if isinstance(value, Mapping):
            return {key: redact(item) for key, item in value.items() if key in approved}
        if isinstance(value, tuple):
            return [redact(item) for item in value]
        return None if value is None else "[REDACTED]"

    return {key: redact(value) for key, value in frozen.items() if key in approved}
