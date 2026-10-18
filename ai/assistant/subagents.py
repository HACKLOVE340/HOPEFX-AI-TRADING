# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Request-local lifetimes and budgets for temporary chat agents.

Execution stays in agent.loop and ToolBus; admission stays in jobs.lineage.
This module owns neither a scheduler nor a persistent agent registry.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import contextlib
import math
import threading
import time
from contextvars import ContextVar
from dataclasses import dataclass
from functools import wraps
from typing import Any

from ai.jobs.lineage import (
    DelegationBounds,
    DelegationLedger,
    DelegationRefused,
    Lineage,
)


class TurnBudget:
    """One atomic allowance for the parent and all of its children.

    Model calls are gateway requests, not provider attempts or tokens. The
    gateway still enforces the authenticated operator's monetary ceiling.
    """

    def __init__(self, *, timeout_s: float, max_models: int = 12, max_tools: int = 8):
        if not math.isfinite(timeout_s) or timeout_s <= 0:
            raise ValueError("a finite positive turn timeout is required")
        if any(type(n) is not int or n <= 0 for n in (max_models, max_tools)):
            raise ValueError("positive integer call limits are required")
        self.deadline = time.monotonic() + timeout_s
        self._models = max_models
        self._tools = max_tools
        self._closed = False
        self._lock = threading.RLock()

    def remaining(self) -> float:
        with self._lock:
            remaining = self.deadline - time.monotonic()
            if self._closed or remaining <= 0:
                raise TimeoutError("chat tree cancelled or deadline exhausted")
            return remaining

    def claim_model(self) -> None:
        with self._lock:
            self.remaining()
            if self._models <= 0:
                raise TimeoutError("chat tree model-call budget exhausted")
            self._models -= 1

    def claim_tool(self) -> None:
        with self._lock:
            self.remaining()
            if self._tools <= 0:
                raise TimeoutError("chat tree tool-call budget exhausted")
            self._tools -= 1

    def close(self) -> None:
        with self._lock:
            self._closed = True


@dataclass(frozen=True)
class ChatScope:
    tree: ChatTree
    agent: Any
    lineage: Lineage
    allowed: frozenset[str]


_CURRENT: ContextVar[ChatScope | None] = ContextVar("hopefx_chat_scope", default=None)


def current_scope() -> ChatScope | None:
    return _CURRENT.get()


@contextlib.contextmanager
def bound(scope: ChatScope):
    token = _CURRENT.set(scope)
    try:
        yield
    finally:
        _CURRENT.reset(token)


def claim_model() -> None:
    scope = current_scope()
    if scope is not None:
        scope.tree.budget.claim_model()


def check_active() -> None:
    """Recheck acceptance/dispatch after work that may have blocked the loop."""
    scope = current_scope()
    if scope is not None:
        scope.tree.budget.remaining()


def enforce_tool_scope(tool: str, operator: str, *, charge: bool = True) -> None:
    """Additional narrowing at ToolBus dispatch; never supplies a wider grant."""
    scope = current_scope()
    if scope is None:
        return
    if operator != scope.tree.caller.subject or tool not in scope.allowed:
        raise PermissionError("tool outside the bound chat scope")
    if charge:
        scope.tree.budget.claim_tool()
    else:
        scope.tree.budget.remaining()


class ChatTree:
    """At most three leaf children, all joining within the original turn."""

    def __init__(self, agent: Any, caller: Any, *, bus: Any, timeout_s: float):
        from ai.assistant.agentic import CHAT_TOOLS

        if getattr(agent, "operator", caller.subject) != caller.subject:
            raise PermissionError("chat model identity differs from the authenticated caller")
        self.caller = caller
        self.bus = bus
        self.loop = asyncio.get_running_loop()
        self.budget = TurnBudget(timeout_s=timeout_s)
        self.ledger = DelegationLedger(
            DelegationBounds(max_depth=1, max_fanout=3, max_descendants=3)
        )
        allowed = frozenset(
            tool.action
            for name, tool in CHAT_TOOLS.items()
            if name != "delegate" or callable(getattr(agent, "fork_for_task", None))
        )
        self.root = ChatScope(self, agent, self.ledger.open_root(), allowed)
        self._pending: set[concurrent.futures.Future] = set()
        self._lock = threading.RLock()

    def close(self) -> None:
        with self._lock:
            self.budget.close()
            for future in tuple(self._pending):
                future.cancel()

    async def _child(self, scope: ChatScope, goal: str) -> dict[str, Any]:
        from ai.assistant.agentic import converse_with_tools

        with bound(scope):
            answer, outcomes = await converse_with_tools(
                scope.agent,
                goal,
                (),
                self.caller,
                bus=self.bus,
                timeout_s=self.budget.remaining(),
                extra_context=(
                    "You are a temporary research assistant. Complete only the assigned task. "
                    "Return concise findings with sources and uncertainty to your parent. "
                    "You cannot create more agents or change the platform."
                ),
            )
        self.budget.remaining()
        if getattr(scope.agent, "last_error", None):
            return {"available": False, "status": "failed", "reason": "child model unavailable"}
        return {
            "available": True,
            "status": "completed",
            "root_id": scope.lineage.root_id,
            "parent_id": scope.lineage.parent_id,
            "child_id": scope.lineage.node_id,
            "answer": answer[:8000],
            "truncated": len(answer) > 8000,
            "tools": outcomes,
        }

    def delegate(self, parent: ChatScope, *, goal: str, tools: str) -> dict[str, Any]:
        """Synchronous bus handler bridge; only a root worker can create a child."""
        from ai.assistant.agentic import CHAT_TOOLS

        if parent.tree is not self or "assistant.delegate" not in parent.allowed:
            raise PermissionError("this agent has no delegation grant")
        if not isinstance(goal, str) or not goal.strip() or len(goal) > 2000:
            raise ValueError("child goal must contain 1-2000 characters")
        if not isinstance(tools, str) or len(tools) > 300:
            raise ValueError("child tools must be a bounded comma-separated list")
        names = {
            name.strip().removeprefix("assistant.") for name in tools.split(",") if name.strip()
        }
        if "delegate" in names or not names <= CHAT_TOOLS.keys():
            raise PermissionError("unknown or recursive child tool requested")
        allowed = frozenset(CHAT_TOOLS[name].action for name in names)
        if not allowed <= parent.allowed:
            raise PermissionError("child tools exceed the parent's grant")
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is self.loop:
            raise RuntimeError("delegation must run in the tool worker")
        with self._lock:
            remaining = self.budget.remaining()
            lineage = self.ledger.admit(parent.lineage, grant=0)
        # A provider's factory must not hold the lock needed by cancellation
        # on the event loop. Recheck before scheduling if it returns late.
        agent = parent.agent.fork_for_task(timeout_s=remaining)
        if agent is parent.agent or getattr(agent, "operator", None) != self.caller.subject:
            raise PermissionError("child factory did not preserve isolated user scope")
        child = ChatScope(self, agent, lineage, allowed)
        with self._lock:
            self.budget.remaining()
            future = asyncio.run_coroutine_threadsafe(self._child(child, goal.strip()), self.loop)
            self._pending.add(future)
        try:
            return future.result(timeout=self.budget.remaining())
        finally:
            future.cancel()
            with self._lock:
                self._pending.discard(future)


def scoped_turn(function):
    """Bind once at the root; children inherit the existing absolute budget."""

    @wraps(function)
    async def wrapped(agent, message, images, caller, **kwargs):
        scope = current_scope()
        owner = scope is None
        if owner:
            tree = ChatTree(
                agent, caller, bus=kwargs.get("bus"), timeout_s=kwargs.get("timeout_s", 85.0)
            )
            scope = tree.root
        elif scope.agent is not agent or scope.tree.caller is not caller:
            raise PermissionError("chat scope cannot be rebound to another session")
        try:
            with bound(scope):
                kwargs["timeout_s"] = min(
                    kwargs.get("timeout_s", 85.0), scope.tree.budget.remaining()
                )
                result = await asyncio.wait_for(
                    function(agent, message, images, caller, **kwargs), timeout=kwargs["timeout_s"]
                )
                check_active()
                return result
        finally:
            if owner:
                scope.tree.close()

    return wrapped


def delegate(*, operator: str, goal: str = "", tools: str = "") -> dict[str, Any]:
    """Registered read-only tool; absent or mismatched request context refuses."""
    from ai.assistant.caller import current

    scope, caller = current_scope(), current()
    if scope is None or caller is not scope.tree.caller or caller.subject != operator:
        return {"available": False, "status": "refused", "reason": "bound chat user scope required"}
    try:
        return scope.tree.delegate(scope, goal=goal, tools=tools)
    except (PermissionError, ValueError, DelegationRefused):
        return {
            "available": False,
            "status": "refused",
            "reason": "child task or delegation grant refused",
        }
    except (TimeoutError, concurrent.futures.CancelledError):
        return {
            "available": False,
            "status": "cancelled",
            "reason": "child cancelled or shared budget exhausted",
        }
    except Exception:  # noqa: BLE001 -- isolate child/provider failures without exposing payloads
        # Do not expose vendor errors, credentials or private prompts to a parent.
        return {"available": False, "status": "failed", "reason": "child agent failed"}
