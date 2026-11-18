# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Read surface for the HOPEFX AI Operating System.

The eight-agent network, the knowledge fabric, the world model, the
blue-team posture, capability governance and the fine-tuning pipeline
all become real only when an operator can see them. This module is that
window.

Three rules, inherited from `api/ai_core.py` because they are correct:

* **Read-only.** Every endpoint here reads. Consequential actions
  (promoting an adapter, approving a remediation, advancing a
  capability) stay where approval already exists. A reporting surface
  that could also act would be a second, weaker door to the same room.
* **Superadmin, because the content is cross-tenant.** The knowledge
  graph holds findings from every mission and every operator. There is
  no per-trader view of it that is not a lie by omission.
* **Nothing invented.** Every field is read from the engine at request
  time. If a subsystem is not wired, the response says so rather than
  rendering a plausible default — the failure this codebase keeps
  correcting is a degraded control plane looking identical to a healthy
  one.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from api.auth import TokenPayload, require_role

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/ai-os", tags=["AI Operating System"])

#: The whole surface is cross-operator, so it starts at the top rank.
_VIEWER_ROLE = "superadmin"

_engine: Any = None


class EngineUnavailable(HTTPException):
    """The shared engine cannot be built, which is every route's failure, not one's.

    Raised as an ``HTTPException`` so FastAPI answers 503 with a body naming the
    missing dependency on all ten routes without each one owning a try/except. A
    bare 500 — the previous behaviour — is worse in two ways: it reads as "the AI
    operating system is broken" rather than "this deployment is missing a package",
    and it names nothing, so the answer had to come from the server log.

    503 rather than 4xx because the fault is the deployment's, not the caller's, and
    retrying after an install is a reasonable ask. Boot-time refusal was the other
    option on the table and was rejected deliberately: a dashboard panel's optional
    dependency should not be able to stop the trading application from starting.
    """

    def __init__(self, detail: str) -> None:
        super().__init__(status_code=503, detail=detail, headers={"Retry-After": "60"})


def _get_engine() -> Any:
    """Return the process-wide engine, creating it on first use.

    Constructed lazily and once: the knowledge graph is backed by a file
    and the world model by in-process state, so a second instance would
    be a second, diverging truth.
    """
    global _engine
    if _engine is None:
        # The import and the constructor are both inside the guard: this line is
        # where a deployment-time dependency surfaces (networkx, and whatever the
        # engine pulls in), and it is the one failure every panel on this router
        # shares. `_safe` cannot see it because `_safe` wraps the panels *below*
        # it — which is how a per-section mitigation ended up not covering the
        # section that was actually load-bearing.
        try:
            from ai.core.unified_intelligence import UnifiedIntelligenceEngine

            engine = UnifiedIntelligenceEngine(
                knowledge_path=".hopefx/knowledge.json",
            )
        except Exception as exc:
            name = getattr(exc, "name", None) or type(exc).__name__
            logger.error("AI OS engine could not be constructed (%s: %s)", name, exc)
            raise EngineUnavailable(
                f"AI Operating System is unavailable: its shared engine could not be constructed "
                f"({name}: {exc}). Every panel behind this route depends on the same object, so "
                f"the deployment is missing something rather than the request being wrong."
            ) from exc
        # Cached only on success, so a deployment that installs the package
        # recovers on the next request instead of needing a restart to clear a
        # memoised failure.
        _engine = engine
        logger.info("AI Operating System engine initialised")
    return _engine


def _viewer(user: TokenPayload = Depends(require_role(_VIEWER_ROLE))) -> TokenPayload:
    return user


def _safe(section: str, fn) -> Any:
    """Run one section, and report its failure as that section's failure.

    A dashboard that 500s because one panel's module is missing hides the
    nine panels that work. Each section degrades on its own.
    """
    try:
        return fn()
    except Exception as exc:  # pragma: no cover - defensive surface
        logger.warning("AI OS section '%s' failed: %s", section, exc)
        return {"error": str(exc), "available": False}


#: The panels the status surface reports, in the order the dashboard renders them.
#: Named once so the degraded answer and the live answer cannot drift apart — a
#: second list is how "the failure shape" stops matching the success shape.
_PANELS: tuple[str, ...] = (
    "agents",
    "summary",
    "knowledge",
    "experience",
    "world",
    "world_issues",
    "capabilities",
    "blue_team",
)


def _panel_callers(engine: Any) -> dict[str, Any]:
    return {
        "agents": engine.list_agents,
        "summary": engine.summary,
        "knowledge": lambda: engine.knowledge.get_stats(),  # noqa: PLW0108 - the lambda defers the attribute lookup into _safe
        "experience": lambda: engine.experience.get_stats(),  # noqa: PLW0108 - the lambda defers the attribute lookup into _safe
        "world": lambda: engine.world.summary(),  # noqa: PLW0108 - the lambda defers the attribute lookup into _safe
        "world_issues": engine.world.consistency_check,
        "capabilities": lambda: engine.evolution.report(),  # noqa: PLW0108 - the lambda defers the attribute lookup into _safe
        "blue_team": lambda: engine.blue_team.coverage_report(),  # noqa: PLW0108 - the lambda defers the attribute lookup into _safe
    }


@router.get("/status")
def ai_os_status(user: TokenPayload = Depends(_viewer)) -> dict[str, Any]:
    """Overall state of the operating system, panel by panel.

    This is the one route on the router that answers 200 when the engine cannot be
    built. It is the observability surface: a degraded board *is* the report, and a
    503 here would leave a monitoring panel showing nothing about why. Every other
    route refuses instead, because a command that never ran must not look like it
    did.

    A value that could not be measured is absent or null, never zero: a
    ``missions_run: 0`` in a degraded report is the same kind of lie as an empty
    position list from a broker that never answered.
    """
    try:
        engine = _get_engine()
    except EngineUnavailable as exc:
        logger.warning("AI OS status served degraded: %s", exc.detail)
        degraded = {"available": False, "error": exc.detail}
        return {
            "available": False,
            "error": exc.detail,
            **{name: dict(degraded) for name in _PANELS},
            "missions_run": None,
            "tool_bus_attached": None,
        }
    callers = _panel_callers(engine)
    return {
        "available": True,
        **{name: _safe(name, callers[name]) for name in _PANELS},
        "missions_run": len(engine.missions()),
        "tool_bus_attached": engine.has_tool_bus,
    }


@router.get("/agents")
def ai_os_agents(user: TokenPayload = Depends(_viewer)) -> dict[str, Any]:
    """The eight specialist agents and the department backing each."""
    engine = _get_engine()
    agents = engine.list_agents()
    return {
        "count": len(agents),
        "agents": agents,
        "execution_authority": [a["role"] for a in agents if a.get("can_execute")],
        "note": (
            "Only the orchestrator holds execution authority, and it "
            "authorises rather than acts. No specialist agent executes."
        ),
    }


@router.get("/knowledge")
def ai_os_knowledge(
    limit: int = Query(50, ge=1, le=500),
    node_type: str | None = Query(None),
    verified_only: bool = Query(False),
    user: TokenPayload = Depends(_viewer),
) -> dict[str, Any]:
    """Institutional memory: what the system has recorded and how much it trusts it."""
    engine = _get_engine()
    graph = engine.knowledge

    if node_type:
        nodes = graph.query_by_type(node_type)
    else:
        nodes = [n for t in graph.types for n in graph.query_by_type(t)]
    if verified_only:
        nodes = [n for n in nodes if n.verified]

    nodes = sorted(nodes, key=lambda n: n.confidence, reverse=True)[:limit]
    return {
        "stats": graph.get_stats(),
        "nodes": [n.to_dict() for n in nodes],
        "contradictions": graph.get_contradictions()[:20],
    }


@router.get("/missions")
def ai_os_missions(
    limit: int = Query(20, ge=1, le=100),
    user: TokenPayload = Depends(_viewer),
) -> dict[str, Any]:
    """Recent missions, what they found, and what they required approval for."""
    engine = _get_engine()
    missions = engine.missions()[-limit:]
    return {
        "total": len(engine.missions()),
        "missions": [m.to_dict() for m in reversed(missions)],
    }


@router.get("/missions/{mission:path}/collaboration")
def ai_os_mission_collaboration(
    mission: str,
    user: TokenPayload = Depends(_viewer),
) -> dict[str, Any]:
    """The collaboration log for one mission: who asked whom for what."""
    engine = _get_engine()
    log = engine.orchestrator.get_mission_collaboration(mission)
    if log is None:
        raise HTTPException(status_code=404, detail="mission not found")
    return {
        "mission": mission,
        "messages": [
            {
                "sender": m.sender.value,
                "recipient": m.recipient.value,
                "type": m.message_type,
                "content": m.content,
                "metadata": m.metadata,
                "timestamp": m.timestamp,
            }
            for m in log.messages
        ],
        "counts": {
            "total": len(log.messages),
            "findings": len(log.get_findings()),
            "evidence": len(log.get_evidence()),
            "challenges": len(log.get_challenges()),
        },
    }


@router.get("/world-model")
def ai_os_world_model(user: TokenPayload = Depends(_viewer)) -> dict[str, Any]:
    """What the system currently believes, with confidence and freshness."""
    engine = _get_engine()
    return {
        "summary": engine.world.summary(),
        "market": engine.world.market_snapshot(),
        "beliefs": [b.to_dict() for b in engine.world.beliefs()],
        "capabilities": [c.to_dict() for c in engine.world.capabilities()],
        "issues": engine.world.consistency_check(),
        "synthetic_markets": [m.symbol for m in engine.world.synthetic_markets()],
    }


@router.get("/blue-team")
def ai_os_blue_team(user: TokenPayload = Depends(_viewer)) -> dict[str, Any]:
    """Defensive posture: coverage, gaps, and remediation state."""
    engine = _get_engine()
    bt = engine.blue_team
    return {
        "coverage": bt.coverage_report(),
        "controls": [c.to_dict() for c in bt.controls()],
        "remediations": [r.to_dict() for r in bt.remediations()],
        "remediation_stats": bt.remediation_stats(),
        "surface": [
            {
                "name": e.name,
                "kind": e.kind,
                "risk_score": round(e.risk_score, 2),
                "requires_auth": e.requires_auth,
            }
            for e in bt.surface_entries()
        ],
    }


@router.get("/capabilities")
def ai_os_capabilities(user: TokenPayload = Depends(_viewer)) -> dict[str, Any]:
    """Capability inventory, gaps, and proposals awaiting approval."""
    engine = _get_engine()
    evo = engine.evolution
    return {
        "report": evo.report(),
        "capabilities": [c.to_dict() for c in evo.capabilities()],
        "gaps": [g.to_dict() for g in evo.gaps()],
        "proposals": [p.to_dict() for p in evo.proposals()],
        "note": (
            "Proposing a capability grants nothing. A capability is only "
            "'available' once it is ESTABLISHED, which requires use evidence "
            "and a recorded approval."
        ),
    }


@router.get("/learning")
def ai_os_learning(
    limit: int = Query(50, ge=1, le=200),
    user: TokenPayload = Depends(_viewer),
) -> dict[str, Any]:
    """Experience learning: outcomes, lessons and playbooks."""
    engine = _get_engine()
    exp = engine.experience
    return {
        "stats": exp.get_stats(),
        "lessons": [l.to_dict() for l in exp.get_lessons()[:limit]],
        "promotable_lessons": [l.to_dict() for l in exp.promotable_lessons()],
        "verified_feedback_examples": len(exp.feedback_training_examples()),
    }


@router.get("/fine-tuning")
def ai_os_fine_tuning(user: TokenPayload = Depends(_viewer)) -> dict[str, Any]:
    """Model specialisation jobs and their gate results."""
    engine = _get_engine()
    return {
        "jobs": engine.finetune.list_jobs(),
        "gates": {
            "min_accuracy": engine.finetune.gates.min_accuracy,
            "min_faithfulness": engine.finetune.gates.min_faithfulness,
            "max_hallucination_rate": engine.finetune.gates.max_hallucination_rate,
            "min_domain_relevance": engine.finetune.gates.min_domain_relevance,
            "require_no_regression": engine.finetune.gates.require_no_regression,
        },
        "note": (
            "Training requires a GPU. Promotion always requires explicit "
            "owner approval — no code path promotes an adapter on its own."
        ),
    }
