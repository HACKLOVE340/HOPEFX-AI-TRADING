"""
HOPEFX AI Operating System — Unified Intelligence Engine (§XII)

One entry point that connects the parts, so they are a system rather
than a set of modules that happen to share a repository.

The cycle this engine implements, end to end:

    mission
      → world model (what do we currently believe?)
      → orchestrator plans and allocates to specialist agents
      → agents work, bridged through the governed tool bus
      → verification challenges the findings
      → outcome recorded, lessons extracted
      → knowledge graph updated with what was learned
      → capability gaps noted
      → feedback becomes training signal

Nothing here executes live trading, and nothing promotes a model or a
capability on its own. Those steps return a request for owner approval.
That is deliberate: this module is the part that *knows everything*,
so it must be the part that *decides nothing unilaterally*.

Composition, not duplication: it holds references to the existing
orchestrator, knowledge graph, experience engine, world model, and
blue-team, and it wires them to the existing tool bus.
"""

from __future__ import annotations

import time
import logging
from dataclasses import dataclass, field
from typing import Any, Callable

from ai.agent.agents import (
    AgentExecutor,
    AgentRole,
    AgentTeam,
    AgentToolBridge,
    CollaborationLog,
    MissionOrchestrator,
    MissionPlan,
    create_default_agents,
    department_for,
)
from ai.core.world_model import WorldModel
from ai.learning.capability_evolution import CapabilityEvolution, GapSeverity
from ai.learning.experience import ExperienceLearningEngine, LessonCategory, OutcomeKind
from ai.learning.finetune_pipeline import FineTuningPipeline
from ai.memory.knowledge_graph import KnowledgeGraph
from ai.security.blueteam import BlueTeam

logger = logging.getLogger(__name__)


@dataclass
class MissionResult:
    """The complete record of a mission run through the engine."""

    mission: str
    objective: str
    plan: MissionPlan
    team: AgentTeam
    verification: dict[str, Any] = field(default_factory=dict)
    knowledge_added: list[str] = field(default_factory=list)
    lessons: list[str] = field(default_factory=list)
    gaps_noted: list[str] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)
    approval_required: list[str] = field(default_factory=list)
    duration_ms: float = 0.0
    completed_at: float = 0.0

    def __post_init__(self) -> None:
        if self.completed_at == 0.0:
            self.completed_at = time.time()

    @property
    def findings(self) -> list[str]:
        return self.team.get_aggregated_findings()

    @property
    def recommendations(self) -> list[str]:
        return self.team.get_aggregated_recommendations()

    def to_dict(self) -> dict[str, Any]:
        return {
            "mission": self.mission,
            "objective": self.objective,
            "duration_ms": round(self.duration_ms, 1),
            "findings": self.findings,
            "recommendations": self.recommendations,
            "verification": self.verification,
            "lessons": self.lessons,
            "gaps_noted": self.gaps_noted,
            "knowledge_added": self.knowledge_added,
            "issues": self.issues,
            "approval_required": self.approval_required,
            "agents_used": [r.agent_role for r in self.team.results],
        }


class UnifiedIntelligenceEngine:
    """
    The single surface the rest of HOPEFX talks to when it wants the
    AI operating system to think.

        engine = UnifiedIntelligenceEngine()
        engine.attach_tool_bus(bus)
        engine.set_generate_fn(ollama_generate)

        result = engine.run_mission(
            "Assess whether the risk limits are adequate for current volatility",
            objective="Produce findings and recommendations; change nothing",
        )
        print(result.findings)
        print(result.verification)

    The engine is safe to construct with no dependencies: every part
    has a working default. GPU, model server, and tool bus are all
    optional and are detected rather than required.
    """

    def __init__(
        self,
        knowledge_graph: KnowledgeGraph | None = None,
        experience: ExperienceLearningEngine | None = None,
        world_model: WorldModel | None = None,
        evolution: CapabilityEvolution | None = None,
        blue_team: BlueTeam | None = None,
        orchestrator: MissionOrchestrator | None = None,
        finetune: FineTuningPipeline | None = None,
        knowledge_path: str | None = None,
    ) -> None:
        self.knowledge = knowledge_graph or KnowledgeGraph(persist_path=knowledge_path)
        self.experience = experience or ExperienceLearningEngine()
        self.world = world_model or WorldModel()
        self.evolution = evolution or CapabilityEvolution()
        self.blue_team = blue_team or BlueTeam()
        self.orchestrator = orchestrator or MissionOrchestrator()
        self.finetune = finetune or FineTuningPipeline()
        self._bridge = AgentToolBridge(self.orchestrator._agents)
        self._missions: list[MissionResult] = []
        self._seed_baseline_capabilities()
        self._seed_baseline_world_state()
        # Ground agents in institutional memory by default. This is what
        # makes mission N+1 better informed than mission N.
        from ai.memory.knowledge_graph import KnowledgeRetriever
        self._retriever = KnowledgeRetriever(self.knowledge)
        self.orchestrator.set_semantic_retriever(self._retriever)

    # ── Wiring ────────────────────────────────────────────────────────

    def attach_tool_bus(self, bus: Any) -> None:
        """Attach the governed tool bus so agents can reach real tools."""
        self._bridge.set_bus(bus)

    @property
    def tool_bridge(self) -> AgentToolBridge:
        return self._bridge

    @property
    def has_tool_bus(self) -> bool:
        return self._bridge.has_bus

    def set_generate_fn(self, fn: Callable[[str], str]) -> None:
        """Attach the local model generation function."""
        self.orchestrator.set_generate_fn(fn)

    def set_semantic_retriever(self, retriever: Any) -> None:
        """Attach semantic retrieval for knowledge-grounded agent responses."""
        self.orchestrator.set_semantic_retriever(retriever)

    def list_agents(self) -> list[dict[str, Any]]:
        """Every specialist agent, with the department that backs it."""
        agents = self.orchestrator.list_agents()
        for agent in agents:
            agent["department"] = department_for(AgentRole(agent["role"]))
        return agents

    # ── The cycle ─────────────────────────────────────────────────────

    def run_mission(
        self,
        mission: str,
        objective: str,
        constraints: list[str] | None = None,
        context: str | None = None,
        operator: str = "system",
    ) -> MissionResult:
        """Run a full mission through the complete intelligence cycle."""
        started = time.time()

        # 1. What do we currently believe? Stale or conflicting beliefs
        #    are surfaced as issues rather than trusted silently.
        world_issues = self.world.consistency_check()
        knowledge_hits = self.knowledge.search(mission, limit=5)
        if knowledge_hits:
            prior = "; ".join(f"{n.label}" for n in knowledge_hits)
            context = f"{context}\nPrior knowledge: {prior}" if context else f"Prior knowledge: {prior}"

        # 2. Plan.
        plan = self.orchestrator.plan_mission(
            mission=mission,
            objective=objective,
            constraints=constraints or [],
        )

        # 3. Execute with the specialist team.
        team = self.orchestrator.execute_mission(plan, context=context)

        # 4. Verification: the verification agent's own result is the
        #    challenge record. Extract it explicitly.
        verification = self._extract_verification(team)

        # 5. Record the outcome and extract lessons.
        errors = [e for r in team.results for e in r.errors]
        kind = self._outcome_kind(team, errors)
        lessons: list[str] = []
        if errors:
            lessons.append(
                f"{len(errors)} agent error(s) during '{mission}' — "
                f"first: {errors[0]}"
            )
        outcome = self.experience.record_outcome(
            mission=mission,
            objective=objective,
            kind=kind,
            agents_involved=[r.agent_role for r in team.results],
            duration_ms=team.results[-1].duration_ms if team.results else 0.0,
            findings_count=len(team.get_aggregated_findings()),
            recommendations_count=len(team.get_aggregated_recommendations()),
            approved=False,
            detail=f"{len(team.get_aggregated_findings())} findings",
            lessons=[
                (LessonCategory.APPROACH, lesson, mission)
                for lesson in lessons
            ],
        )

        # 6. Persist what was learned in the knowledge graph.
        added = self._persist_mission_knowledge(mission, objective, team, outcome.outcome_id)

        # 7. Note any capability gaps the mission exposed.
        gaps_noted = self._note_gaps(team, mission)

        # 8. Anything the engine refuses to do itself becomes an approval request.
        approval_required = self._approval_requests(team, verification)

        result = MissionResult(
            mission=mission,
            objective=objective,
            plan=plan,
            team=team,
            verification=verification,
            knowledge_added=added,
            lessons=lessons,
            gaps_noted=gaps_noted,
            issues=world_issues,
            approval_required=approval_required,
            duration_ms=(time.time() - started) * 1000,
        )
        self._missions.append(result)
        logger.info(
            "Mission '%s' complete in %.0fms: %d findings, %d issues",
            mission, result.duration_ms, len(result.findings), len(world_issues),
        )
        return result

    def ask(
        self,
        question: str,
        operator: str = "system",
    ) -> dict[str, Any]:
        """Answer a question using the agent network, without a mission plan.

        Lighter than `run_mission`: one research pass, grounded in the
        knowledge graph, with the world model's caveats attached.
        """
        plan = self.orchestrator.plan_mission(
            mission=question,
            objective="Answer the question with evidence and stated uncertainty",
        )
        # Trim to research + verification + memory for a question
        keep = {
            AgentRole.ORCHESTRATOR.value,
            AgentRole.RESEARCH.value,
            AgentRole.VERIFICATION.value,
            AgentRole.MEMORY.value,
        }
        plan.steps = [s for s in plan.steps if s["agent_role"] in keep] or plan.steps
        team = self.orchestrator.execute_mission(plan)

        return {
            "question": question,
            "findings": team.get_aggregated_findings(),
            "verification": self._extract_verification(team),
            "caveats": self.world.consistency_check(),
            "confidence": (
                min((r.confidence for r in team.results), default=0.0)
                if team.results else 0.0
            ),
        }

    # ── Tool access ───────────────────────────────────────────────────

    def agent_tool(
        self,
        role: AgentRole,
        tool: str,
        *,
        operator: str,
        approved: bool = False,
        **context: Any,
    ) -> dict[str, Any]:
        """Let a specific agent request a specific tool, through the bus."""
        return self._bridge.invoke(
            role, tool, operator=operator, approved=approved, **context
        )

    # ── Introspection ─────────────────────────────────────────────────

    def missions(self) -> list[MissionResult]:
        return list(self._missions)

    def summary(self) -> dict[str, Any]:
        """The engine's overall state, for an operator or dashboard."""
        return {
            "agents": len(self.orchestrator._agents),
            "tool_bus_attached": self.has_tool_bus,
            "knowledge": self.knowledge.get_stats(),
            "experience": self.experience.get_stats(),
            "world": self.world.summary(),
            "capabilities": self.evolution.report(),
            "blue_team": self.blue_team.coverage_report(),
            "finetune_jobs": len(self.finetune.list_jobs()),
            "missions_run": len(self._missions),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "summary": self.summary(),
            "agents": self.list_agents(),
            "world": self.world.to_dict(),
            "capabilities": self.evolution.to_dict(),
            "blue_team": self.blue_team.to_dict(),
            "missions": [m.to_dict() for m in self._missions],
        }

    # ── Internals ─────────────────────────────────────────────────────

    def _extract_verification(self, team: AgentTeam) -> dict[str, Any]:
        """Pull the verification agent's challenge out of the team results."""
        for r in team.results:
            if r.agent_role == AgentRole.VERIFICATION.value:
                return {
                    "challenges": r.findings,
                    "confidence": r.confidence,
                    "status": r.status,
                    "errors": r.errors,
                }
        return {"challenges": [], "confidence": 0.0, "status": "not_run"}

    def _outcome_kind(self, team: AgentTeam, errors: list[str]) -> OutcomeKind:
        if not team.results:
            return OutcomeKind.FAILURE
        if errors:
            completed = sum(1 for r in team.results if r.status == "completed")
            return OutcomeKind.PARTIAL if completed else OutcomeKind.FAILURE
        return OutcomeKind.SUCCESS

    def _persist_mission_knowledge(
        self,
        mission: str,
        objective: str,
        team: AgentTeam,
        outcome_id: str,
    ) -> list[str]:
        """Write the mission's verified findings into the knowledge graph."""
        added: list[str] = []
        node_id = f"mission_{outcome_id}"
        self.knowledge.add_node(
            node_id=node_id,
            node_type="mission",
            label=mission,
            content=objective,
            metadata={"agents": [r.agent_role for r in team.results]},
            verified=False,
            source="unified_engine",
        )
        added.append(node_id)

        for i, finding in enumerate(team.get_aggregated_findings()[:20]):
            fid = f"{node_id}_finding_{i}"
            self.knowledge.add_node(
                node_id=fid,
                node_type="knowledge",
                label=finding[:120],
                content=finding,
                confidence=0.6,
                verified=False,
                source=f"mission:{outcome_id}",
            )
            self.knowledge.add_edge(fid, node_id, relation="derived_from")
            added.append(fid)

        return added

    def _note_gaps(self, team: AgentTeam, mission: str) -> list[str]:
        """Turn agent errors and blocked work into capability gaps."""
        noted: list[str] = []
        for r in team.results:
            if r.status in ("error", "blocked"):
                gap = self.evolution.note_gap(
                    wanted=f"{r.agent_role} completing its task",
                    reason=r.errors[0] if r.errors else f"status {r.status}",
                    severity=GapSeverity.DEGRADING,
                    encountered_in=mission,
                )
                noted.append(gap.gap_id)
        if not self.has_tool_bus:
            gap = self.evolution.note_gap(
                wanted="agents reaching governed tools",
                reason="no tool bus attached to the engine",
                severity=GapSeverity.DEGRADING,
                encountered_in=mission,
            )
            noted.append(gap.gap_id)
        return noted

    def _approval_requests(
        self,
        team: AgentTeam,
        verification: dict[str, Any],
    ) -> list[str]:
        """Anything the engine will not do alone."""
        requests: list[str] = []
        for r in team.results:
            for rec in r.recommendations:
                low = rec.lower()
                if any(k in low for k in ("live trad", "place order", "deploy",
                                          "promote", "enable", "execute order")):
                    requests.append(
                        f"[{r.agent_role}] requires owner approval: {rec}"
                    )
        if verification.get("challenges"):
            requests.append(
                "verification raised challenges — findings should be reviewed "
                "before being treated as established"
            )
        return requests

    def _seed_baseline_capabilities(self) -> None:
        """Declare what the system can demonstrably do, at honest maturity."""
        baseline = [
            ("mission_planning",
             "Break an objective into specialist-agent tasks and execute them"),
            ("multi_agent_collaboration",
             "Eight specialist agents exchanging structured findings"),
            ("knowledge_persistence",
             "Verified knowledge, decisions and lessons in a queryable graph"),
            ("experience_learning",
             "Outcome recording, lesson extraction and playbook accumulation"),
            ("world_modelling",
             "Tracked beliefs with confidence and freshness, stale detection"),
            ("security_blue_team",
             "Defensive control assessment and remediation tracking"),
            ("capability_governance",
             "Gap identification and owner-approved capability evolution"),
            ("model_specialisation",
             "LoRA/QLoRA pipeline with evaluation gates and approval"),
        ]
        from ai.learning.capability_evolution import CapabilityMaturity
        for name, desc in baseline:
            if self.evolution.capability(name) is None:
                self.evolution.register(
                    name, desc, maturity=CapabilityMaturity.PROTOTYPED
                )

    def _seed_baseline_world_state(self) -> None:
        """Record the standing operational truths that must not be assumed away."""
        self.world.set_capability(
            "live_trading",
            available=False,
            constraints=[
                "owner approval required",
                "synthetic-data guard must be clean",
                "risk limits must be verified",
            ],
            notes="Deliberately disabled by default.",
        )
        self.world.set_capability(
            "model_training",
            available=False,
            constraints=["GPU required", "promotion requires owner approval"],
        )
        self.world.observe(
            "trading_mode",
            "paper",
            confidence=1.0,
            source="engine_baseline",
            max_age_seconds=86400 * 365,
        )
        self.world.assume(
            "market_data_is_real",
            False,
            confidence=0.8,
            max_age_seconds=3600,
        )
