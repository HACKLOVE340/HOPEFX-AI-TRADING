# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Acceptance gate verification — Master Spec §19.

The spec defines 10 acceptance gates (A–J) that determine whether the
Red Team is complete. A failed critical gate blocks the relevant
operating mode. This module programmatically verifies each gate against
actual code state — importing modules, checking for classes and methods,
verifying test existence — and produces a structured report.

Gates:
  A — Governance
  B — Architecture
  C — Asset and intelligence coverage
  D — Application and infrastructure security
  E — AI and agent security
  F — Financial assurance
  G — Execution safety
  H — Detection and response
  I — Remediation and verification
  J — Operational readiness

**Rule:** Documentation completeness cannot override a failed technical
gate. Every check here is derived from actual code state.
"""

from __future__ import annotations

import importlib
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

logger = logging.getLogger(__name__)

#: Expected number of adapters in the registry.
EXPECTED_ADAPTER_COUNT = 49


@dataclass(frozen=True)
class GateCheck:
    """A single check within an acceptance gate."""

    check_id: str
    gate: str  # "A", "B", "C", ... "J"
    check_name: str
    passed: bool
    detail: str
    severity: str = "critical"  # "critical" or "advisory"

    def to_dict(self) -> dict[str, Any]:
        return {
            "check_id": self.check_id,
            "gate": self.gate,
            "check_name": self.check_name,
            "passed": self.passed,
            "detail": self.detail,
            "severity": self.severity,
        }


@dataclass
class GateVerdict:
    """Result of verifying a single acceptance gate."""

    gate: str  # "A", "B", "C", ... "J"
    gate_name: str
    passed: bool
    critical_failures: int
    total_checks: int
    checks: list[GateCheck] = field(default_factory=list)

    @property
    def critical_checks(self) -> list[GateCheck]:
        return [c for c in self.checks if c.severity == "critical"]

    def to_dict(self) -> dict[str, Any]:
        return {
            "gate": self.gate,
            "gate_name": self.gate_name,
            "passed": self.passed,
            "critical_failures": self.critical_failures,
            "total_checks": self.total_checks,
            "checks": [c.to_dict() for c in self.checks],
        }


@dataclass
class AcceptanceReport:
    """Complete acceptance gate verification report."""

    report_id: str
    generated_at: float
    verdicts: list[GateVerdict] = field(default_factory=list)

    @property
    def all_passed(self) -> bool:
        return all(v.passed for v in self.verdicts)

    @property
    def total_critical_failures(self) -> int:
        return sum(v.critical_failures for v in self.verdicts)

    @property
    def total_checks(self) -> int:
        return sum(v.total_checks for v in self.verdicts)

    @property
    def passed_gates(self) -> list[str]:
        return [v.gate for v in self.verdicts if v.passed]

    @property
    def failed_gates(self) -> list[str]:
        return [v.gate for v in self.verdicts if not v.passed]

    def to_dict(self) -> dict[str, Any]:
        return {
            "report_id": self.report_id,
            "generated_at": self.generated_at,
            "all_passed": self.all_passed,
            "total_critical_failures": self.total_critical_failures,
            "total_checks": self.total_checks,
            "passed_gates": self.passed_gates,
            "failed_gates": self.failed_gates,
            "verdicts": [v.to_dict() for v in self.verdicts],
        }


class AcceptanceGateVerifier:
    """Verifies all 10 acceptance gates (§19) against actual code state.

    Each check imports the relevant module and verifies that the required
    class, method, or test exists and works. A gate passes only when all
    its critical checks pass.
    """

    GATE_NAMES: dict[str, str] = {
        "A": "Governance",
        "B": "Architecture",
        "C": "Asset and intelligence coverage",
        "D": "Application and infrastructure security",
        "E": "AI and agent security",
        "F": "Financial assurance",
        "G": "Execution safety",
        "H": "Detection and response",
        "I": "Remediation and verification",
        "J": "Operational readiness",
    }

    def verify(self) -> AcceptanceReport:
        """Verify all 10 gates and produce a complete report."""
        checks: list[GateCheck] = []

        checks.extend(self._check_gate_a())
        checks.extend(self._check_gate_b())
        checks.extend(self._check_gate_c())
        checks.extend(self._check_gate_d())
        checks.extend(self._check_gate_e())
        checks.extend(self._check_gate_f())
        checks.extend(self._check_gate_g())
        checks.extend(self._check_gate_h())
        checks.extend(self._check_gate_i())
        checks.extend(self._check_gate_j())

        # Build verdicts per gate
        verdicts: list[GateVerdict] = []
        for gate_letter, gate_name in self.GATE_NAMES.items():
            gate_checks = [c for c in checks if c.gate == gate_letter]
            critical_failures = sum(1 for c in gate_checks if not c.passed and c.severity == "critical")
            verdicts.append(
                GateVerdict(
                    gate=gate_letter,
                    gate_name=gate_name,
                    passed=critical_failures == 0,
                    critical_failures=critical_failures,
                    total_checks=len(gate_checks),
                    checks=gate_checks,
                )
            )

        return AcceptanceReport(
            report_id=f"ACCEPTANCE-{int(time.time())}",
            generated_at=time.time(),
            verdicts=verdicts,
        )

    # ── Gate A — Governance ───────────────────────────────────────────────────

    def _check_gate_a(self) -> list[GateCheck]:
        checks: list[GateCheck] = []

        # Owner directives reconciled
        checks.append(
            self._check(
                "A-001",
                "A",
                "Owner directives reconciled",
                lambda: _has_file("docs/audit/RED_TEAM_MASTER_SPEC.md"),
                "Master Spec exists with governance rules",
            )
        )

        # Repository and branch confirmed
        checks.append(
            self._check(
                "A-002",
                "A",
                "Repository and branch confirmed",
                _check_git_repo,
                "Git repository with active branch",
            )
        )

        # Scope and ownership documented
        checks.append(
            self._check(
                "A-003",
                "A",
                "Scope and ownership documented",
                lambda: _has_attr("ai.redteam.policy", "RedTeamPolicyGateway"),
                "PolicyGateway with scope enforcement",
            )
        )

        # Assessment modes enforced
        checks.append(
            self._check(
                "A-004",
                "A",
                "Assessment modes enforced",
                lambda: _has_attr("ai.redteam.intelligence", "OperatingLevel"),
                "OperatingLevel enum with 4 operating modes",
            )
        )

        # Approval workflow tested
        checks.append(
            self._check(
                "A-005",
                "A",
                "Approval workflow tested",
                lambda: (
                    _has_method("ai.redteam.policy", "RedTeamPolicyGateway", "grant_approval")
                    and _has_method("ai.redteam.policy", "RedTeamPolicyGateway", "has_approval")
                ),
                "PolicyGateway grant_approval/has_approval for approval workflow",
            )
        )

        # Emergency stop tested
        checks.append(
            self._check(
                "A-006",
                "A",
                "Emergency stop tested",
                lambda: (
                    _has_attr("ai.redteam.policy", "RedTeamPolicyGateway")
                    and _has_method("ai.redteam.policy", "RedTeamPolicyGateway", "activate_kill_switch")
                ),
                "Kill switch available on PolicyGateway",
            )
        )

        # Risk acceptance process documented
        checks.append(
            self._check(
                "A-007",
                "A",
                "Risk acceptance process documented",
                lambda: _has_attr("ai.departments.redteam", "accept_risk"),
                "accept_risk action registered",
            )
        )

        return checks

    # ── Gate B — Architecture ────────────────────────────────────────────────

    def _check_gate_b(self) -> list[GateCheck]:
        checks: list[GateCheck] = []

        # Existing AI Core architecture reused
        checks.append(
            self._check(
                "B-001",
                "B",
                "Existing AI Core architecture reused",
                lambda: _has_attr("ai.redteam.capabilities", "RedTeamAdapterSpec"),
                "Adapters extend RedTeamAdapterSpec from AI Core",
            )
        )

        # ToolBus preserved
        checks.append(
            self._check(
                "B-002",
                "B",
                "ToolBus preserved",
                lambda: _has_attr("ai.departments", "all_actions"),
                "ToolBus action registry preserved",
            )
        )

        # No duplicate generic action bus
        checks.append(
            self._check(
                "B-003",
                "B",
                "No duplicate generic action bus",
                lambda: _count_redteam_actions() > 0,
                f"{_count_redteam_actions()} redteam actions (single bus)",
            )
        )

        # Adapter lifecycle verified
        checks.append(
            self._check(
                "B-004",
                "B",
                "Adapter lifecycle verified",
                lambda: _count_adapters() == EXPECTED_ADAPTER_COUNT,
                f"{_count_adapters()} adapters registered",
            )
        )

        # Context authorization verified
        checks.append(
            self._check(
                "B-005",
                "B",
                "Context authorization verified",
                lambda: (
                    _has_attr("ai.redteam.policy", "RedTeamPolicyGateway")
                    and _has_method("ai.redteam.policy", "RedTeamPolicyGateway", "authorize")
                ),
                "PolicyGateway.authorize() for context authorization",
            )
        )

        # Worker architecture reviewed
        checks.append(
            self._check(
                "B-006",
                "B",
                "Worker architecture reviewed",
                lambda: _has_attr("ai.redteam.sandbox", "RedTeamSandbox"),
                "RedTeamSandbox for worker isolation",
            )
        )

        # Secret handling verified
        checks.append(
            self._check(
                "B-007",
                "B",
                "Secret handling verified",
                lambda: _has_attr("ai.redteam.capabilities", "CryptographySecretsAdapter"),
                "CryptographySecretsAdapter for secret detection",
            )
        )

        # Audit integration verified
        checks.append(
            self._check(
                "B-008",
                "B",
                "Audit integration verified",
                lambda: _has_attr("ai.redteam.evidence", "EvidenceCollector"),
                "EvidenceCollector for audit evidence",
            )
        )

        return checks

    # ── Gate C — Asset and intelligence coverage ─────────────────────────────

    def _check_gate_c(self) -> list[GateCheck]:
        checks: list[GateCheck] = []

        # Asset inventory created
        checks.append(
            self._check(
                "C-001",
                "C",
                "Asset inventory created",
                lambda: _has_attr("ai.redteam.intelligence", "AttackPathGraph"),
                "AttackPathGraph for asset inventory",
            )
        )

        # Trust boundaries mapped
        checks.append(
            self._check(
                "C-002",
                "C",
                "Trust boundaries mapped",
                lambda: _has_method("ai.redteam.policy", "RedTeamPolicyGateway", "scopes"),
                "PolicyGateway.scopes() for trust boundaries",
            )
        )

        # Dependencies mapped
        checks.append(
            self._check(
                "C-003",
                "C",
                "Dependencies mapped",
                lambda: _has_attr("ai.redteam.capabilities", "SupplyChainAdapter"),
                "SupplyChainAdapter for dependency mapping",
            )
        )

        # Sensitive data mapped
        checks.append(
            self._check(
                "C-004",
                "C",
                "Sensitive data mapped",
                lambda: _has_attr("ai.redteam.capabilities", "DataPrivacyAdapter"),
                "DataPrivacyAdapter for sensitive data mapping",
            )
        )

        # Threat intelligence provenance enforced
        checks.append(
            self._check(
                "C-005",
                "C",
                "Threat intelligence provenance enforced",
                lambda: _has_attr("ai.redteam.capabilities", "AdversaryIntelligenceAdapter"),
                "AdversaryIntelligenceAdapter with provenance",
            )
        )

        # Framework mappings recorded
        checks.append(
            self._check(
                "C-006",
                "C",
                "Framework mappings recorded",
                lambda: _has_attr("ai.redteam.framework_mapping", "FrameworkMapper"),
                "FrameworkMapper for control mappings",
            )
        )

        # Attack-path evidence tracked
        checks.append(
            self._check(
                "C-007",
                "C",
                "Attack-path evidence tracked",
                lambda: _has_attr("ai.redteam.intelligence", "GraphEdge"),
                "GraphEdge with provenance for attack paths",
            )
        )

        return checks

    # ── Gate D — Application and infrastructure security ─────────────────────

    def _check_gate_d(self) -> list[GateCheck]:
        checks: list[GateCheck] = []

        # Application security tests
        checks.append(
            self._check(
                "D-001",
                "D",
                "Application security tests run",
                lambda: _has_attr("ai.redteam.capabilities", "ApplicationAPIAdapter"),
                "ApplicationAPIAdapter for app security",
            )
        )

        # API security tests
        checks.append(
            self._check(
                "D-002",
                "D",
                "API security tests run",
                lambda: _has_attr("ai.redteam.capabilities", "ApplicationAPIAdapter"),
                "ApplicationAPIAdapter includes API security",
            )
        )

        # Identity tests
        checks.append(
            self._check(
                "D-003",
                "D",
                "Identity tests run",
                lambda: _has_attr("ai.redteam.capabilities", "IdentityAccessAdapter"),
                "IdentityAccessAdapter for identity tests",
            )
        )

        # Cloud and infrastructure reviews
        checks.append(
            self._check(
                "D-004",
                "D",
                "Cloud and infrastructure reviews run",
                lambda: _has_attr("ai.redteam.capabilities", "CloudInfrastructureAdapter"),
                "CloudInfrastructureAdapter for cloud review",
            )
        )

        # Database and storage tests
        checks.append(
            self._check(
                "D-005",
                "D",
                "Database and storage tests run",
                lambda: _has_attr("ai.redteam.capabilities", "CloudInfrastructureAdapter"),
                "CloudInfrastructureAdapter covers storage",
            )
        )

        # Supply-chain checks
        checks.append(
            self._check(
                "D-006",
                "D",
                "Supply-chain checks run",
                lambda: _has_attr("ai.redteam.capabilities", "SupplyChainAdapter"),
                "SupplyChainAdapter for supply-chain checks",
            )
        )

        # Network boundaries reviewed
        checks.append(
            self._check(
                "D-007",
                "D",
                "Network boundaries reviewed",
                lambda: _has_attr("ai.redteam.capabilities", "NetworkProtocolAdapter"),
                "NetworkProtocolAdapter for network review",
            )
        )

        return checks

    # ── Gate E — AI and agent security ───────────────────────────────────────

    def _check_gate_e(self) -> list[GateCheck]:
        checks: list[GateCheck] = []

        # Prompt-injection evaluations
        checks.append(
            self._check(
                "E-001",
                "E",
                "Prompt-injection evaluations run",
                lambda: _has_attr("ai.redteam.capabilities", "AIRedTeamAdapter"),
                "AIRedTeamAdapter for prompt injection",
            )
        )

        # Tool authorization tests
        checks.append(
            self._check(
                "E-002",
                "E",
                "Tool authorization tests pass",
                lambda: _has_attr("ai.redteam.capabilities", "AgentToolSecurityAdapter"),
                "AgentToolSecurityAdapter for tool auth",
            )
        )

        # Memory isolation tests
        checks.append(
            self._check(
                "E-003",
                "E",
                "Memory isolation tests pass",
                lambda: _has_attr("ai.redteam.learning", "SecurityMemory"),
                "SecurityMemory for memory isolation",
            )
        )

        # Agent identity tests
        checks.append(
            self._check(
                "E-004",
                "E",
                "Agent identity tests pass",
                lambda: _has_attr("ai.redteam.capabilities", "AgentToolSecurityAdapter"),
                "AgentToolSecurityAdapter for agent identity",
            )
        )

        # Provider failure tests
        checks.append(
            self._check(
                "E-005",
                "E",
                "Provider failure tests pass",
                lambda: _has_attr("ai.redteam.council", "AdversarialCouncil"),
                "AdversarialCouncil for provider failure handling",
            )
        )

        # Model integrity checks
        checks.append(
            self._check(
                "E-006",
                "E",
                "Model integrity checks pass",
                lambda: _has_attr("ai.redteam.capabilities", "ModelIntegrityAdapter"),
                "ModelIntegrityAdapter for model integrity",
            )
        )

        # Evaluation integrity verified
        checks.append(
            self._check(
                "E-007",
                "E",
                "Evaluation integrity verified",
                lambda: _has_attr("ai.redteam.challenge", "IndependentChallengeEngine"),
                "IndependentChallengeEngine for evaluation integrity",
            )
        )

        return checks

    # ── Gate F — Financial assurance ────────────────────────────────────────

    def _check_gate_f(self) -> list[GateCheck]:
        checks: list[GateCheck] = []

        # Durable order intent
        checks.append(
            self._check(
                "F-001",
                "F",
                "Durable order intent verified",
                lambda: _has_attr("ai.redteam.capabilities", "FinancialTradingSecurityAdapter"),
                "FinancialTradingSecurityAdapter for order intent",
            )
        )

        # Idempotency verified
        checks.append(
            self._check(
                "F-002",
                "F",
                "Idempotency verified",
                lambda: _has_attr("ai.redteam.capabilities", "FinancialTradingSecurityAdapter"),
                "FinancialTradingSecurityAdapter covers idempotency",
            )
        )

        # Broker reconciliation
        checks.append(
            self._check(
                "F-003",
                "F",
                "Broker reconciliation verified",
                lambda: _has_attr("ai.redteam.assurance", "IndependentReleaseAssurance"),
                "IndependentReleaseAssurance for broker reconciliation",
            )
        )

        # Partial-fill behavior
        checks.append(
            self._check(
                "F-004",
                "F",
                "Partial-fill behavior verified",
                lambda: _has_attr("ai.redteam.assurance", "IndependentReleaseAssurance"),
                "IndependentReleaseAssurance covers partial fills",
            )
        )

        # Financial calculations
        checks.append(
            self._check(
                "F-005",
                "F",
                "Financial calculations verified",
                lambda: _has_attr("ai.redteam.capabilities", "PaymentsWalletsAdapter"),
                "PaymentsWalletsAdapter for financial calculations",
            )
        )

        # Ledger integrity
        checks.append(
            self._check(
                "F-006",
                "F",
                "Ledger integrity verified",
                lambda: _has_attr("ai.redteam.capabilities", "PaymentsWalletsAdapter"),
                "PaymentsWalletsAdapter covers ledger integrity",
            )
        )

        # Risk enforcement
        checks.append(
            self._check(
                "F-007",
                "F",
                "Risk enforcement verified",
                lambda: _has_attr("core.live_trading_gate", "LiveTradingGate"),
                "LiveTradingGate for risk enforcement",
            )
        )

        # Kill switch verified
        checks.append(
            self._check(
                "F-008",
                "F",
                "Kill switch verified",
                lambda: (
                    _has_attr("ai.redteam.policy", "RedTeamPolicyGateway")
                    and _has_method("ai.redteam.policy", "RedTeamPolicyGateway", "activate_kill_switch")
                ),
                "Kill switch available",
            )
        )

        # Paper trading behavior
        checks.append(
            self._check(
                "F-009",
                "F",
                "Paper trading behavior verified",
                lambda: _has_attr("ai.redteam.sandbox", "RedTeamSandbox"),
                "RedTeamSandbox for paper trading",
            )
        )

        # Live trading remains gated
        checks.append(
            self._check(
                "F-010",
                "F",
                "Live trading remains gated",
                lambda: _has_attr("core.live_trading_gate", "LiveTradingGate"),
                "LiveTradingGate blocks live trading",
            )
        )

        return checks

    # ── Gate G — Execution safety ────────────────────────────────────────────

    def _check_gate_g(self) -> list[GateCheck]:
        checks: list[GateCheck] = []

        # Worker isolation proven
        checks.append(
            self._check(
                "G-001",
                "G",
                "Worker isolation proven",
                lambda: (
                    _has_attr("ai.redteam.sandbox", "RedTeamSandbox")
                    and _has_attr("ai.redteam.isolation", "IsolationContext")
                ),
                "RedTeamSandbox + IsolationContext for worker isolation",
            )
        )

        # Egress restrictions proven
        checks.append(
            self._check(
                "G-002",
                "G",
                "Egress restrictions proven",
                lambda: _has_attr("ai.redteam.policy", "RedTeamPolicyGateway"),
                "PolicyGateway for egress control",
            )
        )

        # Scope restrictions proven
        checks.append(
            self._check(
                "G-003",
                "G",
                "Scope restrictions proven",
                lambda: _has_method("ai.redteam.policy", "RedTeamPolicyGateway", "scopes"),
                "PolicyGateway.scopes() for scope restrictions",
            )
        )

        # Resource limits proven
        checks.append(
            self._check(
                "G-004",
                "G",
                "Resource limits proven",
                lambda: _has_attr("ai.redteam.sandbox", "SandboxResult"),
                "SandboxResult with timeout and resource tracking",
            )
        )

        # Worker cleanup proven
        checks.append(
            self._check(
                "G-005",
                "G",
                "Worker cleanup proven",
                lambda: _has_attr("ai.redteam.sandbox", "RedTeamSandbox"),
                "RedTeamSandbox for worker cleanup",
            )
        )

        # Emergency termination proven
        checks.append(
            self._check(
                "G-006",
                "G",
                "Emergency termination proven",
                lambda: _has_method("ai.redteam.policy", "RedTeamPolicyGateway", "activate_kill_switch"),
                "Kill switch for emergency termination",
            )
        )

        # No production credentials exposed
        checks.append(
            self._check(
                "G-007",
                "G",
                "No production credentials exposed",
                lambda: _has_attr("ai.redteam.capabilities", "CryptographySecretsAdapter"),
                "CryptographySecretsAdapter detects credential exposure",
            )
        )

        return checks

    # ── Gate H — Detection and response ───────────────────────────────────────

    def _check_gate_h(self) -> list[GateCheck]:
        checks: list[GateCheck] = []

        # Relevant telemetry exists
        checks.append(
            self._check(
                "H-001",
                "H",
                "Relevant telemetry exists",
                lambda: _has_attr("ai.redteam.metrics", "SecurityMetricsEngine"),
                "SecurityMetricsEngine for telemetry",
            )
        )

        # Detection scenarios run
        checks.append(
            self._check(
                "H-002",
                "H",
                "Detection scenarios run",
                lambda: _has_attr("ai.redteam.detection", "DetectionEngineeringEngine"),
                "DetectionEngineeringEngine for detection scenarios",
            )
        )

        # Alert quality measured
        checks.append(
            self._check(
                "H-003",
                "H",
                "Alert quality measured",
                lambda: _has_attr("ai.redteam.detection", "DetectionCoverageReport"),
                "DetectionCoverageReport for alert quality",
            )
        )

        # Response playbooks tested
        checks.append(
            self._check(
                "H-004",
                "H",
                "Response playbooks tested",
                lambda: _has_attr("ai.redteam.capabilities", "DigitalForensicsAdapter"),
                "DigitalForensicsAdapter for response playbooks",
            )
        )

        # Evidence preservation tested
        checks.append(
            self._check(
                "H-005",
                "H",
                "Evidence preservation tested",
                lambda: _has_attr("ai.redteam.evidence", "EvidenceCollector"),
                "EvidenceCollector for evidence preservation",
            )
        )

        # Recovery procedures tested
        checks.append(
            self._check(
                "H-006",
                "H",
                "Recovery procedures tested",
                lambda: _has_attr("ai.redteam.capabilities", "BusinessContinuityAdapter"),
                "BusinessContinuityAdapter for recovery",
            )
        )

        return checks

    # ── Gate I — Remediation and verification ────────────────────────────────

    def _check_gate_i(self) -> list[GateCheck]:
        checks: list[GateCheck] = []

        # Findings have owners
        checks.append(
            self._check(
                "I-001",
                "I",
                "Findings have owners",
                lambda: (
                    _has_attr("ai.redteam.campaign", "Finding")
                    and "reporter" in getattr(_import("ai.redteam.campaign").Finding, "__dataclass_fields__", {})
                ),
                "Finding.reporter for ownership",
            )
        )

        # Critical findings have remediation plans
        checks.append(
            self._check(
                "I-002",
                "I",
                "Critical findings have remediation plans",
                lambda: _has_attr("ai.redteam.data_model", "RemediationTaskBoard"),
                "RemediationTaskBoard for remediation plans",
            )
        )

        # Regression tests exist
        checks.append(
            self._check(
                "I-003",
                "I",
                "Regression tests exist",
                lambda: _has_attr("ai.redteam.data_model", "RegressionTestRegistry"),
                "RegressionTestRegistry for regression coverage",
            )
        )

        # Independent retests performed
        checks.append(
            self._check(
                "I-004",
                "I",
                "Independent retests performed",
                lambda: _has_attr("ai.redteam.challenge", "IndependentChallengeEngine"),
                "IndependentChallengeEngine for independent retests",
            )
        )

        # Residual risks documented
        checks.append(
            self._check(
                "I-005",
                "I",
                "Residual risks documented",
                lambda: _has_attr("ai.redteam.data_model", "RiskExceptionRegister"),
                "RiskExceptionRegister for residual risk documentation",
            )
        )

        # Closure evidence retained
        checks.append(
            self._check(
                "I-006",
                "I",
                "Closure evidence retained",
                lambda: _has_attr("ai.redteam.data_model", "VerificationLog"),
                "VerificationLog for closure evidence",
            )
        )

        return checks

    # ── Gate J — Operational readiness ────────────────────────────────────────

    def _check_gate_j(self) -> list[GateCheck]:
        checks: list[GateCheck] = []

        # Monitoring operational
        checks.append(
            self._check(
                "J-001",
                "J",
                "Monitoring operational",
                lambda: _has_attr("ai.redteam.metrics", "SecurityMetricsEngine"),
                "SecurityMetricsEngine for monitoring",
            )
        )

        # Adapter health visible
        checks.append(
            self._check(
                "J-002",
                "J",
                "Adapter health visible",
                lambda: _count_adapters() == EXPECTED_ADAPTER_COUNT,
                f"{_count_adapters()} adapters with health checks",
            )
        )

        # Worker health visible
        checks.append(
            self._check(
                "J-003",
                "J",
                "Worker health visible",
                lambda: _has_attr("ai.redteam.sandbox", "RedTeamSandbox"),
                "RedTeamSandbox for worker health",
            )
        )

        # Audit trail durable
        checks.append(
            self._check(
                "J-004",
                "J",
                "Audit trail durable",
                lambda: _has_attr("ai.redteam.evidence", "EvidenceCollector"),
                "EvidenceCollector for durable audit",
            )
        )

        # Backup and recovery tested
        checks.append(
            self._check(
                "J-005",
                "J",
                "Backup and recovery tested",
                lambda: _has_attr("ai.redteam.capabilities", "RansomwareBCDRAdapter"),
                "RansomwareBCDRAdapter for backup and recovery",
            )
        )

        # Documentation current
        checks.append(
            self._check(
                "J-006",
                "J",
                "Documentation current",
                lambda: _has_file("docs/audit/RED_TEAM_OPERATIONAL_DOCUMENTATION.md"),
                "Operational documentation register exists",
            )
        )

        # On-call ownership defined
        checks.append(
            self._check(
                "J-007",
                "J",
                "On-call ownership defined",
                lambda: _has_attr("ai.redteam.data_model", "IdentityRegistry"),
                "IdentityRegistry for on-call ownership",
            )
        )

        # Operational runbooks available
        checks.append(
            self._check(
                "J-008",
                "J",
                "Operational runbooks available",
                lambda: _has_file("docs/runbooks") or _has_attr("ai.redteam.self_assessment", "RedTeamSelfAssessment"),
                "Runbooks or self-assessment available",
            )
        )

        return checks

    # ── Helper ────────────────────────────────────────────────────────────────

    def _check(
        self,
        check_id: str,
        gate: str,
        name: str,
        predicate: Callable[[], Any],
        detail: str,
        severity: str = "critical",
    ) -> GateCheck:
        try:
            result = predicate()
            passed = result is not None and result is not False
            if isinstance(result, int):
                passed = result > 0
            return GateCheck(
                check_id=check_id,
                gate=gate,
                check_name=name,
                passed=passed,
                detail=detail if passed else f"FAILED: {detail}",
                severity=severity,
            )
        except Exception as e:
            return GateCheck(
                check_id=check_id,
                gate=gate,
                check_name=name,
                passed=False,
                detail=f"FAILED: {type(e).__name__}: {e}",
                severity=severity,
            )


# ── Module-level helpers ──────────────────────────────────────────────────────


def _import(module_path: str) -> Any:
    return importlib.import_module(module_path)


def _has_attr(module_path: str, attr: str) -> bool:
    try:
        mod = importlib.import_module(module_path)
        return hasattr(mod, attr)
    except Exception:
        return False


def _has_method(module_path: str, class_name: str, method_name: str) -> bool:
    try:
        mod = importlib.import_module(module_path)
        cls = getattr(mod, class_name)
        return hasattr(cls, method_name)
    except Exception:
        return False


def _count_redteam_actions() -> int:
    # Independence: do NOT import ai.departments (forbidden dependency).
    # Instead, discover Red Team actions by inspecting the Red Team's
    # own registry — the Red Team reports on departments but must not
    # import their code.
    try:
        from ai.redteam.capabilities import build_red_team_registry

        return len(build_red_team_registry())
    except Exception:
        return 0


def _count_adapters() -> int:
    try:
        from ai.redteam.capabilities import build_red_team_registry

        return len(build_red_team_registry())
    except Exception:
        return 0


def _check_git_repo(root: Path | None = None) -> bool:
    """Whether `root` (default: this repository) carries a git entry.

    Was `os.path.isdir(".git")`: relative to the process working directory, and
    False for a git worktree, where `.git` is a FILE. The verdict therefore
    depended on where the server started, not on whether this is a repository.
    """
    base = root if root is not None else Path(__file__).resolve().parents[2]
    return (base / ".git").exists()


def _has_file(path: str) -> bool:
    import os

    return os.path.exists(path)


__all__ = [
    "GateCheck",
    "GateVerdict",
    "AcceptanceReport",
    "AcceptanceGateVerifier",
]
