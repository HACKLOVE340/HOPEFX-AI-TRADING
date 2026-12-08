# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The chat orchestrator as an approved `AgentSpec` (audit WP-13).

Until this module, `ai.assistant.agentic` called `run_loop` with no
``agent_id``, so the registry's governance (approval before planning, tool
authorisation per spec, the spec's own budget and timeout) never ran for the
one agent that runs in production. The registry started empty by design.

`ensure_chat_agent` registers the chat orchestrator with:

* an owner (``platform:assistant``) and an approver
  (``platform:agent-governance``) that differ, so the registry's
  separation-of-duties check is exercised rather than bypassed;
* READ-ONLY tools only — exactly the `ai.assistant.agentic.CHAT_TOOLS` and `CARD_TOOLS`
  actions. Registration refuses (and nothing is approved) if any of them is
  not READ_ONLY in the department action table, because the tier ceiling is
  READ_ONLY;
* a budget equal to the chat loop's own tool-call ceiling.

It is idempotent and safe to call from startup and from the chat path. An agent
that an operator has SUSPENDED or REVOKED is left as it is: re-approving it
here would undo a human decision, so the chat loop then refuses tools.
"""

from __future__ import annotations

import logging
import threading

from ai.agent.registry import (
    AgentRegistry,
    AgentSpec,
    AgentStatus,
    MemoryPolicy,
    get_agent_registry,
)
from core.ai_tool_permissions import ToolRisk

logger = logging.getLogger(__name__)

CHAT_AGENT_ID = "hopefx.assistant.chat"
#: "2" (2026-12-08): widened with the card-only read lookups in
#: ``agentic.CARD_TOOLS`` (model_health). Still READ_ONLY only. The approver is the
#: code-level governance identity, so this widening is an owner-visible decision.
CHAT_AGENT_VERSION = "2"
CHAT_AGENT_OWNER = "platform:assistant"
CHAT_AGENT_APPROVER = "platform:agent-governance"

_lock = threading.Lock()


def chat_tools() -> frozenset[str]:
    from ai.assistant.agentic import CARD_TOOLS, CHAT_TOOLS

    # The model is offered CHAT_TOOLS only; CARD_TOOLS are run by the card
    # selector under this same spec and are never in the model's protocol.
    return frozenset(tool.action for tool in (*CHAT_TOOLS.values(), *CARD_TOOLS.values()))


def chat_agent_spec() -> AgentSpec:
    from ai.assistant.agentic import MAX_TOOL_CALLS

    return AgentSpec(
        agent_id=CHAT_AGENT_ID,
        purpose="Answer a signed-in user's chat turn, looking things up with read-only tools.",
        owner=CHAT_AGENT_OWNER,
        model_route="gateway:reasoning",
        allowed_tools=chat_tools(),
        tier=ToolRisk.READ_ONLY,
        max_budget=float(MAX_TOOL_CALLS),
        # The route's own CHAT_TIMEOUT_S bounds the turn; this is a ceiling
        # above it, so the stricter of the two still wins inside run_loop.
        timeout_seconds=600.0,
        memory_policy=MemoryPolicy.SESSION,
        stop_condition="final answer, or the tool-call budget is spent",
        version=CHAT_AGENT_VERSION,
    )


def ensure_chat_agent(registry: AgentRegistry | None = None) -> str:
    """Register and approve the chat orchestrator once; return its agent id."""
    registry = get_agent_registry() if registry is None else registry
    with _lock:
        try:
            current = registry.status(CHAT_AGENT_ID)
        except KeyError:
            current = None
        if current is None:
            registry.register(chat_agent_spec())
            registry.approve(CHAT_AGENT_ID, CHAT_AGENT_APPROVER)
            logger.info("agent registry: %s registered and approved (read-only tools)", CHAT_AGENT_ID)
        elif current is AgentStatus.REGISTERED:
            registry.approve(CHAT_AGENT_ID, CHAT_AGENT_APPROVER)
    return CHAT_AGENT_ID


__all__ = [
    "CHAT_AGENT_APPROVER",
    "CHAT_AGENT_ID",
    "CHAT_AGENT_OWNER",
    "chat_agent_spec",
    "chat_tools",
    "ensure_chat_agent",
]
