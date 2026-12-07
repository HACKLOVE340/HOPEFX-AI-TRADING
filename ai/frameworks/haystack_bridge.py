# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Haystack: HOPEFX read-only tools as `haystack.tools.Tool` objects (governed)."""

from __future__ import annotations

from typing import Any

from ai.frameworks._core import get_adapter
from ai.frameworks.governance import GovernedToolset

_PARAMETERS = {
    "type": "object",
    "properties": {"arguments_json": {"type": "string", "description": "JSON object of tool parameters"}},
}


def as_haystack_tools(toolset: GovernedToolset) -> list[Any]:
    tools_mod = get_adapter("haystack").require("haystack.tools")
    return [
        tools_mod.Tool(name=t.name, description=t.description, parameters=dict(_PARAMETERS), function=t.as_function())
        for t in toolset.tools
    ]


def haystack_tools_for(agent_id: str, *, bus: Any, operator: str, registry: Any = None) -> list[Any]:
    return as_haystack_tools(GovernedToolset(agent_id, bus=bus, operator=operator, registry=registry, read_only=True))
