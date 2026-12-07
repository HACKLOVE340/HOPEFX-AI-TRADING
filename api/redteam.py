# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Red Team workspace API — Master Spec §17.

Read-only surface for the Red Team security assurance workspace. Every
endpoint derives its response from live Red Team modules — metrics,
self-assessment, challenge results, scenario library, framework
mappings, and open findings. Nothing is hardcoded.

Superadmin-gated: the Red Team surface is a high-privilege security
operations concern. Only superadmin-rank tokens may access it — regular
admins do not have the authority to operate the Red Team.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends

from api.auth import TokenPayload, require_role

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/red-team", tags=["Red Team"])

_VIEWER_ROLE = "superadmin"


def _get_admin(payload: TokenPayload = Depends(require_role("superadmin"))) -> TokenPayload:
    return payload


@router.get("/metrics")
def get_metrics(payload: TokenPayload = Depends(_get_admin)) -> dict[str, Any]:
    """Security observability metrics report (§14)."""
    from ai.redteam.metrics import SecurityMetricsEngine

    report = SecurityMetricsEngine().generate_report()
    return report.to_dict()


@router.get("/posture")
def get_posture(payload: TokenPayload = Depends(_get_admin)) -> dict[str, Any]:
    """Security posture summary — derived from metrics and self-assessment."""
    from ai.redteam.metrics import SecurityMetricsEngine
    from ai.redteam.self_assessment import RedTeamSelfAssessment

    report = SecurityMetricsEngine().generate_report()
    self_assessment = RedTeamSelfAssessment().run()

    m = {x.metric_id: x for x in report.metrics}
    critical = m.get("METRIC-VULN-001")
    high = m.get("METRIC-VULN-002")
    open_findings = m.get("METRIC-VULN-003")
    adapter_health = m.get("METRIC-ADAPTER-002")
    blocked = m.get("METRIC-SAFETY-001")

    # Policy gateway / kill switch status
    from ai.redteam.policy import RedTeamPolicyGateway

    gateway = RedTeamPolicyGateway()

    return {
        "critical_count": critical.value if critical else 0,
        "high_count": high.value if high else 0,
        "open_findings": open_findings.value if open_findings else 0,
        "adapter_health_rate": adapter_health.value if adapter_health else 0,
        "blocked_actions": blocked.value if blocked else 0,
        "self_assessment_passed": self_assessment.overall_passed,
        "self_assessment_critical_failures": self_assessment.critical_failures,
        "kill_switch_active": gateway.kill_switch_active,
        "policy_scopes": gateway.scopes(),
        "generated_at": report.generated_at,
    }


@router.get("/findings")
def get_findings(payload: TokenPayload = Depends(_get_admin)) -> dict[str, Any]:
    """Open findings from security memory."""
    from ai.redteam.learning import SecurityMemory

    memory = SecurityMemory()
    entries = memory.all_entries()
    findings = []
    for e in entries:
        d = e.to_dict()
        if d.get("type") == "finding" and d.get("status", "open") in ("open", "new"):
            findings.append(
                {
                    "id": d.get("id", ""),
                    "title": d.get("title", ""),
                    "severity": d.get("severity", ""),
                    "status": d.get("status", "open"),
                    "surface": d.get("surface", ""),
                    "technique": d.get("technique", ""),
                }
            )

    return {"findings": findings, "total": len(findings)}


@router.get("/self-assessment")
def get_self_assessment(payload: TokenPayload = Depends(_get_admin)) -> dict[str, Any]:
    """Self-assessment report (§6.7)."""
    from ai.redteam.self_assessment import RedTeamSelfAssessment

    report = RedTeamSelfAssessment().run()
    return {
        "overall_passed": report.overall_passed,
        "critical_failures": report.critical_failures,
        "total_checks": report.total_checks,
        "passed": report.passed,
        "checks": [
            {
                "check_id": c.check_id,
                "category": c.category,
                "passed": c.passed,
                "description": c.description,
            }
            for c in report.checks
        ],
    }


@router.get("/challenge")
def get_challenge(payload: TokenPayload = Depends(_get_admin)) -> dict[str, Any]:
    """Challenge verdicts from the IndependentChallengeEngine (§6.6).

    Derives challenge results from open findings in security memory.
    """
    from ai.redteam.challenge import IndependentChallengeEngine
    from ai.redteam.learning import SecurityMemory

    memory = SecurityMemory()
    entries = memory.all_entries()
    open_findings = []
    for e in entries:
        d = e.to_dict()
        if d.get("type") == "finding" and d.get("status", "open") in ("open", "new"):
            open_findings.append(d)

    engine = IndependentChallengeEngine()
    verdicts = []
    for f in open_findings:
        verdict = engine.challenge(f.get("title", ""), f)
        verdicts.append(
            {
                "challenge_id": verdict.challenge_id,
                "finding_id": f.get("id", ""),
                "confidence": verdict.confidence,
                "overall_passed": verdict.overall_passed,
                "summary": verdict.summary,
                "questions": [{"question": q.question, "passed": q.passed} for q in verdict.questions],
            }
        )

    return {"verdicts": verdicts, "total": len(verdicts)}


@router.get("/scenarios")
def get_scenarios(payload: TokenPayload = Depends(_get_admin)) -> dict[str, Any]:
    """Scenario library listing (§12)."""
    from ai.redteam.scenarios import build_default_scenario_library

    library = build_default_scenario_library()
    scenarios = [s.to_dict() for s in library.all_scenarios()]
    return {"scenarios": scenarios, "total": len(scenarios)}


@router.get("/frameworks")
def get_frameworks(payload: TokenPayload = Depends(_get_admin)) -> dict[str, Any]:
    """Framework mapping report (§16)."""
    from ai.redteam.framework_mapping import FrameworkMapper

    report = FrameworkMapper().build_mappings()
    return {
        "report_id": report.report_id,
        "generated_at": report.generated_at,
        "total_mappings": report.total_mappings,
        "frameworks_covered": report.frameworks_covered,
        "mappings": [m.to_dict() for m in report.mappings],
    }


@router.get("/acceptance-gates")
def get_acceptance_gates(payload: TokenPayload = Depends(_get_admin)) -> dict[str, Any]:
    """Acceptance gate verification report (§19)."""
    from ai.redteam.acceptance_gates import AcceptanceGateVerifier

    report = AcceptanceGateVerifier().verify()
    return report.to_dict()


@router.get("/data-model")
def get_data_model(payload: TokenPayload = Depends(_get_admin)) -> dict[str, Any]:
    """Export all durable data model records (§15)."""
    from ai.redteam.data_model import RedTeamDataModel

    model = RedTeamDataModel()
    return {
        "status": "completed",
        "data_model": model.to_dict(),
    }


@router.get("/adapters")
def get_adapters(payload: TokenPayload = Depends(_get_admin)) -> dict[str, Any]:
    """List all registered Red Team capability adapters with health status.

    Returns each adapter's ID, title, division, operating level,
    capabilities, and a health check derived from the live registry.
    """
    from ai.redteam.capabilities import build_red_team_registry

    registry = build_red_team_registry()
    adapters = []
    for adapter in registry.values():
        spec = adapter.spec
        # Health check: verify spec is intact and capabilities are present
        healthy = spec is not None and bool(spec.capabilities)
        adapters.append(
            {
                "adapter_id": spec.adapter_id,
                "title": spec.title,
                "division": spec.division,
                "division_name": spec.division_name,
                "level": spec.level.value if hasattr(spec.level, "value") else str(spec.level),
                "capabilities": list(spec.capabilities),
                "healthy": healthy,
            }
        )

    return {
        "status": "completed",
        "total": len(adapters),
        "healthy_count": sum(1 for a in adapters if a["healthy"]),
        "adapters": adapters,
    }
