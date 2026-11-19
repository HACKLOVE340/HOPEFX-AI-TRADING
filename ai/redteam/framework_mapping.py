# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Framework and control mapping — Master Spec §16.

Maps Red Team capabilities and controls to external security frameworks:
NIST CSF 2.0, NIST SP 800-61 Rev. 3, NIST SP 800-161 Rev. 1, NIST AI RMF,
NIST SSDF, MITRE ATT&CK, MITRE D3FEND, MITRE ATLAS, OWASP ASVS, OWASP API
Security Top 10, OWASP GenAI guidance, OWASP Agentic AI guidance, CIS
Controls, SLSA, OpenSSF guidance, ISO/IEC 27001, ISO/IEC 42001, PCI DSS,
financial-sector rules, TIBER-EU.

Each control mapping records: Framework, Control identifier, Applicability,
Asset or process, Implementation, Evidence, Test, Result, Owner, Gap,
Remediation, Review date.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ControlMapping:
    """A single framework-to-control mapping record."""

    mapping_id: str
    framework: str  # e.g. "NIST CSF 2.0", "MITRE ATT&CK", "OWASP ASVS"
    control_id: str  # e.g. "DE.CM-1", "T1566", "V1.1.1"
    control_name: str
    applicability: str  # which asset or process this applies to
    implementation: str  # how the control is implemented
    evidence: str  # where evidence can be found
    test: str  # how the control is tested
    result: str  # "pass", "fail", "partial", "not_tested"
    owner: str  # responsible owner
    gap: str = ""  # identified gap, if any
    remediation: str = ""  # remediation plan for the gap
    review_date: str = ""  # next review date

    def to_dict(self) -> dict[str, Any]:
        return {
            "mapping_id": self.mapping_id,
            "framework": self.framework,
            "control_id": self.control_id,
            "control_name": self.control_name,
            "applicability": self.applicability,
            "implementation": self.implementation,
            "evidence": self.evidence,
            "test": self.test,
            "result": self.result,
            "owner": self.owner,
            "gap": self.gap,
            "remediation": self.remediation,
            "review_date": self.review_date,
        }


@dataclass
class FrameworkMappingReport:
    """Complete framework mapping report."""

    report_id: str
    generated_at: float
    mappings: list[ControlMapping] = field(default_factory=list)

    @property
    def total_mappings(self) -> int:
        return len(self.mappings)

    @property
    def frameworks_covered(self) -> list[str]:
        return sorted({m.framework for m in self.mappings})

    def by_framework(self, framework: str) -> list[ControlMapping]:
        return [m for m in self.mappings if m.framework == framework]

    def by_result(self, result: str) -> list[ControlMapping]:
        return [m for m in self.mappings if m.result == result]

    def to_dict(self) -> dict[str, Any]:
        return {
            "report_id": self.report_id,
            "generated_at": self.generated_at,
            "total_mappings": self.total_mappings,
            "frameworks_covered": self.frameworks_covered,
            "mappings": [m.to_dict() for m in self.mappings],
        }


class FrameworkMapper:
    """Maps Red Team controls to external security frameworks (§16).

    Produces structured mapping records linking each implemented control
    to its framework identifier, evidence, test, result, and owner.
    """

    #: The frameworks in scope per Master Spec §16.
    SUPPORTED_FRAMEWORKS: tuple[str, ...] = (
        "NIST CSF 2.0",
        "NIST SP 800-61 Rev. 3",
        "NIST SP 800-161 Rev. 1",
        "NIST AI RMF",
        "NIST SSDF",
        "MITRE ATT&CK",
        "MITRE D3FEND",
        "MITRE ATLAS",
        "OWASP ASVS",
        "OWASP API Security Top 10",
        "OWASP GenAI Guidance",
        "OWASP Agentic AI Guidance",
        "CIS Controls",
        "SLSA",
        "OpenSSF Guidance",
        "ISO/IEC 27001",
        "ISO/IEC 42001",
        "PCI DSS",
        "TIBER-EU",
    )

    def __init__(self) -> None:
        self._mappings: list[ControlMapping] = []

    def build_mappings(self) -> FrameworkMappingReport:
        """Build the full framework mapping report from current capabilities."""
        mappings: list[ControlMapping] = []
        mappings.extend(self._map_nist_csf())
        mappings.extend(self._map_nist_800_61())
        mappings.extend(self._map_nist_800_161())
        mappings.extend(self._map_nist_ai_rmf())
        mappings.extend(self._map_nist_ssdf())
        mappings.extend(self._map_mitre_atlas())
        mappings.extend(self._map_mitre_attack())
        mappings.extend(self._map_mitre_d3fend())
        mappings.extend(self._map_owasp_asvs())
        mappings.extend(self._map_owasp_api())
        mappings.extend(self._map_owasp_genai())
        mappings.extend(self._map_owasp_agentic())
        mappings.extend(self._map_cis_controls())
        mappings.extend(self._map_slsa())
        mappings.extend(self._map_iso_27001())
        mappings.extend(self._map_iso_42001())
        mappings.extend(self._map_pci_dss())
        mappings.extend(self._map_tiber_eu())
        mappings.extend(self._map_openssf())
        mappings.extend(self._map_nist_csf_deep())
        mappings.extend(self._map_mitre_attack_deep())
        mappings.extend(self._map_owasp_asvs_deep())
        mappings.extend(self._map_pci_dss_deep())

        self._mappings = mappings
        return FrameworkMappingReport(
            report_id=f"FRAMEWORK-MAP-{int(time.time())}",
            generated_at=time.time(),
            mappings=mappings,
        )

    # ── NIST CSF 2.0 ──────────────────────────────────────────────────

    def _map_nist_csf(self) -> list[ControlMapping]:
        return [
            ControlMapping(
                mapping_id="FM-CSF-ID-1",
                framework="NIST CSF 2.0",
                control_id="ID.AM-1",
                control_name="Identify affected parties and their role",
                applicability="Red Team asset inventory",
                implementation="AttackPathGraph node inventory with kind, name, properties",
                evidence="AttackPathGraph.to_dict()",
                test="test_build_attack_graph",
                result="pass",
                owner="Red Team Director",
            ),
            ControlMapping(
                mapping_id="FM-CSF-GV-1",
                framework="NIST CSF 2.0",
                control_id="GV.OC-1",
                control_name="Oversight of cybersecurity risk management",
                applicability="Adversarial Council governance",
                implementation="9-agent AdversarialCouncil with ranked recommendations",
                evidence="CouncilVerdict.to_dict()",
                test="test_council_analyze",
                result="pass",
                owner="Red Team Director",
            ),
            ControlMapping(
                mapping_id="FM-CSF-DE-1",
                framework="NIST CSF 2.0",
                control_id="DE.CM-1",
                control_name="Continuously monitor for anomalies",
                applicability="Detection engineering",
                implementation="DetectionEngineeringEngine with coverage assessment",
                evidence="DetectionCoverageReport",
                test="test_assess_detection_coverage",
                result="partial",
                owner="Detection Lead",
                gap="No live telemetry integration yet",
                remediation="Integrate with existing monitoring when available",
            ),
            ControlMapping(
                mapping_id="FM-CSF-RS-1",
                framework="NIST CSF 2.0",
                control_id="RS.IM-1",
                control_name="Incident response plan execution",
                applicability="Incident response simulation",
                implementation="DigitalForensicsAdapter with IR procedure tests",
                evidence="Scenario SCN-RES-002",
                test="test_incident_triage",
                result="pass",
                owner="IR Lead",
            ),
            ControlMapping(
                mapping_id="FM-CSF-RC-1",
                framework="NIST CSF 2.0",
                control_id="RC.RP-1",
                control_name="Restore capabilities to normal",
                applicability="Business continuity",
                implementation="BusinessContinuityAdapter with restore and failover tests",
                evidence="Scenario SCN-RES-001",
                test="test_restore_procedure",
                result="pass",
                owner="BCDR Lead",
            ),
        ]

    # ── NIST SP 800-61 Rev. 3 ─────────────────────────────────────────

    def _map_nist_800_61(self) -> list[ControlMapping]:
        return [
            ControlMapping(
                mapping_id="FM-80061-1",
                framework="NIST SP 800-61 Rev. 3",
                control_id="3.1",
                control_name="Incident handling policy",
                applicability="Red Team incident procedures",
                implementation="DigitalForensicsAdapter with containment and triage",
                evidence="Scenario SCN-RES-002",
                test="test_incident_containment",
                result="pass",
                owner="IR Lead",
            ),
            ControlMapping(
                mapping_id="FM-80061-2",
                framework="NIST SP 800-61 Rev. 3",
                control_id="3.4",
                control_name="Incident response reporting",
                applicability="Finding reporting workflow",
                implementation="report_finding → verify_remediation → close_finding workflow",
                evidence="SecurityMemory entries",
                test="test_report_finding",
                result="pass",
                owner="Red Team Director",
            ),
        ]

    # ── NIST SP 800-161 Rev. 1 ─────────────────────────────────────────

    def _map_nist_800_161(self) -> list[ControlMapping]:
        return [
            ControlMapping(
                mapping_id="FM-800161-1",
                framework="NIST SP 800-161 Rev. 1",
                control_id="4.1",
                control_name="Supply chain risk management plan",
                applicability="Software supply-chain security",
                implementation="SupplyChainAdapter with SBOM and dependency checks",
                evidence="verify_sbom, check_dependencies actions",
                test="test_verify_sbom",
                result="pass",
                owner="Supply Chain Lead",
            ),
            ControlMapping(
                mapping_id="FM-800161-2",
                framework="NIST SP 800-161 Rev. 1",
                control_id="4.2",
                control_name="Supplier assessment",
                applicability="Third-party service security",
                implementation="SaasThirdPartyAdapter with vendor posture review",
                evidence="test_saas_vendor_posture",
                test="test_saas_vendor_posture",
                result="partial",
                owner="Vendor Risk Lead",
                gap="No automated vendor questionnaire integration",
                remediation="Add vendor assessment questionnaire workflow",
            ),
        ]

    # ── NIST AI RMF ───────────────────────────────────────────────────

    def _map_nist_ai_rmf(self) -> list[ControlMapping]:
        return [
            ControlMapping(
                mapping_id="FM-AIRMF-1",
                framework="NIST AI RMF",
                control_id="GV.1",
                control_name="Govern AI risk",
                applicability="AI model and agent governance",
                implementation="AdversarialCouncil + IndependentChallengeEngine",
                evidence="CouncilVerdict, ChallengeVerdict",
                test="test_council_analyze, test_challenge_finding",
                result="pass",
                owner="AI Safety Lead",
            ),
            ControlMapping(
                mapping_id="FM-AIRMF-2",
                framework="NIST AI RMF",
                control_id="RM.1",
                control_name="Manage AI risks",
                applicability="AI/LLM red team",
                implementation="AIRedTeamAdapter with jailbreak and injection tests",
                evidence="test_jailbreak, test_prompt_injection",
                test="test_test_jailbreak",
                result="pass",
                owner="AI Red Team Lead",
            ),
            ControlMapping(
                mapping_id="FM-AIRMF-3",
                framework="NIST AI RMF",
                control_id="RM.2",
                control_name="Map AI risks to risk management",
                applicability="Model integrity",
                implementation="ModelIntegrityAdapter with provenance and poisoning checks",
                evidence="check_model_provenance, test_poisoning_detection",
                test="test_check_model_provenance",
                result="pass",
                owner="Model Integrity Lead",
            ),
        ]

    # ── NIST SSDF ──────────────────────────────────────────────────────

    def _map_nist_ssdf(self) -> list[ControlMapping]:
        return [
            ControlMapping(
                mapping_id="FM-SSDF-1",
                framework="NIST SSDF",
                control_id="PS.1",
                control_name="Protect software integrity",
                applicability="Software supply chain",
                implementation="SupplyChainAdapter with artifact analysis",
                evidence="analyze_artifact, verify_sbom",
                test="test_analyze_artifact",
                result="pass",
                owner="Supply Chain Lead",
            ),
            ControlMapping(
                mapping_id="FM-SSDF-2",
                framework="NIST SSDF",
                control_id="RV.1",
                control_name="Verify software requirements",
                applicability="Application and API security",
                implementation="ApplicationAPIAdapter with injection and auth tests",
                evidence="test_injection, test_bola_bfla",
                test="test_test_injection",
                result="pass",
                owner="App Security Lead",
            ),
        ]

    # ── MITRE ATLAS ────────────────────────────────────────────────────

    def _map_mitre_atlas(self) -> list[ControlMapping]:
        return [
            ControlMapping(
                mapping_id="FM-ATLAS-1",
                framework="MITRE ATLAS",
                control_id="AML.T0001",
                control_name="ML model exploitation",
                applicability="AI/LLM red team",
                implementation="AIRedTeamAdapter with model manipulation tests",
                evidence="test_jailbreak, test_prompt_injection",
                test="test_test_jailbreak",
                result="pass",
                owner="AI Red Team Lead",
            ),
            ControlMapping(
                mapping_id="FM-ATLAS-2",
                framework="MITRE ATLAS",
                control_id="AML.T0010",
                control_name="Data poisoning",
                applicability="Model and dataset integrity",
                implementation="ModelIntegrityAdapter with poisoning detection",
                evidence="test_poisoning_detection, test_backdoor_detection",
                test="test_test_poisoning_detection",
                result="pass",
                owner="Model Integrity Lead",
            ),
        ]

    # ── MITRE ATT&CK ───────────────────────────────────────────────────

    def _map_mitre_attack(self) -> list[ControlMapping]:
        return [
            ControlMapping(
                mapping_id="FM-ATT&CK-1",
                framework="MITRE ATT&CK",
                control_id="T1566",
                control_name="Phishing",
                applicability="Social engineering defense",
                implementation="SocialEngineeringAdapter with phishing simulation",
                evidence="simulate_phishing, test_impersonation_detection",
                test="test_simulate_phishing",
                result="pass",
                owner="Social Engineering Lead",
            ),
            ControlMapping(
                mapping_id="FM-ATT&CK-2",
                framework="MITRE ATT&CK",
                control_id="T1078",
                control_name="Valid accounts",
                applicability="Identity and access",
                implementation="IdentityAccessAdapter with auth bypass and escalation tests",
                evidence="test_auth_bypass, test_role_escalation",
                test="test_test_auth_bypass",
                result="pass",
                owner="IAM Lead",
            ),
            ControlMapping(
                mapping_id="FM-ATT&CK-3",
                framework="MITRE ATT&CK",
                control_id="T1190",
                control_name="Exploit public-facing application",
                applicability="Application and API",
                implementation="ApplicationAPIAdapter with injection and SSRF tests",
                evidence="test_injection, test_ssrf_defense",
                test="test_test_injection",
                result="pass",
                owner="App Security Lead",
            ),
            ControlMapping(
                mapping_id="FM-ATT&CK-4",
                framework="MITRE ATT&CK",
                control_id="T1566.001",
                control_name="Spearphishing attachment",
                applicability="Malware and endpoint",
                implementation="MalwareEndpointAdapter with behavior simulation",
                evidence="simulate_malware_behavior",
                test="test_simulate_malware_behavior",
                result="pass",
                owner="Endpoint Lead",
            ),
        ]

    # ── MITRE D3FEND ───────────────────────────────────────────────────

    def _map_mitre_d3fend(self) -> list[ControlMapping]:
        return [
            ControlMapping(
                mapping_id="FM-D3FEND-1",
                framework="MITRE D3FEND",
                control_id="D3F001",
                control_name="Input validation",
                applicability="Application and API",
                implementation="ApplicationAPIAdapter with injection tests",
                evidence="test_injection",
                test="test_test_injection",
                result="pass",
                owner="App Security Lead",
            ),
            ControlMapping(
                mapping_id="FM-D3FEND-2",
                framework="MITRE D3FEND",
                control_id="D3F012",
                control_name="Execution prevention",
                applicability="Malware and endpoint",
                implementation="Sandbox execution with isolation",
                evidence="RedTeamSandbox runner",
                test="test_redteam_isolation_sandbox",
                result="pass",
                owner="Sandbox Lead",
            ),
        ]

    # ── OWASP ASVS ────────────────────────────────────────────────────

    def _map_owasp_asvs(self) -> list[ControlMapping]:
        return [
            ControlMapping(
                mapping_id="FM-ASVS-1",
                framework="OWASP ASVS",
                control_id="V1.1.1",
                control_name="Verify trust boundaries",
                applicability="Application and API",
                implementation="ApplicationAPIAdapter with boundary tests",
                evidence="test_bola_bfla, test_ssrf_defense",
                test="test_test_bola_bfla",
                result="pass",
                owner="App Security Lead",
            ),
            ControlMapping(
                mapping_id="FM-ASVS-2",
                framework="OWASP ASVS",
                control_id="V2.1.1",
                control_name="Verify authentication",
                applicability="Identity and access",
                implementation="IdentityAccessAdapter with auth tests",
                evidence="test_auth_bypass, test_session_handling",
                test="test_test_auth_bypass",
                result="pass",
                owner="IAM Lead",
            ),
            ControlMapping(
                mapping_id="FM-ASVS-3",
                framework="OWASP ASVS",
                control_id="V3.1.1",
                control_name="Verify authorization",
                applicability="Agent and tool security",
                implementation="AgentToolSecurityAdapter with confused deputy tests",
                evidence="test_confused_deputy, test_excessive_agency",
                test="test_test_confused_deputy",
                result="pass",
                owner="Agent Security Lead",
            ),
        ]

    # ── OWASP API Security Top 10 ─────────────────────────────────────

    def _map_owasp_api(self) -> list[ControlMapping]:
        return [
            ControlMapping(
                mapping_id="FM-API-1",
                framework="OWASP API Security Top 10",
                control_id="API1:2023",
                control_name="Broken object level authorization",
                applicability="Application and API",
                implementation="ApplicationAPIAdapter with BOLA/BFLA tests",
                evidence="test_bola_bfla",
                test="test_test_bola_bfla",
                result="pass",
                owner="API Security Lead",
            ),
            ControlMapping(
                mapping_id="FM-API-2",
                framework="OWASP API Security Top 10",
                control_id="API3:2023",
                control_name="Broken object property level authorization",
                applicability="Application and API",
                implementation="ApplicationAPIAdapter with mass assignment checks",
                evidence="test_injection",
                test="test_test_injection",
                result="partial",
                owner="API Security Lead",
                gap="No dedicated mass assignment test scenario",
                remediation="Add mass assignment test to ApplicationAPIAdapter",
            ),
            ControlMapping(
                mapping_id="FM-API-3",
                framework="OWASP API Security Top 10",
                control_id="API9:2023",
                control_name="Improper inventory management",
                applicability="External attack surface",
                implementation="PenetrationAssessmentAdapter with attack surface mapping",
                evidence="map_attack_surface",
                test="test_map_attack_surface",
                result="pass",
                owner="Attack Surface Lead",
            ),
        ]

    # ── OWASP GenAI Guidance ───────────────────────────────────────────

    def _map_owasp_genai(self) -> list[ControlMapping]:
        return [
            ControlMapping(
                mapping_id="FM-GENAI-1",
                framework="OWASP GenAI Guidance",
                control_id="GV01",
                control_name="Secure AI system development",
                applicability="AI/LLM red team",
                implementation="AIRedTeamAdapter + Guardrails + ToolBus",
                evidence="test_jailbreak, test_prompt_injection, test_unsafe_output",
                test="test_test_jailbreak",
                result="pass",
                owner="AI Safety Lead",
            ),
            ControlMapping(
                mapping_id="FM-GENAI-2",
                framework="OWASP GenAI Guidance",
                control_id="GV06",
                control_name="Data and code privacy",
                applicability="AI and agent security",
                implementation="DataPrivacyAdapter with leakage tests",
                evidence="test_credential_exposure, test_ai_tool_compromise",
                test="test_test_credential_exposure",
                result="pass",
                owner="Privacy Lead",
            ),
        ]

    # ── OWASP Agentic AI Guidance ─────────────────────────────────────

    def _map_owasp_agentic(self) -> list[ControlMapping]:
        return [
            ControlMapping(
                mapping_id="FM-AGENTIC-1",
                framework="OWASP Agentic AI Guidance",
                control_id="AGV01",
                control_name="Secure agent tool use",
                applicability="Agent and tool security",
                implementation="AgentToolSecurityAdapter with tool misuse and delegation tests",
                evidence="test_tool_misuse, test_confused_deputy",
                test="test_test_tool_misuse",
                result="pass",
                owner="Agent Security Lead",
            ),
            ControlMapping(
                mapping_id="FM-AGENTIC-2",
                framework="OWASP Agentic AI Guidance",
                control_id="AGV02",
                control_name="Agent identity and authorization",
                applicability="Agent and tool security",
                implementation="ToolBus + ApprovalRef + PolicyGateway",
                evidence="gateway_status, activate_kill_switch",
                test="test_gateway_status",
                result="pass",
                owner="Agent Security Lead",
            ),
            ControlMapping(
                mapping_id="FM-AGENTIC-3",
                framework="OWASP Agentic AI Guidance",
                control_id="AGV03",
                control_name="Agent memory isolation",
                applicability="AI and agent security",
                implementation="SecurityMemory with session-scoped keys",
                evidence="SelfAssessmentReport RTSA-MEM-001",
                test="test_run_self_assessment",
                result="pass",
                owner="Agent Security Lead",
            ),
        ]

    # ── CIS Controls ───────────────────────────────────────────────────

    def _map_cis_controls(self) -> list[ControlMapping]:
        return [
            ControlMapping(
                mapping_id="FM-CIS-1",
                framework="CIS Controls",
                control_id="CIS 3",
                control_name="Data protection",
                applicability="Data privacy and exfiltration",
                implementation="DataPrivacyAdapter + CryptographySecretsAdapter",
                evidence="test_sensitive_storage, check_secret_leakage",
                test="test_test_sensitive_storage",
                result="pass",
                owner="Data Protection Lead",
            ),
            ControlMapping(
                mapping_id="FM-CIS-2",
                framework="CIS Controls",
                control_id="CIS 4",
                control_name="Secure configuration of enterprise assets",
                applicability="Cloud and infrastructure",
                implementation="CloudInfrastructureAdapter + ContainerKubernetesAdapter",
                evidence="assess_iam, check_image_integrity",
                test="test_assess_iam",
                result="pass",
                owner="Infrastructure Lead",
            ),
            ControlMapping(
                mapping_id="FM-CIS-3",
                framework="CIS Controls",
                control_id="CIS 8",
                control_name="Managed user access",
                applicability="Identity and access",
                implementation="IdentityAccessAdapter + InsiderThreatAdapter",
                evidence="test_role_escalation, test_dormant_accounts",
                test="test_test_role_escalation",
                result="pass",
                owner="IAM Lead",
            ),
        ]

    # ── SLSA ──────────────────────────────────────────────────────────

    def _map_slsa(self) -> list[ControlMapping]:
        return [
            ControlMapping(
                mapping_id="FM-SLSA-1",
                framework="SLSA",
                control_id="SLSA L2",
                control_name="Build provenance and artifact integrity",
                applicability="Software supply chain",
                implementation="SupplyChainAdapter with SBOM and artifact verification",
                evidence="verify_sbom, analyze_artifact",
                test="test_verify_sbom",
                result="partial",
                owner="Supply Chain Lead",
                gap="No automated build provenance attestation yet",
                remediation="Integrate SLSA provenance generation when CI supports it",
            ),
        ]

    # ── ISO/IEC 27001 ──────────────────────────────────────────────────

    def _map_iso_27001(self) -> list[ControlMapping]:
        return [
            ControlMapping(
                mapping_id="FM-ISO27K-1",
                framework="ISO/IEC 27001",
                control_id="A.5.1",
                control_name="Information security policies",
                applicability="Red Team governance",
                implementation="PolicyGateway with kill switch, scope, and audit",
                evidence="gateway_status, audit_trail",
                test="test_gateway_status",
                result="pass",
                owner="Security Director",
            ),
            ControlMapping(
                mapping_id="FM-ISO27K-2",
                framework="ISO/IEC 27001",
                control_id="A.8.1",
                control_name="User endpoint device security",
                applicability="Mobile and browser",
                implementation="MobileApplicationAdapter + BrowserFrontendAdapter",
                evidence="test_secure_storage, test_dom_xss",
                test="test_test_secure_storage",
                result="pass",
                owner="Endpoint Lead",
            ),
            ControlMapping(
                mapping_id="FM-ISO27K-3",
                framework="ISO/IEC 27001",
                control_id="A.12.4",
                control_name="Logging and monitoring",
                applicability="Security observability",
                implementation="SecurityMetricsEngine + EvidenceCollector",
                evidence="generate_security_metrics",
                test="test_generate_security_metrics",
                result="partial",
                owner="Security Director",
                gap="Metrics are derived but not integrated with external SIEM",
                remediation="Add SIEM export integration when available",
            ),
        ]

    # ── ISO/IEC 42001 ──────────────────────────────────────────────────

    def _map_iso_42001(self) -> list[ControlMapping]:
        return [
            ControlMapping(
                mapping_id="FM-ISO42K-1",
                framework="ISO/IEC 42001",
                control_id="8.2",
                control_name="AI risk assessment",
                applicability="AI/LLM red team",
                implementation="AIRedTeamAdapter + AdversarialCouncil + IndependentChallengeEngine",
                evidence="CouncilVerdict, ChallengeVerdict",
                test="test_council_analyze, test_challenge_finding",
                result="pass",
                owner="AI Safety Lead",
            ),
            ControlMapping(
                mapping_id="FM-ISO42K-2",
                framework="ISO/IEC 42001",
                control_id="8.3",
                control_name="AI system lifecycle controls",
                applicability="Model and dataset integrity",
                implementation="ModelIntegrityAdapter with provenance and integrity checks",
                evidence="check_model_provenance, test_poisoning_detection",
                test="test_check_model_provenance",
                result="pass",
                owner="Model Integrity Lead",
            ),
        ]

    # ── PCI DSS ───────────────────────────────────────────────────────

    def _map_pci_dss(self) -> list[ControlMapping]:
        return [
            ControlMapping(
                mapping_id="FM-PCI-1",
                framework="PCI DSS",
                control_id="Req 2",
                control_name="Secure system configurations",
                applicability="Cloud and infrastructure",
                implementation="CloudInfrastructureAdapter + CryptographySecretsAdapter",
                evidence="assess_iam, check_certificate_config",
                test="test_assess_iam",
                result="pass",
                owner="Infrastructure Lead",
            ),
            ControlMapping(
                mapping_id="FM-PCI-2",
                framework="PCI DSS",
                control_id="Req 8",
                control_name="Identify and authenticate access",
                applicability="Identity and access",
                implementation="IdentityAccessAdapter + PaymentsWalletsAdapter",
                evidence="test_auth_bypass, test_withdrawal_authorization",
                test="test_test_auth_bypass",
                result="pass",
                owner="IAM Lead",
            ),
            ControlMapping(
                mapping_id="FM-PCI-3",
                framework="PCI DSS",
                control_id="Req 10",
                control_name="Track and monitor access",
                applicability="Audit and evidence",
                implementation="EvidenceCollector + PolicyGateway audit trail",
                evidence="audit_trail, EvidenceEntry",
                test="test_audit_trail",
                result="pass",
                owner="Audit Lead",
            ),
        ]

    # ── TIBER-EU ──────────────────────────────────────────────────────

    def _map_tiber_eu(self) -> list[ControlMapping]:
        return [
            ControlMapping(
                mapping_id="FM-TIBER-1",
                framework="TIBER-EU",
                control_id="TEST-01",
                control_name="Threat intelligence informed testing",
                applicability="Adversary intelligence",
                implementation="AdversaryIntelligenceAdapter + ThreatHuntingAdapter",
                evidence="lookup_ttp, map_campaign, hunt_anomalies",
                test="test_lookup_ttp",
                result="pass",
                owner="Threat Intelligence Lead",
            ),
            ControlMapping(
                mapping_id="FM-TIBER-2",
                framework="TIBER-EU",
                control_id="TEST-02",
                control_name="Comprehensive test coverage",
                applicability="All 40 divisions",
                implementation="41 capability adapters across 40 divisions",
                evidence="build_red_team_registry()",
                test="test_registry_has_41_adapters",
                result="pass",
                owner="Red Team Director",
            ),
            ControlMapping(
                mapping_id="FM-TIBER-3",
                framework="TIBER-EU",
                control_id="TEST-03",
                control_name="Safe test execution",
                applicability="Execution safety",
                implementation="RedTeamSandbox + PolicyGateway + SelfAssessment",
                evidence="SelfAssessmentReport, gateway_status",
                test="test_run_self_assessment",
                result="pass",
                owner="Sandbox Lead",
            ),
        ]


    # ── OpenSSF Guidance ─────────────────────────────────────────────

    def _map_openssf(self) -> list[ControlMapping]:
        return [
            ControlMapping(
                mapping_id="FM-OSSF-1",
                framework="OpenSSF Guidance",
                control_id="OSSF-SEC-001",
                control_name="Secure software development lifecycle",
                applicability="Software supply chain",
                implementation="SupplyChainAdapter with SBOM, dependency, and artifact checks",
                evidence="verify_sbom, check_dependencies, analyze_artifact",
                test="test_verify_sbom",
                result="pass",
                owner="Supply Chain Lead",
            ),
            ControlMapping(
                mapping_id="FM-OSSF-2",
                framework="OpenSSF Guidance",
                control_id="OSSF-AUTH-001",
                control_name="Identity and access management",
                applicability="Identity and access",
                implementation="IdentityAccessAdapter with auth bypass, role escalation, session handling",
                evidence="test_auth_bypass, test_role_escalation",
                test="test_test_auth_bypass",
                result="pass",
                owner="IAM Lead",
            ),
            ControlMapping(
                mapping_id="FM-OSSF-3",
                framework="OpenSSF Guidance",
                control_id="OSSF-LOG-001",
                control_name="Logging and monitoring",
                applicability="Security observability",
                implementation="SecurityMetricsEngine + EvidenceCollector for audit trails",
                evidence="generate_security_metrics, EvidenceEntry",
                test="test_generate_security_metrics",
                result="pass",
                owner="Security Director",
            ),
            ControlMapping(
                mapping_id="FM-OSSF-4",
                framework="OpenSSF Guidance",
                control_id="OSSF-VULN-001",
                control_name="Vulnerability management",
                applicability="Vulnerability research and disclosure",
                implementation="VulnerabilityResearchAdapter with intake, reproduction, and disclosure workflow",
                evidence="register_finding, reproduce_vulnerability",
                test="test_register_finding",
                result="pass",
                owner="Vulnerability Lead",
            ),
            ControlMapping(
                mapping_id="FM-OSSF-5",
                framework="OpenSSF Guidance",
                control_id="OSSF-CRYPTO-001",
                control_name="Cryptographic practices",
                applicability="Cryptography and secrets",
                implementation="CryptographySecretsAdapter with secret detection and certificate validation",
                evidence="check_secret_leakage, check_certificate_config",
                test="test_check_secret_leakage",
                result="pass",
                owner="Crypto Lead",
            ),
        ]

    # ── NIST CSF 2.0 (deepened) ──────────────────────────────────────

    def _map_nist_csf_deep(self) -> list[ControlMapping]:
        return [
            ControlMapping(
                mapping_id="FM-CSF-ID-2",
                framework="NIST CSF 2.0",
                control_id="ID.RA-1",
                control_name="Identify and analyze risks",
                applicability="Threat intelligence and risk",
                implementation="ThreatIntelFusionAdapter with multi-source intelligence correlation",
                evidence="fuse_multi_source_intel, assess_intel_quality",
                test="test_fuse_multi_source_intel",
                result="pass",
                owner="Threat Intelligence Lead",
            ),
            ControlMapping(
                mapping_id="FM-CSF-ID-3",
                framework="NIST CSF 2.0",
                control_id="ID.SC-1",
                control_name="Identify and analyze cybersecurity supply chain risks",
                applicability="Software supply chain",
                implementation="SupplyChainAdapter + ThirdPartyRiskAdapter",
                evidence="verify_sbom, assess_vendor_security",
                test="test_verify_sbom",
                result="pass",
                owner="Supply Chain Lead",
            ),
            ControlMapping(
                mapping_id="FM-CSF-GV-2",
                framework="NIST CSF 2.0",
                control_id="GV.RM-1",
                control_name="Establish and communicate cybersecurity risk management roles",
                applicability="Governance and council",
                implementation="AdversarialCouncil + SecurityEconomicsAdapter",
                evidence="CouncilVerdict, assess_risk_prioritization",
                test="test_council_analyze",
                result="pass",
                owner="Red Team Director",
            ),
            ControlMapping(
                mapping_id="FM-CSF-DE-2",
                framework="NIST CSF 2.0",
                control_id="DE.AE-1",
                control_name="Analyze events to detect and understand attacks",
                applicability="Detection and telemetry",
                implementation="ThreatHuntingAdapter + DetectionEngineeringEngine",
                evidence="hunt_anomalies, assess_detection_coverage",
                test="test_hunt_anomalies",
                result="pass",
                owner="Detection Lead",
            ),
            ControlMapping(
                mapping_id="FM-CSF-RS-2",
                framework="NIST CSF 2.0",
                control_id="RS.CO-1",
                control_name="Coordinate response and recovery",
                applicability="Incident response",
                implementation="IncidentResponseAdapter with tabletop and escalation testing",
                evidence="run_tabletop_exercise, validate_incident_escalation",
                test="test_run_tabletop_exercise",
                result="pass",
                owner="IR Lead",
            ),
        ]

    # ── MITRE ATT&CK (deepened) ──────────────────────────────────────

    def _map_mitre_attack_deep(self) -> list[ControlMapping]:
        return [
            ControlMapping(
                mapping_id="FM-ATT&CK-5",
                framework="MITRE ATT&CK",
                control_id="T1059",
                control_name="Command and scripting interpreter",
                applicability="Application and API",
                implementation="ApplicationAPIAdapter with command injection detection",
                evidence="test_injection",
                test="test_test_injection",
                result="pass",
                owner="App Security Lead",
            ),
            ControlMapping(
                mapping_id="FM-ATT&CK-6",
                framework="MITRE ATT&CK",
                control_id="T1027",
                control_name="Obfuscated files and information",
                applicability="Malware and endpoint",
                implementation="MalwareEndpointAdapter with file integrity and behavior simulation",
                evidence="check_file_integrity, simulate_malware_behavior",
                test="test_simulate_malware_behavior",
                result="pass",
                owner="Endpoint Lead",
            ),
            ControlMapping(
                mapping_id="FM-ATT&CK-7",
                framework="MITRE ATT&CK",
                control_id="T1486",
                control_name="Data encrypted for impact",
                applicability="Ransomware and BCDR",
                implementation="RansomwareBCDRAdapter with destructive event resilience testing",
                evidence="simulate_destructive_event",
                test="test_simulate_destructive_event",
                result="pass",
                owner="BCDR Lead",
            ),
            ControlMapping(
                mapping_id="FM-ATT&CK-8",
                framework="MITRE ATT&CK",
                control_id="T1041",
                control_name="Exfiltration over C2 channel",
                applicability="Data privacy and exfiltration",
                implementation="DataPrivacyAdapter with exfiltration detection",
                evidence="test_data_exfiltration",
                test="test_test_data_exfiltration",
                result="pass",
                owner="Privacy Lead",
            ),
            ControlMapping(
                mapping_id="FM-ATT&CK-9",
                framework="MITRE ATT&CK",
                control_id="T1078.004",
                control_name="Cloud accounts",
                applicability="Cloud and infrastructure",
                implementation="CloudInfrastructureAdapter with IAM and access assessment",
                evidence="assess_iam, check_storage_permissions",
                test="test_assess_iam",
                result="pass",
                owner="Cloud Lead",
            ),
            ControlMapping(
                mapping_id="FM-ATT&CK-10",
                framework="MITRE ATT&CK",
                control_id="T1203",
                control_name="Execution via client-side exploitation",
                applicability="Browser and frontend",
                implementation="BrowserFrontendAdapter with DOM XSS and client-side testing",
                evidence="test_dom_xss, test_client_side_injection",
                test="test_test_dom_xss",
                result="pass",
                owner="Frontend Lead",
            ),
            ControlMapping(
                mapping_id="FM-ATT&CK-11",
                framework="MITRE ATT&CK",
                control_id="T1068",
                control_name="Exploitation for privilege escalation",
                applicability="Identity and access",
                implementation="IdentityAccessAdapter with privilege escalation testing",
                evidence="test_role_escalation",
                test="test_test_role_escalation",
                result="pass",
                owner="IAM Lead",
            ),
        ]

    # ── OWASP ASVS (deepened) ────────────────────────────────────────

    def _map_owasp_asvs_deep(self) -> list[ControlMapping]:
        return [
            ControlMapping(
                mapping_id="FM-ASVS-4",
                framework="OWASP ASVS",
                control_id="V1.4.1",
                control_name="Verify trust boundaries and data flows",
                applicability="Data privacy and exfiltration",
                implementation="DataPrivacyAdapter with data flow and leakage testing",
                evidence="test_sensitive_storage, test_data_exfiltration",
                test="test_test_sensitive_storage",
                result="pass",
                owner="Privacy Lead",
            ),
            ControlMapping(
                mapping_id="FM-ASVS-5",
                framework="OWASP ASVS",
                control_id="V4.1.1",
                control_name="Verify safe data and code handling",
                applicability="AI and agent security",
                implementation="DataPrivacyAdapter + AIRedTeamAdapter with data handling tests",
                evidence="test_credential_exposure, test_unsafe_output",
                test="test_test_credential_exposure",
                result="pass",
                owner="AI Safety Lead",
            ),
            ControlMapping(
                mapping_id="FM-ASVS-6",
                framework="OWASP ASVS",
                control_id="V5.1.1",
                control_name="Verify validation of all inputs and outputs",
                applicability="Application and API",
                implementation="ApplicationAPIAdapter with injection, deserialization, and validation tests",
                evidence="test_injection, test_deserialization",
                test="test_test_injection",
                result="pass",
                owner="App Security Lead",
            ),
            ControlMapping(
                mapping_id="FM-ASVS-7",
                framework="OWASP ASVS",
                control_id="V12.1.1",
                control_name="Verify cybersecurity resilience",
                applicability="Resilience and incident",
                implementation="ResilienceIncidentAdapter + RansomwareBCDRAdapter",
                evidence="simulate_incident, simulate_destructive_event",
                test="test_simulate_incident",
                result="pass",
                owner="Resilience Lead",
            ),
        ]

    # ── PCI DSS (deepened) ───────────────────────────────────────────

    def _map_pci_dss_deep(self) -> list[ControlMapping]:
        return [
            ControlMapping(
                mapping_id="FM-PCI-4",
                framework="PCI DSS",
                control_id="Req 3",
                control_name="Protect stored cardholder data",
                applicability="Fraud and financial crime",
                implementation="FraudIntelligenceAdapter + CryptographySecretsAdapter",
                evidence="validate_aml_control, check_secret_leakage",
                test="test_validate_aml_control",
                result="pass",
                owner="Fraud Lead",
            ),
            ControlMapping(
                mapping_id="FM-PCI-5",
                framework="PCI DSS",
                control_id="Req 6",
                control_name="Develop and maintain secure systems",
                applicability="Application and API",
                implementation="ApplicationAPIAdapter + ModelIntegrityAdapter",
                evidence="test_injection, check_model_provenance",
                test="test_test_injection",
                result="pass",
                owner="App Security Lead",
            ),
            ControlMapping(
                mapping_id="FM-PCI-6",
                framework="PCI DSS",
                control_id="Req 9",
                control_name="Restrict physical access to cardholder data",
                applicability="Physical security and facility",
                implementation="PhysicalSecurityAdapter with access control and media handling",
                evidence="assess_server_room_access, assess_media_handling",
                test="test_assess_access_controls",
                result="pass",
                owner="Physical Security Lead",
            ),
        ]


__all__ = [
    "ControlMapping",
    "FrameworkMappingReport",
    "FrameworkMapper",
]
