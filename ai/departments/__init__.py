# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Spec §4 Cluster A — the Trading Core departments.

The tool bus, the sandbox and the eval runner were each built, tested,
documented and invoked by **nothing**. Departments are what gives them callers:
an agent that can do something has to reach a tool, and reaching a tool is what
makes `ToolBus.invoke` and `enforce_agent_action` run outside a test.

**One table drives three things** — the department directory, the permission
registry and the bus registration. Three hand-maintained lists of the same
tools is how a tool becomes permitted and uncallable, or callable and
unpermitted; `ai/gateway/vendors.py` exists for the same reason.

**Build order is deliberate.** Research & Intelligence has handlers because all
four of its actions are read-only. Markets & Execution is declared and
unimplemented because `place_order` and `cancel_order` are the only actions in
Cluster A that can lose money, and they should be last — after the permission
tiers, the scope gate and the audit trail have been exercised by departments
that cannot.

**A declared action with no handler is not a dead control.** `ToolBus.invoke`
refuses it with `tool_not_implemented` rather than returning a successful no-op,
and `tests/unit/test_departments_cluster_a.py` asserts exactly which are
implemented, so the set cannot grow or shrink quietly.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Final

from core.ai_tool_permissions import ToolPermission, ToolPermissionRegistry, ToolRisk

from ai import execution_shadow

from . import (
    assistant_ops,
    data_ops,
    markets_execution,
    memory_ops,
    model_intelligence,
    news_intelligence,
    notification_ops,
    platform_engineering,
    research,
    risk_compliance,
    system_ops,
    vision_ops,
    voice_interface,
)

#: Bumped whenever the action set or a risk tier changes. An unversioned
#: permission set cannot be audited after the fact.
#: Bumped when the per-department `recall_memory` actions landed — spec §2's
#: `memory/`, which had been a tuple of strings.
#: Bumped again when the chat assistant's read-only tools landed (2026-10-02)
#: and when bounded internal research was added (2026-10-11).
#: Bumped again when Model Intelligence landed (2026-10-16): the signal engine,
#: the production ML model and the RL agent had no action in this table at all,
#: so the AI core could not answer a single question about the platform's own
#: models. A permission set that omits whole capabilities is as unauditable as
#: one that grants too much.
PERMISSIONS_VERSION: Final = (
    "departments-cluster-c-system-vision-memory+assistant-chat-tools+internal-research-2026-10-11"
    "+model-intelligence-2026-10-16"
    "+temporary-chat-children-2026-10-17"
)
ACTION_VERSION: Final = "1.0.0"


@dataclass(frozen=True)
class DepartmentAction:
    """One thing a department can do, and what it takes to be allowed to."""

    name: str
    risk: ToolRisk
    summary: str
    handler: Callable[..., Any] | None = None
    requires_approval: bool = False


@dataclass(frozen=True)
class Department:
    key: str
    title: str
    status: str
    agents: tuple[str, ...]
    actions: tuple[DepartmentAction, ...]
    memory: tuple[str, ...]
    awareness: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "title": self.title,
            "status": self.status,
            "agents": list(self.agents),
            "memory": list(self.memory),
            "awareness": list(self.awareness),
            "actions": [
                {
                    "name": a.name,
                    "risk": str(a.risk),
                    "summary": a.summary,
                    "requires_approval": a.requires_approval,
                    # The honest bit: an action nobody implemented says so here
                    # rather than looking identical to one that works.
                    "implemented": a.handler is not None,
                }
                for a in self.actions
            ],
        }


def _action(dept: str, name: str, risk: ToolRisk, summary: str, handler=None, approval=False) -> DepartmentAction:
    return DepartmentAction(
        name=f"{dept}.{name}",
        risk=risk,
        summary=summary,
        handler=handler,
        requires_approval=approval,
    )


DEPARTMENTS: Final[dict[str, Department]] = {
    "markets_execution": Department(
        key="markets_execution",
        title="Markets & Execution",
        status="watch: OANDA disconnected",
        agents=("Execution Agent", "Broker Liaison"),
        actions=(
            # The two actions in Cluster A that can lose money. LIVE_TRADING
            # means the registry refuses them without an explicit human
            # approval AND without live mode — two separate refusals, so
            # neither one alone is what stands between an agent and an order.
            _action(
                "markets_execution",
                "place_order",
                ToolRisk.LIVE_TRADING,
                "Place an order with the broker.",
                approval=True,
            ),
            _action(
                "markets_execution", "cancel_order", ToolRisk.LIVE_TRADING, "Cancel a working order.", approval=True
            ),
            _action(
                "markets_execution",
                "sync_positions",
                ToolRisk.READ_ONLY,
                "Report how local positions differ from the broker's. Reports only; corrects nothing.",
                markets_execution.sync_positions,
            ),
            _action(
                "markets_execution",
                "query_broker_status",
                ToolRisk.READ_ONLY,
                "Broker connection and heartbeat state.",
                markets_execution.query_broker_status,
            ),
            # Shadow mode. READ_ONLY because it genuinely is: `ai/execution_shadow`
            # imports no broker and no OMS, so there is nothing for it to touch.
            #
            # Separate actions rather than a `dry_run` flag on the two above. A
            # flag is one changed default or one forgotten argument away from a
            # live order; two different tools with two different handlers cannot
            # be confused for each other by a config edit.
            _action(
                "markets_execution",
                "shadow_place_order",
                ToolRisk.READ_ONLY,
                "What placing this order WOULD do, with the risk gate's verdict. Sends nothing.",
                execution_shadow.shadow_place_order,
            ),
            _action(
                "markets_execution",
                "shadow_cancel_order",
                ToolRisk.READ_ONLY,
                "What cancelling this order WOULD do. Sends nothing.",
                execution_shadow.shadow_cancel_order,
            ),
        ),
        memory=("execution/fill history", "slippage per symbol", "last broker heartbeat"),
        awareness=("broker disconnect detection", "orphaned-order flagging"),
    ),
    "risk_compliance": Department(
        key="risk_compliance",
        title="Risk & Compliance",
        status="active",
        agents=("Compliance Guard", "Risk Monitor"),
        actions=(
            _action(
                "risk_compliance",
                "check_drawdown",
                ToolRisk.READ_ONLY,
                "Current drawdown against the configured limits.",
                risk_compliance.check_drawdown,
            ),
            _action(
                "risk_compliance",
                "validate_position_size",
                ToolRisk.READ_ONLY,
                "Whether a proposed size passes the risk gate.",
                risk_compliance.validate_position_size,
            ),
            # Proposing is not acting. block_deploy stops a rollout rather than
            # touching a position, and propose_derisk writes a proposal a human
            # approves — the approval is the money step, not this.
            _action(
                "risk_compliance",
                "block_deploy",
                ToolRisk.IRREVERSIBLE,
                "Block a deployment that would breach a rule.",
                approval=True,
            ),
            _action(
                "risk_compliance",
                "propose_derisk",
                ToolRisk.PAPER_TRADING,
                "Propose a de-risking action for human approval.",
            ),
        ),
        memory=("rule-set per prop firm", "drawdown curve", "past violations"),
        awareness=("live exposure vs rules", "volatility-regime shift"),
    ),
    "research_intelligence": Department(
        key="research_intelligence",
        title="Research & Intelligence",
        status="active",
        agents=("Model Analyst", "Research Scout"),
        actions=(
            _action(
                "research_intelligence",
                "run_backtest",
                ToolRisk.READ_ONLY,
                "Backtest a strategy over historical data.",
                research.run_backtest,
            ),
            _action(
                "research_intelligence",
                "fetch_market_news",
                ToolRisk.READ_ONLY,
                "Upcoming economic events.",
                research.fetch_market_news,
            ),
            _action(
                "research_intelligence",
                "score_regime",
                ToolRisk.READ_ONLY,
                "The current market regime for a symbol.",
                research.score_regime,
            ),
            _action(
                "research_intelligence",
                "walk_forward_validate",
                ToolRisk.READ_ONLY,
                "Out-of-sample walk-forward validation.",
                research.walk_forward_validate,
            ),
        ),
        memory=("model version history", "OOS accuracy log", "regime history"),
        awareness=("strategy drift vs trained regime", "confidence calibration"),
    ),
    "model_intelligence": Department(
        key="model_intelligence",
        title="Model Intelligence",
        status="active: read-only",
        agents=("Signal Analyst", "Model Keeper", "Policy Trainer"),
        actions=(
            # All three READ_ONLY, and not as a label: no handler below trains,
            # predicts, promotes or writes. `ai/agent/sweep.py` invokes the
            # read-only actions on a timer, so an action that retrained a model
            # would retrain it on every sweep — the reason these read state and
            # stop there.
            _action(
                "model_intelligence",
                "signal_status",
                ToolRisk.READ_ONLY,
                "Signal pipeline state: ML availability, symbols, interval, and the four phase stores.",
                model_intelligence.signal_status,
            ),
            _action(
                "model_intelligence",
                "model_status",
                ToolRisk.READ_ONLY,
                "Production inference engine health: loaded model, OOS accuracy, predict/fallback counts.",
                model_intelligence.model_status,
            ),
            _action(
                "model_intelligence",
                "rl_status",
                ToolRisk.READ_ONLY,
                "RL agent state and the saved checkpoint inventory.",
                model_intelligence.rl_status,
            ),
        ),
        memory=("checkpoint inventory", "OOS accuracy log", "signal phase readiness"),
        # Trigger NAMES, not prose: `ai/awareness/watchers.py` registers a check
        # for each of these, and `test_every_declared_trigger_has_a_watcher`
        # fails if a department claims to notice something nothing watches for.
        awareness=("model_not_loaded", "model_stale", "signal_phase_unready", "rl_agent_untrained"),
    ),
    "platform_engineering": Department(
        key="platform_engineering",
        title="Platform Engineering",
        status="reviewing: credential rotation pending",
        agents=("Code Auditor", "Deploy Sentinel"),
        actions=(
            _action(
                "platform_engineering",
                "scan_secrets",
                ToolRisk.READ_ONLY,
                "Scan the tree for committed credentials.",
                platform_engineering.scan_secrets,
            ),
            _action(
                "platform_engineering",
                "run_tests",
                ToolRisk.READ_ONLY,
                "Run a bounded selection of the test suite.",
                platform_engineering.run_tests,
            ),
            _action(
                "platform_engineering", "propose_fix", ToolRisk.PAPER_TRADING, "Propose a code change for human review."
            ),
            _action(
                "platform_engineering",
                "check_broken_imports",
                ToolRisk.READ_ONLY,
                "Find imports that do not resolve.",
                platform_engineering.check_broken_imports,
            ),
            # Owner request, 2026-09-07: an agent that walks all the code,
            # including the AI's own. READ_ONLY is structural here, not a
            # label: `ai/improve/` cannot import the tool bus and calls
            # nothing that writes, both asserted by parsing the package.
            _action(
                "platform_engineering",
                "walk_code",
                ToolRisk.READ_ONLY,
                "Walk the repository, the AI's own code included, and report findings with evidence.",
                platform_engineering.walk_code,
            ),
        ),
        memory=("audit history", "bug registry", "dead execution paths"),
        awareness=("commits touching security-sensitive files", "CI failure patterns"),
    ),
    # ── Cluster B — §11's remaining agents ───────────────────────────────────
    #
    # Every action here is READ_ONLY, and that is a design decision rather than
    # a starting point. A voice agent that could synthesise on its own
    # initiative can talk to somebody who did not ask it to; a notification
    # agent that could notify is a spam generator with a review process. Both
    # belong to a different risk tier and a different review than "can be asked
    # a question", which is all these four do.
    "news_intelligence": Department(
        key="news_intelligence",
        title="News Intelligence",
        status="reading: headlines and geopolitical severity",
        agents=("Headline Reader", "Geopolitical Analyst"),
        actions=(
            _action(
                "news_intelligence",
                "fetch_headlines",
                ToolRisk.READ_ONLY,
                "Recent headlines from the feed manager.",
                news_intelligence.fetch_headlines,
            ),
            _action(
                "news_intelligence",
                "score_geopolitical_risk",
                ToolRisk.READ_ONLY,
                "Geopolitical severity of one piece of text, from the existing scorer.",
                news_intelligence.score_geopolitical_risk,
            ),
        ),
        memory=("headline", "severity_score"),
        awareness=("news_feed_silent",),
    ),
    "voice_interface": Department(
        key="voice_interface",
        title="Voice",
        status="reporting: provider configuration and turn rules",
        agents=("Turn Manager",),
        actions=(
            _action(
                "voice_interface",
                "voice_status",
                ToolRisk.READ_ONLY,
                "Which synthesis and recognition providers are configured. Booleans, never keys.",
                voice_interface.voice_status,
            ),
            _action(
                "voice_interface",
                "turn_policy",
                ToolRisk.READ_ONLY,
                "The turn-taking rules this deployment actually enforces.",
                voice_interface.turn_policy,
            ),
        ),
        memory=("voice_availability",),
        awareness=("no_voice_provider",),
    ),
    "notification_ops": Department(
        key="notification_ops",
        title="Notification",
        status="watching: severity, escalation, interruption",
        agents=("Interruption Warden",),
        actions=(
            _action(
                "notification_ops",
                "evaluate_notification",
                ToolRisk.READ_ONLY,
                "What the policy WOULD do with a notification. A dry run that delivers nothing.",
                notification_ops.evaluate_notification,
            ),
            _action(
                "notification_ops",
                "pending_notifications",
                ToolRisk.READ_ONLY,
                "One operator's inbox, held notifications and unacknowledged keys.",
                notification_ops.pending_notifications,
            ),
            _action(
                "notification_ops",
                "describe_policy",
                ToolRisk.READ_ONLY,
                "One operator's notification settings, and the floor no setting turns off.",
                notification_ops.describe_policy,
            ),
        ),
        memory=("interruption",),
        awareness=("escalation_unacknowledged",),
    ),
    "data_ops": Department(
        key="data_ops",
        title="Data",
        status="validating: acquisition, freshness, cross-source agreement",
        agents=("Feed Warden", "Quality Auditor"),
        actions=(
            _action(
                "data_ops",
                "feed_health",
                ToolRisk.READ_ONLY,
                "Per-source health as the quality engine computes it.",
                data_ops.feed_health,
            ),
            _action(
                "data_ops",
                "stale_sources",
                ToolRisk.READ_ONLY,
                "Which sources the engine currently considers stale, and which it checked.",
                data_ops.stale_sources,
            ),
        ),
        memory=("feed_health",),
        awareness=("feed_stale",),
    ),
    # ── Cluster C — §11's last three agents ──────────────────────────────────
    #
    # Same rule as Cluster B and two sharper reasons for it. The vision agent
    # can be SHOWN a picture and cannot go and take one: a camera opened
    # mid-loop on a trading desk is a different act from interpreting a frame
    # somebody handed over, and only the second is what §25's consent covers.
    # The memory agent can READ and cannot forget: §16's right to be forgotten
    # belongs to the operator, and an agent holding it is a memory hole with a
    # permission tier. Both are asserted by parsing the modules in
    # `tests/unit/test_departments_cluster_c.py`, not promised in a docstring.
    "system_ops": Department(
        key="system_ops",
        title="System",
        status="reporting: host resources, vendor reachability, recent failures",
        agents=("Resource Watch", "Service Warden"),
        actions=(
            _action(
                "system_ops",
                "host_resources",
                ToolRisk.READ_ONLY,
                "CPU, memory, disk and GPU with §22's absences intact — never flattened into bare numbers.",
                system_ops.host_resources,
            ),
            _action(
                "system_ops",
                "service_health",
                ToolRisk.READ_ONLY,
                "Which model vendors are reachable and which breakers are open. States, never keys.",
                system_ops.service_health,
            ),
            _action(
                "system_ops",
                "recent_failures",
                ToolRisk.READ_ONLY,
                "What has been failing, and separately what nobody counted.",
                system_ops.recent_failures,
            ),
        ),
        memory=("resource_pressure", "vendor_outage"),
        # One trigger, and it is the one with a watcher behind it. `breaker_open`
        # was declared here first and had none — a department that declares an
        # awareness trigger nothing watches notices nothing, which is the
        # failure `test_every_declared_trigger_has_a_watcher` now catches for
        # every department rather than for the count of them.
        awareness=("resource_pressure",),
    ),
    "vision_ops": Department(
        key="vision_ops",
        title="Vision",
        status="reading: images it is given, never images it goes and takes",
        agents=("Frame Reader",),
        actions=(
            _action(
                "vision_ops",
                "describe_image",
                ToolRisk.READ_ONLY,
                "Interpret images the caller supplies, behind §25's camera consent. Captures nothing.",
                vision_ops.describe_image,
            ),
            _action(
                "vision_ops",
                "vision_status",
                ToolRisk.READ_ONLY,
                "Whether vision can run and whether consent is held. Booleans, never keys or frames.",
                vision_ops.vision_status,
            ),
        ),
        memory=("detection",),
        awareness=("camera_consent_withdrawn",),
    ),
    "memory_ops": Department(
        key="memory_ops",
        title="Memory",
        status="recalling: tiers, durability, retention — read side only",
        agents=("Recall Warden",),
        actions=(
            _action(
                "memory_ops",
                "recall_operator_memory",
                ToolRisk.READ_ONLY,
                "One operator's memory across the tiers, bounded, and never another operator's.",
                memory_ops.recall_memory,
            ),
            _action(
                "memory_ops",
                "memory_health",
                ToolRisk.READ_ONLY,
                "How much is held per tier, and whether it survives a restart.",
                memory_ops.memory_health,
            ),
            _action(
                "memory_ops",
                "describe_retention",
                ToolRisk.READ_ONLY,
                "What is kept, for how long, and the route to erasure this agent may not take.",
                memory_ops.describe_retention,
            ),
        ),
        memory=("recall_request",),
        awareness=("memory_not_durable",),
    ),
    # The chat assistant's tools (Tier 3.1, owner-approved 2026-10-02). Five
    # READ-ONLY lookups, each an HTTP call to the route the UI itself reads,
    # made as the signed-in user (`ai/assistant/caller.py`): the endpoint's own
    # auth, plan gate and rate limit apply. There is deliberately no mutating
    # action here — `run_loop` only offers READ_ONLY actions, and an order or a
    # settings change from chat needs a separate, confirmed step that does not
    # exist yet. The chat planner narrows further to exactly these five
    # (`ai/assistant/agentic.py::CHAT_TOOLS`): this department's automatic
    # `recall_memory` would read other users' remembered turns.
    "assistant": Department(
        key="assistant",
        title="Assistant (chat tools)",
        status="active",
        agents=("Chat Assistant",),
        actions=(
            _action(
                "assistant",
                "delegate",
                ToolRisk.READ_ONLY,
                "Temporary child research session, narrowed tools and shared turn limits.",
                assistant_ops.delegate,
            ),
            _action(
                "assistant",
                "market_chart",
                ToolRisk.READ_ONLY,
                "Recent candles for an instrument, with the date of the last bar and whether it is stale.",
                assistant_ops.market_chart,
            ),
            _action(
                "assistant",
                "risk_status",
                ToolRisk.READ_ONLY,
                "The signed-in user's risk snapshot (GET /api/trading/risk), as their own UI shows it.",
                assistant_ops.risk_status,
            ),
            _action(
                "assistant",
                "account_balance",
                ToolRisk.READ_ONLY,
                "The signed-in user's balance and where it came from (GET /api/billing/balance).",
                assistant_ops.account_balance,
            ),
            _action(
                "assistant",
                "platform_status",
                ToolRisk.READ_ONLY,
                "Current platform health from GET /api/status; measured component state only.",
                assistant_ops.platform_status,
            ),
            _action(
                "assistant",
                "recent_incidents",
                ToolRisk.READ_ONLY,
                "Recent platform incidents from GET /api/status/incidents.",
                assistant_ops.recent_incidents,
            ),
            _action(
                "assistant",
                "internal_research",
                ToolRisk.READ_ONLY,
                "Bounded internal research with source provenance, locators, retrieval time, and freshness.",
                assistant_ops.internal_research,
            ),
        ),
        memory=("tool calls per turn (names only, never message text)",),
        awareness=("chat_lookups_refused",),
    ),
}


def _recall_handler(department: str) -> Callable[..., Any]:
    """A bound reader for one department's memory.

    Bound rather than parameterised: a single `recall_memory(department=...)`
    tool would let an agent granted Research's scope read Risk's violations by
    passing a different argument. One action per department means the
    permission registry and `enforce_agent_action` are deciding about the
    department, not trusting a parameter.
    """

    def handler(*, kind: str | None = None, limit: int = 50) -> dict[str, Any]:
        from ai.memory.store import recall

        entries = recall(
            department,
            kind=kind,
            limit=min(int(limit), 200),
            require_durable=True,
        )
        return {"available": True, "department": department, "count": len(entries), "entries": entries}

    handler.__name__ = f"recall_{department}_memory"
    return handler


#: Spec §2's `memory/`, reachable the way every other capability is.
#:
#: Registered here rather than exposed as a plain function so recall passes the
#: same two gates as anything else an agent can do. A module-level reader
#: callable from anywhere would be a second door into the same room.
_MEMORY_ACTIONS: Final[dict[str, DepartmentAction]] = {
    key: _action(
        key,
        "recall_memory",
        ToolRisk.READ_ONLY,
        f"What {dept.title} has observed, newest first. Reads only; records nothing.",
        _recall_handler(key),
    )
    for key, dept in DEPARTMENTS.items()
}


def all_actions() -> tuple[DepartmentAction, ...]:
    declared = tuple(a for d in DEPARTMENTS.values() for a in d.actions)
    return declared + tuple(_MEMORY_ACTIONS[k] for k in DEPARTMENTS)


def action_by_name(name: str) -> DepartmentAction:
    """The declared action, or KeyError. Never a default."""
    for action in all_actions():
        if action.name == name:
            return action
    raise KeyError(name)


def implemented_actions() -> tuple[DepartmentAction, ...]:
    return tuple(a for a in all_actions() if a.handler is not None)


def agent_capabilities() -> dict[str, tuple[str, ...]]:
    """Every agent's granted tools, DERIVED from the department table.

    This is the mechanism behind "existing and future agents inherit the policy",
    and the direction of the derivation is the whole point: an agent is granted
    the actions of the department it is declared in, so

    * adding an action to a department grants it to that department's agents with
      no second edit, and
    * adding an agent to a department's ``agents`` tuple provisions it with that
      department's actions, also with no second edit.

    A hand-maintained agent→tool table would be a second source of truth, and the
    failure mode of the second source of truth is always the same: someone adds a
    capability and forgets the other file, so the platform's idea of what an agent
    may do drifts from what agents actually are. Deriving it means the drift is
    structurally impossible rather than merely discouraged.

    The consequence to be honest about: this grants an agent exactly its
    department's tools, and no agent currently spans two departments. That is the
    correct default (least privilege within a declared role), and a genuine
    cross-department role should be expressed by declaring the department, not by
    widening this function.
    """
    grants: dict[str, tuple[str, ...]] = {}
    for department in DEPARTMENTS.values():
        # The department's declared actions AND its `recall_memory` action. That
        # second half is not decoration: the 13 memory tools are built in
        # `_MEMORY_ACTIONS` from the keys of DEPARTMENTS rather than declared in
        # `department.actions`, so a grant derived from `actions` alone left every
        # one of them reachable by no agent at all — registered, permitted, and
        # held by nobody, while `Department.memory` advertised it on the surface.
        # Discovered by printing the derived grants, not by reading the code.
        declared = [action.name for action in department.actions]
        memory_action = _MEMORY_ACTIONS.get(department.key)
        if memory_action is not None:
            declared.append(memory_action.name)
        names = tuple(sorted(declared))
        for agent in department.agents:
            # Two departments claiming one agent name is a real ambiguity: the
            # union would silently hand the agent both roles, which is more
            # authority than either department intended. Refuse instead.
            if agent in grants:
                raise ValueError(
                    f"agent {agent!r} is declared in more than one department "
                    f"({grants[agent]!r} and {department.key!r}); a cross-department role must be "
                    "expressed as one department, because the union of two grants is not a review"
                )
            grants[agent] = names
    return grants


def department_capabilities() -> dict[str, tuple[str, ...]]:
    """Every department's granted tools, as the UNION of its agents' grants.

    Computed from :func:`agent_capabilities` rather than from the table a second
    time, so the coarse identity and the fine identity are the same fact at two
    resolutions instead of two facts that must be kept in step. That matters
    because the agent runtime attributes work to a *department*
    (``Assignment(department=…)``), so without this the runtime path would have to
    borrow one member's grant and would scope a several-agent department by
    whichever member it happened to pick.

    The union is taken over the department's declared agents, so a department with
    no agents has no grant — consistent with the fail-closed reading everywhere
    else here: nothing declared means nothing allowed.
    """
    by_agent = agent_capabilities()
    grants: dict[str, tuple[str, ...]] = {}
    for department in DEPARTMENTS.values():
        tools: set[str] = set()
        for agent in department.agents:
            tools.update(by_agent.get(agent, ()))
        grants[department.key] = tuple(sorted(tools))
    return grants


def agent_capability_matrix() -> list[dict[str, Any]]:
    """The explicit matrix: agent, capability, permission, risk, approval.

    One row per agent per capability. The instruction that produced this asked for
    agent/role, capability, permission, read/write scope, environment, approval
    rule, denial reason and verification result; the fields this platform can
    actually answer are the ones present, and the ones it cannot are named as
    unknown rather than filled with a plausible value. `read_write_scope` is
    "unstated" for every action today because the department table does not declare
    one — printing "read" there would be a guess that reads like a measurement.
    """
    rows: list[dict[str, Any]] = []
    for department_key, department in DEPARTMENTS.items():
        for agent in department.agents:
            for action in department.actions:
                rows.append(
                    {
                        "agent": agent,
                        "department": department_key,
                        "capability": action.name,
                        "risk": str(action.risk),
                        "requires_approval": action.requires_approval,
                        "implemented": action.handler is not None,
                        "read_write_scope": "unstated",
                        "environment": "paper",
                        "denial_reason": (
                            "" if action.handler is not None else "no handler is implemented for this action"
                        ),
                        "verification": "declared; see tests/unit/test_every_agent_inherits_the_policy.py",
                    }
                )
    return rows


def permission_registry() -> ToolPermissionRegistry:
    """Built from the same table the bus registers from, so they cannot drift.

    The grants come from ``agent_capabilities()`` and
    ``department_capabilities()``, which read the same departments — so an agent,
    the department it belongs to, the action either may reach, and the risk tier
    attached to that action are all one table seen four ways rather than four
    tables that have to be kept in agreement.
    """
    return ToolPermissionRegistry(
        (
            ToolPermission(
                tool_name=action.name,
                version=ACTION_VERSION,
                risk=action.risk,
                enabled=True,
                requires_approval=action.requires_approval,
            )
            for action in all_actions()
        ),
        version=PERMISSIONS_VERSION,
        agent_grants=agent_capabilities(),
        department_grants=department_capabilities(),
    )


def build_tool_bus(*, live_mode: bool = False):
    """The bus, with every implemented action registered on it.

    `live_mode` stays False unless a deployment deliberately turns it on: a
    LIVE_TRADING tool is refused without it, and defaulting it True would remove
    one of the two refusals standing in front of `place_order`.
    """
    from ai.tools.bus import ToolBus

    bus = ToolBus(permission_registry(), live_mode=live_mode)
    for action in implemented_actions():
        bus.register(action.name, action.handler, allowed_actions={action.name})
    return bus


def directory() -> list[dict[str, Any]]:
    """The department directory, for the read-only AI Core surface."""
    return [d.as_dict() for d in DEPARTMENTS.values()]


__all__ = [
    "ACTION_VERSION",
    "DEPARTMENTS",
    "PERMISSIONS_VERSION",
    "Department",
    "DepartmentAction",
    "action_by_name",
    "agent_capabilities",
    "agent_capability_matrix",
    "department_capabilities",
    "all_actions",
    "build_tool_bus",
    "directory",
    "implemented_actions",
    "permission_registry",
]

