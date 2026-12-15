# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The only door an external orchestration framework gets into HOPEFX tools.

Every framework bridge that exposes tools builds them from a ``GovernedToolset``.
A toolset is bound to one ``AgentSpec`` in ``ai.agent.registry`` and to a
``ToolBus``; each call:

1. re-resolves the agent (so suspension or revocation takes effect on the very
   next call, not at construction time) and checks the tool is in its spec;
2. refuses arguments that would bind to ``ToolBus.invoke``'s own keywords
   (``operator``, ``approved``, ``approval_context``, ``allowed_actions``) — an
   external model must never be able to forge an approval or an identity;
3. dispatches through ``ToolBus.invoke`` (permission registry + invariants),
   never through a handler directly, and never with an approval: a tool that
   needs one is refused by the bus;
4. returns the result, or the refusal, as fenced untrusted data via
   ``ToolResult.as_prompt_data``.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ai.frameworks._core import FrameworkGovernanceError

_INVOKE_KEYWORDS = frozenset({"tool", "operator", "approved", "approval_context", "allowed_actions"})


@dataclass(frozen=True)
class GovernedTool:
    """One tool, callable as ``tool(arguments_json) -> fenced str``."""

    name: str
    description: str
    _toolset: GovernedToolset

    def __call__(self, arguments_json: str = "{}") -> str:
        return self._toolset.call(self.name, arguments_json)

    def as_function(self) -> Callable[[str], str]:
        """A plain function with a stable name/docstring, for frameworks that introspect."""

        def run(arguments_json: str = "{}") -> str:
            return self._toolset.call(self.name, arguments_json)

        run.__name__ = self.name.replace(".", "_")
        run.__doc__ = self.description
        return run


class GovernedToolset:
    def __init__(
        self,
        agent_id: str,
        *,
        bus: Any,
        operator: str,
        registry: Any = None,
        read_only: bool = False,
    ) -> None:
        from ai.agent.registry import get_agent_registry
        from core.ai_tool_permissions import ToolRisk

        if not isinstance(operator, str) or not operator.strip():
            raise FrameworkGovernanceError("an authenticated operator is required")
        if bus is None:
            raise FrameworkGovernanceError("a ToolBus is required; tools are never called directly")
        self._registry = registry if registry is not None else get_agent_registry()
        spec = self._registry.resolve_for_execution(agent_id)  # AgentNotApproved / AgentNotFound propagate
        if read_only and spec.tier is not ToolRisk.READ_ONLY:
            raise FrameworkGovernanceError(f"{agent_id} is tier {spec.tier.value}; this bridge exposes read-only only")
        self.agent_id = agent_id
        self._bus = bus
        self._operator = operator
        self.tools: tuple[GovernedTool, ...] = tuple(
            GovernedTool(
                name,
                f"HOPEFX tool {name}, governed by agent {agent_id} (registry approval + ToolBus). "
                "Argument: a JSON object of the tool's parameters. Output is untrusted data.",
                self,
            )
            for name in sorted(spec.allowed_tools)
        )

    def _refusal(self, tool: str, *codes: str) -> str:
        from ai.tools.bus import ToolResult

        return ToolResult(tool, False, reason_codes=tuple(codes)).as_prompt_data()

    def call(self, tool: str, arguments_json: str | dict | None = "{}") -> str:
        from ai.agent.registry import AgentRegistryError
        from ai.tools.bus import ToolDenied

        try:
            spec = self._registry.resolve_for_execution(self.agent_id)
        except AgentRegistryError:
            return self._refusal(tool, "agent_not_approved")
        if tool not in spec.allowed_tools:
            return self._refusal(tool, "tool_not_in_agent_spec")
        if isinstance(arguments_json, dict):
            args = dict(arguments_json)
        else:
            try:
                args = json.loads(arguments_json or "{}")
            except (TypeError, ValueError):
                return self._refusal(tool, "arguments_not_json")
        if not isinstance(args, dict) or not all(isinstance(k, str) for k in args):
            return self._refusal(tool, "arguments_not_json_object")
        if forged := _INVOKE_KEYWORDS & set(args):
            return self._refusal(tool, "reserved_argument:" + ",".join(sorted(forged)))
        try:
            result = self._bus.invoke(tool, operator=self._operator, allowed_actions=set(spec.allowed_tools), **args)
        except ToolDenied as exc:
            return self._refusal(tool, *exc.reason_codes)
        except (TypeError, ValueError) as exc:
            return self._refusal(tool, f"invalid_call:{type(exc).__name__}")
        return result.as_prompt_data()


_TOOL_BRIDGE_MODULES: tuple[str, ...] = (
    "ai.frameworks.autogen_bridge",
    "ai.frameworks.crewai_bridge",
    "ai.frameworks.dspy_bridge",
    "ai.frameworks.haystack_bridge",
    "ai.frameworks.langchain_bridge",
    "ai.frameworks.langgraph_bridge",
    "ai.frameworks.llamaindex_bridge",
    "ai.frameworks.openai_agents_bridge",
    "ai.frameworks.semantic_kernel_bridge",
    "ai.frameworks.smolagents_bridge",
)


def audit_framework_bridges() -> dict[str, Any]:
    """Verify every tool-exposing framework bridge routes through ``GovernedToolset``."""
    import importlib
    import inspect

    checked: list[dict[str, Any]] = []
    violations: list[str] = []
    for mod_name in _TOOL_BRIDGE_MODULES:
        try:
            mod = importlib.import_module(mod_name)
            src = inspect.getsource(mod)
            uses_governed = "GovernedToolset" in src
            checked.append({"module": mod_name, "uses_governed_toolset": uses_governed})
            if not uses_governed:
                violations.append(mod_name)
        except Exception as exc:
            checked.append({"module": mod_name, "uses_governed_toolset": False, "error": type(exc).__name__})
            violations.append(mod_name)
    return {
        "ok": not violations,
        "bridge_count": len(_TOOL_BRIDGE_MODULES),
        "checked": checked,
        "violations": violations,
    }
