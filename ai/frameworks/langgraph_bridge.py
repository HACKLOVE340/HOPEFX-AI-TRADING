# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""LangGraph: a graph whose tool node executes through a governed AgentSpec.

The node reads `state["tool_calls"]` (a list of `{"name": ..., "arguments": {...}}`)
and appends fenced results to `state["tool_results"]`. Every call goes through
`GovernedToolset.call`, so the graph cannot reach a tool the approved spec does
not list, and cannot approve anything.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ai.frameworks._core import get_adapter
from ai.frameworks.governance import GovernedToolset


def governed_tool_node(toolset: GovernedToolset) -> Callable[[dict], dict]:
    def node(state: dict) -> dict:
        results = list(state.get("tool_results", []))
        for call in state.get("tool_calls", []) or []:
            name = str(call.get("name", "")) if isinstance(call, dict) else ""
            args = call.get("arguments", {}) if isinstance(call, dict) else {}
            results.append({"name": name, "result": toolset.call(name, args if isinstance(args, dict) else "x")})
        return {**state, "tool_calls": [], "tool_results": results}

    return node


def build_governed_graph(agent_id: str, *, bus: Any, operator: str, registry: Any = None) -> Any:
    graph_mod = get_adapter("langgraph").require("langgraph.graph")
    toolset = GovernedToolset(agent_id, bus=bus, operator=operator, registry=registry)
    graph = graph_mod.StateGraph(dict)
    graph.add_node("hopefx_tools", governed_tool_node(toolset))
    graph.set_entry_point("hopefx_tools")
    graph.set_finish_point("hopefx_tools")
    return graph.compile()
