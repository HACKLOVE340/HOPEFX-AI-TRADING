# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Semantic Kernel: a governed AgentSpec's tools as kernel functions."""

from __future__ import annotations

from typing import Any

from ai.frameworks._core import get_adapter
from ai.frameworks.governance import GovernedToolset


def kernel_functions_for(agent_id: str, *, bus: Any, operator: str, registry: Any = None) -> list[Any]:
    fn_mod = get_adapter("semantic_kernel").require("semantic_kernel.functions")
    toolset = GovernedToolset(agent_id, bus=bus, operator=operator, registry=registry)
    return [
        fn_mod.kernel_function(name=t.name.replace(".", "_"), description=t.description)(t.as_function())
        for t in toolset.tools
    ]
