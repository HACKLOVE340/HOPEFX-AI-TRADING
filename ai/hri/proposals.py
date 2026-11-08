# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Command proposals that need human confirmation. Builds on ``ai.twin.device.CommandProposal``.

Confirming does not execute: it yields a ``ConfirmedCommand`` that the device layer
(``devices/``) must still pass through its own authority gates.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from ai.hri.arbitration import IntentMessage, Principal
from ai.hri.audit import InteractionAuditLog
from ai.hri.envelope import MotionRequest, SafetyEnvelope
from ai.twin.device import CommandProposal


class ConfirmationRefused(PermissionError):
    """The confirmation was rejected; the reason is in the message and the audit log."""


@dataclass(frozen=True)
class ConfirmedCommand:
    proposal: CommandProposal
    confirmed_by: str
    confirmed_at: float
    executed: bool = False  # never True here

    def __post_init__(self) -> None:
        if self.executed:
            raise ValueError("a confirmation does not execute")


@dataclass
class ConfirmationGate:
    envelope: SafetyEnvelope
    audit: InteractionAuditLog = field(default_factory=InteractionAuditLog)
    ttl_s: float = 30.0
    _pending: dict[str, CommandProposal] = field(default_factory=dict)
    _proposer: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not math.isfinite(self.ttl_s) or self.ttl_s <= 0:
            raise ValueError("ttl_s must be positive and finite")

    @staticmethod
    def _key(p: CommandProposal) -> str:
        return f"{p.device_id}:{p.command}:{p.proposed_at}"

    def submit(self, proposal: CommandProposal, proposer: str, motion: MotionRequest | None) -> str:
        """Register a proposal. A motion command whose request breaches the envelope is refused at once."""
        key = self._key(proposal)
        if motion is not None:
            res = self.envelope.check(motion)
            if not res.ok:
                self.audit.record(
                    proposal.proposed_at,
                    "proposal_refused",
                    proposer,
                    proposal.device_id,
                    violations=list(res.violations),
                )
                raise ConfirmationRefused(f"envelope violation: {', '.join(res.violations)}")
        self._pending[key] = proposal
        self._proposer[key] = proposer
        self.audit.record(
            proposal.proposed_at, "proposal_submitted", proposer, proposal.device_id, command=proposal.command
        )
        return key

    def confirm(self, key: str, by: IntentMessage, now: float, motion: MotionRequest | None) -> ConfirmedCommand:
        """Single-use. Needs a human other than the proposer, within the TTL, with the envelope re-checked on fresh data."""
        proposal = self._pending.get(key)
        if proposal is None:
            raise ConfirmationRefused("unknown or already-used proposal")

        def refuse(why: str) -> ConfirmationRefused:
            self.audit.record(now, "confirmation_refused", by.actor, proposal.device_id, why=why)
            return ConfirmationRefused(why)

        if by.principal is not Principal.HUMAN:
            raise refuse("only a human can confirm")
        if by.actor == self._proposer[key]:
            raise refuse("the proposer cannot confirm its own proposal")
        if by.device_id != proposal.device_id:
            raise refuse("confirmation is for a different device")
        if now - proposal.proposed_at > self.ttl_s:
            del self._pending[key]
            raise refuse("proposal expired")
        if motion is not None:
            res = self.envelope.check(motion)
            if not res.ok:
                raise refuse(f"envelope violation at confirmation: {', '.join(res.violations)}")
        del self._pending[key]
        self.audit.record(now, "proposal_confirmed", by.actor, proposal.device_id, command=proposal.command)
        return ConfirmedCommand(proposal, by.actor, now)
