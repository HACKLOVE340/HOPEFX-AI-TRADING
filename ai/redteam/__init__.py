# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Red Team — adversary simulation and security testing capability suite.

**Jailbreak and adversarial testing (existing)**
* ``jailbreak``  -- scores USER input for jailbreak techniques (persona
                    override, hypothetical framing, refusal suppression,
                    encoded payloads) on top of ``ai.guardrails.untrusted.scan``.
* ``moderation`` -- rule-based moderation of financial-promotion abuse that a
                    trading platform must not emit or relay (guaranteed
                    returns, pump coordination, impersonating a regulator).
* ``adversarial``-- mutates seed attacks (case, leetspeak, zero-width,
                    spacing, base64) and measures a detector's detection rate
                    per mutation, so evasions are counted rather than assumed.
* ``campaign``   -- red-team findings ledger: reproducer, severity, owner,
                    status; a finding closes only with a regression test named
                    and a closer other than the reporter.

**Intelligence core (new)**
* ``intelligence`` -- adversary reasoning engine, attack-path graph, evidence
                     model, and mission planner.

**25 specialist capability adapters (new)**
* ``capabilities`` -- 25 division adapters covering adversary intelligence,
                      penetration testing, AI/LLM red team, agent security,
                      fraud, social engineering, cloud, containers, network,
                      identity, application, malware, model integrity, supply
                      chain, reverse engineering, threat hunting, financial
                      trading security, data privacy, resilience, purple
                      team, payments/wallets, cryptography/secrets,
                      ransomware/BCDR, deception, and security architecture.

**Policy enforcement (new)**
* ``policy`` -- execution gateway with kill switch, scope validation, human
                approval, rate limiting, and audit trail.

**Isolated execution infrastructure (new)**
* ``isolation`` -- per-mission ephemeral state: synthetic accounts, paper
                  brokers, fake ledgers. Nothing here can reach a real venue.
* ``evidence``  -- hash-chained, append-only evidence log. Each entry
                  digests the previous, so tampering breaks the chain.
* ``sandbox``   -- bounded executor that wraps adapter execution with
                  timeout, output capture, and evidence collection.

**Purple team + learning (new)**
* ``purple``    -- bridges Red Team findings to the campaign ledger and
                  security memory; enforces close-only-with-regression-test.
* ``learning``  -- security memory, institutional learning, and vulnerability
                  prioritization. Derives patterns from historical findings.
* ``council``   -- 9-agent adversarial council for collaborative attack
                  reasoning. Intelligence-level only; recommends, never executes.

**Phase 7 — independent release assurance (new)**
* ``adaptive``  -- adaptive testing intelligence: plans the next tests to
                  run based on risk state, findings, and coverage gaps.
* ``detection`` -- detection engineering intelligence: assesses control
                  coverage, identifies gaps, and recommends detections.
* ``assurance`` -- independent release gate: seven-point assessment that
                  produces a go/no-go decision before any promotion to live
                  trading. Re-derives everything independently.

All deterministic heuristics and safe internal simulations. No network calls,
no model calls, no autonomous action. The load-bearing controls remain the
approval gates downstream.
"""

from ai.redteam.intelligence import (
    AttackPathGraph,
    GraphNode,
    GraphEdge,
    EvidenceRecord,
    AttackHypothesis,
    ReasoningReport,
    AdversaryReasoningEngine,
    MissionPhase,
    Mission,
    MissionPlanner,
    OperatingLevel,
)
from ai.redteam.capabilities import (
    RedTeamAdapterSpec,
    AdapterResult,
    RedTeamAdapter,
    build_red_team_registry,
)
from ai.redteam.policy import (
    DecisionCode,
    GatewayDecision,
    ScopeEntry,
    AuditEntry,
    RedTeamPolicyGateway,
)
from ai.redteam.isolation import (
    SyntheticAccount,
    PaperOrder,
    PaperPosition,
    PaperBroker,
    FakeLedger,
    IsolationContext,
)
from ai.redteam.evidence import (
    EvidenceEntry,
    EvidenceCollector,
)
from ai.redteam.sandbox import (
    SandboxResult,
    RedTeamSandbox,
)
from ai.redteam.learning import (
    SecurityMemoryEntry,
    SecurityMemory,
    PriorityScore,
    VulnerabilityPrioritizer,
    InstitutionalLearner,
)
from ai.redteam.council import (
    CouncilMember,
    CouncilVerdict,
    AdversarialCouncil,
)
from ai.redteam.purple import (
    FindingReport,
    RemediationVerification,
    PurpleTeamIntegration,
)
from ai.redteam.adaptive import (
    TestCandidate,
    AdaptiveTestPlan,
    AdaptiveTestingEngine,
)
from ai.redteam.detection import (
    DetectionCoverage,
    DetectionGap,
    DetectionCoverageReport,
    DetectionEngineeringEngine,
)
from ai.redteam.assurance import (
    GateCheck,
    ReleaseGateDecision,
    IndependentReleaseAssurance,
)
from ai.redteam.executor import (
    TestExecutionRecord,
    CycleReport,
    AdaptiveTestingExecutor,
)
from ai.redteam.release_cache import (
    CachedDecision,
    ReleaseGateCache,
)
from ai.redteam.council_pipeline import (
    CouncilActionPlan,
    CouncilActionPipeline,
)
from ai.redteam.self_assessment import (
    SelfAssessmentCheck,
    SelfAssessmentReport,
    RedTeamSelfAssessment,
)

__all__ = [
    # Intelligence core
    "OperatingLevel",
    "AttackPathGraph",
    "GraphNode",
    "GraphEdge",
    "EvidenceRecord",
    "AttackHypothesis",
    "ReasoningReport",
    "AdversaryReasoningEngine",
    "MissionPhase",
    "Mission",
    "MissionPlanner",
    # Capability adapters
    "RedTeamAdapterSpec",
    "AdapterResult",
    "RedTeamAdapter",
    "build_red_team_registry",
    # Policy enforcement
    "DecisionCode",
    "GatewayDecision",
    "ScopeEntry",
    "AuditEntry",
    "RedTeamPolicyGateway",
    # Isolated execution
    "SyntheticAccount",
    "PaperOrder",
    "PaperPosition",
    "PaperBroker",
    "FakeLedger",
    "IsolationContext",
    "EvidenceEntry",
    "EvidenceCollector",
    "SandboxResult",
    "RedTeamSandbox",
    # Purple team + learning
    "SecurityMemoryEntry",
    "SecurityMemory",
    "PriorityScore",
    "VulnerabilityPrioritizer",
    "InstitutionalLearner",
    "CouncilMember",
    "CouncilVerdict",
    "AdversarialCouncil",
    "FindingReport",
    "RemediationVerification",
    "PurpleTeamIntegration",
    # Phase 7: adaptive testing, detection engineering, release assurance
    "TestCandidate",
    "AdaptiveTestPlan",
    "AdaptiveTestingEngine",
    "DetectionCoverage",
    "DetectionGap",
    "DetectionCoverageReport",
    "DetectionEngineeringEngine",
    "GateCheck",
    "ReleaseGateDecision",
    "IndependentReleaseAssurance",
    # Phase 7: adaptive testing execution loop
    "TestExecutionRecord",
    "CycleReport",
    "AdaptiveTestingExecutor",
    "CachedDecision",
    "ReleaseGateCache",
    "CouncilActionPlan",
    "CouncilActionPipeline",
    # Master Spec §6.7 — Red Team self-assessment
    "SelfAssessmentCheck",
    "SelfAssessmentReport",
    "RedTeamSelfAssessment",
]
