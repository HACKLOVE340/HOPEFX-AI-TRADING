# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""CrewAI: a governed AgentSpec's tools as CrewAI tools.

A crew gets exactly the tools the approved `AgentSpec` lists, each dispatched
through `ToolBus.invoke`. Building it for an unapproved agent raises.
"""

from __future__ import annotations

from typing import Any

from ai.frameworks._core import get_adapter
from ai.frameworks.governance import GovernedToolset


def crewai_tools_for(agent_id: str, *, bus: Any, operator: str, registry: Any = None) -> list[Any]:
    tools_mod = get_adapter("crewai").require("crewai.tools")
    toolset = GovernedToolset(agent_id, bus=bus, operator=operator, registry=registry)
    return [tools_mod.tool(t.name)(t.as_function()) for t in toolset.tools]
