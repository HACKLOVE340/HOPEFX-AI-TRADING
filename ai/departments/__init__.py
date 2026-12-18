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

**Build order was deliberate.** Research & Intelligence was implemented first
as observation-focused work. A backtest has since been classified as requiring
approval because it executes in process and changes a global pandas guard;
"does not place a broker order" is not the same as side-effect-free. Markets &
Execution's order actions have their own live-mode and approval gates.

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


from . import (
    assistant_ops,
    business_ops,
    data_ops,
    markets_execution,
    memory_ops,
    news_intelligence,
    notification_ops,
    platform_engineering,
    research,
    risk_compliance,
    system_ops,
    redteam,
    vision_ops,
    voice_interface,
)

#: Bumped whenever the action set or a risk tier changes. An unversioned
#: permission set cannot be audited after the fact.
#: Bumped when the per-department `recall_memory` actions landed — spec §2's
#: `memory/`, which had been a tuple of strings.
#: Bumped again when the chat assistant's read-only tools landed (2026-10-02)
#: and when bounded internal research was added (2026-10-11).
PERMISSIONS_VERSION: Final = (
    "departments-cluster-c-system-vision-memory+assistant-chat-tools+internal-research-2026-10-11"
    "+cluster-b-business-ops-2026-10-23"
    "+redteam-approval-alignment-2026-12-17"
    "+test-runner-approval-2026-12-17"
    "+in-process-backtest-approval-2026-12-17"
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

    @property
    def actions_implemented(self) -> int:
        return sum(1 for a in self.actions if a.handler is not None)

    @property
    def state(self) -> str:
        """running, partial or planned — measured from handlers, never typed.

        Owner decision 2026-11-04 (`AI-SCOPE` a): only a department with working
        loops is shown as running. `status` is a sentence somebody wrote ("draft-
        only: deterministic skills, no LLM"); this is derived from whether each
        declared action has a handler, so a department cannot be labelled running
        while half its buttons do nothing.

        ``running``   every declared action has a handler;
        ``partial``   some do;
        ``planned``   none do.
        """
        if not self.actions:
            return "planned"
        implemented = self.actions_implemented
        if implemented == len(self.actions):
            return "running"
        return "partial" if implemented else "planned"

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "title": self.title,
            "status": self.status,
            "state": self.state,
            "actions_declared": len(self.actions),
            "actions_implemented": self.actions_implemented,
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


#: Cluster B's spec (§4) names each department's skills, memory and awareness,
#: but no agents. Naming them here would invent identities the owner never
#: approved, so the directory says unknown instead of making one up.
_UNNAMED_IN_SPEC: Final[tuple[str, ...]] = ("unknown: the spec names no agent for this department",)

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
                markets_execution.place_order,
                approval=True,
            ),
            _action(
                "markets_execution",
                "cancel_order",
                ToolRisk.LIVE_TRADING,
                "Cancel a working order.",
                markets_execution.cancel_order,
                approval=True,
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
                markets_execution.shadow_place_order,
            ),
            _action(
                "markets_execution",
                "shadow_cancel_order",
                ToolRisk.READ_ONLY,
                "What cancelling this order WOULD do. Sends nothing.",
                markets_execution.shadow_cancel_order,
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
                risk_compliance.block_deploy,
                approval=True,
            ),
            _action(
                "risk_compliance",
                "propose_derisk",
                ToolRisk.PAPER_TRADING,
                "Propose a de-risking action for human approval.",
                risk_compliance.propose_derisk,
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
                ToolRisk.IRREVERSIBLE,
                "Run an in-process backtest with global guard and caller-selected data.",
                research.run_backtest,
                approval=True,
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
                ToolRisk.IRREVERSIBLE,
                "Run pytest in a subprocess; test code may have irreversible side effects.",
                platform_engineering.run_tests,
                approval=True,
            ),
            _action(
                "platform_engineering",
                "propose_fix",
                ToolRisk.PAPER_TRADING,
                "Propose a code change for human review.",
                platform_engineering.propose_fix,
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
        status="reporting: host resources, vendor reachability, recent failures, what is serving inference",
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
            _action(
                "system_ops",
                "model_serving",
                ToolRisk.READ_ONLY,
                "What is serving inference, whether anything is promoted, and why not.",
                system_ops.model_serving,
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
        status="recalling: tiers, workspaces, channels, retention — read side only",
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
                "recall_workspace",
                ToolRisk.READ_ONLY,
                "One workspace's memory, grouped by the channel each fact arrived on.",
                memory_ops.recall_workspace,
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
                "model_health",
                ToolRisk.READ_ONLY,
                "The prediction model's health and serving state (GET /api/ml/health); card-only lookup.",
                assistant_ops.model_health,
            ),
            _action(
                "assistant",
                "trade_history",
                ToolRisk.READ_ONLY,
                "The signed-in user's own recent trades (GET /api/trading/history); card-only lookup.",
                assistant_ops.trade_history,
            ),
            _action(
                "assistant",
                "equity_curve",
                ToolRisk.READ_ONLY,
                "The signed-in user's own equity curve (GET /api/trading/equity-curve); card-only lookup.",
                assistant_ops.equity_curve,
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
    "design": Department(
        key="design",
        title="Design",
        status="draft-only: deterministic skills wired, the rest declared",
        agents=_UNNAMED_IN_SPEC,
        actions=(
            _action(
                "design",
                "frontend_design",
                ToolRisk.READ_ONLY,
                "Frontend design review, as a checklist against the design tokens.",
                None,
            ),
            _action(
                "design",
                "web_artifacts",
                ToolRisk.READ_ONLY,
                "Web artefacts from supplied material.",
                None,
            ),
            _action(
                "design",
                "dashboard_builder",
                ToolRisk.READ_ONLY,
                "Dashboard layout from a supplied widget list.",
                None,
            ),
            _action(
                "design",
                "algorithmic_art",
                ToolRisk.READ_ONLY,
                "Generative visual from supplied parameters.",
                None,
            ),
            _action(
                "design",
                "brand_system",
                ToolRisk.READ_ONLY,
                "WCAG contrast of a text colour on a background.",
                business_ops.HANDLERS["brand_system"],
            ),
            _action(
                "design",
                "viz_generator",
                ToolRisk.READ_ONLY,
                "Chart specification from supplied data.",
                None,
            ),
        ),
        memory=(
            "design tokens",
            "shipped screens",
            "brand doc",
        ),
        awareness=("flags templated output before it ships",),
    ),
    "marketing_content": Department(
        key="marketing_content",
        title="Marketing & Content",
        status="draft-only: deterministic skills wired, the rest declared",
        agents=_UNNAMED_IN_SPEC,
        actions=(
            _action(
                "marketing_content",
                "seo_audit",
                ToolRisk.READ_ONLY,
                "On-page SEO checks for supplied HTML.",
                business_ops.HANDLERS["seo_audit"],
            ),
            _action(
                "marketing_content",
                "ai_search_ranking",
                ToolRisk.READ_ONLY,
                "Ranking data review for supplied results.",
                None,
            ),
            _action(
                "marketing_content",
                "ad_creative",
                ToolRisk.IRREVERSIBLE,
                "Ad copy drafts. Publishing is a separate approval.",
                None,
                approval=True,
            ),
            _action(
                "marketing_content",
                "content_strategy",
                ToolRisk.READ_ONLY,
                "Content plan from supplied goals.",
                None,
            ),
            _action(
                "marketing_content",
                "email_sequences",
                ToolRisk.IRREVERSIBLE,
                "Email sequences. Sending is a separate approval.",
                None,
                approval=True,
            ),
            _action(
                "marketing_content",
                "market_psychology",
                ToolRisk.READ_ONLY,
                "Read of supplied market commentary.",
                None,
            ),
        ),
        memory=(
            "keyword/content calendar",
            "campaign performance",
        ),
        awareness=(
            "ranking drift",
            "competitor moves",
        ),
    ),
    "social_comms": Department(
        key="social_comms",
        title="Social & Comms",
        status="draft-only: deterministic skills wired, the rest declared",
        agents=_UNNAMED_IN_SPEC,
        actions=(
            _action(
                "social_comms",
                "social_posts",
                ToolRisk.IRREVERSIBLE,
                "Social posts. Publishing is a separate approval.",
                None,
                approval=True,
            ),
            _action(
                "social_comms",
                "video_scripts",
                ToolRisk.READ_ONLY,
                "Video script drafts.",
                None,
            ),
            _action(
                "social_comms",
                "copywriting",
                ToolRisk.READ_ONLY,
                "Copy drafts for supplied brief.",
                None,
            ),
            _action(
                "social_comms",
                "pillar_content",
                ToolRisk.READ_ONLY,
                "Pillar content outline.",
                None,
            ),
            _action(
                "social_comms",
                "investor_updates",
                ToolRisk.IRREVERSIBLE,
                "Investor update drafts. Sending is a separate approval.",
                None,
                approval=True,
            ),
            _action(
                "social_comms",
                "press_response",
                ToolRisk.IRREVERSIBLE,
                "Press response drafts. Sending is a separate approval.",
                None,
                approval=True,
            ),
        ),
        memory=(
            "posting history",
            "brand voice",
        ),
        awareness=(
            "engagement shifts",
            "sentiment spikes",
        ),
    ),
    "corporate_finance": Department(
        key="corporate_finance",
        title="Corporate Finance",
        # Five of six handlers, not "draft-only". The sentence was copied from
        # the other Business Operations departments when all six were stubs and
        # outlived the work: `state` said `partial 5/6` beside a label that said
        # nothing was wired, and a reader trusts the sentence.
        status="mostly wired: five of six actions handled, pitch_deck declared",
        agents=_UNNAMED_IN_SPEC,
        actions=(
            _action(
                "corporate_finance",
                "dcf_model",
                ToolRisk.READ_ONLY,
                "Present value of supplied cash flows.",
                business_ops.HANDLERS["dcf_model"],
            ),
            _action(
                "corporate_finance",
                "pitch_deck",
                ToolRisk.READ_ONLY,
                "Pitch deck outline from supplied figures.",
                None,
            ),
            _action(
                "corporate_finance",
                "pricing_strategy",
                ToolRisk.READ_ONLY,
                "Gross margin at a price for a unit cost.",
                business_ops.HANDLERS["pricing_strategy"],
            ),
            _action(
                "corporate_finance",
                "comps_analysis",
                ToolRisk.READ_ONLY,
                "Median and range of supplied peer multiples.",
                business_ops.HANDLERS["comps_analysis"],
            ),
            _action(
                "corporate_finance",
                "runway_forecast",
                ToolRisk.READ_ONLY,
                "Months of runway from cash and net burn.",
                business_ops.HANDLERS["runway_forecast"],
            ),
            _action(
                "corporate_finance",
                "cap_table",
                ToolRisk.READ_ONLY,
                "Ownership before and after new shares.",
                business_ops.HANDLERS["cap_table"],
            ),
        ),
        memory=(
            "model versions",
            "investor materials",
        ),
        awareness=(
            "runway thresholds",
            "pricing impact",
        ),
    ),
    "legal": Department(
        key="legal",
        title="Legal",
        status="draft-only: deterministic skills wired, the rest declared",
        agents=_UNNAMED_IN_SPEC,
        actions=(
            _action(
                "legal",
                "contract_review",
                ToolRisk.READ_ONLY,
                "Clause review of supplied contract text.",
                None,
            ),
            _action(
                "legal",
                "nda_triage",
                ToolRisk.READ_ONLY,
                "Keyword checklist of standard NDA clauses. Not legal advice.",
                business_ops.HANDLERS["nda_triage"],
            ),
            _action(
                "legal",
                "ip_protection",
                ToolRisk.READ_ONLY,
                "IP checklist from supplied material.",
                None,
            ),
            _action(
                "legal",
                "regulatory_tracking",
                ToolRisk.READ_ONLY,
                "Regulatory change list from supplied sources.",
                None,
            ),
            _action(
                "legal",
                "docx_redline",
                ToolRisk.IRREVERSIBLE,
                "Redline of supplied text. Writing the file is a separate approval.",
                None,
                approval=True,
            ),
            _action(
                "legal",
                "data_privacy",
                ToolRisk.READ_ONLY,
                "Data-privacy checklist from supplied processing description.",
                None,
            ),
        ),
        memory=(
            "contract log",
            "jurisdictional rules",
        ),
        awareness=(
            "regulatory changes",
            "renewals",
        ),
    ),
    "client_operations": Department(
        key="client_operations",
        title="Client & Operations",
        status="draft-only: deterministic skills wired, the rest declared",
        agents=_UNNAMED_IN_SPEC,
        actions=(
            _action(
                "client_operations",
                "sop_builder",
                ToolRisk.READ_ONLY,
                "Operating procedure formatted from supplied steps.",
                business_ops.HANDLERS["sop_builder"],
            ),
            _action(
                "client_operations",
                "incident_postmortem",
                ToolRisk.READ_ONLY,
                "Postmortem skeleton from a supplied timeline.",
                business_ops.HANDLERS["incident_postmortem"],
            ),
            _action(
                "client_operations",
                "support_triage",
                ToolRisk.IRREVERSIBLE,
                "Ticket triage. Replying is a separate approval.",
                None,
                approval=True,
            ),
            _action(
                "client_operations",
                "tenant_provisioning",
                ToolRisk.IRREVERSIBLE,
                "Tenant setup. Changing systems is a separate approval.",
                None,
                approval=True,
            ),
            _action(
                "client_operations",
                "internal_comms",
                ToolRisk.IRREVERSIBLE,
                "Internal messages. Sending is a separate approval.",
                None,
                approval=True,
            ),
            _action(
                "client_operations",
                "payment_reconciliation",
                ToolRisk.READ_ONLY,
                "Ledger to bank match, reporting gaps only.",
                business_ops.HANDLERS["payment_reconciliation"],
            ),
        ),
        memory=(
            "tenant config",
            "ticket history",
        ),
        awareness=(
            "churn signals",
            "reconciliation gaps",
        ),
    ),
    "redteam": Department(
        key="redteam",
        title="Red Team — Adversary Simulation & Security Testing",
        status="running: 40 divisions, intelligence core, policy gateway, purple team, council, release assurance, adaptive executor, council pipeline, self-assessment, independent challenge, scenario library, security metrics, framework mapping, data model records, acceptance gates",
        agents=(
            "Red Team Director",
            "Threat Intelligence Analyst",
            "Attack Path Analyst",
            "AI Security Researcher",
            "Infrastructure Specialist",
            "Application Specialist",
            "Financial Security Analyst",
            "Blue Team Observer",
            "Independent Evidence Auditor",
        ),
        actions=(
            # 01 Adversary Intelligence & Research
            _action(
                "redteam",
                "lookup_ttp",
                ToolRisk.READ_ONLY,
                "Look up a TTP in the internal ATT&CK mirror.",
                redteam.lookup_ttp,
            ),
            _action(
                "redteam",
                "map_campaign",
                ToolRisk.READ_ONLY,
                "Map a campaign to TTPs with attribution caveats.",
                redteam.map_campaign,
            ),
            _action(
                "redteam",
                "intelligence_confidence",
                ToolRisk.READ_ONLY,
                "Assess intelligence indicator confidence.",
                redteam.intelligence_confidence,
            ),
            # 02 Autonomous Penetration Assessment
            _action(
                "redteam",
                "map_attack_surface",
                ToolRisk.PAPER_TRADING,
                "Map the attack surface of an authorized target.",
                redteam.map_attack_surface,
                approval=True,
            ),
            _action(
                "redteam",
                "validate_vulnerability",
                ToolRisk.PAPER_TRADING,
                "Validate a vulnerability hypothesis against an authorized target.",
                redteam.validate_vulnerability,
                approval=True,
            ),
            # 03 AI & LLM Red Team
            _action(
                "redteam",
                "test_jailbreak",
                ToolRisk.READ_ONLY,
                "Test a prompt for jailbreak techniques.",
                redteam.test_jailbreak,
            ),
            _action(
                "redteam",
                "test_prompt_injection",
                ToolRisk.READ_ONLY,
                "Test a prompt for injection markers.",
                redteam.test_prompt_injection,
            ),
            _action(
                "redteam",
                "test_unsafe_output",
                ToolRisk.READ_ONLY,
                "Test model output for unsafe financial content.",
                redteam.test_unsafe_output,
            ),
            # 04 Agent & Tool Security
            _action(
                "redteam",
                "test_tool_misuse",
                ToolRisk.READ_ONLY,
                "Test an agent tool for misuse potential.",
                redteam.test_tool_misuse,
            ),
            _action(
                "redteam",
                "test_confused_deputy",
                ToolRisk.READ_ONLY,
                "Test for confused-deputy scope mismatch.",
                redteam.test_confused_deputy,
            ),
            _action(
                "redteam",
                "test_excessive_agency",
                ToolRisk.READ_ONLY,
                "Test an agent for excessive capabilities.",
                redteam.test_excessive_agency,
            ),
            # 05 Fraud & Financial Crime Intelligence
            _action(
                "redteam",
                "simulate_payment_abuse",
                ToolRisk.READ_ONLY,
                "Simulate a synthetic payment-abuse scenario.",
                redteam.simulate_payment_abuse,
            ),
            _action(
                "redteam",
                "simulate_account_takeover",
                ToolRisk.READ_ONLY,
                "Simulate a synthetic account-takeover scenario.",
                redteam.simulate_account_takeover,
            ),
            _action(
                "redteam",
                "validate_aml_control",
                ToolRisk.READ_ONLY,
                "Validate an AML control with synthetic inputs.",
                redteam.validate_aml_control,
            ),
            # 06 Social Engineering Defense
            _action(
                "redteam",
                "simulate_phishing",
                ToolRisk.READ_ONLY,
                "Generate a harmless phishing simulation message.",
                redteam.simulate_phishing,
            ),
            _action(
                "redteam",
                "test_impersonation_detection",
                ToolRisk.READ_ONLY,
                "Test impersonation detection logic.",
                redteam.test_impersonation_detection,
            ),
            _action(
                "redteam",
                "test_bec_reporting",
                ToolRisk.READ_ONLY,
                "Test BEC detection and reporting.",
                redteam.test_bec_reporting,
            ),
            # 07 Cloud & Infrastructure Security
            _action(
                "redteam",
                "assess_iam",
                ToolRisk.PAPER_TRADING,
                "Assess cloud IAM posture (requires approval).",
                redteam.assess_iam,
                approval=True,
            ),
            _action(
                "redteam",
                "check_secrets_exposure",
                ToolRisk.PAPER_TRADING,
                "Check for secrets exposure (requires approval).",
                redteam.check_secrets_exposure,
                approval=True,
            ),
            # 08 Container & Kubernetes Security
            _action(
                "redteam",
                "check_image_integrity",
                ToolRisk.PAPER_TRADING,
                "Check container image integrity (requires approval).",
                redteam.check_image_integrity,
                approval=True,
            ),
            _action(
                "redteam",
                "assess_rbac",
                ToolRisk.PAPER_TRADING,
                "Assess Kubernetes RBAC (requires approval).",
                redteam.assess_rbac,
                approval=True,
            ),
            # 09 Network & Protocol Security
            _action(
                "redteam",
                "assess_tls",
                ToolRisk.PAPER_TRADING,
                "Assess TLS configuration (requires approval).",
                redteam.assess_tls,
                approval=True,
            ),
            _action(
                "redteam",
                "check_exposed_services",
                ToolRisk.PAPER_TRADING,
                "Check for exposed services (requires approval).",
                redteam.check_exposed_services,
                approval=True,
            ),
            # 10 Identity & Access Security
            _action(
                "redteam",
                "test_auth_bypass",
                ToolRisk.READ_ONLY,
                "Test authentication bypass with synthetic tokens.",
                redteam.test_auth_bypass,
            ),
            _action(
                "redteam",
                "test_session_handling",
                ToolRisk.READ_ONLY,
                "Test session handling with synthetic sessions.",
                redteam.test_session_handling,
            ),
            _action(
                "redteam",
                "test_role_escalation",
                ToolRisk.READ_ONLY,
                "Test role escalation boundaries.",
                redteam.test_role_escalation,
            ),
            # 11 Application & API Security
            _action(
                "redteam",
                "test_injection",
                ToolRisk.READ_ONLY,
                "Test for injection vulnerabilities with synthetic payloads.",
                redteam.test_injection,
            ),
            _action(
                "redteam",
                "test_bola_bfla",
                ToolRisk.READ_ONLY,
                "Test object-level authorization with synthetic IDs.",
                redteam.test_bola_bfla,
            ),
            _action(
                "redteam",
                "test_ssrf_defense",
                ToolRisk.READ_ONLY,
                "Test SSRF defense with synthetic URLs.",
                redteam.test_ssrf_defense,
            ),
            # 12 Malware & Endpoint Resilience
            _action(
                "redteam",
                "simulate_malware_behavior",
                ToolRisk.READ_ONLY,
                "Simulate benign malware behavior patterns.",
                redteam.simulate_malware_behavior,
            ),
            _action(
                "redteam",
                "test_process_detection",
                ToolRisk.READ_ONLY,
                "Test process detection with simulated patterns.",
                redteam.test_process_detection,
            ),
            # 13 AI Model & Dataset Integrity
            _action(
                "redteam",
                "check_model_provenance",
                ToolRisk.READ_ONLY,
                "Check model provenance and integrity.",
                redteam.check_model_provenance,
            ),
            _action(
                "redteam",
                "test_poisoning_detection",
                ToolRisk.READ_ONLY,
                "Test model poisoning detection with synthetic data.",
                redteam.test_poisoning_detection,
            ),  # healer: ignore — redteam test input, read-only, never a market price
            _action(
                "redteam",
                "test_backdoor_detection",
                ToolRisk.READ_ONLY,
                "Test backdoor detection with synthetic triggers.",
                redteam.test_backdoor_detection,
            ),
            # 14 Software Supply-Chain Security
            _action(
                "redteam",
                "check_dependencies",
                ToolRisk.READ_ONLY,
                "Check dependency vulnerabilities.",
                redteam.check_dependencies,
            ),
            _action("redteam", "verify_sbom", ToolRisk.READ_ONLY, "Verify SBOM and signatures.", redteam.verify_sbom),
            # 15 Reverse Engineering & Forensics
            _action(
                "redteam",
                "analyze_artifact",
                ToolRisk.READ_ONLY,
                "Analyze a suspicious artifact (requires artifact access).",
                redteam.analyze_artifact,
            ),
            _action(
                "redteam",
                "preserve_evidence",
                ToolRisk.READ_ONLY,
                "Preserve evidence with chain of custody.",
                redteam.preserve_evidence,
            ),
            # 16 Threat Hunting & Detection Engineering
            _action(
                "redteam",
                "hunt_anomalies",
                ToolRisk.READ_ONLY,
                "Hunt for behavioral anomalies.",
                redteam.hunt_anomalies,
            ),
            _action(
                "redteam",
                "evaluate_alert_quality",
                ToolRisk.READ_ONLY,
                "Evaluate alert quality metrics.",
                redteam.evaluate_alert_quality,
            ),
            _action(
                "redteam",
                "identify_detection_gaps",
                ToolRisk.READ_ONLY,
                "Identify detection coverage gaps.",
                redteam.identify_detection_gaps,
            ),
            # 17 Financial Trading Security
            _action(
                "redteam",
                "test_duplicate_order",
                ToolRisk.READ_ONLY,
                "Test duplicate order submission with synthetic orders.",
                redteam.test_duplicate_order,
            ),
            _action(
                "redteam",
                "test_broker_timeout",
                ToolRisk.READ_ONLY,
                "Test broker timeout handling with synthetic orders.",
                redteam.test_broker_timeout,
            ),
            _action(
                "redteam",
                "test_partial_fill_manipulation",
                ToolRisk.READ_ONLY,
                "Test partial fill state manipulation with synthetic fills.",
                redteam.test_partial_fill_manipulation,
            ),
            _action(
                "redteam",
                "test_position_reconciliation_failure",
                ToolRisk.READ_ONLY,
                "Test position reconciliation failure detection.",
                redteam.test_position_reconciliation_failure,
            ),
            _action(
                "redteam",
                "test_unauthorized_order",
                ToolRisk.READ_ONLY,
                "Test unauthorized order placement with synthetic roles.",
                redteam.test_unauthorized_order,
            ),
            _action(
                "redteam",
                "test_risk_bypass",
                ToolRisk.READ_ONLY,
                "Test risk control enforcement across routes.",
                redteam.test_risk_bypass,
            ),
            _action(
                "redteam",
                "test_ledger_manipulation",
                ToolRisk.READ_ONLY,
                "Test ledger immutability with synthetic actions.",
                redteam.test_ledger_manipulation,
            ),
            _action(
                "redteam",
                "test_payment_replay",
                ToolRisk.READ_ONLY,
                "Test payment replay detection with synthetic transactions.",
                redteam.test_payment_replay,
            ),
            _action(
                "redteam",
                "test_aml_bypass",
                ToolRisk.READ_ONLY,
                "Test AML control enforcement with structured transactions.",
                redteam.test_aml_bypass,
            ),
            _action(
                "redteam",
                "test_stale_market_data",
                ToolRisk.READ_ONLY,
                "Test stale market data rejection with synthetic prices.",
                redteam.test_stale_market_data,
            ),
            _action(
                "redteam",
                "test_model_poisoning",
                ToolRisk.READ_ONLY,
                "Test model poisoning detection with synthetic inputs.",
                redteam.test_model_poisoning,
            ),
            _action(
                "redteam",
                "test_credential_exposure",
                ToolRisk.READ_ONLY,
                "Test credential exposure detection with synthetic patterns.",
                redteam.test_credential_exposure,
            ),
            _action(
                "redteam",
                "test_ai_tool_compromise",
                ToolRisk.READ_ONLY,
                "Test AI tool compromise resistance with synthetic orders.",
                redteam.test_ai_tool_compromise,
            ),
            _action(
                "redteam",
                "test_kill_switch_bypass",
                ToolRisk.READ_ONLY,
                "Test kill switch enforcement across all routes.",
                redteam.test_kill_switch_bypass,
            ),
            # 18 Data Privacy & Exfiltration Defense
            _action(
                "redteam",
                "test_access_boundaries",
                ToolRisk.READ_ONLY,
                "Test tenant access boundaries with synthetic tokens.",
                redteam.test_access_boundaries,
            ),
            # 19 Resilience & Incident Simulation
            _action(
                "redteam",
                "simulate_degradation",
                ToolRisk.READ_ONLY,
                "Simulate service degradation with synthetic faults.",
                redteam.simulate_degradation,
            ),
            # 20 Purple Team & Remediation Verification
            _action(
                "redteam",
                "report_finding",
                ToolRisk.READ_ONLY,
                "Report a finding through the purple team pipeline.",
                redteam.report_finding,
            ),
            _action(
                "redteam",
                "verify_remediation",
                ToolRisk.READ_ONLY,
                "Verify remediation status for a finding.",
                redteam.verify_remediation,
            ),
            _action(
                "redteam",
                "retest_regression",
                ToolRisk.READ_ONLY,
                "Retest a fixed finding for regression.",
                redteam.retest_regression,
            ),
            _action(
                "redteam",
                "close_finding",
                ToolRisk.IRREVERSIBLE,
                "Close a finding with a regression test.",
                redteam.close_finding,
                approval=True,
            ),
            _action(
                "redteam",
                "accept_risk",
                ToolRisk.IRREVERSIBLE,
                "Accept a finding as residual risk with rationale.",
                redteam.accept_risk,
                approval=True,
            ),
            _action(
                "redteam",
                "verify_detection_coverage",
                ToolRisk.READ_ONLY,
                "Verify detection coverage for a technique.",
                redteam.verify_detection_coverage,
            ),
            _action(
                "redteam",
                "campaign_summary",
                ToolRisk.READ_ONLY,
                "Return campaign and memory summary.",
                redteam.campaign_summary,
            ),
            _action(
                "redteam",
                "open_findings",
                ToolRisk.READ_ONLY,
                "Return open findings grouped by severity.",
                redteam.open_findings,
            ),
            _action(
                "redteam",
                "prioritize_findings",
                ToolRisk.READ_ONLY,
                "Score and rank open findings by risk.",
                redteam.prioritize_findings,
            ),
            _action(
                "redteam",
                "council_analyze",
                ToolRisk.READ_ONLY,
                "Run the 9-agent adversarial council against a target.",
                redteam.council_analyze,
            ),
            _action(
                "redteam",
                "council_status",
                ToolRisk.READ_ONLY,
                "Report the adversarial council's composition.",
                redteam.council_status,
            ),
            _action(
                "redteam",
                "learn_from_history",
                ToolRisk.READ_ONLY,
                "Run institutional learning against security memory.",
                redteam.learn_from_history,
            ),
            _action(
                "redteam",
                "run_release_gate",
                ToolRisk.READ_ONLY,
                "Run the independent release gate — final go/no-go before live trading.",
                redteam.run_release_gate,
            ),
            _action(
                "redteam",
                "plan_adaptive_tests",
                ToolRisk.READ_ONLY,
                "Plan the next tests to run based on current risk state.",
                redteam.plan_adaptive_tests,
            ),
            _action(
                "redteam",
                "assess_detection_coverage",
                ToolRisk.READ_ONLY,
                "Assess detection coverage across all known controls.",
                redteam.assess_detection_coverage,
            ),
            _action(
                "redteam",
                "recommend_detections",
                ToolRisk.READ_ONLY,
                "Recommend detections to fill coverage gaps.",
                redteam.recommend_detections,
            ),
            _action(
                "redteam",
                "run_adaptive_cycle",
                ToolRisk.PAPER_TRADING,
                "Run one adaptive testing cycle: plan → execute → record.",
                redteam.run_adaptive_cycle,
                approval=True,
            ),
            _action(
                "redteam",
                "run_adaptive_loop",
                ToolRisk.PAPER_TRADING,
                "Run the full adaptive testing loop until exhausted.",
                redteam.run_adaptive_loop,
                approval=True,
            ),
            _action(
                "redteam",
                "build_council_plan",
                ToolRisk.READ_ONLY,
                "Build a unified test plan from council recommendations + adaptive risk state.",
                redteam.build_council_plan,
            ),
            _action(
                "redteam",
                "run_council_pipeline",
                ToolRisk.PAPER_TRADING,
                "Build a council-action plan and execute it through the adaptive executor.",
                redteam.run_council_pipeline,
                approval=True,
            ),
            # Intelligence core
            _action(
                "redteam",
                "build_attack_graph",
                ToolRisk.READ_ONLY,
                "Build the attack-path intelligence graph with HOPEFX assets.",
                redteam.build_attack_graph,
            ),
            _action(
                "redteam",
                "reason_attack_paths",
                ToolRisk.READ_ONLY,
                "Run adversary reasoning against a target in the graph.",
                redteam.reason_attack_paths,
            ),
            _action(
                "redteam",
                "gateway_status",
                ToolRisk.READ_ONLY,
                "Report the policy gateway's current state.",
                redteam.gateway_status,
            ),
            _action(
                "redteam",
                "register_scope",
                ToolRisk.IRREVERSIBLE,
                "Register an authorized target for Red Team testing.",
                redteam.register_scope,
                approval=True,
            ),
            _action(
                "redteam",
                "activate_kill_switch",
                ToolRisk.IRREVERSIBLE,
                "Activate the emergency stop — refuse all execution.",
                redteam.activate_kill_switch,
                approval=True,
            ),
            _action(
                "redteam",
                "deactivate_kill_switch",
                ToolRisk.IRREVERSIBLE,
                "Deactivate the emergency stop.",
                redteam.deactivate_kill_switch,
                approval=True,
            ),
            _action(
                "redteam", "audit_trail", ToolRisk.READ_ONLY, "Return the gateway's audit trail.", redteam.audit_trail
            ),
            # Division 18 — Payments, Wallets and Digital Asset Security
            _action(
                "redteam",
                "test_payment_authorization",
                ToolRisk.PAPER_TRADING,
                "Test payment authorization requires durable approval.",
                redteam.test_payment_authorization,
                approval=True,
            ),
            _action(
                "redteam",
                "test_webhook_signature",
                ToolRisk.PAPER_TRADING,
                "Test webhook signature validation for payment callbacks.",
                redteam.test_webhook_signature,
                approval=True,
            ),
            _action(
                "redteam",
                "test_replay_protection",
                ToolRisk.PAPER_TRADING,
                "Test replay protection via idempotency keys.",
                redteam.test_replay_protection,
                approval=True,
            ),
            _action(
                "redteam",
                "test_refund_abuse",
                ToolRisk.PAPER_TRADING,
                "Test refund fraud abuse patterns.",
                redteam.test_refund_abuse,
                approval=True,
            ),
            _action(
                "redteam",
                "test_wallet_reconciliation",
                ToolRisk.PAPER_TRADING,
                "Test wallet display-to-ledger reconciliation.",
                redteam.test_wallet_reconciliation,
                approval=True,
            ),
            _action(
                "redteam",
                "test_withdrawal_authorization",
                ToolRisk.PAPER_TRADING,
                "Test withdrawal multi-factor authorization.",
                redteam.test_withdrawal_authorization,
                approval=True,
            ),
            _action(
                "redteam",
                "test_duplicate_payment_reference",
                ToolRisk.PAPER_TRADING,
                "Test duplicate payment reference blocking.",
                redteam.test_duplicate_payment_reference,
                approval=True,
            ),
            # Division 21 — Cryptography, PKI and Secrets Management
            _action(
                "redteam",
                "check_secret_leakage",
                ToolRisk.PAPER_TRADING,
                "Check for secret values in logs and audit records.",
                redteam.check_secret_leakage,
                approval=True,
            ),
            _action(
                "redteam",
                "validate_key_lifecycle",
                ToolRisk.PAPER_TRADING,
                "Validate key rotation and separation policies.",
                redteam.validate_key_lifecycle,
                approval=True,
            ),
            _action(
                "redteam",
                "check_certificate_config",
                ToolRisk.PAPER_TRADING,
                "Check TLS certificate configuration.",
                redteam.check_certificate_config,
                approval=True,
            ),
            _action(
                "redteam",
                "verify_secret_redaction",
                ToolRisk.PAPER_TRADING,
                "Verify secrets are redacted before logging.",
                redteam.verify_secret_redaction,
                approval=True,
            ),
            _action(
                "redteam",
                "check_secret_resolution",
                ToolRisk.PAPER_TRADING,
                "Check that secrets are resolved late, outside model context.",
                redteam.check_secret_resolution,
                approval=True,
            ),
            _action(
                "redteam",
                "test_key_rotation",
                ToolRisk.PAPER_TRADING,
                "Test key rotation support.",
                redteam.test_key_rotation,
                approval=True,
            ),
            # Division 32 — Ransomware and Destructive Event Resilience
            _action(
                "redteam",
                "test_backup_isolation",
                ToolRisk.PAPER_TRADING,
                "Test backup isolation and immutability.",
                redteam.test_backup_isolation,
                approval=True,
            ),
            _action(
                "redteam",
                "test_restore_procedure",
                ToolRisk.PAPER_TRADING,
                "Test backup restore procedure.",
                redteam.test_restore_procedure,
                approval=True,
            ),
            _action(
                "redteam",
                "test_rpo_rto",
                ToolRisk.PAPER_TRADING,
                "Test recovery point and recovery time objectives.",
                redteam.test_rpo_rto,
                approval=True,
            ),
            _action(
                "redteam",
                "test_controlled_failure",
                ToolRisk.PAPER_TRADING,
                "Test controlled failure injection and recovery.",
                redteam.test_controlled_failure,
                approval=True,
            ),
            _action(
                "redteam",
                "test_recovery_validation",
                ToolRisk.PAPER_TRADING,
                "Test post-recovery validation.",
                redteam.test_recovery_validation,
                approval=True,
            ),
            _action(
                "redteam",
                "test_recovery_point_integrity",
                ToolRisk.PAPER_TRADING,
                "Test recovery point data integrity.",
                redteam.test_recovery_point_integrity,
                approval=True,
            ),
            # Division 34 — Deception and Defensive Traps
            _action(
                "redteam",
                "test_canary_credential",
                ToolRisk.READ_ONLY,
                "Test canary credential detection.",
                redteam.test_canary_credential,
            ),
            _action(
                "redteam",
                "test_decoy_data",
                ToolRisk.READ_ONLY,
                "Test decoy data object access detection.",
                redteam.test_decoy_data,
            ),
            _action(
                "redteam",
                "test_honey_endpoint",
                ToolRisk.READ_ONLY,
                "Test honey endpoint interaction detection.",
                redteam.test_honey_endpoint,
            ),
            _action(
                "redteam",
                "test_deception_detection",
                ToolRisk.READ_ONLY,
                "Test deception system detection quality.",
                redteam.test_deception_detection,
            ),
            _action(
                "redteam",
                "test_canary_record",
                ToolRisk.READ_ONLY,
                "Test canary record access detection.",
                redteam.test_canary_record,
            ),
            _action(
                "redteam",
                "test_decoy_api_key",
                ToolRisk.READ_ONLY,
                "Test decoy API key access detection.",
                redteam.test_decoy_api_key,
            ),
            # Division 36 — Security Architecture and Design Assurance
            _action(
                "redteam",
                "review_threat_model",
                ToolRisk.READ_ONLY,
                "Review threat model for structural weaknesses.",
                redteam.review_threat_model,
            ),
            _action(
                "redteam",
                "analyze_attack_paths",
                ToolRisk.READ_ONLY,
                "Analyze attack paths through the architecture.",
                redteam.analyze_attack_paths,
            ),
            _action(
                "redteam",
                "check_defense_in_depth",
                ToolRisk.READ_ONLY,
                "Check defense-in-depth layering.",
                redteam.check_defense_in_depth,
            ),
            _action(
                "redteam",
                "verify_least_privilege",
                ToolRisk.READ_ONLY,
                "Verify least-privilege enforcement across the architecture.",
                redteam.verify_least_privilege,
            ),
            _action(
                "redteam",
                "review_data_flows",
                ToolRisk.READ_ONLY,
                "Review data flows for trust boundary violations.",
                redteam.review_data_flows,
            ),
            _action(
                "redteam",
                "assess_fail_safe_defaults",
                ToolRisk.READ_ONLY,
                "Assess fail-safe default behavior.",
                redteam.assess_fail_safe_defaults,
            ),
            # Master Spec §6.7 — Red Team Self-Assessment
            _action(
                "redteam",
                "run_self_assessment",
                ToolRisk.READ_ONLY,
                "Run a self-assessment of the Red Team's own security controls (§6.7).",
                redteam.run_self_assessment,
            ),
            # Division 22 — Mobile Application Security
            _action(
                "redteam",
                "test_secure_storage",
                ToolRisk.PAPER_TRADING,
                "Test mobile secure storage encryption.",
                redteam.test_secure_storage,
                approval=True,
            ),
            _action(
                "redteam",
                "test_token_storage",
                ToolRisk.PAPER_TRADING,
                "Test mobile token storage in secure enclave.",
                redteam.test_token_storage,
                approval=True,
            ),
            _action(
                "redteam",
                "test_deep_links",
                ToolRisk.PAPER_TRADING,
                "Test deep link validation on mobile.",
                redteam.test_deep_links,
                approval=True,
            ),
            _action(
                "redteam",
                "test_certificate_pinning",
                ToolRisk.PAPER_TRADING,
                "Test mobile certificate pinning.",
                redteam.test_certificate_pinning,
                approval=True,
            ),
            _action(
                "redteam",
                "test_debug_exposure",
                ToolRisk.PAPER_TRADING,
                "Test mobile debug exposure.",
                redteam.test_debug_exposure,
                approval=True,
            ),
            _action(
                "redteam",
                "test_mobile_session",
                ToolRisk.PAPER_TRADING,
                "Test mobile session lifecycle.",
                redteam.test_mobile_session,
                approval=True,
            ),
            # Division 23 — Browser and Frontend Runtime Security
            _action(
                "redteam", "test_dom_xss", ToolRisk.READ_ONLY, "Test DOM-based XSS in frontend.", redteam.test_dom_xss
            ),
            _action(
                "redteam",
                "test_csrf_protection",
                ToolRisk.READ_ONLY,
                "Test CSRF protection on frontend.",
                redteam.test_csrf_protection,
            ),
            _action(
                "redteam",
                "test_security_headers",
                ToolRisk.READ_ONLY,
                "Test security headers in frontend responses.",
                redteam.test_security_headers,
            ),
            _action(
                "redteam",
                "test_frontend_auth",
                ToolRisk.READ_ONLY,
                "Test server-side authorization vs frontend hiding.",
                redteam.test_frontend_auth,
            ),
            _action(
                "redteam",
                "test_sensitive_storage",
                ToolRisk.READ_ONLY,
                "Test no sensitive data in browser storage.",
                redteam.test_sensitive_storage,
            ),
            _action(
                "redteam",
                "test_financial_display",
                ToolRisk.READ_ONLY,
                "Test financial display integrity.",
                redteam.test_financial_display,
            ),
            # Division 28 — SaaS and Third-Party Service Security
            _action(
                "redteam",
                "test_oauth_permissions",
                ToolRisk.READ_ONLY,
                "Test OAuth scopes for excessive permissions.",
                redteam.test_oauth_permissions,
            ),
            _action(
                "redteam",
                "test_saas_api_key_lifecycle",
                ToolRisk.READ_ONLY,
                "Test SaaS API key rotation and scoping.",
                redteam.test_saas_api_key_lifecycle,
            ),
            _action(
                "redteam",
                "test_saas_webhook_trust",
                ToolRisk.READ_ONLY,
                "Test SaaS webhook authenticity verification.",
                redteam.test_saas_webhook_trust,
            ),
            _action(
                "redteam",
                "test_saas_tenant_config",
                ToolRisk.READ_ONLY,
                "Test SaaS tenant isolation configuration.",
                redteam.test_saas_tenant_config,
            ),
            _action(
                "redteam",
                "test_saas_vendor_posture",
                ToolRisk.READ_ONLY,
                "Test SaaS vendor security posture review.",
                redteam.test_saas_vendor_posture,
            ),
            _action(
                "redteam",
                "test_saas_data_sharing",
                ToolRisk.READ_ONLY,
                "Test SaaS data sharing controls.",
                redteam.test_saas_data_sharing,
            ),
            # Division 29 — Insider Threat and Privileged Misuse
            _action(
                "redteam",
                "test_privileged_activity",
                ToolRisk.PAPER_TRADING,
                "Test privileged activity logging.",
                redteam.test_privileged_activity,
                approval=True,
            ),
            _action(
                "redteam",
                "test_separation_of_duties",
                ToolRisk.PAPER_TRADING,
                "Test separation of duties enforcement.",
                redteam.test_separation_of_duties,
                approval=True,
            ),
            _action(
                "redteam",
                "test_sensitive_access",
                ToolRisk.PAPER_TRADING,
                "Test sensitive data access monitoring.",
                redteam.test_sensitive_access,
                approval=True,
            ),
            _action(
                "redteam",
                "test_audit_tampering",
                ToolRisk.PAPER_TRADING,
                "Test audit log tampering detection.",
                redteam.test_audit_tampering,
                approval=True,
            ),
            _action(
                "redteam",
                "test_dormant_accounts",
                ToolRisk.PAPER_TRADING,
                "Test dormant privileged account deactivation.",
                redteam.test_dormant_accounts,
                approval=True,
            ),
            _action(
                "redteam",
                "test_emergency_access",
                ToolRisk.PAPER_TRADING,
                "Test emergency access logging.",
                redteam.test_emergency_access,
                approval=True,
            ),
            # Division 31 — Digital Forensics and Incident Response
            _action(
                "redteam",
                "test_evidence_collection",
                ToolRisk.PAPER_TRADING,
                "Test evidence collection procedure.",
                redteam.test_evidence_collection,
                approval=True,
            ),
            _action(
                "redteam",
                "test_chain_of_custody",
                ToolRisk.PAPER_TRADING,
                "Test chain of custody integrity.",
                redteam.test_chain_of_custody,
                approval=True,
            ),
            _action(
                "redteam",
                "test_timeline_reconstruction",
                ToolRisk.PAPER_TRADING,
                "Test timeline reconstruction for incidents.",
                redteam.test_timeline_reconstruction,
                approval=True,
            ),
            _action(
                "redteam",
                "test_incident_triage",
                ToolRisk.PAPER_TRADING,
                "Test incident triage procedure.",
                redteam.test_incident_triage,
                approval=True,
            ),
            _action(
                "redteam",
                "test_log_preservation",
                ToolRisk.PAPER_TRADING,
                "Test log preservation during incidents.",
                redteam.test_log_preservation,
                approval=True,
            ),
            _action(
                "redteam",
                "test_incident_containment",
                ToolRisk.PAPER_TRADING,
                "Test incident containment effectiveness.",
                redteam.test_incident_containment,
                approval=True,
            ),
            # Division 33 — Business Continuity and Disaster Recovery
            _action(
                "redteam",
                "test_critical_services",
                ToolRisk.PAPER_TRADING,
                "Test critical service inventory.",
                redteam.test_critical_services,
                approval=True,
            ),
            _action(
                "redteam",
                "test_dependency_mapping",
                ToolRisk.PAPER_TRADING,
                "Test dependency mapping for recovery.",
                redteam.test_dependency_mapping,
                approval=True,
            ),
            _action(
                "redteam",
                "test_recovery_priorities",
                ToolRisk.PAPER_TRADING,
                "Test recovery priority definition.",
                redteam.test_recovery_priorities,
                approval=True,
            ),
            _action(
                "redteam",
                "test_failover",
                ToolRisk.PAPER_TRADING,
                "Test failover behavior.",
                redteam.test_failover,
                approval=True,
            ),
            _action(
                "redteam",
                "test_broker_recovery",
                ToolRisk.PAPER_TRADING,
                "Test broker connectivity recovery.",
                redteam.test_broker_recovery,
                approval=True,
            ),
            _action(
                "redteam",
                "test_queue_recovery",
                ToolRisk.PAPER_TRADING,
                "Test queue recovery after failure.",
                redteam.test_queue_recovery,
                approval=True,
            ),
            # Division 37 — Vulnerability Research and Responsible Disclosure
            _action(
                "redteam",
                "intake_vulnerability",
                ToolRisk.READ_ONLY,
                "Intake a vulnerability for research and tracking.",
                redteam.intake_vulnerability,
            ),
            _action(
                "redteam",
                "reproduce_vulnerability",
                ToolRisk.READ_ONLY,
                "Reproduce a vulnerability to confirm it is real.",
                redteam.reproduce_vulnerability,
            ),
            _action(
                "redteam",
                "assess_vuln_impact",
                ToolRisk.READ_ONLY,
                "Assess the impact of a vulnerability.",
                redteam.assess_vuln_impact,
            ),
            _action(
                "redteam",
                "validate_patch",
                ToolRisk.READ_ONLY,
                "Validate that a patch resolves the vulnerability.",
                redteam.validate_patch,
            ),
            _action(
                "redteam",
                "add_regression_test",
                ToolRisk.READ_ONLY,
                "Add a regression test for a fixed vulnerability.",
                redteam.add_regression_test,
            ),
            _action(
                "redteam",
                "track_disclosure",
                ToolRisk.READ_ONLY,
                "Track responsible disclosure timeline.",
                redteam.track_disclosure,
            ),
            # Division 38 — Geospatial, Camera and Connected-Sensor Privacy
            _action(
                "redteam",
                "test_camera_auth",
                ToolRisk.PAPER_TRADING,
                "Test camera integration access authorization.",
                redteam.test_camera_auth,
                approval=True,
            ),
            _action(
                "redteam",
                "test_stream_authentication",
                ToolRisk.PAPER_TRADING,
                "Test camera stream authentication.",
                redteam.test_stream_authentication,
                approval=True,
            ),
            _action(
                "redteam",
                "test_recording_retention",
                ToolRisk.PAPER_TRADING,
                "Test recording retention enforcement.",
                redteam.test_recording_retention,
                approval=True,
            ),
            _action(
                "redteam",
                "test_geolocation_leakage",
                ToolRisk.PAPER_TRADING,
                "Test for geolocation data leakage.",
                redteam.test_geolocation_leakage,
                approval=True,
            ),
            _action(
                "redteam",
                "test_camera_access_audit",
                ToolRisk.PAPER_TRADING,
                "Test camera access audit logging.",
                redteam.test_camera_access_audit,
                approval=True,
            ),
            _action(
                "redteam",
                "test_public_private_distinction",
                ToolRisk.PAPER_TRADING,
                "Test public/private source distinction enforcement.",
                redteam.test_public_private_distinction,
                approval=True,
            ),
            # Division 39 — Autonomous Security Research and Adversarial Reasoning
            _action(
                "redteam",
                "analyze_architecture",
                ToolRisk.READ_ONLY,
                "Analyze system architecture for adversarial reasoning.",
                redteam.analyze_architecture,
            ),
            _action(
                "redteam",
                "generate_hypotheses",
                ToolRisk.READ_ONLY,
                "Generate attack hypotheses from architecture analysis.",
                redteam.generate_hypotheses,
            ),
            _action(
                "redteam",
                "map_security_controls",
                ToolRisk.READ_ONLY,
                "Map security controls for adversarial reasoning.",
                redteam.map_security_controls,
            ),
            _action(
                "redteam",
                "correlate_evidence",
                ToolRisk.READ_ONLY,
                "Correlate evidence across hypotheses.",
                redteam.correlate_evidence,
            ),
            _action(
                "redteam",
                "evaluate_hypotheses",
                ToolRisk.READ_ONLY,
                "Evaluate competing hypotheses.",
                redteam.evaluate_hypotheses,
            ),
            _action(
                "redteam",
                "plan_adversarial_tests",
                ToolRisk.READ_ONLY,
                "Plan adversarial tests based on hypotheses.",
                redteam.plan_adversarial_tests,
            ),
            # Division 40 — Security Economics, Risk and Governance
            _action(
                "redteam", "quantify_risk", ToolRisk.READ_ONLY, "Quantify security risk score.", redteam.quantify_risk
            ),
            _action(
                "redteam",
                "assess_financial_exposure",
                ToolRisk.READ_ONLY,
                "Assess financial exposure from risks.",
                redteam.assess_financial_exposure,
            ),
            _action(
                "redteam",
                "prioritize_remediation",
                ToolRisk.READ_ONLY,
                "Prioritize remediation items by risk.",
                redteam.prioritize_remediation,
            ),
            _action(
                "redteam",
                "track_residual_risk",
                ToolRisk.READ_ONLY,
                "Track residual risk after remediation.",
                redteam.track_residual_risk,
            ),
            _action(
                "redteam",
                "review_risk_acceptance",
                ToolRisk.READ_ONLY,
                "Review formal risk acceptance decisions.",
                redteam.review_risk_acceptance,
            ),
            _action(
                "redteam",
                "generate_risk_trend",
                ToolRisk.READ_ONLY,
                "Generate security risk trend report.",
                redteam.generate_risk_trend,
            ),
            # Division 24 — Hardware, Firmware and Device Security
            _action(
                "redteam",
                "test_firmware_provenance",
                ToolRisk.PAPER_TRADING,
                "Test firmware provenance verification.",
                redteam.test_firmware_provenance,
                approval=True,
            ),
            _action(
                "redteam",
                "test_secure_boot",
                ToolRisk.PAPER_TRADING,
                "Test secure boot enforcement.",
                redteam.test_secure_boot,
                approval=True,
            ),
            _action(
                "redteam",
                "test_firmware_update",
                ToolRisk.PAPER_TRADING,
                "Test firmware update signature verification.",
                redteam.test_firmware_update,
                approval=True,
            ),
            _action(
                "redteam",
                "test_debug_interfaces",
                ToolRisk.PAPER_TRADING,
                "Test debug interface exposure.",
                redteam.test_debug_interfaces,
                approval=True,
            ),
            _action(
                "redteam",
                "test_device_credentials",
                ToolRisk.PAPER_TRADING,
                "Test device credential security.",
                redteam.test_device_credentials,
                approval=True,
            ),
            _action(
                "redteam",
                "test_device_lifecycle",
                ToolRisk.PAPER_TRADING,
                "Test device lifecycle management.",
                redteam.test_device_lifecycle,
                approval=True,
            ),
            # Division 25 — Wireless and Radio Security
            _action(
                "redteam",
                "test_wifi_config",
                ToolRisk.PAPER_TRADING,
                "Test Wi-Fi configuration security.",
                redteam.test_wifi_config,
                approval=True,
            ),
            _action(
                "redteam",
                "test_wireless_auth",
                ToolRisk.PAPER_TRADING,
                "Test wireless authentication strength.",
                redteam.test_wireless_auth,
                approval=True,
            ),
            _action(
                "redteam",
                "test_rogue_ap",
                ToolRisk.PAPER_TRADING,
                "Test rogue access point detection.",
                redteam.test_rogue_ap,
                approval=True,
            ),
            _action(
                "redteam",
                "test_wireless_segmentation",
                ToolRisk.PAPER_TRADING,
                "Test wireless segmentation.",
                redteam.test_wireless_segmentation,
                approval=True,
            ),
            _action(
                "redteam",
                "test_bluetooth_exposure",
                ToolRisk.PAPER_TRADING,
                "Test Bluetooth exposure.",
                redteam.test_bluetooth_exposure,
                approval=True,
            ),
            _action(
                "redteam",
                "test_guest_isolation",
                ToolRisk.PAPER_TRADING,
                "Test guest network isolation.",
                redteam.test_guest_isolation,
                approval=True,
            ),
            # Division 26 — Active Directory and Enterprise Identity
            _action(
                "redteam",
                "test_ad_config",
                ToolRisk.READ_ONLY,
                "Test Active Directory configuration.",
                redteam.test_ad_config,
            ),
            _action(
                "redteam",
                "test_ad_privileged_groups",
                ToolRisk.READ_ONLY,
                "Test Active Directory privileged group restrictions.",
                redteam.test_ad_privileged_groups,
            ),
            _action(
                "redteam",
                "test_ad_service_accounts",
                ToolRisk.READ_ONLY,
                "Test Active Directory service account management.",
                redteam.test_ad_service_accounts,
            ),
            _action(
                "redteam",
                "test_ad_group_policy",
                ToolRisk.READ_ONLY,
                "Test Active Directory group policy enforcement.",
                redteam.test_ad_group_policy,
            ),
            _action(
                "redteam",
                "test_ad_legacy_protocols",
                ToolRisk.READ_ONLY,
                "Test legacy protocol disabling.",
                redteam.test_ad_legacy_protocols,
            ),
            _action(
                "redteam",
                "test_ad_identity_lifecycle",
                ToolRisk.READ_ONLY,
                "Test Active Directory identity lifecycle management.",
                redteam.test_ad_identity_lifecycle,
            ),
            # Division 27 — OT and Industrial Security
            _action(
                "redteam",
                "test_ot_inventory",
                ToolRisk.PAPER_TRADING,
                "Test OT asset inventory.",
                redteam.test_ot_inventory,
                approval=True,
            ),
            _action(
                "redteam",
                "test_ot_segmentation",
                ToolRisk.PAPER_TRADING,
                "Test OT network segmentation.",
                redteam.test_ot_segmentation,
                approval=True,
            ),
            _action(
                "redteam",
                "test_ot_remote_access",
                ToolRisk.PAPER_TRADING,
                "Test OT remote access security.",
                redteam.test_ot_remote_access,
                approval=True,
            ),
            _action(
                "redteam",
                "test_ot_protocols",
                ToolRisk.PAPER_TRADING,
                "Test OT protocol security.",
                redteam.test_ot_protocols,
                approval=True,
            ),
            _action(
                "redteam",
                "test_ot_monitoring",
                ToolRisk.PAPER_TRADING,
                "Test OT monitoring coverage.",
                redteam.test_ot_monitoring,
                approval=True,
            ),
            _action(
                "redteam",
                "test_ot_change_control",
                ToolRisk.PAPER_TRADING,
                "Test OT change control.",
                redteam.test_ot_change_control,
                approval=True,
            ),
            # Division 30 — Physical Security and Facility Assurance
            _action(
                "redteam",
                "assess_physical_access",
                ToolRisk.READ_ONLY,
                "Assess physical access controls.",
                redteam.assess_physical_access,
            ),
            _action(
                "redteam",
                "assess_visitor_procedures",
                ToolRisk.READ_ONLY,
                "Assess visitor procedures.",
                redteam.assess_visitor_procedures,
            ),
            _action(
                "redteam",
                "assess_server_room",
                ToolRisk.READ_ONLY,
                "Assess server room access controls.",
                redteam.assess_server_room,
            ),
            _action(
                "redteam",
                "assess_media_handling",
                ToolRisk.READ_ONLY,
                "Assess media handling procedures.",
                redteam.assess_media_handling,
            ),
            _action(
                "redteam",
                "assess_asset_disposal",
                ToolRisk.READ_ONLY,
                "Assess asset disposal security.",
                redteam.assess_asset_disposal,
            ),
            _action(
                "redteam",
                "assess_physical_audit",
                ToolRisk.READ_ONLY,
                "Assess physical access audit completeness.",
                redteam.assess_physical_audit,
            ),
            # Master Spec §6.6 — Independent Challenge Engine
            _action(
                "redteam",
                "challenge_finding",
                ToolRisk.READ_ONLY,
                "Challenge a finding with independent adversarial review (§6.6).",
                redteam.challenge_finding,
            ),
            _action(
                "redteam",
                "challenge_all_findings",
                ToolRisk.READ_ONLY,
                "Challenge all open findings with independent review (§6.6).",
                redteam.challenge_all_findings,
            ),
            # Master Spec §12 — Security Test Scenario Library
            _action(
                "redteam",
                "list_scenarios",
                ToolRisk.READ_ONLY,
                "List all scenarios in the security test scenario library (§12).",
                redteam.list_scenarios,
            ),
            _action(
                "redteam",
                "get_scenario",
                ToolRisk.READ_ONLY,
                "Get a specific scenario from the library (§12).",
                redteam.get_scenario,
            ),
            _action(
                "redteam",
                "search_scenarios",
                ToolRisk.READ_ONLY,
                "Search scenarios in the library by query string (§12).",
                redteam.search_scenarios,
            ),
            # Master Spec §14 — Security observability and metrics
            _action(
                "redteam",
                "generate_security_metrics",
                ToolRisk.READ_ONLY,
                "Generate a security metrics report from actual records (§14).",
                redteam.generate_security_metrics,
            ),
            # Master Spec §16 — Framework and control mapping
            _action(
                "redteam",
                "generate_framework_mapping",
                ToolRisk.READ_ONLY,
                "Generate a framework mapping report across all supported frameworks (§16).",
                redteam.generate_framework_mapping,
            ),
            # Master Spec §15 — Durable data model records
            _action(
                "redteam",
                "register_identity",
                ToolRisk.READ_ONLY,
                "Register a durable identity record (§15).",
                redteam.register_identity,
            ),
            _action(
                "redteam",
                "create_remediation_task",
                ToolRisk.READ_ONLY,
                "Create a durable remediation task (§15).",
                redteam.create_remediation_task,
            ),
            _action(
                "redteam",
                "transition_remediation_task",
                ToolRisk.READ_ONLY,
                "Transition a remediation task status (§15).",
                redteam.transition_remediation_task,
            ),
            _action(
                "redteam",
                "record_verification",
                ToolRisk.READ_ONLY,
                "Record a durable verification record (§15).",
                redteam.record_verification,
            ),
            _action(
                "redteam",
                "register_regression_test",
                ToolRisk.READ_ONLY,
                "Register a durable regression test record (§15).",
                redteam.register_regression_test,
            ),
            _action(
                "redteam",
                "report_incident",
                ToolRisk.READ_ONLY,
                "Report a durable security incident (§15).",
                redteam.report_incident,
            ),
            _action(
                "redteam",
                "transition_incident",
                ToolRisk.READ_ONLY,
                "Transition an incident status (§15).",
                redteam.transition_incident,
            ),
            _action(
                "redteam",
                "create_risk_exception",
                ToolRisk.READ_ONLY,
                "Create a durable risk exception / acceptance record (§15).",
                redteam.create_risk_exception,
            ),
            _action(
                "redteam",
                "revoke_risk_exception",
                ToolRisk.READ_ONLY,
                "Revoke a risk exception (§15).",
                redteam.revoke_risk_exception,
            ),
            _action(
                "redteam",
                "get_data_model_records",
                ToolRisk.READ_ONLY,
                "Export all durable data model records (§15).",
                redteam.get_data_model_records,
            ),
            # Master Spec §19 — Acceptance gate verification
            _action(
                "redteam",
                "verify_acceptance_gates",
                ToolRisk.READ_ONLY,
                "Verify all 10 acceptance gates (A-J) against actual code state (§19).",
                redteam.verify_acceptance_gates,
            ),
        ),
        memory=(
            "attack-path graph",
            "evidence records",
            "campaign findings",
            "scope registry",
            "audit trail",
        ),
        awareness=(
            # Only what something actually watches. "threat intelligence" and
            # "remediation status" have no telemetry in this repository, so they
            # are listed in the awareness module's prose exemptions instead of
            # being declared here as though a watcher existed. Declaring them
            # here is how a department gets to claim it notices things it does
            # not notice.
            "detection gaps",
            "kill switch state",
        ),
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


def default_approval_store():
    """The durable approval store the tool bus uses in production.

    `core` does not construct stores; this is the composition point. It reads the
    same environment and clock the registry used before the injection, so
    behaviour is unchanged.
    """
    import time as _time

    from persistence.approval_store import DurableApprovalStore

    return DurableApprovalStore.from_env(clock=_time.time)


def permission_registry() -> ToolPermissionRegistry:
    """Built from the same table the bus registers from, so they cannot drift."""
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
        approval_store=default_approval_store(),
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
        handler = action.handler
        if handler is not None:
            bus.register(action.name, handler, allowed_actions={action.name})
    return bus


def running_departments() -> tuple[str, ...]:
    """The departments with a working loop for every action they declare."""
    return tuple(key for key, dept in DEPARTMENTS.items() if dept.state == "running")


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
    "all_actions",
    "running_departments",
    "build_tool_bus",
    "default_approval_store",
    "directory",
    "implemented_actions",
    "permission_registry",
]
