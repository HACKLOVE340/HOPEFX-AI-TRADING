# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""DSPy: a governed AgentSpec's tools as `dspy.Tool` (e.g. for `dspy.ReAct`)."""

from __future__ import annotations

from typing import Any

from ai.frameworks._core import get_adapter
from ai.frameworks.governance import GovernedToolset


def dspy_tools_for(agent_id: str, *, bus: Any, operator: str, registry: Any = None) -> list[Any]:
    dspy = get_adapter("dspy").require()
    toolset = GovernedToolset(agent_id, bus=bus, operator=operator, registry=registry)
    return [dspy.Tool(t.as_function(), name=t.name, desc=t.description) for t in toolset.tools]
