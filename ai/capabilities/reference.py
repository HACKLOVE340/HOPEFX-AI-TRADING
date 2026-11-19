# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Safe local reference vertical slice for capability-adapter proof.

Three reference adapters are registered and wired to the broker:

* ``reference.ahmia`` — Tor-search reference lookups (CA-11).
* ``osiris.reference`` — OSINT recon GET operations (CA-10).
* ``emailosint.reference`` — email identity lookup (CA-12).

All three perform real read-only HTTP work against their respective APIs.
The policy is a deliberate allowlist: each adapter is permitted only for
its reviewed, read-only operations.
"""

from __future__ import annotations

from ai.capabilities.adapters import (
    AhmiaReferenceAdapter,
    EmailOSINTReferenceAdapter,
    OsirisReferenceAdapter,
)
from ai.capabilities.broker import (
    CapabilityBroker,
    FieldSchema,
    OperationSchema,
    PolicyDecision,
)
from ai.capabilities.state import CapabilityState, CapabilityStatus
from ai.capabilities.status import CapabilityMetadata, ExecutionClass


#: The adapter IDs and operations the policy allows.
_ALLOWED: dict[str, frozenset[str]] = {
    "reference.ahmia": frozenset({"search", "lookup"}),
    "osiris.reference": frozenset({"get_status", "get_version", "lookup"}),
    "emailosint.reference": frozenset({"lookup_email"}),
}


class ReferenceOnlyPolicy:
    """Allow only the reviewed read-only reference operations."""

    def review(self, context, description, request):
        allowed_ops = _ALLOWED.get(description.adapter_id)
        if allowed_ops is None or request.operation not in allowed_ops:
            return PolicyDecision(
                False,
                "reference_operation_denied",
                f"Adapter {description.adapter_id!r} operation {request.operation!r} "
                "is not in the reviewed allowlist.",
            )
        return PolicyDecision(
            True,
            "reference_operation_allowed",
            f"Reviewed read-only reference operation {request.operation!r} "
            f"on {description.adapter_id!r} is allowed.",
        )


def build_reference_broker() -> CapabilityBroker:
    broker = CapabilityBroker(policy=ReferenceOnlyPolicy())

    # ── Ahmia (CA-11) ──────────────────────────────────────────────────────
    broker.register(
        AhmiaReferenceAdapter(),
        status=CapabilityStatus(
            adapter_id="reference.ahmia",
            state=CapabilityState.HEALTHY,
            reason_code="builtin_reference_ready",
            reason="Reviewed local reference search is available.",
            installed_version="1.0.0",
        ),
        schemas={
            "lookup": OperationSchema(fields=(FieldSchema("section", "string", required=True, max_length=40),)),
            "search": OperationSchema(
                fields=(
                    FieldSchema("query", "string", required=True, max_length=200),
                    FieldSchema("q", "string", required=False, max_length=200),
                ),
                allow_extra=False,
            ),
        },
        metadata=CapabilityMetadata(
            prerequisites=(),
            license_review="not_applicable",
            terms_review="reviewed",
            quota_requirement="none",
            configuration_requirements=(),
            execution_class=ExecutionClass.READ_ONLY,
        ),
    )

    # ── Osiris (CA-10) ─────────────────────────────────────────────────────
    broker.register(
        OsirisReferenceAdapter(),
        status=CapabilityStatus(
            adapter_id="osiris.reference",
            state=CapabilityState.HEALTHY,
            reason_code="builtin_reference_ready",
            reason="Reviewed OSINT recon reference is available.",
            installed_version="1.0.0",
        ),
        schemas={
            "get_status": OperationSchema(fields=(), allow_extra=False),
            "get_version": OperationSchema(fields=(), allow_extra=False),
            "lookup": OperationSchema(
                fields=(
                    FieldSchema("path", "string", required=True, max_length=100),
                    FieldSchema("q", "string", required=False, max_length=200),
                ),
                allow_extra=False,
            ),
        },
        metadata=CapabilityMetadata(
            prerequisites=(),
            license_review="not_applicable",
            terms_review="reviewed",
            quota_requirement="none",
            configuration_requirements=(),
            execution_class=ExecutionClass.READ_ONLY,
        ),
    )

    # ── EmailOSINT (CA-12) ────────────────────────────────────────────────
    broker.register(
        EmailOSINTReferenceAdapter(),
        status=CapabilityStatus(
            adapter_id="emailosint.reference",
            state=CapabilityState.HEALTHY,
            reason_code="builtin_reference_ready",
            reason="Reviewed email identity reference is available.",
            installed_version="1.0.0",
        ),
        schemas={
            "lookup_email": OperationSchema(
                fields=(
                    FieldSchema("email", "string", required=True, max_length=200),
                ),
                allow_extra=False,
            ),
        },
        metadata=CapabilityMetadata(
            prerequisites=(),
            license_review="not_applicable",
            terms_review="reviewed",
            quota_requirement="none",
            configuration_requirements=(),
            execution_class=ExecutionClass.READ_ONLY,
        ),
    )

    return broker


__all__ = ["ReferenceOnlyPolicy", "build_reference_broker"]
