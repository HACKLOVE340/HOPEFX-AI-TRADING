# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Safe local reference vertical slice for capability-adapter proof."""

from __future__ import annotations

from ai.capabilities.adapters import AhmiaReferenceAdapter
from ai.capabilities.broker import (
    CapabilityBroker,
    FieldSchema,
    OperationSchema,
    PolicyDecision,
)
from ai.capabilities.state import CapabilityState, CapabilityStatus
from ai.capabilities.status import CapabilityMetadata, ExecutionClass


class ReferenceOnlyPolicy:
    """Allow only the reviewed network-free reference lookup."""

    def review(self, context, description, request):
        if description.adapter_id != "reference.ahmia" or request.operation != "lookup":
            return PolicyDecision(
                False,
                "reference_operation_denied",
                "Only the reviewed Ahmia reference lookup is allowed by this policy.",
            )
        return PolicyDecision(
            True,
            "reference_lookup_allowed",
            "Network-free official-reference metadata lookup is allowed.",
        )


def build_reference_broker() -> CapabilityBroker:
    broker = CapabilityBroker(policy=ReferenceOnlyPolicy())
    broker.register(
        AhmiaReferenceAdapter(),
        status=CapabilityStatus(
            adapter_id="reference.ahmia",
            state=CapabilityState.HEALTHY,
            reason_code="builtin_reference_ready",
            reason="Reviewed local reference metadata is available.",
            installed_version="1.0.0",
        ),
        schemas={
            "lookup": OperationSchema(
                fields=(FieldSchema("section", "string", required=True, max_length=40),)
            )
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
