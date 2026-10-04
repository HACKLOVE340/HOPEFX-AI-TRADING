# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Conservative input redaction; durable invocation audit is not wired yet.

Approved field names must come from a reviewed operation schema, never model
input. All scalar values are withheld, including numeric or boolean secrets.
Unknown keys are discarded because a key can itself carry sensitive data.
This module creates no independent hash chain and claims no persistence.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from ai.capabilities.contracts import _freeze_mapping, _require_identifier
from ai.capabilities.results import _plain


class AuditUnavailable(RuntimeError):
    """An audit sink did not acknowledge durable persistence."""


class InvocationAuditWriter:
    """Append-only interface to one trusted, acknowledged compliance writer.

    The sink is injected by server startup, not an agent. It must return
    literal True only after persistence completes. Legacy best-effort writers
    returning None do not satisfy this contract. Record construction and
    broker integration remain pending; append accepts an already-safe record.
    """

    def __init__(self, *, sink: Callable[[dict[str, Any]], bool] | None = None) -> None:
        self._sink = sink

    def append(self, record: Mapping[str, Any]) -> None:
        if self._sink is None:
            raise AuditUnavailable("No acknowledged durable audit sink is installed.")
        try:
            copied = _plain(_freeze_mapping(record, path="audit record"))
            acknowledged = self._sink(copied)
        except Exception:  # noqa: BLE001 - scrub arbitrary sink failures before exposure
            raise AuditUnavailable("Durable audit append failed.") from None
        if acknowledged is not True:
            raise AuditUnavailable("Durable audit append was not acknowledged.")


def redact_inputs(
    arguments: Mapping[str, Any], *, approved_fields: frozenset[str] = frozenset()
) -> dict[str, Any]:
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

    return redact(frozen)
