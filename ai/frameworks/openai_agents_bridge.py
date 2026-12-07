# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""OpenAI Agents SDK: a governed AgentSpec's tools as `agents.function_tool`s.

Only the tool layer is bridged. Model calls the SDK makes are its own; HOPEFX
model traffic still goes through `ai/gateway`, so wire the SDK to a gateway
route rather than a vendor key if a model is attached.
"""

from __future__ import annotations

from typing import Any

from ai.frameworks._core import get_adapter
from ai.frameworks.governance import GovernedToolset


def agents_sdk_tools_for(agent_id: str, *, bus: Any, operator: str, registry: Any = None) -> list[Any]:
    agents = get_adapter("openai_agents").require()
    toolset = GovernedToolset(agent_id, bus=bus, operator=operator, registry=registry)
    return [
        agents.function_tool(
            t.as_function(), name_override=t.name.replace(".", "_"), description_override=t.description
        )
        for t in toolset.tools
    ]
