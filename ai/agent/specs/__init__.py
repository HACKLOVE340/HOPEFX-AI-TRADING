# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Declared AgentSpecs for the agents the platform itself runs."""

from ai.agent.specs.chat import CHAT_AGENT_ID, chat_agent_spec, chat_tools, ensure_chat_agent
from ai.agent.specs.roster import (
    PRESENCE_ORCHESTRATOR_ID,
    ROSTER_APPROVER,
    ROSTER_VERSION,
    AgentRosterEntry,
    agents_for_department,
    agents_for_role,
    default_roster,
    departments_covered,
    ensure_default_agents,
    roster_by_id,
)

__all__ = [
    "CHAT_AGENT_ID",
    "PRESENCE_ORCHESTRATOR_ID",
    "ROSTER_APPROVER",
    "ROSTER_VERSION",
    "AgentRosterEntry",
    "agents_for_department",
    "agents_for_role",
    "chat_agent_spec",
    "chat_tools",
    "default_roster",
    "departments_covered",
    "ensure_chat_agent",
    "ensure_default_agents",
    "roster_by_id",
]
