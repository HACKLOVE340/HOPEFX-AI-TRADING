# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Human-robot interaction safety layer (domain 37). Arbitrates, checks and records; executes nothing."""

from ai.hri.arbitration import ArbitrationDecision, IntentMessage, Principal, SharedControlArbiter
from ai.hri.audit import AuditEntry, InteractionAuditLog
from ai.hri.envelope import EnvelopeResult, MotionRequest, SafetyEnvelope, Zone
from ai.hri.proposals import ConfirmationGate, ConfirmationRefused, ConfirmedCommand

__all__ = [
    "ArbitrationDecision",
    "AuditEntry",
    "ConfirmationGate",
    "ConfirmationRefused",
    "ConfirmedCommand",
    "EnvelopeResult",
    "IntentMessage",
    "InteractionAuditLog",
    "MotionRequest",
    "Principal",
    "SafetyEnvelope",
    "SharedControlArbiter",
    "Zone",
]
