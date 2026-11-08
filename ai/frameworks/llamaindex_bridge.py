# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""LlamaIndex: HOPEFX read-only tools as LlamaIndex `FunctionTool` objects (governed)."""

from __future__ import annotations

from typing import Any

from ai.frameworks._core import get_adapter
from ai.frameworks.governance import GovernedToolset


def as_llamaindex_tools(toolset: GovernedToolset) -> list[Any]:
    tools_mod = get_adapter("llamaindex").require("llama_index.core.tools")
    return [
        tools_mod.FunctionTool.from_defaults(fn=t.as_function(), name=t.name, description=t.description)
        for t in toolset.tools
    ]


def llamaindex_tools_for(agent_id: str, *, bus: Any, operator: str, registry: Any = None) -> list[Any]:
    return as_llamaindex_tools(GovernedToolset(agent_id, bus=bus, operator=operator, registry=registry, read_only=True))
