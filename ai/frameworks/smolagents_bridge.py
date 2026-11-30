# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Hugging Face smolagents: a governed AgentSpec's tools as ``smolagents.Tool``s.

HF plan item 14. smolagents is Apache-2.0 (LICENSE read at the upstream repo
2026-11-30). Every tool goes through ``GovernedToolset`` — the agent is
re-resolved per call, arguments that would forge an approval or an identity are
refused, dispatch is ``ToolBus.invoke`` only, and output is fenced data.

``CodeAgent`` is refused: it runs model-written Python in this process, which is
outside the ToolBus boundary. Use a ``ToolCallingAgent`` with these tools.

Not one of the twenty section-3.16 crosswalk adapters, so it carries its own
``Adapter`` record and is not in ``ai.frameworks._core.ADAPTERS``. Optional
package, not installed here; tested with an injected fake module.
"""

from __future__ import annotations

from typing import Any

from ai.frameworks._core import Adapter, FrameworkGovernanceError
from ai.frameworks.governance import GovernedTool, GovernedToolset

ADAPTER = Adapter(
    "smolagents",
    "smolagents",
    "smolagents",
    "smolagents",
    "Governed AgentSpec tools as smolagents Tools (ToolCallingAgent only)",
    "",
    "ai/frameworks/smolagents_bridge.py",
)


def _tool_class(base: type, governed: GovernedTool) -> type:
    def forward(self: Any, arguments_json: str = "{}") -> str:
        return governed(arguments_json)

    return type(
        "GovernedSmolTool",
        (base,),
        {
            "name": governed.name.replace(".", "_"),
            "description": governed.description,
            "inputs": {"arguments_json": {"type": "string", "description": "JSON object of the tool's parameters"}},
            "output_type": "string",
            "forward": forward,
        },
    )


def smolagents_tools_for(agent_id: str, *, bus: Any, operator: str, registry: Any = None) -> list[Any]:
    smol = ADAPTER.require()
    toolset = GovernedToolset(agent_id, bus=bus, operator=operator, registry=registry)
    return [_tool_class(smol.Tool, t)() for t in toolset.tools]


def code_agent(*_a: Any, **_k: Any) -> Any:
    raise FrameworkGovernanceError(
        "smolagents CodeAgent executes model-written Python outside the ToolBus boundary; "
        "use ToolCallingAgent with smolagents_tools_for(...)"
    )
