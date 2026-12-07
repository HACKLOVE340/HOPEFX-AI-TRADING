# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""AutoGen: a governed AgentSpec's tools as `autogen_core.tools.FunctionTool`."""

from __future__ import annotations

from typing import Any

from ai.frameworks._core import get_adapter
from ai.frameworks.governance import GovernedToolset


def autogen_tools_for(agent_id: str, *, bus: Any, operator: str, registry: Any = None) -> list[Any]:
    tools_mod = get_adapter("autogen").require("autogen_core.tools")
    toolset = GovernedToolset(agent_id, bus=bus, operator=operator, registry=registry)
    return [tools_mod.FunctionTool(t.as_function(), description=t.description, name=t.name) for t in toolset.tools]
