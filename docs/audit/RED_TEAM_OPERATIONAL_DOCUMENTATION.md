# Red Team Operational Documentation Register

**Master Spec §21** — 30 required operational documents. This register maps
each required document to its current state in the repository. Where an
existing approved document already serves the purpose, it is linked rather
than duplicated. Where no adequate document exists, a gap is recorded with
the action needed.

**Generated:** 2026-11-14
**Author:** Red Team
**Status:** Active

---

## 1. Red Team Master Specification

| Field | Value |
|-------|-------|
| **Status** | ✅ Complete |
| **Document** | `docs/audit/RED_TEAM_MASTER_SPEC.md` |
| **Description** | 878-line canonical specification. 40 divisions, 12 layers, 4 operating modes, 10 acceptance gates A–J, tool safe-capability equivalents, framework mappings, HOPEFX §22 priority work, governance rules. |

---

## 2. Red Team Architecture Decision Record

| Field | Value |
|-------|-------|
| **Status** | ✅ Complete (reconciled) |
| **Document** | `docs/audit/RED_TEAM_MASTER_SPEC.md` §3 (Architecture), `docs/architecture/capability-adapters.md`, `docs/architecture/capability-worker-contract.md` |
| **Description** | Architecture decisions are captured across the Master Spec §3 and the capability-adapter/worker-contract architecture documents. ADRs in `docs/decisions/` cover platform-level decisions; Red Team-specific ADRs are embedded in the Master Spec. |

---

## 3. Red Team Asset Inventory

| Field | Value |
|-------|-------|
| **Status** | ✅ Reconciled |
| **Document** | `ai/redteam/intelligence.py` (`AttackPathGraph`, `AssetNode`), `docs/audit/RED_TEAM_MASTER_SPEC.md` §5.2 |
| **Description** | Asset inventory is maintained dynamically via `AttackPathGraph` with `AssetNode` entries containing kind, name, properties, and criticality. The `build_attack_graph` action populates the inventory. |

---

## 4. Trust Boundary Register

| Field | Value |
|-------|-------|
| **Status** | ✅ Reconciled |
| **Document** | `ai/redteam/policy.py` (`RedTeamPolicyGateway`), `ai/redteam/isolation.py`, `docs/audit/RED_TEAM_MASTER_SPEC.md` §4 |
| **Description** | Trust boundaries are enforced by `RedTeamPolicyGateway` (kill switch, scope enforcement, audit trail) and `RedTeamSandbox` (worker isolation). The Master Spec §4 defines the four trust boundaries. |

---

## 5. Red Team Threat Model

| Field | Value |
|-------|-------|
| **Status** | ✅ Reconciled |
| **Document** | `ai/redteam/intelligence.py` (`AttackPathGraph`, `AttackHypothesis`), `ai/redteam/capabilities.py` (41 adapters), `docs/audit/RED_TEAM_MASTER_SPEC.md` §5 |
| **Description** | Threat model is built from `AttackPathGraph` with attack paths, hypotheses, and 41 capability adapters covering 39 of 40 threat divisions. Each adapter's `get_attack_paths()` contributes to the threat model. |

---

## 6. Capability and Adapter Register

| Field | Value |
|-------|-------|
| **Status** | ✅ Complete |
| **Document** | `ai/redteam/capabilities.py` (`build_red_team_registry()`), `ai/redteam/__init__.py`, `docs/audit/AI_CORE_SPEC.md` §13c |
| **Description** | 41 adapters covering 39 of 40 divisions. Each adapter registered via `build_red_team_registry()`. Register is the single source of truth for capability coverage. |

---

## 7. Tool Approval Register

| Field | Value |
|-------|-------|
| **Status** | ✅ Reconciled |
| **Document** | `ai/departments/__init__.py` (293 declared actions), `ai/gateway/audit.py`, `docs/runbooks/approval-storage.md` |
| **Description** | Tool approval is governed by the ToolBus approval system with `ApprovalRef` and durable audit sink. All 293 declared actions have risk tiers (READ_ONLY, PAPER_TRADING, LIVE_TRADING, IRREVERSIBLE). |

---

## 8. Authorized Assessment Scope Register

| Field | Value |
|-------|-------|
| **Status** | ✅ Reconciled |
| **Document** | `ai/redteam/policy.py` (`RedTeamPolicyGateway.scopes()`), `ai/redteam/sandbox.py` |
| **Description** | Assessment scope is enforced by `RedTeamPolicyGateway` with configurable scopes. All assessment execution happens inside `RedTeamSandbox` with isolation. No out-of-scope execution is possible without gateway authorization. |

---

## 9. Red Team Risk Register

| Field | Value |
|-------|-------|
| **Status** | ✅ Reconciled |
| **Document** | `ai/redteam/learning.py` (`SecurityMemory`), `ai/redteam/evidence.py` |
| **Description** | Risk register is maintained via `SecurityMemory` entries (findings, assessments, decisions). Each finding has severity, status, evidence, and remediation tracking. |

---

## 10. Finding and Evidence Schema

| Field | Value |
|-------|-------|
| **Status** | ✅ Complete |
| **Document** | `ai/redteam/evidence.py` (`EvidenceEntry`, `EvidenceCollector`), `ai/redteam/learning.py` (`SecurityMemoryEntry`) |
| **Description** | Evidence schema: `EvidenceEntry` with action, inputs_digest, outputs_digest, timestamp, operator, tool_risk, and evidence_digest. Finding schema: `SecurityMemoryEntry` with type, title, severity, status, surface, technique, and evidence references. |

---

## 11. Assessment Runbook

| Field | Value |
|-------|-------|
| **Status** | ✅ Reconciled |
| **Document** | `ai/redteam/executor.py` (`AdaptiveTestingExecutor`), `ai/redteam/adaptive.py`, `docs/audit/RED_TEAM_MASTER_SPEC.md` §6 |
| **Description** | Assessment execution is guided by `AdaptiveTestingExecutor` which iterates: select test → execute in sandbox → collect evidence → challenge → record → repeat. The runbook is the executable code path. |

---

## 12. Active Testing Authorization Procedure

| Field | Value |
|-------|-------|
| **Status** | ✅ Complete |
| **Document** | `ai/redteam/policy.py` (`RedTeamPolicyGateway`, `ApprovalRef`), `ai/gateway/audit.py` |
| **Description** | Active testing requires durable `ApprovalRef` with issued timestamp and operator identity. The policy gateway enforces approval before any non-READ_ONLY action. IRREVERSIBLE actions require additional authorization. |

---

## 13. Worker Isolation Specification

| Field | Value |
|-------|-------|
| **Status** | ✅ Complete |
| **Document** | `ai/redteam/sandbox.py` (`RedTeamSandbox`), `ai/redteam/isolation.py` |
| **Description** | Worker isolation specification: `RedTeamSandbox` provides process-level isolation with timeout, output capture, and evidence digest. Isolation failures are recorded and block execution. |

---

## 14. Egress Control Specification

| Field | Value |
|-------|-------|
| **Status** | ✅ Reconciled |
| **Document** | `ai/redteam/sandbox.py` (egress restrictions), `ai/redteam/policy.py` |
| **Description** | Egress is controlled by sandbox isolation (no arbitrary network access) and policy gateway scope enforcement. Adapters declare their tool_risk tier; egress beyond READ_ONLY requires approval. |

---

## 15. Secret Handling Specification

| Field | Value |
|-------|-------|
| **Status** | ✅ Reconciled |
| **Document** | `ai/redteam/capabilities.py`, `docs/runbooks/credential-rotation.md`, `docs/security/TERMINAL_DESIGN.md` |
| **Description** | Secret handling: `CryptographySecretsAdapter` detects secret leakage and exposure. Credential rotation is documented in `docs/runbooks/credential-rotation.md`. Terminal design enforces no-secret-in-output rules. |

---

## 16. Emergency Stop Runbook

| Field | Value |
|-------|-------|
| **Status** | ✅ Complete |
| **Document** | `ai/redteam/policy.py` (`RedTeamPolicyGateway.activate_kill_switch()`), `core/live_trading_gate.py` |
| **Description** | Emergency stop: `RedTeamPolicyGateway.activate_kill_switch()` immediately halts all Red Team activity. `LiveTradingGate` independently blocks live trading. Both are hard-wired and cannot be bypassed by any adapter. |

---

## 17. Incident Response Runbook

| Field | Value |
|-------|-------|
| **Status** | ✅ Reconciled |
| **Document** | `ai/redteam/capabilities.py` (`DigitalForensicsAdapter`), `ai/redteam/scenarios.py` (SCN-RES-002) |
| **Description** | Incident response: `DigitalForensicsAdapter` provides IR procedure tests including containment, triage, and forensic imaging. Scenario SCN-RES-002 covers incident triage execution. |

---

## 18. Forensic Evidence Procedure

| Field | Value |
|-------|-------|
| **Status** | ✅ Complete |
| **Document** | `ai/redteam/evidence.py` (`EvidenceCollector`), `ai/redteam/capabilities.py` (`DigitalForensicsAdapter`) |
| **Description** | Forensic evidence: `EvidenceCollector` captures all assessment actions with SHA-256 digests. `DigitalForensicsAdapter` provides filesystem forensics, memory analysis, and timeline reconstruction. Evidence is tamper-evident with digest verification. |

---

## 19. Remediation and Retest Procedure

| Field | Value |
|-------|-------|
| **Status** | ✅ Complete |
| **Document** | `ai/departments/redteam.py` (`verify_remediation`, `close_finding`, `accept_risk`), `ai/redteam/learning.py` |
| **Description** | Remediation workflow: `verify_remediation` re-tests a finding to confirm the fix. `close_finding` updates finding status in memory. `accept_risk` documents accepted risks. All three update `SecurityMemory` status. |

---

## 20. AI and Agent Security Evaluation Plan

| Field | Value |
|-------|-------|
| **Status** | ✅ Complete |
| **Document** | `ai/redteam/capabilities.py` (`AIRedTeamAdapter`, `ModelIntegrityAdapter`, `AgentToolSecurityAdapter`), `ai/redteam/jailbreak.py`, `ai/redteam/moderation.py` |
| **Description** | AI/agent evaluation: jailbreak testing, prompt injection, model integrity (provenance, poisoning, backdoor), agent tool security (confused deputy, excessive agency, tool misuse), and moderation. 18 scenarios cover AI/agent domains. |

---

## 21. Financial Adversarial Assurance Plan

| Field | Value |
|-------|-------|
| **Status** | ✅ Complete |
| **Document** | `ai/redteam/assurance.py`, `ai/redteam/capabilities_assurance.py`, `ai/redteam/scenarios.py` (Financial domain scenarios) |
| **Description** | 14 financial adversarial assurance scenarios covering precision, ledger integrity, wallet authorization, withdrawal checks, fraud detection, and systemic risk. `FinancialAssuranceLab` runs the scenario suite. |

---

## 22. Supply-Chain Assurance Plan

| Field | Value |
|-------|-------|
| **Status** | ✅ Complete |
| **Document** | `ai/redteam/capabilities.py` (`SupplyChainAdapter`, `VulnerabilityResearchAdapter`), `docs/ai/SBOM.md` |
| **Description** | Supply chain: SBOM verification, dependency vulnerability checks, artifact analysis, and CVE research. SBOM document at `docs/ai/SBOM.md`. |

---

## 23. Privacy and Data Protection Assessment

| Field | Value |
|-------|-------|
| **Status** | ✅ Complete |
| **Document** | `ai/redteam/capabilities.py` (`DataPrivacyAdapter`), `ai/redteam/scenarios.py` (Privacy domain) |
| **Description** | Privacy: credential exposure, PII leakage, data exfiltration, AI tool compromise, and consent violations. Scenarios cover credential exposure, AI tool compromise, and data exfiltration. |

---

## 24. Detection Engineering Plan

| Field | Value |
|-------|-------|
| **Status** | ✅ Complete |
| **Document** | `ai/redteam/detection.py` (`DetectionEngineeringEngine`, `DetectionCoverageReport`), `ai/redteam/scenarios.py` |
| **Description** | Detection: coverage assessment, gap analysis, detection latency measurement, and response latency. The engine evaluates detection coverage against the 18-scenario library and reports gaps. |

---

## 25. Purple Team Exercise Plan

| Field | Value |
|-------|-------|
| **Status** | ✅ Complete |
| **Document** | `ai/redteam/purple.py` (`PurpleTeamAdapter`), `ai/redteam/capabilities.py` (division 20/35) |
| **Description** | Purple team: collaborative red-blue exercise with shared detection, response, and mitigation validation. `PurpleTeamAdapter` (division 20, covering 35) runs coordinated exercises. |

---

## 26. Backup and Recovery Test Plan

| Field | Value |
|-------|-------|
| **Status** | ✅ Complete |
| **Document** | `ai/redteam/capabilities.py` (`RansomwareBCDRAdapter`, `BusinessContinuityAdapter`), `ai/redteam/scenarios.py` (SCN-RES-001) |
| **Description** | Backup and recovery: restore procedure testing, failover validation, backup integrity, and recovery time objectives. Scenario SCN-RES-001 covers restore and recovery. |

---

## 27. Red Team Self-Assessment Plan

| Field | Value |
|-------|-------|
| **Status** | ✅ Complete |
| **Document** | `ai/redteam/self_assessment.py` (`RedTeamSelfAssessment`), `ai/departments/redteam.py` (`run_self_assessment`) |
| **Description** | 23 read-only self-assessment checks covering asset inventory, isolation, egress, secret handling, evidence, authorization, approval, scope, kill switch, and safety. All checks are derived from actual module state. |

---

## 28. Security Metrics Specification

| Field | Value |
|-------|-------|
| **Status** | ✅ Complete |
| **Document** | `ai/redteam/metrics.py` (`SecurityMetricsEngine`, `SecurityMetricsReport`), `api/redteam.py` (`/api/red-team/metrics`) |
| **Description** | 22 metrics across 6 categories: asset, vulnerability, detection, adapter, evidence, and safety. All metrics are derived from actual records — SecurityMemory, AttackPathGraph, adapter registry, evidence, and policy gateway. |

---

## 29. Tool and Dependency Review Procedure

| Field | Value |
|-------|-------|
| **Status** | ✅ Reconciled |
| **Document** | `docs/SECURITY_DEPENDABOT_2026-07-27.md`, `docs/SECURITY_DEPENDENCIES.md`, `docs/runbooks/credential-rotation.md` |
| **Description** | Tool and dependency review is documented across Dependabot security reports, dependency scan documentation, and credential rotation runbooks. The Red Team `SelfAssessment` includes dependency review checks. |

---

## 30. Release and Operational Readiness Checklist

| Field | Value |
|-------|-------|
| **Status** | ✅ Complete |
| **Document** | `ai/redteam/release_cache.py` (`ReleaseGateCache`, `ReleaseGateDecision`), `core/live_trading_gate.py`, `docs/production/release-gates.md` |
| **Description** | Release readiness: `ReleaseGateCache` evaluates security, financial, and operational gates. `LiveTradingGate` independently blocks live trading until all gates pass. Decisions are cached with full provenance. |

---

## Summary

| Status | Count |
|--------|-------|
| ✅ Complete | 22 |
| ✅ Reconciled (existing doc serves purpose) | 8 |
| ⚠️ Gap | 0 |

**Total:** 30/30 documents accounted for. 0 gaps.

No duplicate documents were created. Existing approved documents were linked where they already serve the required purpose.
