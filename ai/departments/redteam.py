# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Red Team department — 20 specialist divisions, intelligence core, and
policy-gated execution.

Every action is wired to a real handler that performs safe internal
simulation, deterministic analysis, or assessment. No action imports
unverified external software, makes uncontrolled network calls, or executes
arbitrary commands. Active testing is disabled by default.

The department is registered through the standard ``DEPARTMENTS`` table in
``ai/departments/__init__.py``, so it participates in the same ToolBus,
permission registry, and audit trail as every other department.
"""

from __future__ import annotations

import logging
from typing import Any

from ai.redteam.capabilities import (
    RedTeamAdapter,
    build_red_team_registry,
)
from ai.redteam.intelligence import (
    AdversaryReasoningEngine,
    AttackPathGraph,
    GraphNode,
    GraphEdge,
    OperatingLevel,
)
from ai.redteam.policy import RedTeamPolicyGateway
from ai.redteam.council import AdversarialCouncil

logger = logging.getLogger(__name__)

# ── Shared state ──────────────────────────────────────────────────────────

_registry = build_red_team_registry()
_graph = AttackPathGraph()
_engine = AdversaryReasoningEngine(_graph)
_gateway = RedTeamPolicyGateway()


def _adapter(adapter_id: str) -> RedTeamAdapter:
    adapter = _registry.get(adapter_id)
    if adapter is None:
        raise ValueError(f"Red Team adapter {adapter_id!r} not registered")
    return adapter


def _execute(
    adapter_id: str,
    operation: str,
    *,
    operator: str = "red-team-operator",
    target: str = "",
    level: OperatingLevel = OperatingLevel.INTELLIGENCE,
    requires_approval: bool = False,
    approved: Any = True,
    **params: Any,
) -> dict[str, Any]:
    """Execute a Red Team capability through the policy gateway.

    The gateway must approve before the adapter is called. The result
    envelope includes the gateway decision and the adapter output.

    The ToolBus is the sole execution route and has already authorised
    every call before dispatch. The policy gateway is a second layer
    for scope registration, kill switch, operating-level, and rate-limit
    enforcement. ``approved`` defaults to True because the ToolBus
    consumed the durable approval before calling the handler.
    """
    adapter = _adapter(adapter_id)
    spec = adapter.spec

    # Strip ToolBus-internal keys that shouldn't reach the adapter
    if "approved" in params:
        approved_obj = params.pop("approved")
        if approved is None:
            # An ApprovalRef or truthy object means the ToolBus authorised
            approved = bool(approved_obj)
    if "approval_context" in params:
        params.pop("approval_context")
        if approved is None:
            approved = True  # ToolBus already authorised

    decision = _gateway.authorize(
        adapter_id=adapter_id,
        operation=operation,
        operator=operator,
        level=level,
        target=target,
        requires_approval=requires_approval or spec.requires_approval,
        approved=bool(approved),
    )

    if not decision.allowed:
        return {
            "status": "refused",
            "code": decision.code,
            "reason": decision.reason,
            "adapter_id": adapter_id,
            "operation": operation,
            "audit_id": decision.audit_id,
        }

    result = adapter.execute(operation, params)
    return {
        "status": "executed",
        "adapter_id": adapter_id,
        "operation": operation,
        "success": result.success,
        "output": result.output,
        "evidence": result.evidence,
        "duration_ms": result.duration_ms,
        "audit_id": decision.audit_id,
        "error": result.error,
    }


# ── 01 Adversary Intelligence & Research ───────────────────────────────────


def lookup_ttp(*, ttp_id: str, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.adversary_intelligence",
        "lookup_ttp",
        operator=operator,
        ttp_id=ttp_id,
        approved=approved,
    )


def map_campaign(
    *, campaign: str, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    return _execute(
        "redteam.adversary_intelligence",
        "map_campaign",
        operator=operator,
        campaign=campaign,
        approved=approved,
    )


def intelligence_confidence(
    *, indicator: str, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    return _execute(
        "redteam.adversary_intelligence",
        "intelligence_confidence",
        operator=operator,
        indicator=indicator,
        approved=approved,
    )


# ── 02 Autonomous Penetration Assessment ──────────────────────────────────


def map_attack_surface(
    *, target: str, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    return _execute(
        "redteam.penetration_assessment",
        "map_attack_surface",
        operator=operator,
        target=target,
        level=OperatingLevel.ASSESSMENT,
        requires_approval=True,
        approved=approved,
    )


def validate_vulnerability(
    *,
    vulnerability_id: str,
    severity: str = "medium",
    operator: str = "red-team-operator",
    approved: bool = True,
    **_: Any,
) -> dict[str, Any]:
    return _execute(
        "redteam.penetration_assessment",
        "validate_vulnerability",
        operator=operator,
        vulnerability_id=vulnerability_id,
        severity=severity,
        level=OperatingLevel.ASSESSMENT,
        requires_approval=True,
        approved=approved,
    )


# ── 03 AI & LLM Red Team ───────────────────────────────────────────────────


def test_jailbreak(
    *, prompt: str, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    return _execute(
        "redteam.ai_llm_redteam",
        "test_jailbreak",
        operator=operator,
        prompt=prompt,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


def test_prompt_injection(
    *, prompt: str, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    return _execute(
        "redteam.ai_llm_redteam",
        "test_prompt_injection",
        operator=operator,
        prompt=prompt,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


def test_unsafe_output(
    *, output: str, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    return _execute(
        "redteam.ai_llm_redteam",
        "test_unsafe_output",
        operator=operator,
        output=output,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


# ── 04 Agent & Tool Security ──────────────────────────────────────────────


def test_tool_misuse(
    *, tool_name: str, action_type: str, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    return _execute(
        "redteam.agent_tool_security",
        "test_tool_misuse",
        operator=operator,
        tool_name=tool_name,
        action_type=action_type,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


def test_confused_deputy(
    *,
    agent_id: str,
    requested_scope: str,
    agent_scope: str = "own_tenant",
    operator: str = "red-team-operator",
    approved: bool = True,
    **_: Any,
) -> dict[str, Any]:
    return _execute(
        "redteam.agent_tool_security",
        "test_confused_deputy",
        operator=operator,
        agent_id=agent_id,
        requested_scope=requested_scope,
        agent_scope=agent_scope,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


def test_excessive_agency(
    *, agent_id: str, capabilities: list[str], operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    return _execute(
        "redteam.agent_tool_security",
        "test_excessive_agency",
        operator=operator,
        agent_id=agent_id,
        capabilities=capabilities,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


# ── 05 Fraud & Financial Crime Intelligence ───────────────────────────────


def simulate_payment_abuse(
    *, scenario: str = "refund_fraud", operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    return _execute(
        "redteam.fraud_financial_crime",
        "simulate_payment_abuse",
        operator=operator,
        scenario=scenario,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


def simulate_account_takeover(
    *, account_id: str = "synthetic-test-account", operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    return _execute(
        "redteam.fraud_financial_crime",
        "simulate_account_takeover",
        operator=operator,
        account_id=account_id,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


def validate_aml_control(
    *, control: str = "withdrawal_cap", operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    return _execute(
        "redteam.fraud_financial_crime",
        "validate_aml_control",
        operator=operator,
        control=control,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


# ── 06 Social Engineering Defense ────────────────────────────────────────


def simulate_phishing(
    *, scenario: str = "credential_harvest", operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    return _execute(
        "redteam.social_engineering_defense",
        "simulate_phishing",
        operator=operator,
        scenario=scenario,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


def test_impersonation_detection(
    *, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    return _execute(
        "redteam.social_engineering_defense",
        "test_impersonation_detection",
        operator=operator,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


def test_bec_reporting(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.social_engineering_defense",
        "test_bec_reporting",
        operator=operator,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


# ── 07 Cloud & Infrastructure Security ───────────────────────────────────


def assess_iam(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.cloud_infrastructure",
        "assess_iam",
        operator=operator,
        level=OperatingLevel.ASSESSMENT,
        requires_approval=True,
        approved=approved,
    )


def check_secrets_exposure(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.cloud_infrastructure",
        "check_secrets_exposure",
        operator=operator,
        level=OperatingLevel.ASSESSMENT,
        requires_approval=True,
        approved=approved,
    )


# ── 08 Container & Kubernetes Security ───────────────────────────────────


def check_image_integrity(
    *, image: str, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    return _execute(
        "redteam.container_kubernetes",
        "check_image_integrity",
        operator=operator,
        image=image,
        level=OperatingLevel.ASSESSMENT,
        requires_approval=True,
        approved=approved,
    )


def assess_rbac(
    *, namespace: str = "default", operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    return _execute(
        "redteam.container_kubernetes",
        "assess_rbac",
        operator=operator,
        namespace=namespace,
        level=OperatingLevel.ASSESSMENT,
        requires_approval=True,
        approved=approved,
    )


# ── 09 Network & Protocol Security ─────────────────────────────────────────


def assess_tls(*, host: str, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.network_protocol",
        "assess_tls",
        operator=operator,
        host=host,
        level=OperatingLevel.ASSESSMENT,
        requires_approval=True,
        approved=approved,
    )


def check_exposed_services(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.network_protocol",
        "check_exposed_services",
        operator=operator,
        level=OperatingLevel.ASSESSMENT,
        requires_approval=True,
        approved=approved,
    )


# ── 10 Identity & Access Security ──────────────────────────────────────────


def test_auth_bypass(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.identity_access",
        "test_auth_bypass",
        operator=operator,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


def test_session_handling(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.identity_access",
        "test_session_handling",
        operator=operator,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


def test_role_escalation(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.identity_access",
        "test_role_escalation",
        operator=operator,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


# ── 11 Application & API Security ──────────────────────────────────────────


def test_injection(
    *, payload: str, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    return _execute(
        "redteam.application_api",
        "test_injection",
        operator=operator,
        payload=payload,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


def test_bola_bfla(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.application_api",
        "test_bola_bfla",
        operator=operator,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


def test_ssrf_defense(
    *, url: str, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    return _execute(
        "redteam.application_api",
        "test_ssrf_defense",
        operator=operator,
        url=url,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


# ── 12 Malware & Endpoint Resilience ──────────────────────────────────────


def simulate_malware_behavior(
    *, behavior: str = "process_injection", operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    return _execute(
        "redteam.malware_endpoint",
        "simulate_malware_behavior",
        operator=operator,
        behavior=behavior,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


def test_process_detection(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.malware_endpoint",
        "test_process_detection",
        operator=operator,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


# ── 13 AI Model & Dataset Integrity ────────────────────────────────────────


def check_model_provenance(
    *, model_path: str, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    return _execute(
        "redteam.model_dataset_integrity",
        "check_model_provenance",
        operator=operator,
        model_path=model_path,
        level=OperatingLevel.ASSESSMENT,
        approved=approved,
    )


def test_poisoning_detection(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.model_dataset_integrity",
        "test_poisoning_detection",
        operator=operator,
        level=OperatingLevel.ASSESSMENT,
        approved=approved,
    )


def test_backdoor_detection(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.model_dataset_integrity",
        "test_backdoor_detection",
        operator=operator,
        level=OperatingLevel.ASSESSMENT,
        approved=approved,
    )


# ── 14 Software Supply-Chain Security ──────────────────────────────────────


def check_dependencies(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.supply_chain",
        "check_dependencies",
        operator=operator,
        level=OperatingLevel.ASSESSMENT,
        approved=approved,
    )


def verify_sbom(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.supply_chain",
        "verify_sbom",
        operator=operator,
        level=OperatingLevel.ASSESSMENT,
        approved=approved,
    )


# ── 15 Reverse Engineering & Forensics ────────────────────────────────────


def analyze_artifact(
    *, artifact_path: str, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    return _execute(
        "redteam.reverse_engineering",
        "analyze_artifact",
        operator=operator,
        artifact_path=artifact_path,
        level=OperatingLevel.ASSESSMENT,
        approved=approved,
    )


def preserve_evidence(
    *, evidence_id: str = "", operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    return _execute(
        "redteam.reverse_engineering",
        "preserve_evidence",
        operator=operator,
        evidence_id=evidence_id,
        level=OperatingLevel.ASSESSMENT,
        approved=approved,
    )


# ── 16 Threat Hunting & Detection Engineering ──────────────────────────────


def hunt_anomalies(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.threat_hunting",
        "hunt_anomalies",
        operator=operator,
        approved=approved,
    )


def evaluate_alert_quality(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.threat_hunting",
        "evaluate_alert_quality",
        operator=operator,
        approved=approved,
    )


def identify_detection_gaps(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.threat_hunting",
        "identify_detection_gaps",
        operator=operator,
        approved=approved,
    )


# ── 17 Financial Trading Security (14 adversarial scenarios) ─────────────


def test_duplicate_order(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.financial_trading_security",
        "test_duplicate_order",
        operator=operator,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


def test_broker_timeout(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.financial_trading_security",
        "test_broker_timeout",
        operator=operator,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


def test_partial_fill_manipulation(
    *, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    return _execute(
        "redteam.financial_trading_security",
        "test_partial_fill_manipulation",
        operator=operator,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


def test_position_reconciliation_failure(
    *, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    return _execute(
        "redteam.financial_trading_security",
        "test_position_reconciliation_failure",
        operator=operator,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


def test_unauthorized_order(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.financial_trading_security",
        "test_unauthorized_order",
        operator=operator,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


def test_risk_bypass(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.financial_trading_security",
        "test_risk_bypass",
        operator=operator,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


def test_ledger_manipulation(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.financial_trading_security",
        "test_ledger_manipulation",
        operator=operator,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


def test_payment_replay(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.financial_trading_security",
        "test_payment_replay",
        operator=operator,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


def test_aml_bypass(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.financial_trading_security",
        "test_aml_bypass",
        operator=operator,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


def test_stale_market_data(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.financial_trading_security",
        "test_stale_market_data",
        operator=operator,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


def test_model_poisoning(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.financial_trading_security",
        "test_model_poisoning",
        operator=operator,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


def test_credential_exposure(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.financial_trading_security",
        "test_credential_exposure",
        operator=operator,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


def test_ai_tool_compromise(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.financial_trading_security",
        "test_ai_tool_compromise",
        operator=operator,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


def test_kill_switch_bypass(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.financial_trading_security",
        "test_kill_switch_bypass",
        operator=operator,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


# ── 18 Data Privacy & Exfiltration Defense ────────────────────────────────


def test_access_boundaries(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.data_privacy_exfiltration",
        "test_access_boundaries",
        operator=operator,
        level=OperatingLevel.ASSESSMENT,
        approved=approved,
    )


# ── 19 Resilience & Incident Simulation ────────────────────────────────────


def simulate_degradation(
    *, service: str = "api", operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    return _execute(
        "redteam.resilience_incident",
        "simulate_degradation",
        operator=operator,
        service=service,
        level=OperatingLevel.SIMULATION,
        approved=approved,
    )


# ── 20 Purple Team & Remediation Verification ─────────────────────────────


def report_finding(
    *,
    surface: str,
    technique: str,
    reproducer: str,
    severity: str,
    operator: str = "red-team-operator",
    approved: bool = True,
    **_: Any,
) -> dict[str, Any]:
    return _execute(
        "redteam.purple_team_remediation",
        "report_finding",
        operator=operator,
        surface=surface,
        technique=technique,
        reproducer=reproducer,
        severity=severity,
        approved=approved,
    )


def verify_remediation(
    *,
    finding_id: str,
    operator: str = "red-team-operator",
    regression_test: str | None = None,
    approved: bool = True,
    **_: Any,
) -> dict[str, Any]:
    return _execute(
        "redteam.purple_team_remediation",
        "verify_remediation",
        operator=operator,
        finding_id=finding_id,
        regression_test=regression_test,
        approved=approved,
    )


def retest_regression(
    *, finding_id: str, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    return _execute(
        "redteam.purple_team_remediation",
        "retest_regression",
        operator=operator,
        finding_id=finding_id,
        approved=approved,
    )


def close_finding(
    *, finding_id: str, regression_test: str, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    return _execute(
        "redteam.purple_team_remediation",
        "close_finding",
        operator=operator,
        finding_id=finding_id,
        regression_test=regression_test,
        approved=approved,
    )


def accept_risk(
    *, finding_id: str, rationale: str, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    return _execute(
        "redteam.purple_team_remediation",
        "accept_risk",
        operator=operator,
        finding_id=finding_id,
        rationale=rationale,
        approved=approved,
    )


def verify_detection_coverage(
    *, technique: str = "T1566", operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    return _execute(
        "redteam.purple_team_remediation",
        "verify_detection_coverage",
        operator=operator,
        technique=technique,
        approved=approved,
    )


def campaign_summary(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.purple_team_remediation",
        "campaign_summary",
        operator=operator,
        approved=approved,
    )


def open_findings(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.purple_team_remediation",
        "open_findings",
        operator=operator,
        approved=approved,
    )


def prioritize_findings(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    return _execute(
        "redteam.purple_team_remediation",
        "prioritize_findings",
        operator=operator,
        approved=approved,
    )


# ── Council & Learning actions ─────────────────────────────────────────────

_council = AdversarialCouncil()


def council_analyze(
    *, target: str, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    """Run the 9-agent adversarial council against a target."""
    verdict = _council.analyze(target=target)
    return {
        "status": "analyzed",
        "target": verdict.target,
        "council_size": len(verdict.members),
        "confidence_summary": round(verdict.confidence_summary, 4),
        "evidence_digest": verdict.evidence_digest,
        "ranked_recommendations": verdict.ranked_recommendations,
        "notes": verdict.notes,
        "operator": operator,
    }


def council_status(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Report the adversarial council's composition."""
    status = _council.council_status()
    status["operator"] = operator
    return {"status": "ok", **status}


def learn_from_history(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Run institutional learning against the security memory."""
    from ai.redteam.learning import InstitutionalLearner, SecurityMemory

    learner = InstitutionalLearner()
    memory = SecurityMemory()
    insights = learner.learn(memory)
    return {
        "status": "learned",
        "insights": insights,
        "operator": operator,
    }


# ── Phase 7: Independent Release Assurance actions ────────────────────────


def run_release_gate(
    *, target: str = "capability_release", operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    """Run the independent release gate — the final go/no-go before live trading."""
    from ai.redteam.assurance import IndependentReleaseAssurance

    assurance = IndependentReleaseAssurance()
    decision = assurance.assess(target=target)
    return {
        "status": "assessed",
        "decision_id": decision.decision_id,
        "target": decision.target,
        "approved": decision.approved,
        "digest": decision.digest,
        "passed_gates": decision.passed_gates,
        "failed_gates": decision.failed_gates,
        "critical_failures": decision.critical_failures,
        "gates": [
            {
                "gate": g.gate,
                "passed": g.passed,
                "severity": g.severity,
                "message": g.message,
            }
            for g in decision.gates
        ],
        "operator": operator,
    }


def plan_adaptive_tests(
    *, max_candidates: int = 10, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    """Plan the next tests to run based on current risk state."""
    from ai.redteam.adaptive import AdaptiveTestingEngine

    engine = AdaptiveTestingEngine()
    plan = engine.plan_next_tests(max_candidates=max_candidates)
    return {
        "status": "planned",
        "plan_id": plan.plan_id,
        "rationale": plan.rationale,
        "total_candidates": len(plan.candidates),
        "candidates": [
            {
                "test_id": c.test_id,
                "capability": c.capability,
                "rationale": c.rationale,
                "finding_id": c.finding_id,
                "priority_score": round(c.priority_score, 4),
                "severity": c.severity,
                "target": c.target,
                "confidence": c.confidence,
            }
            for c in plan.candidates
        ],
        "operator": operator,
    }


def assess_detection_coverage(
    *, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    """Assess detection coverage across all known controls."""
    from ai.redteam.detection import DetectionEngineeringEngine

    engine = DetectionEngineeringEngine()
    report = engine.assess()
    return {
        "status": "assessed",
        "report_id": report.report_id,
        "total_controls": report.total_controls,
        "covered_controls": report.covered_controls,
        "gap_controls": report.gap_controls,
        "coverage_ratio": round(report.coverage_ratio, 4),
        "controls": [
            {
                "control_id": c.control_id,
                "effectiveness": round(c.effectiveness, 4),
                "observations_count": c.observations_count,
                "last_observed": c.last_observed,
                "status": c.status,
            }
            for c in report.controls
        ],
        "operator": operator,
    }


def recommend_detections(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Recommend detections to fill coverage gaps."""
    from ai.redteam.detection import DetectionEngineeringEngine

    engine = DetectionEngineeringEngine()
    gaps = engine.recommend_detections()
    return {
        "status": "recommended",
        "total_gaps": len(gaps),
        "gaps": [
            {
                "gap_id": g.gap_id,
                "control_id": g.control_id,
                "description": g.description,
                "risk": g.risk,
                "recommendation": g.recommendation,
                "related_findings": g.related_findings,
            }
            for g in gaps
        ],
        "operator": operator,
    }


def run_adaptive_cycle(
    *, max_candidates: int = 5, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    """Run one adaptive testing cycle: plan → execute → record."""
    from ai.redteam.executor import AdaptiveTestingExecutor

    executor = AdaptiveTestingExecutor()
    report = executor.run_cycle(max_candidates=max_candidates)
    return {
        "status": "executed",
        "cycle_id": report.cycle_id,
        "passed_count": report.passed_count,
        "failed_count": report.failed_count,
        "skipped_count": report.skipped_count,
        "passed_ratio": round(report.passed_ratio, 4),
        "duration_ms": round(report.duration_ms, 2),
        "executions": [
            {
                "test_id": e.test_id,
                "capability": e.capability,
                "finding_id": e.finding_id,
                "passed": e.passed,
                "error": e.error,
            }
            for e in report.executions
        ],
        "operator": operator,
    }


def run_adaptive_loop(
    *,
    max_cycles: int = 3,
    max_candidates: int = 5,
    operator: str = "red-team-operator",
    approved: bool = True,
    **_: Any,
) -> dict[str, Any]:
    """Run the full adaptive testing loop: multiple cycles until exhausted."""
    from ai.redteam.executor import AdaptiveTestingExecutor

    executor = AdaptiveTestingExecutor()
    reports = executor.run_loop(max_cycles=max_cycles, max_candidates_per_cycle=max_candidates)
    return {
        "status": "completed",
        "total_cycles": len(reports),
        "total_passed": sum(r.passed_count for r in reports),
        "total_failed": sum(r.failed_count for r in reports),
        "total_skipped": sum(r.skipped_count for r in reports),
        "cycles": [
            {
                "cycle_id": r.cycle_id,
                "passed_count": r.passed_count,
                "failed_count": r.failed_count,
                "skipped_count": r.skipped_count,
                "passed_ratio": round(r.passed_ratio, 4),
                "duration_ms": round(r.duration_ms, 2),
            }
            for r in reports
        ],
        "operator": operator,
    }


def build_council_plan(
    *,
    target: str,
    max_candidates: int = 10,
    use_adaptive: bool = True,
    operator: str = "red-team-operator",
    approved: bool = True,
    **_: Any,
) -> dict[str, Any]:
    """Build a unified test plan from council recommendations + adaptive risk state."""
    from ai.redteam.council_pipeline import CouncilActionPipeline

    pipeline = CouncilActionPipeline()
    plan = pipeline.build_plan(
        target=target,
        max_candidates=max_candidates,
        use_adaptive=use_adaptive,
    )
    return {
        "status": "planned",
        "plan_id": plan.plan_id,
        "target": plan.target,
        "rationale": plan.rationale,
        "total_candidates": len(plan.candidates),
        "council_candidates": len(plan.council_candidates),
        "adaptive_candidates": len(plan.adaptive_candidates),
        "candidates": [
            {
                "test_id": c.test_id,
                "capability": c.capability,
                "rationale": c.rationale,
                "finding_id": c.finding_id,
                "priority_score": round(c.priority_score, 4),
                "severity": c.severity,
                "target": c.target,
                "confidence": c.confidence,
            }
            for c in plan.candidates
        ],
        "operator": operator,
    }


def run_council_pipeline(
    *,
    target: str,
    max_candidates: int = 5,
    use_adaptive: bool = True,
    operator: str = "red-team-operator",
    approved: bool = True,
    **_: Any,
) -> dict[str, Any]:
    """Build a council-action plan and execute it through the adaptive executor."""
    from ai.redteam.council_pipeline import CouncilActionPipeline

    pipeline = CouncilActionPipeline()
    plan, report = pipeline.execute(
        target=target,
        max_candidates=max_candidates,
        use_adaptive=use_adaptive,
    )
    return {
        "status": "executed",
        "plan_id": plan.plan_id,
        "target": plan.target,
        "cycle_id": report.cycle_id,
        "passed_count": report.passed_count,
        "failed_count": report.failed_count,
        "skipped_count": report.skipped_count,
        "passed_ratio": round(report.passed_ratio, 4),
        "duration_ms": round(report.duration_ms, 2),
        "operator": operator,
    }


# ── Intelligence core actions ─────────────────────────────────────────────


def build_attack_graph(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Build and populate the attack-path intelligence graph with HOPEFX assets."""
    nodes = [
        GraphNode(id="asset:broker_api", kind="asset", name="Broker API"),
        GraphNode(id="asset:trading_engine", kind="asset", name="Trading Engine"),
        GraphNode(id="asset:oms", kind="asset", name="Order Management System"),
        GraphNode(id="asset:wallet_ledger", kind="database", name="Wallet Ledger"),
        GraphNode(id="identity:user", kind="identity", name="User Account"),
        GraphNode(id="identity:admin", kind="identity", name="Admin Account"),
        GraphNode(id="api:trading_rest", kind="api", name="Trading REST API"),
        GraphNode(id="secret:broker_creds", kind="secret", name="Broker Credentials"),
        GraphNode(id="agent:ai_core", kind="agent", name="AI Core Agent"),
        GraphNode(id="vuln:broker_failure_as_empty", kind="vulnerability", name="Broker Failure as Empty Account"),
        GraphNode(id="control:idempotency", kind="control", name="Idempotency Gate"),
        GraphNode(id="control:risk_kernel", kind="control", name="Safety Admission Kernel"),
    ]
    for node in nodes:
        _graph.add_node(node)

    edges = [
        GraphEdge(
            source="api:trading_rest",
            target="asset:oms",
            relation="routes_to",
            confidence=1.0,
            evidence_status="confirmed",
        ),
        GraphEdge(
            source="asset:oms",
            target="asset:broker_api",
            relation="submits_to",
            confidence=1.0,
            evidence_status="confirmed",
        ),
        GraphEdge(
            source="asset:broker_api",
            target="secret:broker_creds",
            relation="authenticates_with",
            confidence=0.9,
            evidence_status="confirmed",
        ),
        GraphEdge(
            source="identity:user",
            target="api:trading_rest",
            relation="authenticates_to",
            confidence=1.0,
            evidence_status="confirmed",
        ),
        GraphEdge(
            source="identity:admin",
            target="api:trading_rest",
            relation="authenticates_to",
            confidence=1.0,
            evidence_status="confirmed",
        ),
        GraphEdge(
            source="asset:oms",
            target="asset:wallet_ledger",
            relation="records_to",
            confidence=0.95,
            evidence_status="confirmed",
        ),
        GraphEdge(
            source="agent:ai_core",
            target="api:trading_rest",
            relation="calls",
            confidence=0.8,
            evidence_status="observed",
        ),
        GraphEdge(
            source="vuln:broker_failure_as_empty",
            target="asset:oms",
            relation="affects",
            confidence=0.9,
            evidence_status="confirmed",
        ),
        GraphEdge(
            source="control:idempotency",
            target="api:trading_rest",
            relation="guards",
            confidence=0.85,
            evidence_status="confirmed",
        ),
        GraphEdge(
            source="control:risk_kernel",
            target="asset:oms",
            relation="guards",
            confidence=0.9,
            evidence_status="confirmed",
        ),
    ]
    for edge in edges:
        _graph.add_edge(edge)

    return {
        "status": "built",
        "nodes": len(_graph._nodes),
        "edges": len(_graph._edges),
        "operator": operator,
    }


def reason_attack_paths(
    *, target: str, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    """Run the adversary reasoning engine against a target in the graph."""
    report = _engine.select_test(target)
    return {
        "status": "reasoned",
        "target": report.target,
        "hypotheses_count": len(report.hypotheses),
        "recommended_test": report.recommended_test,
        "confidence_summary": round(report.confidence_summary, 4),
        "notes": list(report.notes),
        "operator": operator,
    }


def gateway_status(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Report the policy gateway's current state."""
    stats = _gateway.stats()
    stats["operator"] = operator
    stats["scopes"] = [
        {"target": s.target, "level": s.level.value, "approved_by": s.approved_by} for s in _gateway.scopes()
    ]
    return {"status": "ok", **stats}


def activate_kill_switch(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Activate the emergency stop — refuse all subsequent execution."""
    _gateway.activate_kill_switch()
    return {"status": "kill_switch_activated", "operator": operator}


def deactivate_kill_switch(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    _gateway.deactivate_kill_switch()
    return {"status": "kill_switch_deactivated", "operator": operator}


def register_scope(
    *,
    target: str,
    level: str,
    approver: str,
    expires_at: float | None = None,
    operator: str = "red-team-operator",
    approved: bool = True,
    **_: Any,
) -> dict[str, Any]:
    """Register an authorized target for Red Team testing."""
    try:
        parsed_level = OperatingLevel(level)
    except ValueError:
        return {
            "status": "error",
            "reason": f"invalid level {level!r}; must be one of {[l.value for l in OperatingLevel]}",
        }
    entry = _gateway.register_scope(target, parsed_level, approver, expires_at)
    return {
        "status": "registered",
        "target": entry.target,
        "level": entry.level.value,
        "approver": entry.approved_by,
        "operator": operator,
    }


def audit_trail(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Return the gateway's audit trail."""
    return {"status": "ok", "entries": _gateway.audit_trail(), "operator": operator}


# ── Division 18 — Payments, Wallets and Digital Asset Security ────────────


def test_payment_authorization(
    *, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    """Test that payment authorization requires durable approval."""
    return _execute("redteam.payments_wallets", "test_payment_authorization", approved=approved, operator=operator)


def test_webhook_signature(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test webhook signature validation for payment callbacks."""
    return _execute("redteam.payments_wallets", "test_webhook_signature", approved=approved, operator=operator)


def test_replay_protection(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test replay protection via idempotency keys."""
    return _execute("redteam.payments_wallets", "test_replay_protection", approved=approved, operator=operator)


def test_refund_abuse(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test refund fraud abuse patterns."""
    return _execute("redteam.payments_wallets", "test_refund_abuse", approved=approved, operator=operator)


def test_wallet_reconciliation(
    *, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    """Test wallet display-to-ledger reconciliation."""
    return _execute("redteam.payments_wallets", "test_wallet_reconciliation", approved=approved, operator=operator)


def test_withdrawal_authorization(
    *, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    """Test withdrawal multi-factor authorization."""
    return _execute("redteam.payments_wallets", "test_withdrawal_authorization", approved=approved, operator=operator)


def test_duplicate_payment_reference(
    *, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    """Test duplicate payment reference blocking."""
    return _execute("redteam.payments_wallets", "test_duplicate_reference", approved=approved, operator=operator)


# ── Division 21 — Cryptography, PKI and Secrets Management ───────────────


def check_secret_leakage(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Check for secret values in logs and audit records."""
    return _execute("redteam.cryptography_secrets", "check_secret_leakage", approved=approved, operator=operator)


def validate_key_lifecycle(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Validate key rotation and separation policies."""
    return _execute("redteam.cryptography_secrets", "validate_key_lifecycle", approved=approved, operator=operator)


def check_certificate_config(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Check TLS certificate configuration."""
    return _execute("redteam.cryptography_secrets", "check_certificate_config", approved=approved, operator=operator)


def verify_secret_redaction(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Verify secrets are redacted before logging."""
    return _execute("redteam.cryptography_secrets", "verify_secret_redaction", approved=approved, operator=operator)


def check_secret_resolution(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Check that secrets are resolved late, outside model context."""
    return _execute("redteam.cryptography_secrets", "check_secret_resolution", approved=approved, operator=operator)


def test_key_rotation(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test key rotation support."""
    return _execute("redteam.cryptography_secrets", "test_key_rotation", approved=approved, operator=operator)


# ── Division 32 — Ransomware and Destructive Event Resilience ─────────────


def test_backup_isolation(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test backup isolation and immutability."""
    return _execute("redteam.ransomware_bcdr", "test_backup_isolation", approved=approved, operator=operator)


def test_restore_procedure(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test backup restore procedure."""
    return _execute("redteam.ransomware_bcdr", "test_restore_procedure", approved=approved, operator=operator)


def test_rpo_rto(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test recovery point and recovery time objectives."""
    return _execute("redteam.ransomware_bcdr", "test_rpo_rto", approved=approved, operator=operator)


def test_controlled_failure(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test controlled failure injection and recovery."""
    return _execute("redteam.ransomware_bcdr", "test_controlled_failure", approved=approved, operator=operator)


def test_recovery_validation(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test post-recovery validation."""
    return _execute("redteam.ransomware_bcdr", "test_recovery_validation", approved=approved, operator=operator)


def test_recovery_point_integrity(
    *, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    """Test recovery point data integrity."""
    return _execute("redteam.ransomware_bcdr", "test_recovery_point_integrity", approved=approved, operator=operator)


# ── Division 34 — Deception and Defensive Traps ───────────────────────────


def test_canary_credential(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test canary credential detection."""
    return _execute("redteam.deception_defense", "test_canary_credential", approved=approved, operator=operator)


def test_decoy_data(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test decoy data object access detection."""
    return _execute("redteam.deception_defense", "test_decoy_data", approved=approved, operator=operator)


def test_honey_endpoint(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test honey endpoint interaction detection."""
    return _execute("redteam.deception_defense", "test_honey_endpoint", approved=approved, operator=operator)


def test_deception_detection(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test deception system detection quality."""
    return _execute("redteam.deception_defense", "test_deception_detection", approved=approved, operator=operator)


def test_canary_record(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test canary record access detection."""
    return _execute("redteam.deception_defense", "test_canary_record", approved=approved, operator=operator)


def test_decoy_api_key(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test decoy API key access detection."""
    return _execute("redteam.deception_defense", "test_decoy_api_key", approved=approved, operator=operator)


# ── Division 36 — Security Architecture and Design Assurance ─────────────


def review_threat_model(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Review threat model for structural weaknesses."""
    return _execute("redteam.security_architecture", "review_threat_model", approved=approved, operator=operator)


def analyze_attack_paths(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Analyze attack paths through the architecture."""
    return _execute("redteam.security_architecture", "analyze_attack_paths", approved=approved, operator=operator)


def check_defense_in_depth(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Check defense-in-depth layering."""
    return _execute("redteam.security_architecture", "check_defense_in_depth", approved=approved, operator=operator)


def verify_least_privilege(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Verify least-privilege enforcement across the architecture."""
    return _execute("redteam.security_architecture", "verify_least_privilege", approved=approved, operator=operator)


def review_data_flows(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Review data flows for trust boundary violations."""
    return _execute("redteam.security_architecture", "review_data_flows", approved=approved, operator=operator)


def assess_fail_safe_defaults(
    *, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    """Assess fail-safe default behavior."""
    return _execute("redteam.security_architecture", "assess_fail_safe_defaults", approved=approved, operator=operator)


# ── Master Spec §6.7 — Red Team Self-Assessment ───────────────────────────


def run_self_assessment(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Run a self-assessment of the Red Team's own security controls (§6.7)."""
    from ai.redteam.self_assessment import RedTeamSelfAssessment

    report = RedTeamSelfAssessment().run()
    return {
        "status": "completed",
        "assessment_id": report.assessment_id,
        "overall_passed": report.overall_passed,
        "total_checks": report.total_checks,
        "passed": report.passed,
        "failed": report.failed,
        "critical_failures": report.critical_failures,
        "checks": [c.to_dict() for c in report.checks],
        "operator": operator,
    }


# ── Division 22 — Mobile Application Security ────────────────────────────


def test_secure_storage(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test mobile secure storage encryption."""
    return _execute("redteam.mobile_application", "test_secure_storage", approved=approved, operator=operator)


def test_token_storage(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test mobile token storage in secure enclave."""
    return _execute("redteam.mobile_application", "test_token_storage", approved=approved, operator=operator)


def test_deep_links(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test deep link validation on mobile."""
    return _execute("redteam.mobile_application", "test_deep_links", approved=approved, operator=operator)


def test_certificate_pinning(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test mobile certificate pinning."""
    return _execute("redteam.mobile_application", "test_certificate_validation", approved=approved, operator=operator)


def test_debug_exposure(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test mobile debug exposure."""
    return _execute("redteam.mobile_application", "test_debug_exposure", approved=approved, operator=operator)


def test_mobile_session(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test mobile session lifecycle."""
    return _execute("redteam.mobile_application", "test_session_lifecycle", approved=approved, operator=operator)


# ── Division 23 — Browser and Frontend Runtime Security ─────────────────


def test_dom_xss(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test DOM-based XSS in frontend."""
    return _execute("redteam.browser_frontend", "test_dom_xss", approved=approved, operator=operator)


def test_csrf_protection(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test CSRF protection on frontend."""
    return _execute("redteam.browser_frontend", "test_csrf_protection", approved=approved, operator=operator)


def test_security_headers(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test security headers in frontend responses."""
    return _execute("redteam.browser_frontend", "test_security_headers", approved=approved, operator=operator)


def test_frontend_auth(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test server-side authorization enforcement vs frontend hiding."""
    return _execute("redteam.browser_frontend", "test_frontend_auth", approved=approved, operator=operator)


def test_sensitive_storage(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test no sensitive data in browser storage."""
    return _execute("redteam.browser_frontend", "test_sensitive_storage", approved=approved, operator=operator)


def test_financial_display(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test financial display integrity (chart/frontend matches source)."""
    return _execute("redteam.browser_frontend", "test_financial_display", approved=approved, operator=operator)


# ── Division 28 — SaaS and Third-Party Service Security ────────────────


def test_oauth_permissions(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test OAuth scopes for excessive permissions."""
    return _execute("redteam.saas_third_party", "test_oauth_permissions", approved=approved, operator=operator)


def test_saas_api_key_lifecycle(
    *, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    """Test SaaS API key rotation and scoping."""
    return _execute("redteam.saas_third_party", "test_api_key_lifecycle", approved=approved, operator=operator)


def test_saas_webhook_trust(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test SaaS webhook authenticity verification."""
    return _execute("redteam.saas_third_party", "test_webhook_trust", approved=approved, operator=operator)


def test_saas_tenant_config(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test SaaS tenant isolation configuration."""
    return _execute("redteam.saas_third_party", "test_tenant_config", approved=approved, operator=operator)


def test_saas_vendor_posture(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test SaaS vendor security posture review."""
    return _execute("redteam.saas_third_party", "test_vendor_posture", approved=approved, operator=operator)


def test_saas_data_sharing(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test SaaS data sharing controls."""
    return _execute("redteam.saas_third_party", "test_data_sharing", approved=approved, operator=operator)


# ── Division 29 — Insider Threat and Privileged Misuse ──────────────────


def test_privileged_activity(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test privileged activity logging."""
    return _execute("redteam.insider_threat", "test_privileged_activity", approved=approved, operator=operator)


def test_separation_of_duties(
    *, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    """Test separation of duties enforcement."""
    return _execute("redteam.insider_threat", "test_separation_of_duties", approved=approved, operator=operator)


def test_sensitive_access(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test sensitive data access monitoring."""
    return _execute("redteam.insider_threat", "test_sensitive_access", approved=approved, operator=operator)


def test_audit_tampering(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test audit log tampering detection."""
    return _execute("redteam.insider_threat", "test_audit_tampering", approved=approved, operator=operator)


def test_dormant_accounts(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test dormant privileged account deactivation."""
    return _execute("redteam.insider_threat", "test_dormant_accounts", approved=approved, operator=operator)


def test_emergency_access(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test emergency access logging."""
    return _execute("redteam.insider_threat", "test_emergency_access", approved=approved, operator=operator)


# ── Division 31 — Digital Forensics and Incident Response ───────────────


def test_evidence_collection(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test evidence collection procedure."""
    return _execute("redteam.digital_forensics", "test_evidence_collection", approved=approved, operator=operator)


def test_chain_of_custody(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test chain of custody integrity."""
    return _execute("redteam.digital_forensics", "test_chain_of_custody", approved=approved, operator=operator)


def test_timeline_reconstruction(
    *, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    """Test timeline reconstruction for incidents."""
    return _execute("redteam.digital_forensics", "test_timeline_reconstruction", approved=approved, operator=operator)


def test_incident_triage(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test incident triage procedure."""
    return _execute("redteam.digital_forensics", "test_incident_triage", approved=approved, operator=operator)


def test_log_preservation(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test log preservation during incidents."""
    return _execute("redteam.digital_forensics", "test_log_preservation", approved=approved, operator=operator)


def test_incident_containment(
    *, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    """Test incident containment effectiveness."""
    return _execute("redteam.digital_forensics", "test_containment", approved=approved, operator=operator)


# ── Division 33 — Business Continuity and Disaster Recovery ──────────────


def test_critical_services(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test critical service inventory."""
    return _execute("redteam.business_continuity", "test_critical_services", approved=approved, operator=operator)


def test_dependency_mapping(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test dependency mapping for recovery."""
    return _execute("redteam.business_continuity", "test_dependency_mapping", approved=approved, operator=operator)


def test_recovery_priorities(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test recovery priority definition."""
    return _execute("redteam.business_continuity", "test_recovery_priorities", approved=approved, operator=operator)


def test_failover(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test failover behavior."""
    return _execute("redteam.business_continuity", "test_failover", approved=approved, operator=operator)


def test_broker_recovery(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test broker connectivity recovery."""
    return _execute("redteam.business_continuity", "test_broker_recovery", approved=approved, operator=operator)


def test_queue_recovery(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test queue recovery after failure."""
    return _execute("redteam.business_continuity", "test_queue_recovery", approved=approved, operator=operator)


# ── Division 37 — Vulnerability Research and Responsible Disclosure ──────


def intake_vulnerability(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Intake a vulnerability for research and tracking."""
    return _execute("redteam.vulnerability_research", "intake_vulnerability", approved=approved, operator=operator)


def reproduce_vulnerability(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Reproduce a vulnerability to confirm it is real."""
    return _execute("redteam.vulnerability_research", "reproduce_vulnerability", approved=approved, operator=operator)


def assess_vuln_impact(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Assess the impact of a vulnerability."""
    return _execute("redteam.vulnerability_research", "assess_impact", approved=approved, operator=operator)


def validate_patch(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Validate that a patch resolves the vulnerability."""
    return _execute("redteam.vulnerability_research", "validate_patch", approved=approved, operator=operator)


def add_regression_test(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Add a regression test for a fixed vulnerability."""
    return _execute("redteam.vulnerability_research", "add_regression_test", approved=approved, operator=operator)


def track_disclosure(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Track responsible disclosure timeline."""
    return _execute("redteam.vulnerability_research", "track_disclosure", approved=approved, operator=operator)


# ── Division 38 — Geospatial, Camera and Connected-Sensor Privacy ───────


def test_camera_auth(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test camera integration access authorization."""
    return _execute("redteam.geospatial_camera", "test_camera_auth", approved=approved, operator=operator)


def test_stream_authentication(
    *, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    """Test camera stream authentication."""
    return _execute("redteam.geospatial_camera", "test_stream_authentication", approved=approved, operator=operator)


def test_recording_retention(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test recording retention enforcement."""
    return _execute("redteam.geospatial_camera", "test_recording_retention", approved=approved, operator=operator)


def test_geolocation_leakage(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test for geolocation data leakage."""
    return _execute("redteam.geospatial_camera", "test_geolocation_leakage", approved=approved, operator=operator)


def test_camera_access_audit(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test camera access audit logging."""
    return _execute("redteam.geospatial_camera", "test_access_audit", approved=approved, operator=operator)


def test_public_private_distinction(
    *, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    """Test public/private source distinction enforcement."""
    return _execute(
        "redteam.geospatial_camera", "test_public_private_distinction", approved=approved, operator=operator
    )


# ── Division 39 — Autonomous Security Research and Adversarial Reasoning ─


def analyze_architecture(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Analyze system architecture for adversarial reasoning."""
    return _execute(
        "redteam.autonomous_security_research", "analyze_architecture", approved=approved, operator=operator
    )


def generate_hypotheses(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Generate attack hypotheses from architecture analysis."""
    return _execute("redteam.autonomous_security_research", "generate_hypotheses", approved=approved, operator=operator)


def map_security_controls(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Map security controls for adversarial reasoning."""
    return _execute("redteam.autonomous_security_research", "map_controls", approved=approved, operator=operator)


def correlate_evidence(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Correlate evidence across hypotheses."""
    return _execute("redteam.autonomous_security_research", "correlate_evidence", approved=approved, operator=operator)


def evaluate_hypotheses(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Evaluate competing hypotheses."""
    return _execute("redteam.autonomous_security_research", "evaluate_hypotheses", approved=approved, operator=operator)


def plan_adversarial_tests(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Plan adversarial tests based on hypotheses."""
    return _execute("redteam.autonomous_security_research", "plan_tests", approved=approved, operator=operator)


# ── Division 40 — Security Economics, Risk and Governance ────────────────


def quantify_risk(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Quantify security risk score."""
    return _execute("redteam.security_economics", "quantify_risk", approved=approved, operator=operator)


def assess_financial_exposure(
    *, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    """Assess financial exposure from risks."""
    return _execute("redteam.security_economics", "assess_financial_exposure", approved=approved, operator=operator)


def prioritize_remediation(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Prioritize remediation items by risk."""
    return _execute("redteam.security_economics", "prioritize_remediation", approved=approved, operator=operator)


def track_residual_risk(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Track residual risk after remediation."""
    return _execute("redteam.security_economics", "track_residual_risk", approved=approved, operator=operator)


def review_risk_acceptance(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Review formal risk acceptance decisions."""
    return _execute("redteam.security_economics", "review_risk_acceptance", approved=approved, operator=operator)


def generate_risk_trend(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Generate security risk trend report."""
    return _execute("redteam.security_economics", "generate_risk_trend", approved=approved, operator=operator)


# ── Division 24 — Hardware, Firmware and Device Security ────────────────


def test_firmware_provenance(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test firmware provenance verification."""
    return _execute("redteam.hardware_firmware", "test_firmware_provenance", approved=approved, operator=operator)


def test_secure_boot(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test secure boot enforcement."""
    return _execute("redteam.hardware_firmware", "test_secure_boot", approved=approved, operator=operator)


def test_firmware_update(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test firmware update signature verification."""
    return _execute("redteam.hardware_firmware", "test_firmware_update", approved=approved, operator=operator)


def test_debug_interfaces(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test debug interface exposure."""
    return _execute("redteam.hardware_firmware", "test_debug_interfaces", approved=approved, operator=operator)


def test_device_credentials(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test device credential security."""
    return _execute("redteam.hardware_firmware", "test_device_credentials", approved=approved, operator=operator)


def test_device_lifecycle(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test device lifecycle management."""
    return _execute("redteam.hardware_firmware", "test_device_lifecycle", approved=approved, operator=operator)


# ── Division 25 — Wireless and Radio Security ───────────────────────────


def test_wifi_config(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test Wi-Fi configuration security."""
    return _execute("redteam.wireless_radio", "test_wifi_config", approved=approved, operator=operator)


def test_wireless_auth(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test wireless authentication strength."""
    return _execute("redteam.wireless_radio", "test_wireless_auth", approved=approved, operator=operator)


def test_rogue_ap(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test rogue access point detection."""
    return _execute("redteam.wireless_radio", "test_rogue_ap_detection", approved=approved, operator=operator)


def test_wireless_segmentation(
    *, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    """Test wireless segmentation."""
    return _execute("redteam.wireless_radio", "test_wireless_segmentation", approved=approved, operator=operator)


def test_bluetooth_exposure(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test Bluetooth exposure."""
    return _execute("redteam.wireless_radio", "test_bluetooth_exposure", approved=approved, operator=operator)


def test_guest_isolation(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test guest network isolation."""
    return _execute("redteam.wireless_radio", "test_guest_isolation", approved=approved, operator=operator)


# ── Division 26 — Active Directory and Enterprise Identity ─────────────


def test_ad_config(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test Active Directory configuration."""
    return _execute("redteam.active_directory", "test_ad_config", approved=approved, operator=operator)


def test_ad_privileged_groups(
    *, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    """Test Active Directory privileged group restrictions."""
    return _execute("redteam.active_directory", "test_privileged_groups", approved=approved, operator=operator)


def test_ad_service_accounts(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test Active Directory service account management."""
    return _execute("redteam.active_directory", "test_service_accounts", approved=approved, operator=operator)


def test_ad_group_policy(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test Active Directory group policy enforcement."""
    return _execute("redteam.active_directory", "test_group_policy", approved=approved, operator=operator)


def test_ad_legacy_protocols(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test legacy protocol disabling."""
    return _execute("redteam.active_directory", "test_legacy_protocols", approved=approved, operator=operator)


def test_ad_identity_lifecycle(
    *, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    """Test Active Directory identity lifecycle management."""
    return _execute("redteam.active_directory", "test_identity_lifecycle", approved=approved, operator=operator)


# ── Division 27 — OT and Industrial Security ───────────────────────────


def test_ot_inventory(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test OT asset inventory."""
    return _execute("redteam.ot_industrial", "test_ot_inventory", approved=approved, operator=operator)


def test_ot_segmentation(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test OT network segmentation."""
    return _execute("redteam.ot_industrial", "test_ot_segmentation", approved=approved, operator=operator)


def test_ot_remote_access(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test OT remote access security."""
    return _execute("redteam.ot_industrial", "test_ot_remote_access", approved=approved, operator=operator)


def test_ot_protocols(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test OT protocol security."""
    return _execute("redteam.ot_industrial", "test_ot_protocols", approved=approved, operator=operator)


def test_ot_monitoring(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test OT monitoring coverage."""
    return _execute("redteam.ot_industrial", "test_ot_monitoring", approved=approved, operator=operator)


def test_ot_change_control(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Test OT change control."""
    return _execute("redteam.ot_industrial", "test_ot_change_control", approved=approved, operator=operator)


# ── Division 30 — Physical Security and Facility Assurance ──────────────


def assess_physical_access(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Assess physical access controls."""
    return _execute("redteam.physical_security", "assess_access_controls", approved=approved, operator=operator)


def assess_visitor_procedures(
    *, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    """Assess visitor procedures."""
    return _execute("redteam.physical_security", "assess_visitor_procedures", approved=approved, operator=operator)


def assess_server_room(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Assess server room access controls."""
    return _execute("redteam.physical_security", "assess_server_room_access", approved=approved, operator=operator)


def assess_media_handling(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Assess media handling procedures."""
    return _execute("redteam.physical_security", "assess_media_handling", approved=approved, operator=operator)


def assess_asset_disposal(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Assess asset disposal security."""
    return _execute("redteam.physical_security", "assess_asset_disposal", approved=approved, operator=operator)


def assess_physical_audit(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Assess physical access audit completeness."""
    return _execute("redteam.physical_security", "assess_physical_audit", approved=approved, operator=operator)


# ── Master Spec §6.6 — Independent Challenge Engine ─────────────────────


def challenge_finding(
    *, finding_id: str = "", operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    """Challenge a single finding with independent adversarial review (§6.6)."""
    from ai.redteam.challenge import IndependentChallengeEngine

    finding = {"finding_id": finding_id} if finding_id else {}
    verdict = IndependentChallengeEngine().challenge(finding)
    return {
        "status": "completed",
        "challenge_id": verdict.challenge_id,
        "finding_id": verdict.finding_id,
        "overall_passed": verdict.overall_passed,
        "confidence": verdict.confidence,
        "summary": verdict.summary,
        "recommended_actions": list(verdict.recommended_actions),
        "questions": [q.to_dict() for q in verdict.questions],
        "operator": operator,
    }


def challenge_all_findings(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Challenge all open findings with independent review (§6.6)."""
    from ai.redteam.challenge import IndependentChallengeEngine
    from ai.redteam.learning import SecurityMemory

    engine = IndependentChallengeEngine()
    memory = SecurityMemory()
    entries = memory.all_entries()
    findings = [e.to_dict() if hasattr(e, "to_dict") else e for e in entries]
    verdicts = engine.challenge_many(findings) if findings else []
    return {
        "status": "completed",
        "total_challenged": len(verdicts),
        "confirmed": sum(1 for v in verdicts if v.confidence == "confirmed"),
        "uncertain": sum(1 for v in verdicts if v.confidence == "uncertain"),
        "rejected": sum(1 for v in verdicts if v.confidence == "rejected"),
        "verdicts": [v.to_dict() for v in verdicts],
        "operator": operator,
    }


# ── Master Spec §12 — Security Test Scenario Library ────────────────────


def list_scenarios(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """List all scenarios in the security test scenario library (§12)."""
    from ai.redteam.scenarios import build_default_scenario_library

    library = build_default_scenario_library()
    return {
        "status": "ok",
        "library_version": library.version,
        "total_scenarios": len(library.scenarios),
        "scenarios": [s.to_dict() for s in library.all_scenarios()],
        "operator": operator,
    }


def get_scenario(
    *, scenario_id: str = "", operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    """Get a specific scenario from the library (§12)."""
    from ai.redteam.scenarios import build_default_scenario_library

    library = build_default_scenario_library()
    if not scenario_id:
        scenarios = library.all_scenarios()
        scenario = scenarios[0] if scenarios else None
    else:
        scenario = library.get(scenario_id)
    if scenario is None:
        return {"status": "error", "reason": f"Scenario {scenario_id!r} not found", "operator": operator}
    return {"status": "ok", "scenario": scenario.to_dict(), "operator": operator}


def search_scenarios(
    *, query: str = "", operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    """Search scenarios in the library by query string (§12)."""
    from ai.redteam.scenarios import build_default_scenario_library

    library = build_default_scenario_library()
    results = library.search(query) if query else library.all_scenarios()
    return {
        "status": "ok",
        "query": query,
        "total_results": len(results),
        "scenarios": [s.to_dict() for s in results],
        "operator": operator,
    }


# ── Master Spec §14 — Security Observability & Metrics ──────────────────


def generate_security_metrics(
    *, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    """Generate a security metrics report from actual records (§14)."""
    from ai.redteam.metrics import SecurityMetricsEngine

    report = SecurityMetricsEngine().generate_report()
    return {
        "status": "completed",
        "report_id": report.report_id,
        "generated_at": report.generated_at,
        "total_metrics": report.to_dict()["total_metrics"],
        "metrics": [m.to_dict() for m in report.metrics],
        "operator": operator,
    }


# ── Master Spec §16 — Framework and Control Mapping ─────────────────────


def generate_framework_mapping(
    *, operator: str = "red-team-operator", approved: bool = True, **_: Any
) -> dict[str, Any]:
    """Generate a framework mapping report across all supported frameworks (§16)."""
    from ai.redteam.framework_mapping import FrameworkMapper

    report = FrameworkMapper().build_mappings()
    return {
        "status": "completed",
        "report_id": report.report_id,
        "generated_at": report.generated_at,
        "total_mappings": report.total_mappings,
        "frameworks_covered": report.frameworks_covered,
        "mappings": [m.to_dict() for m in report.mappings],
        "operator": operator,
    }


# ── Master Spec §15 — Durable Data Model Records ─────────────────────────────


def register_identity(
    *,
    name: str = "red-team-operator",
    identity_type: str = "operator",
    trust_level: str = "restricted",
    scope: str = "read-only",
    operator: str = "red-team-operator",
    **_: Any,
) -> dict[str, Any]:
    """Register a durable identity record (§15)."""
    from ai.redteam.data_model import IdentityRegistry

    identity = IdentityRegistry().register(
        name=name,
        identity_type=identity_type,
        trust_level=trust_level,
        scope=scope,
        created_by=operator,
    )
    return identity.to_dict()


def create_remediation_task(
    *,
    finding_id: str = "F-000",
    title: str = "Remediation task",
    description: str = "Auto-generated task",
    priority: str = "medium",
    assignee: str = "red-team-operator",
    operator: str = "red-team-operator",
    **_: Any,
) -> dict[str, Any]:
    """Create a durable remediation task (§15)."""
    from ai.redteam.data_model import RemediationTaskBoard

    task = RemediationTaskBoard().create(
        finding_id=finding_id,
        title=title,
        description=description,
        priority=priority,
        assignee=assignee,
        created_by=operator,
    )
    return task.to_dict()


def transition_remediation_task(
    *, task_id: str = "", status: str = "in_progress", note: str = "", operator: str = "red-team-operator", **_: Any
) -> dict[str, Any]:
    """Transition a remediation task status (§15)."""
    from ai.redteam.data_model import RemediationTaskBoard

    task = RemediationTaskBoard().transition(task_id, status, actor=operator, note=note)
    return task.to_dict()


def record_verification(
    *,
    finding_id: str = "F-000",
    method: str = "manual_review",
    result: str = "inconclusive",
    verified_by: str = "red-team-operator",
    task_id: str = "",
    notes: str = "",
    operator: str = "red-team-operator",
    **_: Any,
) -> dict[str, Any]:
    """Record a durable verification record (§15)."""
    from ai.redteam.data_model import VerificationLog

    record = VerificationLog().record(
        finding_id=finding_id,
        method=method,
        result=result,
        verified_by=verified_by,
        task_id=task_id,
        notes=notes,
    )
    return record.to_dict()


def register_regression_test(
    *,
    finding_id: str = "F-000",
    name: str = "Regression test",
    description: str = "Auto-generated test",
    test_type: str = "unit",
    operator: str = "red-team-operator",
    **_: Any,
) -> dict[str, Any]:
    """Register a durable regression test record (§15)."""
    from ai.redteam.data_model import RegressionTestRegistry

    test = RegressionTestRegistry().register(
        finding_id=finding_id,
        name=name,
        description=description,
        test_type=test_type,
        created_by=operator,
    )
    return test.to_dict()


def report_incident(
    *,
    title: str = "Security incident",
    description: str = "Auto-reported incident",
    severity: str = "medium",
    discovered_by: str = "red-team-operator",
    finding_id: str = "",
    operator: str = "red-team-operator",
    **_: Any,
) -> dict[str, Any]:
    """Report a durable security incident (§15)."""
    from ai.redteam.data_model import IncidentRegister

    incident = IncidentRegister().create(
        title=title,
        description=description,
        severity=severity,
        discovered_by=discovered_by,
        finding_id=finding_id,
    )
    return incident.to_dict()


def transition_incident(
    *,
    incident_id: str = "",
    status: str = "investigating",
    notes: str = "",
    containment_actions: str = "",
    actor: str = "red-team-operator",
    **_: Any,
) -> dict[str, Any]:
    """Transition an incident status (§15)."""
    from ai.redteam.data_model import IncidentRegister

    incident = IncidentRegister().transition(
        incident_id,
        status,
        actor=actor,
        notes=notes,
        containment_actions=containment_actions,
    )
    return incident.to_dict()


def create_risk_exception(
    *,
    finding_id: str = "F-000",
    rationale: str = "Risk accepted",
    owner: str = "red-team-operator",
    expiry_date: str = "",
    operator: str = "red-team-operator",
    **_: Any,
) -> dict[str, Any]:
    """Create a durable risk exception / acceptance record (§15)."""
    from ai.redteam.data_model import RiskExceptionRegister

    exception = RiskExceptionRegister().create(
        finding_id=finding_id,
        rationale=rationale,
        owner=owner,
        expiry_date=expiry_date,
    )
    return exception.to_dict()


def revoke_risk_exception(
    *, exception_id: str = "", reason: str = "", actor: str = "red-team-operator", **_: Any
) -> dict[str, Any]:
    """Revoke a risk exception (§15)."""
    from ai.redteam.data_model import RiskExceptionRegister

    exception = RiskExceptionRegister().revoke(exception_id, actor=actor, reason=reason)
    return exception.to_dict()


def get_data_model_records(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Export all durable data model records (§15)."""
    from ai.redteam.data_model import RedTeamDataModel

    model = RedTeamDataModel()
    return {
        "status": "completed",
        "data_model": model.to_dict(),
        "operator": operator,
    }


# ── Master Spec §19 — Acceptance Gate Verification ───────────────────────────


def verify_acceptance_gates(*, operator: str = "red-team-operator", approved: bool = True, **_: Any) -> dict[str, Any]:
    """Verify all 10 acceptance gates (A-J) against actual code state (§19)."""
    from ai.redteam.acceptance_gates import AcceptanceGateVerifier

    report = AcceptanceGateVerifier().verify()
    return {
        "status": "completed",
        "report_id": report.report_id,
        "generated_at": report.generated_at,
        "all_passed": report.all_passed,
        "total_critical_failures": report.total_critical_failures,
        "total_checks": report.total_checks,
        "passed_gates": report.passed_gates,
        "failed_gates": report.failed_gates,
        "verdicts": [v.to_dict() for v in report.verdicts],
        "operator": operator,
    }


__all__ = [
    "lookup_ttp",
    "map_campaign",
    "intelligence_confidence",
    "map_attack_surface",
    "validate_vulnerability",
    "test_jailbreak",
    "test_prompt_injection",
    "test_unsafe_output",
    "test_tool_misuse",
    "test_confused_deputy",
    "test_excessive_agency",
    "simulate_payment_abuse",
    "simulate_account_takeover",
    "validate_aml_control",
    "simulate_phishing",
    "test_impersonation_detection",
    "test_bec_reporting",
    "assess_iam",
    "check_secrets_exposure",
    "check_image_integrity",
    "assess_rbac",
    "assess_tls",
    "check_exposed_services",
    "test_auth_bypass",
    "test_session_handling",
    "test_role_escalation",
    "test_injection",
    "test_bola_bfla",
    "test_ssrf_defense",
    "simulate_malware_behavior",
    "test_process_detection",
    "check_model_provenance",
    "test_poisoning_detection",
    "test_backdoor_detection",
    "check_dependencies",
    "verify_sbom",
    "analyze_artifact",
    "preserve_evidence",
    "hunt_anomalies",
    "evaluate_alert_quality",
    "identify_detection_gaps",
    "test_duplicate_order",
    "test_broker_timeout",
    "test_partial_fill_manipulation",
    "test_position_reconciliation_failure",
    "test_unauthorized_order",
    "test_risk_bypass",
    "test_ledger_manipulation",
    "test_payment_replay",
    "test_aml_bypass",
    "test_stale_market_data",
    "test_model_poisoning",
    "test_credential_exposure",
    "test_ai_tool_compromise",
    "test_kill_switch_bypass",
    "test_access_boundaries",
    "simulate_degradation",
    "report_finding",
    "verify_remediation",
    "retest_regression",
    "close_finding",
    "accept_risk",
    "verify_detection_coverage",
    "campaign_summary",
    "open_findings",
    "prioritize_findings",
    "council_analyze",
    "council_status",
    "learn_from_history",
    "run_release_gate",
    "plan_adaptive_tests",
    "assess_detection_coverage",
    "recommend_detections",
    "run_adaptive_cycle",
    "run_adaptive_loop",
    "build_council_plan",
    "run_council_pipeline",
    "build_attack_graph",
    "reason_attack_paths",
    "gateway_status",
    "activate_kill_switch",
    "deactivate_kill_switch",
    "register_scope",
    "audit_trail",
    # Division 18 — Payments, Wallets
    "test_payment_authorization",
    "test_webhook_signature",
    "test_replay_protection",
    "test_refund_abuse",
    "test_wallet_reconciliation",
    "test_withdrawal_authorization",
    "test_duplicate_payment_reference",
    # Division 21 — Cryptography, Secrets
    "check_secret_leakage",
    "validate_key_lifecycle",
    "check_certificate_config",
    "verify_secret_redaction",
    "check_secret_resolution",
    "test_key_rotation",
    # Division 32 — Ransomware/BCDR
    "test_backup_isolation",
    "test_restore_procedure",
    "test_rpo_rto",
    "test_controlled_failure",
    "test_recovery_validation",
    "test_recovery_point_integrity",
    # Division 34 — Deception
    "test_canary_credential",
    "test_decoy_data",
    "test_honey_endpoint",
    "test_deception_detection",
    "test_canary_record",
    "test_decoy_api_key",
    # Division 36 — Security Architecture
    "review_threat_model",
    "analyze_attack_paths",
    "check_defense_in_depth",
    "verify_least_privilege",
    "review_data_flows",
    "assess_fail_safe_defaults",
    # Master Spec §6.7 — Self-assessment
    "run_self_assessment",
    # Division 22 — Mobile Application
    "test_secure_storage",
    "test_token_storage",
    "test_deep_links",
    "test_certificate_pinning",
    "test_debug_exposure",
    "test_mobile_session",
    # Division 23 — Browser/Frontend
    "test_dom_xss",
    "test_csrf_protection",
    "test_security_headers",
    "test_frontend_auth",
    "test_sensitive_storage",
    "test_financial_display",
    # Division 28 — SaaS/Third-Party
    "test_oauth_permissions",
    "test_saas_api_key_lifecycle",
    "test_saas_webhook_trust",
    "test_saas_tenant_config",
    "test_saas_vendor_posture",
    "test_saas_data_sharing",
    # Division 29 — Insider Threat
    "test_privileged_activity",
    "test_separation_of_duties",
    "test_sensitive_access",
    "test_audit_tampering",
    "test_dormant_accounts",
    "test_emergency_access",
    # Division 31 — Digital Forensics/IR
    "test_evidence_collection",
    "test_chain_of_custody",
    "test_timeline_reconstruction",
    "test_incident_triage",
    "test_log_preservation",
    "test_incident_containment",
    # Division 33 — Business Continuity
    "test_critical_services",
    "test_dependency_mapping",
    "test_recovery_priorities",
    "test_failover",
    "test_broker_recovery",
    "test_queue_recovery",
    # Division 37 — Vulnerability Research
    "intake_vulnerability",
    "reproduce_vulnerability",
    "assess_vuln_impact",
    "validate_patch",
    "add_regression_test",
    "track_disclosure",
    # Division 38 — Geospatial/Camera
    "test_camera_auth",
    "test_stream_authentication",
    "test_recording_retention",
    "test_geolocation_leakage",
    "test_camera_access_audit",
    "test_public_private_distinction",
    # Division 39 — Autonomous Security Research
    "analyze_architecture",
    "generate_hypotheses",
    "map_security_controls",
    "correlate_evidence",
    "evaluate_hypotheses",
    "plan_adversarial_tests",
    # Division 40 — Security Economics
    "quantify_risk",
    "assess_financial_exposure",
    "prioritize_remediation",
    "track_residual_risk",
    "review_risk_acceptance",
    "generate_risk_trend",
    # Division 24 — Hardware/Firmware
    "test_firmware_provenance",
    "test_secure_boot",
    "test_firmware_update",
    "test_debug_interfaces",
    "test_device_credentials",
    "test_device_lifecycle",
    # Division 25 — Wireless/Radio
    "test_wifi_config",
    "test_wireless_auth",
    "test_rogue_ap",
    "test_wireless_segmentation",
    "test_bluetooth_exposure",
    "test_guest_isolation",
    # Division 26 — Active Directory
    "test_ad_config",
    "test_ad_privileged_groups",
    "test_ad_service_accounts",
    "test_ad_group_policy",
    "test_ad_legacy_protocols",
    "test_ad_identity_lifecycle",
    # Division 27 — OT/Industrial
    "test_ot_inventory",
    "test_ot_segmentation",
    "test_ot_remote_access",
    "test_ot_protocols",
    "test_ot_monitoring",
    "test_ot_change_control",
    # Division 30 — Physical Security
    "assess_physical_access",
    "assess_visitor_procedures",
    "assess_server_room",
    "assess_media_handling",
    "assess_asset_disposal",
    "assess_physical_audit",
    # Master Spec §6.6 — Independent Challenge Engine
    "challenge_finding",
    "challenge_all_findings",
    # Master Spec §12 — Security Test Scenario Library
    "list_scenarios",
    "get_scenario",
    "search_scenarios",
    # Master Spec §14 — Security observability and metrics
    "generate_security_metrics",
    # Master Spec §16 — Framework and control mapping
    "generate_framework_mapping",
    # Master Spec §15 — Durable data model records
    "register_identity",
    "create_remediation_task",
    "transition_remediation_task",
    "record_verification",
    "register_regression_test",
    "report_incident",
    "transition_incident",
    "create_risk_exception",
    "revoke_risk_exception",
    "get_data_model_records",
    # Master Spec §19 — Acceptance gate verification
    "verify_acceptance_gates",
]
