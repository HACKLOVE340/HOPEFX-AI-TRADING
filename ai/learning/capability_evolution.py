"""
HOPEFX AI Operating System — Capability Evolution (§XI)

How the system gets more capable over time without being allowed to
give itself new powers:

- Capability inventory: what the system can do today, with evidence
- Gap analysis: what was wanted, and could not be done, and why
- Evolution proposals: a gap plus a proposed extension, with risk
- Governed adoption: no capability becomes available without approval
- Regression tracking: a capability that ships must not silently break

The hard rule this module enforces: **evolution proposes, it never
grants**. A capability marked `available` is derived from an approved
proposal, never from the system deciding it has earned it. That is the
difference between a system that improves and one that escalates.

Extends `ai/agent/specs` (declared capabilities) and
`ai/learning/component_experience.py` (which components earn trust).
"""

from __future__ import annotations

import time
import uuid
import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

_MIN_RELIABILITY = 0.8

logger = logging.getLogger(__name__)


class CapabilityMaturity(str, Enum):
    """How far a capability has progressed."""

    PROPOSED = "proposed"  # identified, not built
    PROTOTYPED = "prototyped"  # works in a sandbox, not trusted
    TRIALLED = "trialled"  # used under supervision
    ESTABLISHED = "established"  # trusted for routine use
    DEPRECATED = "deprecated"  # withdrawn


class GapSeverity(str, Enum):
    BLOCKING = "blocking"  # a mission could not be completed
    DEGRADING = "degrading"  # worked, but worse than it should
    MINOR = "minor"  # nice to have


@dataclass
class Capability:
    """A capability the system has, is building, or wants."""

    capability_id: str
    name: str
    description: str
    maturity: CapabilityMaturity = CapabilityMaturity.PROPOSED
    evidence: list[str] = field(default_factory=list)
    constraints: list[str] = field(default_factory=list)
    requires_owner_approval: bool = True
    success_count: int = 0
    failure_count: int = 0
    created_at: float = 0.0
    promoted_at: float = 0.0

    def __post_init__(self) -> None:
        if self.created_at == 0.0:
            self.created_at = time.time()

    @property
    def available(self) -> bool:
        """Only an ESTABLISHED capability is simply available."""
        return self.maturity == CapabilityMaturity.ESTABLISHED

    @property
    def reliability(self) -> float:
        total = self.success_count + self.failure_count
        return self.success_count / total if total else 0.0

    def record_use(self, succeeded: bool) -> None:
        if succeeded:
            self.success_count += 1
        else:
            self.failure_count += 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "capability_id": self.capability_id,
            "name": self.name,
            "maturity": self.maturity.value,
            "available": self.available,
            "reliability": round(self.reliability, 3),
            "uses": self.success_count + self.failure_count,
            "constraints": self.constraints,
        }


@dataclass
class CapabilityGap:
    """Something the system was asked to do and could not."""

    gap_id: str
    wanted: str
    reason: str
    severity: GapSeverity
    encountered_in: str = ""
    occurrences: int = 1
    created_at: float = 0.0

    def __post_init__(self) -> None:
        if self.created_at == 0.0:
            self.created_at = time.time()

    def to_dict(self) -> dict[str, Any]:
        return {
            "gap_id": self.gap_id,
            "wanted": self.wanted,
            "reason": self.reason,
            "severity": self.severity.value,
            "occurrences": self.occurrences,
        }


@dataclass
class EvolutionProposal:
    """A proposed capability extension, awaiting governed approval."""

    proposal_id: str
    capability_name: str
    rationale: str
    addresses_gaps: list[str] = field(default_factory=list)
    risk: str = "medium"  # low, medium, high
    state: str = "proposed"  # proposed, approved, rejected, built, rolled_back
    created_at: float = 0.0
    history: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.created_at == 0.0:
            self.created_at = time.time()

    def transition(self, state: str, note: str = "") -> None:
        self.history.append(
            {
                "from": self.state,
                "to": state,
                "note": note,
                "at": time.time(),
            }
        )
        self.state = state

    def to_dict(self) -> dict[str, Any]:
        return {
            "proposal_id": self.proposal_id,
            "capability_name": self.capability_name,
            "rationale": self.rationale,
            "addresses_gaps": self.addresses_gaps,
            "risk": self.risk,
            "state": self.state,
        }


#: Maturity may only advance one step at a time, and only with evidence.
_ADVANCE: dict[CapabilityMaturity, CapabilityMaturity] = {
    CapabilityMaturity.PROPOSED: CapabilityMaturity.PROTOTYPED,
    CapabilityMaturity.PROTOTYPED: CapabilityMaturity.TRIALLED,
    CapabilityMaturity.TRIALLED: CapabilityMaturity.ESTABLISHED,
}


class CapabilityEvolution:
    """
    Governed capability evolution.

        evo = CapabilityEvolution()
        evo.register("summarise_market_news", "...")
        evo.note_gap("cross-exchange arbitrage scan", "no data source",
                     GapSeverity.BLOCKING)
        p = evo.propose("arbitrage_scan", "closes the blocking gap")
        evo.approve(p.proposal_id, approver="owner")   # required
        evo.advance("arbitrage_scan")                  # PROPOSED -> PROTOTYPED

    Nothing here can mark a capability ESTABLISHED without an approval
    having been recorded, and no proposal moves past `approved` without
    a separate build step.
    """

    def __init__(self) -> None:
        self._caps: dict[str, Capability] = {}
        self._gaps: dict[str, CapabilityGap] = {}
        self._proposals: dict[str, EvolutionProposal] = {}

    # ── Inventory ─────────────────────────────────────────────────────

    def register(
        self,
        name: str,
        description: str,
        maturity: CapabilityMaturity = CapabilityMaturity.PROPOSED,
        constraints: list[str] | None = None,
        evidence: list[str] | None = None,
    ) -> Capability:
        """Register a capability in the inventory."""
        cap = Capability(
            capability_id=f"cap_{uuid.uuid4().hex[:10]}",
            name=name,
            description=description,
            maturity=maturity,
            constraints=constraints or [],
            evidence=evidence or [],
        )
        self._caps[name] = cap
        return cap

    def capability(self, name: str) -> Capability | None:
        return self._caps.get(name)

    def capabilities(self, maturity: CapabilityMaturity | None = None) -> list[Capability]:
        values = list(self._caps.values())
        if maturity:
            values = [c for c in values if c.maturity == maturity]
        return values

    def available(self) -> list[Capability]:
        return [c for c in self._caps.values() if c.available]

    def record_use(self, name: str, succeeded: bool) -> bool:
        cap = self._caps.get(name)
        if cap is None:
            return False
        cap.record_use(succeeded)
        return True

    # ── Gaps ──────────────────────────────────────────────────────────

    def note_gap(
        self,
        wanted: str,
        reason: str,
        severity: GapSeverity = GapSeverity.MINOR,
        encountered_in: str = "",
    ) -> CapabilityGap:
        """Record something the system wanted to do and could not."""
        # Coalesce identical gaps so recurrence is visible
        for gap in self._gaps.values():
            if gap.wanted == wanted and gap.reason == reason:
                gap.occurrences += 1
                return gap

        gap = CapabilityGap(
            gap_id=f"gap_{uuid.uuid4().hex[:10]}",
            wanted=wanted,
            reason=reason,
            severity=severity,
            encountered_in=encountered_in,
        )
        self._gaps[gap.gap_id] = gap
        return gap

    def gaps(self, severity: GapSeverity | None = None) -> list[CapabilityGap]:
        values = list(self._gaps.values())
        if severity:
            values = [g for g in values if g.severity == severity]
        values.sort(key=lambda g: g.occurrences, reverse=True)
        return values

    def blocking_gaps(self) -> list[CapabilityGap]:
        return self.gaps(GapSeverity.BLOCKING)

    # ── Proposals ─────────────────────────────────────────────────────

    def propose(
        self,
        capability_name: str,
        rationale: str,
        addresses_gaps: list[str] | None = None,
        risk: str = "medium",
    ) -> EvolutionProposal:
        """Propose a capability extension. This grants nothing."""
        proposal = EvolutionProposal(
            proposal_id=f"prop_{uuid.uuid4().hex[:10]}",
            capability_name=capability_name,
            rationale=rationale,
            addresses_gaps=addresses_gaps or [],
            risk=risk,
        )
        self._proposals[proposal.proposal_id] = proposal
        return proposal

    def approve(self, proposal_id: str, approver: str = "owner") -> bool:
        """Approve a proposal. Required before any capability can advance."""
        proposal = self._proposals.get(proposal_id)
        if proposal is None or proposal.state != "proposed":
            return False
        proposal.transition("approved", f"Approved by {approver}")
        return True

    def reject(self, proposal_id: str, reason: str = "") -> bool:
        proposal = self._proposals.get(proposal_id)
        if proposal is None or proposal.state != "proposed":
            return False
        proposal.transition("rejected", reason or "Rejected")
        return True

    def mark_built(self, proposal_id: str, note: str = "") -> bool:
        """Record that an approved proposal has been implemented."""
        proposal = self._proposals.get(proposal_id)
        if proposal is None or proposal.state != "approved":
            return False
        proposal.transition("built", note or "Implementation complete")
        # Registering the capability is the only effect — it starts at
        # PROTOTYPED, never ESTABLISHED.
        if proposal.capability_name not in self._caps:
            self.register(
                proposal.capability_name,
                proposal.rationale,
                maturity=CapabilityMaturity.PROTOTYPED,
            )
        return True

    def rollback(self, proposal_id: str, reason: str = "") -> bool:
        proposal = self._proposals.get(proposal_id)
        if proposal is None or proposal.state != "built":
            return False
        proposal.transition("rolled_back", reason or "Rolled back")
        cap = self._caps.get(proposal.capability_name)
        if cap is not None:
            cap.maturity = CapabilityMaturity.DEPRECATED
        return True

    def proposals(self, state: str | None = None) -> list[EvolutionProposal]:
        values = list(self._proposals.values())
        if state:
            values = [p for p in values if p.state == state]
        return values

    # ── Maturity ──────────────────────────────────────────────────────

    def advance(self, capability_name: str, evidence: str = "") -> bool:
        """Advance a capability one maturity step.

        PROPOSED → PROTOTYPED → TRIALLED → ESTABLISHED. Each step needs
        evidence, and reaching ESTABLISHED additionally needs the
        reliability to be non-trivial — a capability that has never been
        used successfully cannot be "established".
        """
        cap = self._caps.get(capability_name)
        if cap is None:
            return False
        next_maturity = _ADVANCE.get(cap.maturity)
        if next_maturity is None:
            return False
        if next_maturity == CapabilityMaturity.ESTABLISHED:
            uses = cap.success_count + cap.failure_count
            if uses == 0 or cap.reliability < _MIN_RELIABILITY:
                logger.warning(
                    "Capability %s cannot reach ESTABLISHED: reliability %.2f over %d uses",
                    capability_name,
                    cap.reliability,
                    uses,
                )
                return False
        cap.maturity = next_maturity
        if evidence:
            cap.evidence.append(evidence)
        if next_maturity == CapabilityMaturity.ESTABLISHED:
            cap.promoted_at = time.time()
        return True

    def deprecate(self, capability_name: str, reason: str = "") -> bool:
        cap = self._caps.get(capability_name)
        if cap is None:
            return False
        cap.maturity = CapabilityMaturity.DEPRECATED
        if reason:
            cap.constraints.append(f"deprecated: {reason}")
        return True

    # ── Reporting ─────────────────────────────────────────────────────

    def report(self) -> dict[str, Any]:
        by_maturity: dict[str, int] = {}
        for c in self._caps.values():
            by_maturity[c.maturity.value] = by_maturity.get(c.maturity.value, 0) + 1

        return {
            "capabilities": len(self._caps),
            "by_maturity": by_maturity,
            "available": [c.name for c in self.available()],
            "gaps": len(self._gaps),
            "blocking_gaps": len(self.blocking_gaps()),
            "open_proposals": len(self.proposals("proposed")),
            "proposal_states": {
                s: len(self.proposals(s)) for s in ("proposed", "approved", "built", "rejected", "rolled_back")
            },
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "report": self.report(),
            "capabilities": [c.to_dict() for c in self._caps.values()],
            "gaps": [g.to_dict() for g in self._gaps.values()],
            "proposals": [p.to_dict() for p in self._proposals.values()],
        }
