# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""LangChain: HOPEFX read-only tools as LangChain `StructuredTool` objects.

Each tool's function is a `GovernedTool`, so a LangChain agent can only reach a
tool by going through registry approval and `ToolBus.invoke`; results are fenced.
"""

from __future__ import annotations

from typing import Any

from ai.frameworks._core import get_adapter
from ai.frameworks.governance import GovernedToolset


def as_langchain_tools(toolset: GovernedToolset) -> list[Any]:
    tools_mod = get_adapter("langchain").require("langchain_core.tools")
    return [
        tools_mod.StructuredTool.from_function(func=t.as_function(), name=t.name, description=t.description)
        for t in toolset.tools
    ]


def langchain_tools_for(agent_id: str, *, bus: Any, operator: str, registry: Any = None) -> list[Any]:
    """Read-only only: the toolset refuses an agent whose tier is not READ_ONLY."""
    return as_langchain_tools(GovernedToolset(agent_id, bus=bus, operator=operator, registry=registry, read_only=True))
