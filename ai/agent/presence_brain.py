# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Unified AI Presence Orchestrator Brain across models, agents, and departments.

Coordinates the 25-agent governed roster (19 departments, 8 AgentRoles), resolves
gateway model routes (reasoning / fast / vision) alongside enhanced-inference toggles,
plans read-only multi-department missions via ``ai.agent.orchestrator.decompose``,
routes readings through optional signed A2A deliberation, and keeps disagreements visible
via ``ai.agent.synthesis.synthesise``.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Sequence
from dataclasses import asdict
from typing import Any

from ai.agent.credentials import CredentialAuthority
from ai.agent.deliberation_a2a import A2ADeliberationSession
from ai.agent.orchestrator import OrchestrationPlan, Step, decompose
from ai.agent.registry import AgentNotFound, AgentRegistry, AgentStatus, get_agent_registry
from ai.agent.specs.roster import (
    PRESENCE_ORCHESTRATOR_ID,
    AgentRosterEntry,
    agents_for_department,
    agents_for_role,
    default_roster,
    departments_covered,
    ensure_default_agents,
    roster_by_id,
)
from ai.agent.synthesis import Recommendation, synthesise
from ai.council.session import Reading, interpret

logger = logging.getLogger(__name__)

_DEPARTMENT_DEFAULT_ACTION: dict[str, str] = {
    "assistant": "platform_status",
    "client_operations": "sop_builder",
    "corporate_finance": "pricing_strategy",
    "data_ops": "feed_health",
    "design": "brand_system",
    "legal": "nda_triage",
    "marketing_content": "seo_audit",
    "markets_execution": "query_broker_status",
    "memory_ops": "memory_health",
    "news_intelligence": "score_geopolitical_risk",
    "notification_ops": "pending_notifications",
    "platform_engineering": "scan_secrets",
    "redteam": "council_status",
    "research_intelligence": "score_regime",
    "risk_compliance": "check_drawdown",
    "social_comms": "recall_memory",
    "system_ops": "service_health",
    "vision_ops": "vision_status",
    "voice_interface": "voice_status",
}

MISSION_SPECS: dict[str, tuple[tuple[str, str], ...]] = {
    "platform_audit": (
        ("data_ops", "feed_health"),
        ("system_ops", "service_health"),
        ("system_ops", "model_serving"),
        ("risk_compliance", "check_drawdown"),
        ("markets_execution", "query_broker_status"),
        ("research_intelligence", "score_regime"),
        ("memory_ops", "memory_health"),
        ("platform_engineering", "scan_secrets"),
    ),
    "market_risk_brief": (
        ("data_ops", "feed_health"),
        ("markets_execution", "query_broker_status"),
        ("markets_execution", "sync_positions"),
        ("risk_compliance", "check_drawdown"),
        ("research_intelligence", "score_regime"),
        ("news_intelligence", "score_geopolitical_risk"),
    ),
    "security_posture": (
        ("redteam", "gateway_status"),
        ("redteam", "council_status"),
        ("redteam", "audit_trail"),
        ("redteam", "check_model_provenance"),
        ("system_ops", "recent_failures"),
        ("platform_engineering", "scan_secrets"),
    ),
    "full_platform_sweep": (
        ("data_ops", "feed_health"),
        ("data_ops", "stale_sources"),
        ("system_ops", "service_health"),
        ("system_ops", "host_resources"),
        ("system_ops", "model_serving"),
        ("system_ops", "recent_failures"),
        ("risk_compliance", "check_drawdown"),
        ("markets_execution", "query_broker_status"),
        ("markets_execution", "sync_positions"),
        ("research_intelligence", "score_regime"),
        ("memory_ops", "memory_health"),
        ("notification_ops", "pending_notifications"),
        ("news_intelligence", "score_geopolitical_risk"),
        ("vision_ops", "vision_status"),
        ("voice_interface", "voice_status"),
        ("redteam", "gateway_status"),
        ("redteam", "council_status"),
        ("assistant", "platform_status"),
        ("platform_engineering", "scan_secrets"),
    ),
}


def _rec_dict(rec: Recommendation | None) -> dict[str, Any] | None:
    if rec is None:
        return None
    return {
        "headline": rec.headline,
        "severity": rec.severity,
        "confidence": rec.confidence,
        "disagreements": list(rec.disagreements),
        "unresolved": list(rec.unresolved),
        "unmapped": list(rec.unmapped),
        "contributing": list(rec.contributing),
    }


def _agent_for_department(department: str) -> str | None:
    candidates = agents_for_department(department)
    if candidates:
        return candidates[0].spec.agent_id
    return None


class PresenceOrchestrator:
    """Unified platform orchestrator anchored on ``hopefx.presence.orchestrator``."""

    def ensure_ready(self, registry: AgentRegistry | None = None) -> tuple[str, ...]:
        """Register & approve the 25-agent governed roster idempotently."""
        return ensure_default_agents(registry)

    def route_department(self, department: str) -> tuple[AgentRosterEntry, ...]:
        """Return governed agents handling ``department``."""
        return agents_for_department(department)

    def route_role(self, role: str) -> tuple[AgentRosterEntry, ...]:
        """Return governed agents holding ``role``."""
        return agents_for_role(role)

    def route_model(self, agent_id: str) -> dict[str, Any]:
        """Resolve an agent's declared model route and current inference settings."""
        entry = roster_by_id().get(agent_id)
        if entry is None:
            raise KeyError(f"unknown roster agent: {agent_id!r}")
        from ai.assistant import enhanced_inference

        return {
            "agent_id": entry.spec.agent_id,
            "model_route": entry.spec.model_route,
            "tier": entry.spec.tier.value,
            "inference": enhanced_inference.status_dict(),
        }

    def plan_mission(
        self,
        mission: str,
        *,
        departments: Sequence[str] | None = None,
    ) -> OrchestrationPlan:
        """Build a deterministic DAG plan for a named mission or explicit departments."""
        steps: list[Step] = []
        if departments is not None:
            seen_ids: set[str] = set()
            for dept in departments:
                action = _DEPARTMENT_DEFAULT_ACTION.get(dept, "status")
                task_id = f"{dept}.{action}"
                if task_id in seen_ids:
                    continue
                seen_ids.add(task_id)
                steps.append(Step(task_id=task_id, department=dept, action=action))
        else:
            pairs = MISSION_SPECS.get(mission)
            if pairs is None:
                raise ValueError(f"unknown mission {mission!r}; choose from {sorted(MISSION_SPECS)}")
            for dept, action in pairs:
                steps.append(Step(task_id=f"{dept}.{action}", department=dept, action=action))
        if not steps:
            raise ValueError("mission plan produced zero steps")
        return decompose(mission, steps)

    def run_mission(
        self,
        mission: str,
        *,
        bus: Any,
        operator: str,
        registry: AgentRegistry | None = None,
        departments: Sequence[str] | None = None,
        signing_key: bytes | str | None = None,
        credential_key: bytes | str | None = None,
    ) -> dict[str, Any]:
        """Execute read-only mission steps through ToolBus and synthesize all findings."""
        t0 = time.perf_counter()
        reg = get_agent_registry() if registry is None else registry
        spec = reg.resolve_for_execution(PRESENCE_ORCHESTRATOR_ID)

        plan = self.plan_mission(mission, departments=departments)
        readings: list[Reading] = []
        a2a_meta: dict[str, Any] | None = None

        for item in plan.assignments:
            qualified = f"{item.department}.{item.action}"
            try:
                res = bus.invoke(qualified, operator=operator, allowed_actions={qualified})
                value = getattr(res, "value", None)
                readings.append(interpret(item.department, item.action, value))
            except Exception as exc:
                logger.warning("presence orchestrator: %s raised %s", qualified, type(exc).__name__)
                readings.append(
                    Reading(
                        item.department,
                        item.action,
                        "unknown",
                        "info",
                        f"not measured: action raised {type(exc).__name__}",
                    )
                )

        if signing_key is not None and readings:
            approved_ids = {s.agent_id for s in reg.list(AgentStatus.APPROVED)}
            participants: list[str] = [PRESENCE_ORCHESTRATOR_ID]
            sender_by_dept: dict[str, str] = {}
            for item in plan.assignments:
                agent_id = _agent_for_department(item.department)
                if agent_id and agent_id != PRESENCE_ORCHESTRATOR_ID and agent_id in approved_ids:
                    sender_by_dept[item.department] = agent_id
                    if agent_id not in participants:
                        participants.append(agent_id)
            authority = CredentialAuthority(reg, key=credential_key or signing_key)
            session = A2ADeliberationSession(
                reg,
                authority,
                signing_key=signing_key,
                participants=participants,
            )
            creds = {
                pid: session.issue_participant_credential(pid, actor=operator)
                for pid in participants
                if pid != PRESENCE_ORCHESTRATOR_ID
            }
            conv_id = f"presence-{mission}-{int(t0 * 1000)}"
            direct_readings: list[Reading] = []
            routed_count = 0
            for reading in readings:
                sender = sender_by_dept.get(reading.department)
                if sender and sender in creds:
                    session.send_council_reading(
                        sender,
                        PRESENCE_ORCHESTRATOR_ID,
                        conv_id,
                        reading,
                        credential=creds[sender],
                    )
                    routed_count += 1
                else:
                    direct_readings.append(reading)
            mailbox_result = session.synthesize_council_mailbox(PRESENCE_ORCHESTRATOR_ID, subject=mission)
            combined_readings = [
                Reading(
                    department=r["department"],
                    action=r["action"],
                    stance=r["stance"],
                    severity=r["severity"],
                    summary=r["summary"],
                    topic=r.get("topic", ""),
                )
                for r in mailbox_result["readings"]
            ] + direct_readings
            rec = (
                synthesise(subject=mission, findings=[r.as_finding() for r in combined_readings])
                if combined_readings
                else None
            )
            synthesis = _rec_dict(rec)
            a2a_meta = {
                "enabled": True,
                "routed_envelopes": routed_count,
                "verified_senders": mailbox_result["verified_senders"],
                "credential_ids": mailbox_result["credential_ids"],
            }
        else:
            rec = synthesise(subject=mission, findings=[r.as_finding() for r in readings]) if readings else None
            synthesis = _rec_dict(rec)

        counts = {
            stance: sum(1 for r in readings if r.stance == stance)
            for stance in ("concern", "clear", "unknown", "no_rule")
        }
        result_body: dict[str, Any] = {
            "mission": mission,
            "presence_agent_id": spec.agent_id,
            "plan": plan.summary(),
            "readings": [asdict(r) for r in readings],
            "counts": counts,
            "synthesis": synthesis,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }
        if a2a_meta is not None:
            result_body["a2a"] = a2a_meta

        cards: list[dict[str, Any]] = []
        try:
            from ai.generative_ui import builders as genui_builders

            build_council_card = getattr(genui_builders, "build_council_card", None)
            build_roster_card = getattr(genui_builders, "build_agent_roster_card", None)
            if callable(build_council_card):
                council_card = build_council_card(result_body, index=0)
                if council_card is not None:
                    cards.append(council_card)
            if callable(build_roster_card):
                roster_card = build_roster_card(self.snapshot(reg), index=1)
                if roster_card is not None:
                    cards.append(roster_card)
        except Exception as exc:
            logger.debug("presence orchestrator: GenUI card build skipped (%s)", type(exc).__name__)
        result_body["ui_cards"] = cards
        return result_body

    def snapshot(self, registry: AgentRegistry | None = None) -> dict[str, Any]:
        """Non-blocking, zero-model-call control-plane status for GET /api/ai-core/presence."""
        reg = get_agent_registry() if registry is None else registry
        roster = default_roster()
        try:
            presence_status = reg.status(PRESENCE_ORCHESTRATOR_ID).value
        except AgentNotFound:
            presence_status = "unregistered"
        registered_specs = reg.list()
        approved_specs = reg.list(AgentStatus.APPROVED)
        routes = sorted({entry.spec.model_route for entry in roster})
        roles = sorted({entry.role for entry in roster})
        depts = sorted(departments_covered())

        from ai.assistant import enhanced_inference

        return {
            "presence_agent_id": PRESENCE_ORCHESTRATOR_ID,
            "status": presence_status,
            "roster_total": len(roster),
            "registered_count": len(registered_specs),
            "approved_count": len(approved_specs),
            "roster": [
                {
                    "agent_id": entry.spec.agent_id,
                    "department": entry.department,
                    "role": entry.role,
                    "wave": entry.wave,
                    "category": entry.category,
                    "model_route": entry.spec.model_route,
                    "tier": entry.spec.tier.value,
                    "tool_count": len(entry.spec.allowed_tools),
                    "is_orchestrator": entry.is_orchestrator,
                    "status": _safe_status(reg, entry.spec.agent_id),
                }
                for entry in roster
            ],
            "departments_covered": depts,
            "departments_count": len(depts),
            "roles_covered": roles,
            "model_routes": routes,
            "missions": sorted(MISSION_SPECS),
            "inference": enhanced_inference.status_dict(),
            "subsystems": {
                "a2a_deliberation": True,
                "durable_workflows": True,
                "loop_credentials": True,
            },
            "governance_floor": "read_only_default_write_gated",
        }


def _safe_status(reg: AgentRegistry, agent_id: str) -> str:
    try:
        return reg.status(agent_id).value
    except AgentNotFound:
        return "unregistered"


__all__ = ["MISSION_SPECS", "PresenceOrchestrator"]
