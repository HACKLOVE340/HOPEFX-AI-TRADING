# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Governed 25-agent roster spanning all 19 departments and AI Presence orchestration.

Every declared agent starts with a strict ``ToolRisk.READ_ONLY`` permission ceiling,
distinct ``owner`` vs ``ROSTER_APPROVER`` (``platform:agent-governance``) to enforce
separation of duties, bounded tool-call budgets/timeouts, and backed actions from
``ai.departments.all_actions()``.

``ensure_default_agents`` is idempotent and safe to call at application startup or on
demand; it never overrides an operator's ``SUSPENDED`` or ``REVOKED`` decision.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass

from ai.agent.registry import (
    AgentRegistry,
    AgentSpec,
    AgentStatus,
    MemoryPolicy,
    get_agent_registry,
)
from ai.agent.specs.chat import CHAT_AGENT_ID, chat_agent_spec, ensure_chat_agent
from core.ai_tool_permissions import ToolRisk

logger = logging.getLogger(__name__)

ROSTER_APPROVER = "platform:agent-governance"
ROSTER_VERSION = "1"
PRESENCE_ORCHESTRATOR_ID = "hopefx.presence.orchestrator"

_lock = threading.Lock()


@dataclass(frozen=True)
class AgentRosterEntry:
    """One registered specialist (or orchestrator) bound to a department & role."""

    spec: AgentSpec
    department: str
    role: str
    wave: int
    category: str
    is_orchestrator: bool = False


def _ro_spec(
    agent_id: str,
    *,
    purpose: str,
    owner: str,
    allowed_tools: tuple[str, ...],
    model_route: str = "gateway:reasoning",
    max_budget: float = 6.0,
    timeout_seconds: float = 180.0,
    memory_policy: MemoryPolicy = MemoryPolicy.OPERATOR_SCOPED,
    stop_condition: str = "verified read-only report delivered or budget exhausted",
    version: str = ROSTER_VERSION,
) -> AgentSpec:
    return AgentSpec(
        agent_id=agent_id,
        purpose=purpose,
        owner=owner,
        model_route=model_route,
        allowed_tools=frozenset(allowed_tools),
        tier=ToolRisk.READ_ONLY,
        max_budget=max_budget,
        timeout_seconds=timeout_seconds,
        memory_policy=memory_policy,
        stop_condition=stop_condition,
        version=version,
    )


def default_roster() -> tuple[AgentRosterEntry, ...]:
    """Return all 25 governed agent entries covering 19 departments and 8 AgentRoles."""
    chat_entry = AgentRosterEntry(
        spec=chat_agent_spec(),
        department="assistant",
        role="orchestrator",
        wave=1,
        category="assistant",
        is_orchestrator=False,
    )
    entries: tuple[AgentRosterEntry, ...] = (
        AgentRosterEntry(
            spec=_ro_spec(
                PRESENCE_ORCHESTRATOR_ID,
                purpose=(
                    "Unified AI Presence Orchestrator Brain coordinating platform health, models, "
                    "risk, market regime, memory, and multi-department governance."
                ),
                owner="platform:presence",
                allowed_tools=(
                    "system_ops.service_health",
                    "system_ops.model_serving",
                    "data_ops.feed_health",
                    "risk_compliance.check_drawdown",
                    "markets_execution.query_broker_status",
                    "research_intelligence.score_regime",
                    "memory_ops.memory_health",
                    "notification_ops.pending_notifications",
                    "news_intelligence.score_geopolitical_risk",
                ),
                model_route="gateway:reasoning",
                max_budget=12.0,
                timeout_seconds=300.0,
                memory_policy=MemoryPolicy.OPERATOR_SCOPED,
                stop_condition="platform synthesis complete with disagreements preserved or budget spent",
            ),
            department="system_ops",
            role="orchestrator",
            wave=1,
            category="orchestrator",
            is_orchestrator=True,
        ),
        chat_entry,
        AgentRosterEntry(
            spec=_ro_spec(
                "hopefx.agent.market_analyst",
                purpose="Analyze broker connectivity, positions, and multi-regime market state (read-only).",
                owner="platform:markets-execution",
                allowed_tools=(
                    "markets_execution.query_broker_status",
                    "markets_execution.sync_positions",
                    "markets_execution.recall_memory",
                    "research_intelligence.score_regime",
                ),
            ),
            department="markets_execution",
            role="trading",
            wave=1,
            category="trading",
        ),
        AgentRosterEntry(
            spec=_ro_spec(
                "hopefx.agent.execution_shadow",
                purpose="Simulate shadow order/cancel lifecycle checks without touching live execution.",
                owner="platform:execution-shadow",
                allowed_tools=(
                    "markets_execution.shadow_place_order",
                    "markets_execution.shadow_cancel_order",
                    "markets_execution.query_broker_status",
                    "markets_execution.sync_positions",
                    "markets_execution.recall_memory",
                ),
            ),
            department="markets_execution",
            role="trading",
            wave=1,
            category="trading",
        ),
        AgentRosterEntry(
            spec=_ro_spec(
                "hopefx.agent.risk_auditor",
                purpose="Audit drawdown, position sizing compliance, and financial exposure.",
                owner="platform:risk-compliance",
                allowed_tools=(
                    "risk_compliance.check_drawdown",
                    "risk_compliance.validate_position_size",
                    "risk_compliance.recall_memory",
                    "redteam.assess_financial_exposure",
                ),
            ),
            department="risk_compliance",
            role="trading",
            wave=1,
            category="risk",
        ),
        AgentRosterEntry(
            spec=_ro_spec(
                "hopefx.agent.news_intelligence",
                purpose="Inspect geopolitical events, macro headlines, and market news briefings.",
                owner="platform:news-intelligence",
                allowed_tools=(
                    "news_intelligence.fetch_headlines",
                    "news_intelligence.score_geopolitical_risk",
                    "news_intelligence.recall_memory",
                    "research_intelligence.fetch_market_news",
                ),
            ),
            department="news_intelligence",
            role="research",
            wave=1,
            category="intelligence",
        ),
        AgentRosterEntry(
            spec=_ro_spec(
                "hopefx.agent.data_ops",
                purpose="Monitor market data feeds and surface stale or broken data sources.",
                owner="platform:data-ops",
                allowed_tools=(
                    "data_ops.feed_health",
                    "data_ops.stale_sources",
                    "data_ops.recall_memory",
                ),
            ),
            department="data_ops",
            role="engineering",
            wave=1,
            category="data",
        ),
        AgentRosterEntry(
            spec=_ro_spec(
                "hopefx.agent.research_scientist",
                purpose="Review walk-forward checks, market news, and regime scoring.",
                owner="platform:research-intelligence",
                allowed_tools=(
                    "research_intelligence.walk_forward_validate",
                    "research_intelligence.score_regime",
                    "research_intelligence.fetch_market_news",
                    "research_intelligence.recall_memory",
                ),
                max_budget=8.0,
                timeout_seconds=240.0,
                version="2",  # In-process backtests require approval.
            ),
            department="research_intelligence",
            role="research",
            wave=1,
            category="research",
        ),
        AgentRosterEntry(
            spec=_ro_spec(
                "hopefx.agent.ml_engineer",
                purpose="Inspect local/hosted model serving and provenance manifests.",
                owner="platform:ml-engineering",
                allowed_tools=(
                    "system_ops.model_serving",
                    "assistant.model_health",
                    "redteam.check_model_provenance",
                    "redteam.analyze_artifact",
                    "platform_engineering.recall_memory",
                ),
                max_budget=8.0,
                version="2",  # Test execution is approval-gated, not a read.
            ),
            department="platform_engineering",
            role="ai_ml",
            wave=1,
            category="ai_ml",
        ),
        AgentRosterEntry(
            spec=_ro_spec(
                "hopefx.agent.platform_ops",
                purpose="Monitor service health, host CPU/RAM/VRAM resources, and recent failures.",
                owner="platform:system-ops",
                allowed_tools=(
                    "system_ops.service_health",
                    "system_ops.host_resources",
                    "system_ops.recent_failures",
                    "system_ops.model_serving",
                    "system_ops.recall_memory",
                ),
            ),
            department="system_ops",
            role="engineering",
            wave=1,
            category="operations",
        ),
        AgentRosterEntry(
            spec=_ro_spec(
                "hopefx.agent.code_reviewer",
                purpose="Audit import discipline, secret scan baselines, and codebase layout.",
                owner="platform:platform-engineering",
                allowed_tools=(
                    "platform_engineering.walk_code",
                    "platform_engineering.check_broken_imports",
                    "platform_engineering.scan_secrets",
                    "platform_engineering.recall_memory",
                ),
                timeout_seconds=240.0,
                version="2",  # Test execution is approval-gated, not a read.
            ),
            department="platform_engineering",
            role="engineering",
            wave=1,
            category="engineering",
        ),
        AgentRosterEntry(
            spec=_ro_spec(
                "hopefx.agent.security_auditor",
                purpose="Review architecture, attack paths, and fail-safe security defaults.",
                owner="platform:redteam-security",
                allowed_tools=(
                    "redteam.analyze_architecture",
                    "redteam.analyze_attack_paths",
                    "redteam.review_threat_model",
                    "redteam.check_defense_in_depth",
                    "redteam.assess_fail_safe_defaults",
                    # IAM and secret-redaction assessments require approval;
                    # this roster is strictly read-only and cannot invoke them.
                    "redteam.verify_least_privilege",
                    "redteam.audit_trail",
                ),
                max_budget=10.0,
                version="2",  # Removed approval-required tools from this read-only spec.
            ),
            department="redteam",
            role="security",
            wave=1,
            category="security",
        ),
        AgentRosterEntry(
            spec=_ro_spec(
                "hopefx.agent.purple_defender",
                purpose="Assess detection coverage, anomaly hunting, alert quality, and remediation state.",
                owner="platform:purple-defender",
                allowed_tools=(
                    "redteam.hunt_anomalies",
                    "redteam.assess_detection_coverage",
                    "redteam.verify_detection_coverage",
                    "redteam.evaluate_alert_quality",
                    "redteam.evaluate_hypotheses",
                    "redteam.verify_remediation",
                ),
            ),
            department="redteam",
            role="security",
            wave=1,
            category="security",
        ),
        AgentRosterEntry(
            spec=_ro_spec(
                "hopefx.agent.supply_chain_auditor",
                purpose="Review dependencies, SBOM, and model provenance.",
                owner="platform:supply-chain",
                allowed_tools=(
                    "redteam.check_dependencies",
                    "redteam.check_model_provenance",
                    "redteam.verify_sbom",
                    # Image, certificate and service assessments require
                    # approval and are not in the read-only roster.
                ),
                version="2",  # Removed approval-required tools from this read-only spec.
            ),
            department="redteam",
            role="security",
            wave=1,
            category="security",
        ),
        AgentRosterEntry(
            spec=_ro_spec(
                "hopefx.agent.memory_curator",
                purpose="Audit hierarchical memory health, retention policies, and operator-scoped recall.",
                owner="platform:memory-ops",
                allowed_tools=(
                    "memory_ops.memory_health",
                    "memory_ops.describe_retention",
                    "memory_ops.recall_memory",
                    "memory_ops.recall_operator_memory",
                    "memory_ops.recall_workspace",
                ),
            ),
            department="memory_ops",
            role="memory",
            wave=1,
            category="memory",
        ),
        AgentRosterEntry(
            spec=_ro_spec(
                "hopefx.agent.verifier",
                purpose="Independently challenge release gates, data flows, hypotheses, and risk acceptances.",
                owner="platform:verification",
                allowed_tools=(
                    "redteam.verify_acceptance_gates",
                    "redteam.evaluate_hypotheses",
                    "redteam.review_data_flows",
                    "redteam.review_risk_acceptance",
                ),
                version="2",  # Test execution is approval-gated, not a read.
            ),
            department="redteam",
            role="verification",
            wave=1,
            category="governance",
        ),
        AgentRosterEntry(
            spec=_ro_spec(
                "hopefx.agent.vision_analyst",
                purpose="Inspect vision runtime availability and analyze chart/image inputs.",
                owner="platform:vision-ops",
                allowed_tools=(
                    "vision_ops.describe_image",
                    "vision_ops.vision_status",
                    "vision_ops.recall_memory",
                ),
                model_route="gateway:vision",
            ),
            department="vision_ops",
            role="ai_ml",
            wave=2,
            category="multimodal",
        ),
        AgentRosterEntry(
            spec=_ro_spec(
                "hopefx.agent.voice_concierge",
                purpose="Coordinate read-only voice turn policy and voice interface readiness.",
                owner="platform:voice-interface",
                allowed_tools=(
                    "voice_interface.voice_status",
                    "voice_interface.turn_policy",
                    "voice_interface.recall_memory",
                ),
                model_route="gateway:fast",
            ),
            department="voice_interface",
            role="orchestrator",
            wave=2,
            category="multimodal",
        ),
        AgentRosterEntry(
            spec=_ro_spec(
                "hopefx.agent.notification_ops",
                purpose="Evaluate notification policy decisions and inspect pending operational alerts.",
                owner="platform:notification-ops",
                allowed_tools=(
                    "notification_ops.describe_policy",
                    "notification_ops.evaluate_notification",
                    "notification_ops.pending_notifications",
                    "notification_ops.recall_memory",
                ),
                model_route="gateway:fast",
            ),
            department="notification_ops",
            role="engineering",
            wave=2,
            category="comms",
        ),
        AgentRosterEntry(
            spec=_ro_spec(
                "hopefx.agent.social_comms",
                purpose="Draft read-only educational pillar content, copy, and video scripts.",
                owner="platform:social-comms",
                allowed_tools=(
                    "social_comms.copywriting",
                    "social_comms.pillar_content",
                    "social_comms.video_scripts",
                    "social_comms.recall_memory",
                ),
            ),
            department="social_comms",
            role="research",
            wave=2,
            category="comms",
        ),
        AgentRosterEntry(
            spec=_ro_spec(
                "hopefx.agent.client_support",
                purpose="Prepare incident postmortems, payment reconciliation checks, and operator SOPs.",
                owner="platform:client-operations",
                allowed_tools=(
                    "client_operations.incident_postmortem",
                    "client_operations.payment_reconciliation",
                    "client_operations.sop_builder",
                    "client_operations.recall_memory",
                ),
            ),
            department="client_operations",
            role="orchestrator",
            wave=2,
            category="operations",
        ),
        AgentRosterEntry(
            spec=_ro_spec(
                "hopefx.agent.finance_billing",
                purpose="Analyze pricing strategy, unit economics, runway forecasts, and valuation comps.",
                owner="platform:corporate-finance",
                allowed_tools=(
                    "corporate_finance.cap_table",
                    "corporate_finance.comps_analysis",
                    "corporate_finance.dcf_model",
                    "corporate_finance.pitch_deck",
                    "corporate_finance.pricing_strategy",
                    "corporate_finance.runway_forecast",
                    "corporate_finance.recall_memory",
                ),
                max_budget=8.0,
            ),
            department="corporate_finance",
            role="research",
            wave=2,
            category="business",
        ),
        AgentRosterEntry(
            spec=_ro_spec(
                "hopefx.agent.compliance_legal",
                purpose="Review contracts, data privacy posture, NDA triage, IP, and regulatory tracking.",
                owner="platform:legal",
                allowed_tools=(
                    "legal.contract_review",
                    "legal.data_privacy",
                    "legal.ip_protection",
                    "legal.nda_triage",
                    "legal.regulatory_tracking",
                    "legal.recall_memory",
                ),
            ),
            department="legal",
            role="verification",
            wave=2,
            category="governance",
        ),
        AgentRosterEntry(
            spec=_ro_spec(
                "hopefx.agent.design_architect",
                purpose="Design dashboard layouts, frontend specs, brand systems, and visual components.",
                owner="platform:design",
                allowed_tools=(
                    "design.algorithmic_art",
                    "design.brand_system",
                    "design.dashboard_builder",
                    "design.frontend_design",
                    "design.viz_generator",
                    "design.web_artifacts",
                    "design.recall_memory",
                ),
                max_budget=8.0,
            ),
            department="design",
            role="engineering",
            wave=2,
            category="product",
        ),
        AgentRosterEntry(
            spec=_ro_spec(
                "hopefx.agent.growth_marketer",
                purpose="Audit SEO, AI search visibility, market psychology, and content strategy.",
                owner="platform:marketing-content",
                allowed_tools=(
                    "marketing_content.ai_search_ranking",
                    "marketing_content.content_strategy",
                    "marketing_content.market_psychology",
                    "marketing_content.seo_audit",
                    "marketing_content.recall_memory",
                ),
            ),
            department="marketing_content",
            role="research",
            wave=2,
            category="business",
        ),
    )
    return entries


def roster_by_id() -> dict[str, AgentRosterEntry]:
    """Return mapping of ``agent_id`` -> :class:`AgentRosterEntry`."""
    return {entry.spec.agent_id: entry for entry in default_roster()}


def agents_for_department(department: str) -> tuple[AgentRosterEntry, ...]:
    """Return all roster entries mapped to ``department``."""
    return tuple(entry for entry in default_roster() if entry.department == department)


def agents_for_role(role: str) -> tuple[AgentRosterEntry, ...]:
    """Return all roster entries assigned to ``role``."""
    return tuple(entry for entry in default_roster() if entry.role == role)


def departments_covered() -> frozenset[str]:
    """Return all department keys represented by tools or primaries in the roster."""
    covered = {entry.department for entry in default_roster()}
    for entry in default_roster():
        for tool_name in entry.spec.allowed_tools:
            if "." in tool_name:
                covered.add(tool_name.split(".", 1)[0])
    return frozenset(covered)


def ensure_default_agents(registry: AgentRegistry | None = None) -> tuple[str, ...]:
    """Register and approve all 25 governed agents idempotently.

    Respects human ``SUSPENDED`` and ``REVOKED`` decisions (never re-approves them).
    Delegates ``hopefx.assistant.chat`` to ``ensure_chat_agent``.
    """
    reg = get_agent_registry() if registry is None else registry
    ensure_chat_agent(reg)
    entries = default_roster()
    with _lock:
        for entry in entries:
            spec = entry.spec
            if spec.agent_id == CHAT_AGENT_ID:
                continue
            try:
                current = reg.status(spec.agent_id)
            except KeyError:
                current = None
            if current is None:
                reg.register(spec)
                reg.approve(spec.agent_id, ROSTER_APPROVER)
            elif current is AgentStatus.REGISTERED:
                reg.approve(spec.agent_id, ROSTER_APPROVER)
    logger.debug(
        "agent roster ensured: %d governed agents across %d departments", len(entries), len(departments_covered())
    )
    return tuple(entry.spec.agent_id for entry in entries)


__all__ = [
    "PRESENCE_ORCHESTRATOR_ID",
    "ROSTER_APPROVER",
    "ROSTER_VERSION",
    "AgentRosterEntry",
    "agents_for_department",
    "agents_for_role",
    "default_roster",
    "departments_covered",
    "ensure_default_agents",
    "roster_by_id",
]
