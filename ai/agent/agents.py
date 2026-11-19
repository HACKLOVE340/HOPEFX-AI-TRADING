"""
HOPEFX AI Operating System — Specialist Agent Definitions (§V: Multi-Agent Intelligence)

Eight specialist agents coordinated by a central orchestrator.
Each agent has a defined role, capabilities, permitted tools, and
authority boundaries. Agents exchange structured findings and evidence.
No agent gains execution authority simply because it can recommend actions.

Extends existing ai/agent/registry.py, ai/assistant/toolcalling.py,
and ai/assistant/semantic.py — no new independent AI system.

Owner decision: Custom orchestration extending existing components.
"""

from __future__ import annotations

import time
import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable

logger = logging.getLogger(__name__)


class AgentRole(str, Enum):
    """The eight specialist agent roles."""

    ORCHESTRATOR = "orchestrator"        # Central coordinator, mission allocation
    RESEARCH = "research"                # Investigate information, collect evidence
    ENGINEERING = "engineering"          # Inspect, build, debug, improve software
    AI_ML = "ai_ml"                      # Models, datasets, training, evaluation
    SECURITY = "security"                # Red-team assessments, vulnerability analysis
    TRADING = "trading"                  # Market analysis, strategies, risk
    VERIFICATION = "verification"        # Independent challenge and testing
    MEMORY = "memory"                    # Preserve validated knowledge and decisions


class AgentStatus(str, Enum):
    IDLE = "idle"
    WORKING = "working"
    AWAITING_INPUT = "awaiting_input"
    BLOCKED = "blocked"
    ERROR = "error"


@dataclass
class AgentCapability:
    """A specific capability an agent can perform."""

    name: str
    description: str
    requires_authorization: bool = False


@dataclass
class AgentResult:
    """Structured result from an agent's work."""

    agent_role: str
    task: str
    findings: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    recommendations: list[str] = field(default_factory=list)
    confidence: float = 0.0
    status: str = "completed"
    duration_ms: float = 0.0
    errors: list[str] = field(default_factory=list)
    #: True when a real model produced the response. False means the agent
    #: fell back to structural analysis — findings are still shaped
    #: correctly but contain no model reasoning, and callers must know.
    grounded: bool = False


@dataclass
class SpecialistAgent:
    """A specialist agent with defined role, capabilities, and boundaries."""

    role: AgentRole
    name: str
    description: str
    capabilities: list[AgentCapability] = field(default_factory=list)
    permitted_tools: list[str] = field(default_factory=list)
    can_execute: bool = False  # Only agents with execution authority can act
    status: AgentStatus = AgentStatus.IDLE

    @property
    def role_id(self) -> str:
        return self.role.value

    @property
    def is_available(self) -> bool:
        return self.status not in (AgentStatus.BLOCKED, AgentStatus.ERROR)

    def to_dict(self) -> dict[str, Any]:
        return {
            "role": self.role_id,
            "name": self.name,
            "description": self.description,
            "capabilities": [c.name for c in self.capabilities],
            "permitted_tools": self.permitted_tools,
            "can_execute": self.can_execute,
            "status": self.status.value,
        }


#: Maps each specialist agent role onto an *existing* department in
#: `ai/departments`. The agent layer adds mission planning, collaboration
#: and verification on top of departments that already own actions,
#: permissions and memory — it does not create a parallel department
#: system. `None` means the role is cross-departmental (orchestrator)
#: or a governance function with no action surface (verification).
ROLE_TO_DEPARTMENT: dict["AgentRole", str | None] = {
    "orchestrator": None,
    "research": "research_intelligence",
    "engineering": "platform_engineering",
    "ai_ml": "platform_engineering",
    "security": "redteam",
    "trading": "markets_execution",
    "verification": None,
    "memory": "memory_ops",
}


def department_for(role: "AgentRole") -> str | None:
    """Return the existing department key backing an agent role."""
    return ROLE_TO_DEPARTMENT.get(role.value)


def departments_bound() -> dict[str, str | None]:
    """Return the full role → department binding."""
    return dict(ROLE_TO_DEPARTMENT)


def create_default_agents() -> dict[AgentRole, SpecialistAgent]:
    """Create the eight specialist agents with their default configurations.

    Authority boundaries:
    - Orchestrator: coordinates, does NOT execute directly
    - Research, Engineering, AI/ML, Security, Trading, Memory: analyze and
      recommend, do NOT execute without orchestrator approval
    - Verification: independently challenges results, has no execution authority
    - No agent can execute actions without explicit orchestrator authorization
    """
    agents: dict[AgentRole, SpecialistAgent] = {}

    agents[AgentRole.ORCHESTRATOR] = SpecialistAgent(
        role=AgentRole.ORCHESTRATOR,
        name="Central Orchestrator",
        description="Understands the mission, allocates work to specialist agents, "
                    "aggregates findings, and authorizes actions.",
        capabilities=[
            AgentCapability("mission_planning", "Break missions into sub-tasks"),
            AgentCapability("agent_allocation", "Assign tasks to specialist agents"),
            AgentCapability("finding_aggregation", "Merge results from multiple agents"),
            AgentCapability("action_authorization", "Approve or deny execution requests"),
        ],
        permitted_tools=["audit_tool_call", "get_operational_context"],
        can_execute=True,  # Orchestrator controls execution authorization
    )

    agents[AgentRole.RESEARCH] = SpecialistAgent(
        role=AgentRole.RESEARCH,
        name="Research Agent",
        description="Investigates information, collects evidence, compares sources, "
                    "and identifies contradictions.",
        capabilities=[
            AgentCapability("information_gathering", "Search and collect information"),
            AgentCapability("source_comparison", "Compare sources and identify contradictions"),
            AgentCapability("evidence_collection", "Gather and document evidence"),
        ],
        permitted_tools=["get_price", "get_account_positions", "get_operational_context"],
        can_execute=False,
    )

    agents[AgentRole.ENGINEERING] = SpecialistAgent(
        role=AgentRole.ENGINEERING,
        name="Engineering Agent",
        description="Inspects, builds, debugs, and improves software components.",
        capabilities=[
            AgentCapability("code_inspection", "Review and analyze code"),
            AgentCapability("debugging", "Diagnose and fix defects"),
            AgentCapability("improvement", "Propose and implement improvements"),
        ],
        permitted_tools=["get_operational_context", "log_decision"],
        can_execute=False,
    )

    agents[AgentRole.AI_ML] = SpecialistAgent(
        role=AgentRole.AI_ML,
        name="AI/ML Agent",
        description="Investigates models, datasets, training pipelines, and evaluation.",
        capabilities=[
            AgentCapability("model_analysis", "Analyze model configurations and performance"),
            AgentCapability("dataset_curation", "Prepare and validate training datasets"),
            AgentCapability("evaluation", "Run model evaluation and benchmarks"),
        ],
        permitted_tools=["get_operational_context", "log_decision"],
        can_execute=False,
    )

    agents[AgentRole.SECURITY] = SpecialistAgent(
        role=AgentRole.SECURITY,
        name="Security Agent (Red-Team)",
        description="Assesses vulnerabilities, tests security controls, and produces "
                    "findings with severity assessments.",
        capabilities=[
            AgentCapability("threat_modeling", "Model threats and attack paths"),
            AgentCapability("security_testing", "Test security controls"),
            AgentCapability("vulnerability_assessment", "Identify and assess vulnerabilities"),
            AgentCapability("finding_reporting", "Produce reproducible findings and severity"),
        ],
        permitted_tools=["get_operational_context", "log_decision"],
        can_execute=False,
    )

    agents[AgentRole.TRADING] = SpecialistAgent(
        role=AgentRole.TRADING,
        name="Trading Agent",
        description="Analyses market conditions, strategies, and risk. Recommends only — "
                    "never executes live trades.",
        capabilities=[
            AgentCapability("market_analysis", "Analyse market conditions and trends"),
            AgentCapability("strategy_evaluation", "Evaluate trading strategies"),
            AgentCapability("risk_assessment", "Assess risk exposure and controls"),
        ],
        permitted_tools=["get_price", "check_risk_limits", "get_account_positions",
                         "get_trade_history", "check_synthetic_data_status"],
        can_execute=False,  # Trading agents never execute live trades
    )

    agents[AgentRole.VERIFICATION] = SpecialistAgent(
        role=AgentRole.VERIFICATION,
        name="Verification Agent",
        description="Independently challenges and tests results. Has no execution "
                    "authority — its role is to validate, not to act.",
        capabilities=[
            AgentCapability("result_challenge", "Independently challenge agent findings"),
            AgentCapability("test_validation", "Validate claims through testing"),
            AgentCapability("evidence_verification", "Verify evidence authenticity and relevance"),
        ],
        permitted_tools=["get_operational_context"],
        can_execute=False,  # Verification never executes
    )

    agents[AgentRole.MEMORY] = SpecialistAgent(
        role=AgentRole.MEMORY,
        name="Memory and Knowledge Agent",
        description="Preserves validated information, decisions, and institutional "
                    "knowledge across missions.",
        capabilities=[
            AgentCapability("knowledge_preservation", "Store validated knowledge"),
            AgentCapability("decision_logging", "Record decisions and rationale"),
            AgentCapability("knowledge_retrieval", "Retrieve relevant institutional knowledge"),
            AgentCapability("lesson_extraction", "Extract lessons from outcomes"),
        ],
        permitted_tools=["get_operational_context", "log_decision"],
        can_execute=False,
    )

    return agents


class AgentTeam:
    """A temporary specialist team assembled for a particular mission."""

    def __init__(self, mission: str, agents: dict[AgentRole, SpecialistAgent]) -> None:
        self.mission = mission
        self._agents = agents
        self._tasks: dict[str, AgentRole] = {}  # task_id -> assigned agent
        self._results: list[AgentResult] = []
        self._created_at = time.time()

    @property
    def mission_id(self) -> str:
        return self.mission

    @property
    def results(self) -> list[AgentResult]:
        return list(self._results)

    def assign_task(self, task: str, role: AgentRole) -> None:
        """Assign a task to a specific agent role."""
        if role not in self._agents:
            raise ValueError(f"Agent role {role} not found in team")
        self._tasks[task] = role

    def record_result(self, result: AgentResult) -> None:
        """Record an agent's result for the mission."""
        self._results.append(result)

    def get_aggregated_findings(self) -> list[str]:
        """Return all findings aggregated across agents."""
        all_findings: list[str] = []
        for r in self._results:
            for f in r.findings:
                all_findings.append(f)
        return all_findings

    def get_aggregated_recommendations(self) -> list[str]:
        """Return all recommendations aggregated across agents."""
        all_recs: list[str] = []
        for r in self._results:
            for rec in r.recommendations:
                all_recs.append(rec)
        return all_recs

    def to_dict(self) -> dict[str, Any]:
        return {
            "mission": self.mission,
            "tasks": {t: r.value for t, r in self._tasks.items()},
            "results": [
                {
                    "agent": r.agent_role,
                    "task": r.task,
                    "findings": r.findings,
                    "recommendations": r.recommendations,
                    "confidence": r.confidence,
                    "status": r.status,
                }
                for r in self._results
            ],
        }


# ── Agent collaboration ───────────────────────────────────────────────────

@dataclass
class CollaborationMessage:
    """A structured message exchanged between agents.

    Agents communicate through structured findings, evidence, and
    task results — not free-form conversation. This ensures every
    exchange is auditable and evidence-backed.
    """

    sender: AgentRole
    recipient: AgentRole
    message_type: str  # "finding", "evidence", "task_result", "request", "challenge"
    content: str
    metadata: dict[str, Any] = field(default_factory=dict)
    timestamp: float = 0.0

    def __post_init__(self) -> None:
        if self.timestamp == 0.0:
            self.timestamp = time.time()


@dataclass
class CollaborationLog:
    """Log of all inter-agent collaboration messages for a mission."""

    messages: list[CollaborationMessage] = field(default_factory=list)

    def send(
        self,
        sender: AgentRole,
        recipient: AgentRole,
        message_type: str,
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> CollaborationMessage:
        msg = CollaborationMessage(
            sender=sender,
            recipient=recipient,
            message_type=message_type,
            content=content,
            metadata=metadata or {},
        )
        self.messages.append(msg)
        return msg

    def get_messages_from(self, role: AgentRole) -> list[CollaborationMessage]:
        return [m for m in self.messages if m.sender == role]

    def get_messages_to(self, role: AgentRole) -> list[CollaborationMessage]:
        return [m for m in self.messages if m.recipient == role]

    def get_findings(self) -> list[CollaborationMessage]:
        return [m for m in self.messages if m.message_type == "finding"]

    def get_evidence(self) -> list[CollaborationMessage]:
        return [m for m in self.messages if m.message_type == "evidence"]

    def get_challenges(self) -> list[CollaborationMessage]:
        return [m for m in self.messages if m.message_type == "challenge"]


class AgentToolBridge:
    """
    Routes specialist-agent tool calls through `ai/tools/bus.py`.

    An agent can only reach a tool if:
    1. the tool is in that agent's `permitted_tools` allowlist, AND
    2. the existing `ToolBus` gates allow the call for the requesting operator.

    This is deliberately a bridge and not a second permission system: the
    bus already decides what may run at what risk tier. The bridge adds the
    *agent* boundary on top — an agent's role limits which already-permitted
    tools it may ask for, so a research agent cannot reach `place_order`
    even if the operator technically could.
    """

    def __init__(
        self,
        agents: dict[AgentRole, "SpecialistAgent"],
        bus: Any | None = None,
    ) -> None:
        self._agents = agents
        self._bus = bus

    def set_bus(self, bus: Any) -> None:
        self._bus = bus

    @property
    def has_bus(self) -> bool:
        return self._bus is not None

    def allowed_for(self, role: AgentRole) -> list[str]:
        """Which tools this role may request."""
        agent = self._agents.get(role)
        return list(agent.permitted_tools) if agent else []

    def invoke(
        self,
        role: AgentRole,
        tool: str,
        *,
        operator: str,
        approved: bool = False,
        **context: Any,
    ) -> dict[str, Any]:
        """Call a tool for an agent, enforcing both gates.

        Returns a structured dict rather than raising, so an agent can
        report a refusal as a finding instead of crashing mid-mission.
        A refusal is information: it says the agent tried to exceed its
        boundary, and that is worth recording.
        """
        permitted = self.allowed_for(role)
        if tool not in permitted:
            return {
                "allowed": False,
                "tool": tool,
                "value": None,
                "reason": (
                    f"agent '{role.value}' may not request '{tool}'; "
                    f"permitted: {sorted(permitted)}"
                ),
                "boundary": "agent",
            }

        if self._bus is None:
            return {
                "allowed": False,
                "tool": tool,
                "value": None,
                "reason": "no tool bus attached — agent tools are unavailable",
                "boundary": "bus_missing",
            }

        try:
            result = self._bus.invoke(
                tool, operator=operator, approved=approved, **context
            )
        except Exception as exc:  # ToolDenied and handler failures
            return {
                "allowed": False,
                "tool": tool,
                "value": None,
                "reason": str(exc),
                "boundary": "bus",
            }

        return {
            "allowed": bool(getattr(result, "allowed", False)),
            "tool": tool,
            "value": getattr(result, "value", None),
            "reason_codes": list(getattr(result, "reason_codes", ()) or ()),
            "boundary": "bus",
        }


# ── Mission planning ──────────────────────────────────────────────────────

@dataclass
class MissionPlan:
    """A structured plan for a mission, broken into sub-tasks."""

    mission: str
    objective: str
    constraints: list[str] = field(default_factory=list)
    steps: list[dict[str, str]] = field(default_factory=list)  # {step, description, agent_role}
    status: str = "planned"  # planned, executing, completed, failed
    created_at: float = 0.0
    completed_at: float = 0.0

    def __post_init__(self) -> None:
        if self.created_at == 0.0:
            self.created_at = time.time()

    def add_step(self, step: str, description: str, agent_role: str) -> None:
        """Add a step to the mission plan."""
        self.steps.append({
            "step": step,
            "description": description,
            "agent_role": agent_role,
        })

    def to_dict(self) -> dict[str, Any]:
        return {
            "mission": self.mission,
            "objective": self.objective,
            "constraints": self.constraints,
            "steps": self.steps,
            "status": self.status,
        }


# ── Agent executor ───────────────────────────────────────────────────────

class AgentExecutor:
    """
    Executes tasks for specialist agents.

    Each agent has a executor function that processes a task and returns
    an AgentResult. The executor ensures:
    - Agents only use their permitted tools
    - Agents without execution authority only recommend, never act
    - All results are structured and evidence-backed
    - The orchestrator must authorize any execution action

    Extends the existing ai/agent/registry.py pattern.
    """

    def __init__(
        self,
        agents: dict[AgentRole, SpecialistAgent],
        semantic_retriever: Any | None = None,
        generate_fn: Callable[[str], str] | None = None,
    ) -> None:
        self._agents = agents
        self._semantic_retriever = semantic_retriever
        self._generate_fn = generate_fn

    def set_generate_fn(self, fn: Callable[[str], str]) -> None:
        """Set the generation function used by agents."""
        self._generate_fn = fn

    def set_semantic_retriever(self, retriever: Any) -> None:
        """Set the semantic retriever for knowledge-grounded responses."""
        self._semantic_retriever = retriever

    def get_agent(self, role: AgentRole) -> SpecialistAgent | None:
        return self._agents.get(role)

    def list_agents(self) -> list[SpecialistAgent]:
        return list(self._agents.values())

    def list_by_role(self) -> list[dict[str, Any]]:
        return [a.to_dict() for a in self._agents.values()]

    def execute_task(
        self,
        role: AgentRole,
        task: str,
        context: str | None = None,
    ) -> AgentResult:
        """Execute a task for a specific agent role.

        The agent processes the task using its capabilities and the
        available generate_fn / semantic_retriever. Results are structured
        with findings, evidence, and recommendations.
        """
        agent = self._agents.get(role)
        if agent is None:
            return AgentResult(
                agent_role=role.value,
                task=task,
                status="error",
                errors=[f"Agent {role} not found"],
                duration_ms=0.0,
            )

        if not agent.is_available:
            return AgentResult(
                agent_role=role.value,
                task=task,
                status="blocked",
                errors=[f"Agent {role} is {agent.status.value}"],
                duration_ms=0.0,
            )

        agent.status = AgentStatus.WORKING
        start = time.time()
        result = AgentResult(agent_role=role.value, task=task)

        try:
            # Build the prompt for the agent based on its role
            prompt = self._build_agent_prompt(role, task, context)

            # Use semantic retriever to ground the response in knowledge
            retrieved: list[str] = []
            if self._semantic_retriever is not None:
                relevant = self._semantic_retriever.retrieve(prompt, max_results=3)
                if relevant:
                    retrieved = [r.text for r in relevant]
                    context_text = " ".join(retrieved)
                    prompt = f"{prompt}\n\nRelevant knowledge:\n{context_text}"

            # Generate the response
            if self._generate_fn is not None:
                response = self._generate_fn(prompt)
                grounded = True
            else:
                response = self._default_response(role, task, context, retrieved)
                grounded = False

            result.grounded = grounded
            result.findings = self._extract_findings(response, role)
            result.evidence = self._extract_evidence(response, role)
            result.recommendations = self._extract_recommendations(response, role)
            result.confidence = self._compute_confidence(response, role)
            result.status = "completed"

        except Exception as exc:
            result.status = "error"
            result.errors.append(str(exc))
            logger.error("Agent %s task failed: %s", role.value, exc)
        finally:
            agent.status = AgentStatus.IDLE
            result.duration_ms = (time.time() - start) * 1000

        return result

    def _build_agent_prompt(
        self,
        role: AgentRole,
        task: str,
        context: str | None,
    ) -> str:
        """Build a role-specific prompt for the agent."""
        agent = self._agents[role]
        role_instructions = {
            AgentRole.ORCHESTRATOR: (
                "You are the Central Orchestrator. Analyze the mission, "
                "identify required specialist agents, and produce a structured "
                "plan with task assignments. Do not execute actions directly."
            ),
            AgentRole.RESEARCH: (
                "You are the Research Agent. Investigate the topic thoroughly, "
                "collect evidence from multiple angles, compare sources, and "
                "produce structured findings. Cite your evidence."
            ),
            AgentRole.ENGINEERING: (
                "You are the Engineering Agent. Analyze the technical problem, "
                "identify root causes, and propose concrete improvements. "
                "Provide technical findings and recommendations."
            ),
            AgentRole.AI_ML: (
                "You are the AI/ML Agent. Analyze the model, dataset, or "
                "evaluation question. Provide technical analysis of models, "
                "training approaches, and evaluation results."
            ),
            AgentRole.SECURITY: (
                "You are the Security Agent (Red-Team). Assess the security "
                "posture, identify potential vulnerabilities, and produce "
                "findings with severity assessments. Be thorough but precise."
            ),
            AgentRole.TRADING: (
                "You are the Trading Agent. Analyze market conditions, evaluate "
                "strategies, and assess risk. Provide analysis and "
                "recommendations. Never recommend executing live trades."
            ),
            AgentRole.VERIFICATION: (
                "You are the Verification Agent. Independently challenge the "
                "claims and findings. Identify gaps, inconsistencies, and "
                "unsupported conclusions. Provide verification assessments."
            ),
            AgentRole.MEMORY: (
                "You are the Memory and Knowledge Agent. Extract key "
                "knowledge, decisions, and lessons from the information. "
                "Identify what should be preserved for institutional memory."
            ),
        }

        instructions = role_instructions.get(role, f"You are the {agent.name}.")
        prompt = f"{instructions}\n\nTask: {task}"
        if context:
            prompt += f"\n\nContext: {context}"
        return prompt

    def _default_response(
        self,
        role: AgentRole,
        task: str,
        context: str | None,
        retrieved: list[str] | None = None,
    ) -> str:
        """Structural analysis when no model is attached.

        This is deliberately labelled as such in the output. An agent that
        invents plausible prose without a model is worse than one that
        says plainly it has no model: the first produces findings an
        operator cannot tell apart from reasoned ones.
        """
        agent = self._agents[role]
        lines = [
            f"- TASK ACCEPTED by {agent.name}: {task}",
            f"- NO MODEL ATTACHED: findings below are structural, not reasoned.",
        ]
        if context:
            lines.append(f"- Context supplied: {context[:200]}")
        if retrieved:
            lines.append(
                f"- INSTITUTIONAL KNOWLEDGE ({len(retrieved)} item(s) retrieved):"
            )
            for item in retrieved:
                lines.append(f"- {item[:200]}")
        else:
            lines.append(
                "- No relevant institutional knowledge found for this task."
            )
        lines.append(
            f"- Recommended: attach a local model via set_generate_fn() to "
            f"obtain {agent.name} reasoning."
        )
        return "\n".join(lines)

    def _extract_findings(self, response: str, role: AgentRole) -> list[str]:
        """Extract findings from the agent's response."""
        findings = []
        for line in response.split("\n"):
            line = line.strip()
            if line.startswith(("- ", "* ")) and line:
                findings.append(line.lstrip("-* ").strip())
        if not findings:
            # If no bullet points, take the first sentence as a finding
            if response:
                first_sentence = response.split(".")[0] + "."
                findings.append(first_sentence)
        return findings

    def _extract_evidence(self, response: str, role: AgentRole) -> list[str]:
        """Extract evidence references from the agent's response."""
        evidence = []
        for line in response.split("\n"):
            line = line.strip()
            if "evidence" in line.lower() or "source" in line.lower() or "data" in line.lower():
                evidence.append(line)
        return evidence

    def _extract_recommendations(self, response: str, role: AgentRole) -> list[str]:
        """Extract recommendations from the agent's response."""
        recs = []
        for line in response.split("\n"):
            line = line.strip()
            if "recommend" in line.lower() or "suggest" in line.lower() or "propose" in line.lower():
                recs.append(line)
        return recs

    def _compute_confidence(self, response: str, role: AgentRole) -> float:
        """Compute a confidence score for the agent's response."""
        if not response:
            return 0.0
        # Base confidence on response length and structure
        confidence = 0.5
        if len(response) > 100:
            confidence += 0.2
        if len(response) > 300:
            confidence += 0.1
        # Confidence is lower if the response contains uncertainty markers
        uncertainty_markers = ["unclear", "uncertain", "unknown", "maybe", "possibly", "cannot determine"]
        uncertainty_count = sum(1 for m in uncertainty_markers if m in response.lower())
        confidence -= uncertainty_count * 0.1
        return max(0.0, min(1.0, confidence))


# ── Mission orchestrator ─────────────────────────────────────────────────

class MissionOrchestrator:
    """
    Central orchestrator that plans missions, allocates work to specialist
    agents, aggregates findings, and authorizes actions.

    The orchestrator implements the HOPEFX operating cycle:
    1. Understand the mission objective
    2. Identify constraints and missing information
    3. Assemble context
    4. Develop competing approaches
    5. Allocate specialist agents
    6. Execute permitted work in parallel
    7. Challenge and verify findings
    8. Deliver results or request approval
    9. Record outcomes
    10. Use results for improvement

    Extends the existing ai/agent/registry.py pattern with governance.
    """

    def __init__(
        self,
        agents: dict[AgentRole, SpecialistAgent] | None = None,
        executor: AgentExecutor | None = None,
    ) -> None:
        self._agents = agents or create_default_agents()
        self._executor = executor or AgentExecutor(self._agents)
        self._missions: list[MissionPlan] = []
        self._teams: dict[str, AgentTeam] = {}
        self._collab_logs: dict[str, CollaborationLog] = {}

    @property
    def executor(self) -> AgentExecutor:
        return self._executor

    def set_generate_fn(self, fn: Callable[[str], str]) -> None:
        """Set the generation function for all agents."""
        self._executor.set_generate_fn(fn)

    def set_semantic_retriever(self, retriever: Any) -> None:
        """Set the semantic retriever for knowledge-grounded responses."""
        self._executor.set_semantic_retriever(retriever)

    def list_agents(self) -> list[dict[str, Any]]:
        """List all specialist agents."""
        return [a.to_dict() for a in self._agents.values()]

    def plan_mission(
        self,
        mission: str,
        objective: str,
        constraints: list[str] | None = None,
    ) -> MissionPlan:
        """Create a mission plan with steps assigned to agents.

        The orchestrator analyzes the mission and breaks it into
        sub-tasks assigned to appropriate specialist agents.
        """
        plan = MissionPlan(
            mission=mission,
            objective=objective,
            constraints=constraints or [],
        )

        # Analyze the mission to determine required agents
        required_roles = self._analyze_mission(mission, objective)

        step = 1
        for role in required_roles:
            agent = self._agents[role]
            plan.add_step(
                step=str(step),
                description=f"{agent.name}: {self._describe_agent_task(role, mission)}",
                agent_role=role.value,
            )
            step += 1

        # Always add verification as the final step
        plan.add_step(
            step=str(step),
            description="Verification Agent: independently challenge and validate all findings",
            agent_role=AgentRole.VERIFICATION.value,
        )

        self._missions.append(plan)
        return plan

    def execute_mission(
        self,
        plan: MissionPlan,
        context: str | None = None,
    ) -> AgentTeam:
        """Execute a mission plan by allocating work to specialist agents.

        Returns an AgentTeam with aggregated results.
        """
        plan.status = "executing"
        team = AgentTeam(mission=plan.mission, agents=self._agents)
        collab = CollaborationLog()
        self._collab_logs[plan.mission] = collab

        # Execute each step
        for step in plan.steps:
            agent_role = AgentRole(step["agent_role"])
            agent = self._agents.get(agent_role)
            if agent is None:
                continue

            # Log the task assignment
            collab.send(
                sender=AgentRole.ORCHESTRATOR,
                recipient=agent_role,
                message_type="request",
                content=step["description"],
                metadata={"step": step["step"], "mission": plan.mission},
            )

            # Execute the task
            result = self._executor.execute_task(
                role=agent_role,
                task=step["description"],
                context=context,
            )

            # Record the result
            team.record_result(result)

            # Log the result back to orchestrator
            if result.status == "completed":
                collab.send(
                    sender=agent_role,
                    recipient=AgentRole.ORCHESTRATOR,
                    message_type="task_result",
                    content=f"Task '{step['step']}' completed with "
                            f"{len(result.findings)} findings and "
                            f"{len(result.recommendations)} recommendations",
                    metadata={
                        "confidence": result.confidence,
                        "duration_ms": result.duration_ms,
                    },
                )

        # Verification step: challenge all findings. `plan_mission` already
        # appends a verification step, so only run the extra challenge pass
        # when the plan did not include one — otherwise the same agent is
        # asked the same question twice and its result counts double.
        plan_roles = {s["agent_role"] for s in plan.steps}
        if AgentRole.VERIFICATION.value not in plan_roles:
            verification_result = self._executor.execute_task(
                role=AgentRole.VERIFICATION,
                task=f"Challenge and validate all findings from mission: {plan.mission}",
                context="\n".join(
                    f"- {f}" for r in team.results for f in r.findings
                ),
            )
            team.record_result(verification_result)

        # Log the verification challenge from whichever pass produced it,
        # so the collaboration log always shows verification happened.
        verification_result = next(
            (r for r in team.results
             if r.agent_role == AgentRole.VERIFICATION.value),
            None,
        )
        if verification_result is not None:
            collab.send(
                sender=AgentRole.VERIFICATION,
                recipient=AgentRole.ORCHESTRATOR,
                message_type="challenge",
                content=f"Verification complete: {len(verification_result.findings)} "
                        f"challenges raised, confidence {verification_result.confidence}",
            )

        self._teams[plan.mission] = team
        plan.status = "completed"
        plan.completed_at = time.time()

        return team

    def get_mission_team(self, mission: str) -> AgentTeam | None:
        """Get the team and results for a completed mission."""
        return self._teams.get(mission)

    def get_mission_collaboration(self, mission: str) -> CollaborationLog | None:
        """Get the collaboration log for a mission."""
        return self._collab_logs.get(mission)

    def get_all_missions(self) -> list[MissionPlan]:
        """Get all mission plans."""
        return list(self._missions)

    def _analyze_mission(
        self,
        mission: str,
        objective: str,
    ) -> list[AgentRole]:
        """Analyze a mission to determine which agents are needed.

        Uses keyword matching to identify relevant agent roles.
        """
        text = f"{mission} {objective}".lower()

        roles: list[AgentRole] = [AgentRole.ORCHESTRATOR]

        # Map keywords to agent roles
        role_keywords: dict[AgentRole, list[str]] = {
            AgentRole.RESEARCH: ["research", "investigate", "discover", "find", "study", "analyze", "evidence"],
            AgentRole.ENGINEERING: ["engineering", "code", "debug", "fix", "build", "software", "implement", "inspect"],
            AgentRole.AI_ML: ["model", "training", "dataset", "evaluation", "fine-tune", "ml", "ai", "inference", "lora"],
            AgentRole.SECURITY: ["security", "vulnerability", "attack", "red-team", "threat", "audit", "defensive"],
            AgentRole.TRADING: ["trading", "market", "strategy", "risk", "trade", "xau", "price", "position"],
            AgentRole.MEMORY: ["memory", "knowledge", "decision", "lesson", "retain", "record", "institutional"],
        }

        for role, keywords in role_keywords.items():
            if any(kw in text for kw in keywords):
                roles.append(role)

        # Always include memory agent for knowledge preservation
        if AgentRole.MEMORY not in roles:
            roles.append(AgentRole.MEMORY)

        return roles

    def _describe_agent_task(self, role: AgentRole, mission: str) -> str:
        """Describe what an agent should do for this mission."""
        descriptions = {
            AgentRole.RESEARCH: f"Research and investigate: {mission}",
            AgentRole.ENGINEERING: f"Analyze and recommend improvements for: {mission}",
            AgentRole.AI_ML: f"Provide AI/ML analysis for: {mission}",
            AgentRole.SECURITY: f"Assess security aspects of: {mission}",
            AgentRole.TRADING: f"Analyze trading and risk for: {mission}",
            AgentRole.MEMORY: f"Extract knowledge and lessons from: {mission}",
            AgentRole.VERIFICATION: f"Verify all findings from: {mission}",
        }
        return descriptions.get(role, f"Assist with: {mission}")
