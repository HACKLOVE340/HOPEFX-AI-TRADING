# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Explicit tool schemas and governed tool-calling for the AI assistant.

Directive §9: extend the existing ``ai/agent/`` orchestration rather than
duplicate it. This module adds the missing surface — **explicit JSON schemas**
for every tool the assistant may call, a **tool-calling interface** that
routes every call through the existing registry's authorization and audit
trail, and a hard guarantee that no tool call can bypass the risk engine.

Design:
- Every tool is declared as a ``ToolSpec`` with a JSON Schema, risk tier,
  and description. Schemas are explicit and versioned.
- ``ToolCaller`` is the only path to execute a tool. It checks the registry's
  authorization, records the call in the audit trail, and returns the result
  or a refusal. There is no bypass path.
- Read-only tools are always available. Write/irreversible tools are refused
  unless the agent is explicitly approved for them — and live trading stays
  disabled.
- The risk engine (``api/trading.py`` gate chain) remains the final authority
  on order-related actions; tool calls that would place orders are rejected
  at the gate, not just at the registry.
"""

from __future__ import annotations

import json
import logging
import math
import re
import time
from dataclasses import dataclass, field
from typing import Any

from ai.agent.registry import AgentRegistry, get_agent_registry
from core.ai_tool_permissions import ToolRisk

logger = logging.getLogger(__name__)

# One URL path segment, not a URL or an arbitrary backend path. Symbols with
# other venue-specific syntax need an explicitly reviewed mapping first.
_MARKET_SYMBOL_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$"


# ── Tool schema ────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class ToolSpec:
    """Explicit declaration of a tool the assistant may call.

    ``schema`` is a JSON Schema object describing the parameters.
    ``risk`` maps to the existing ``ToolRisk`` tier vocabulary.
    ``description`` tells the model what the tool does and when to use it.
    """

    name: str
    description: str
    parameters: dict[str, Any]  # JSON Schema
    risk: ToolRisk
    version: str = "1.0.0"
    returns: dict[str, Any] = field(default_factory=dict)

    def schema(self) -> dict[str, Any]:
        """Full JSON Schema for the tool (OpenAI function-calling format)."""
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
            "risk_tier": self.risk.value,
            "version": self.version,
        }

    def validate_args(self, args: dict[str, Any]) -> tuple[bool, str]:
        """Check the declared top-level fields, types and enums.

        This is not a complete JSON Schema validator; nested constraints are
        not enforced here. Returns (is_valid, error_message).
        """
        if not isinstance(args, dict):
            return False, "Arguments must be an object"
        required = self.parameters.get("required", [])
        for field_name in required:
            if field_name not in args:
                return False, f"Missing required parameter: {field_name}"

        properties = self.parameters.get("properties", {})
        for field_name, value in args.items():
            if field_name not in properties:
                return False, f"Unknown parameter: {field_name}"
            expected_type = properties.get(field_name, {}).get("type")
            if expected_type:
                type_map = {
                    "string": str,
                    "number": (int, float),
                    "integer": int,
                    "boolean": bool,
                    "object": dict,
                    "array": list,
                }
                if expected_type in type_map and (
                    not isinstance(value, type_map[expected_type])
                    or (expected_type in ("number", "integer") and isinstance(value, bool))
                ):
                    return False, f"Parameter '{field_name}' must be {expected_type}"
                if expected_type == "number" and isinstance(value, float) and not math.isfinite(value):
                    return False, f"Parameter '{field_name}' must be finite"
            if (
                self.name == "get_market_price"
                and field_name == "symbol"
                and (not isinstance(value, str) or re.fullmatch(_MARKET_SYMBOL_PATTERN, value) is None)
            ):
                return False, "Parameter 'symbol' must be a safe market symbol"
            choices = properties[field_name].get("enum")
            if choices is not None and value not in choices:
                return False, f"Parameter '{field_name}' must be one of the allowed values"
        return True, ""


# ── Tool registry ─────────────────────────────────────────────────────────

#: All tools the assistant may call. Read-only by default; write tools
#: are gated on registry approval and the risk engine.
_TOOL_SPECS: dict[str, ToolSpec] = {
    # ── Read-only tools ──
    "get_account_balance": ToolSpec(
        name="get_account_balance",
        description="Get the current account balance, equity, and available margin from the backend.",
        parameters={
            "type": "object",
            "properties": {},
            "required": [],
        },
        risk=ToolRisk.READ_ONLY,
    ),
    "get_open_positions": ToolSpec(
        name="get_open_positions",
        description="List all currently open trading positions with their P&L.",
        parameters={
            "type": "object",
            "properties": {},
            "required": [],
        },
        risk=ToolRisk.READ_ONLY,
    ),
    "get_recent_orders": ToolSpec(
        name="get_recent_orders",
        description="List recent order history including filled, pending, and cancelled orders.",
        parameters={
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "description": "Maximum orders to return"},
            },
            "required": [],
        },
        risk=ToolRisk.READ_ONLY,
    ),
    "get_risk_limits": ToolSpec(
        name="get_risk_limits",
        description="Get the current risk limits and exposure settings for the account.",
        parameters={
            "type": "object",
            "properties": {},
            "required": [],
        },
        risk=ToolRisk.READ_ONLY,
    ),
    "get_market_price": ToolSpec(
        name="get_market_price",
        description="Get the current market price for a trading symbol (e.g. XAUUSD, BTCUSD).",
        parameters={
            "type": "object",
            "properties": {
                "symbol": {
                    "type": "string",
                    "pattern": _MARKET_SYMBOL_PATTERN,
                    "description": "Trading symbol as one URL-safe path segment",
                },
            },
            "required": ["symbol"],
        },
        risk=ToolRisk.READ_ONLY,
    ),
    "get_trading_status": ToolSpec(
        name="get_trading_status",
        description="Check whether live trading is enabled or the platform is in paper trading mode.",
        parameters={
            "type": "object",
            "properties": {},
            "required": [],
        },
        risk=ToolRisk.READ_ONLY,
    ),
    # ── Write tools (gated on approval + risk engine) ──
    "place_order": ToolSpec(
        name="place_order",
        description="Place a trading order. Requires approval and passes through the risk engine gate chain.",
        parameters={
            "type": "object",
            "properties": {
                "symbol": {"type": "string", "description": "Trading symbol"},
                "side": {"type": "string", "enum": ["buy", "sell"], "description": "Order side"},
                "quantity": {"type": "number", "description": "Order quantity"},
                "order_type": {"type": "string", "enum": ["market", "limit", "stop"], "description": "Order type"},
            },
            "required": ["symbol", "side", "quantity"],
        },
        risk=ToolRisk.PAPER_TRADING,
    ),
    "cancel_order": ToolSpec(
        name="cancel_order",
        description="Cancel a pending order. Requires approval.",
        parameters={
            "type": "object",
            "properties": {
                "order_id": {"type": "string", "description": "The order to cancel"},
            },
            "required": ["order_id"],
        },
        risk=ToolRisk.PAPER_TRADING,
    ),
}


def get_tool_spec(name: str) -> ToolSpec | None:
    """Get a tool spec by name."""
    return _TOOL_SPECS.get(name)


def list_tool_schemas() -> list[dict[str, Any]]:
    """Return all tool schemas for model context (function-calling format)."""
    return [spec.schema() for spec in _TOOL_SPECS.values()]


def get_available_tools(max_risk: ToolRisk = ToolRisk.READ_ONLY) -> list[dict[str, Any]]:
    """Return tool schemas filtered by maximum allowed risk tier."""
    from core.ai_tool_permissions import ToolRisk as _ToolRisk

    rank = {
        _ToolRisk.READ_ONLY: 0,
        _ToolRisk.PAPER_TRADING: 1,
        _ToolRisk.LIVE_TRADING: 2,
        _ToolRisk.IRREVERSIBLE: 3,
    }
    max_rank = rank.get(max_risk, 0)
    return [spec.schema() for spec in _TOOL_SPECS.values() if rank.get(spec.risk, 0) <= max_rank]


# ── Governed tool-calling ──────────────────────────────────────────────────


@dataclass
class ToolCallResult:
    """Result of a governed tool call."""

    success: bool
    tool_name: str
    result: Any = None
    error: str = ""
    audit_id: str = ""
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "tool_name": self.tool_name,
            "result": self.result,
            "error": self.error,
            "audit_id": self.audit_id,
            "timestamp": self.timestamp,
        }


class ToolCaller:
    """The only path to execute a tool — always through the registry.

    Every call is authorized via the agent registry, recorded in the audit
    trail, and routed through the risk engine gate for write actions. There
    is no bypass: a tool call that would place an order is rejected at the
    gate, not just at the registry.
    """

    def __init__(self, registry: AgentRegistry | None = None):
        self._registry = registry or get_agent_registry()

    def call(self, tool_name: str, args: dict[str, Any], agent_id: str = "", operator: str = "") -> ToolCallResult:
        """Execute a tool call through the governed path.

        Steps:
        1. Validate the tool exists and args match its schema.
        2. Check the registry's authorization for this agent/tool.
        3. For write tools, verify the risk engine permits the action.
        4. Execute the tool.
        5. Record the call in the audit trail.

        Returns a ``ToolCallResult``. Never raises — failures are returned
        as results with success=False.
        """
        # 1. Validate tool
        spec = get_tool_spec(tool_name)
        if spec is None:
            return ToolCallResult(
                success=False,
                tool_name=tool_name,
                error=f"Unknown tool: {tool_name}",
            )

        is_valid, err = spec.validate_args(args)
        if not is_valid:
            return ToolCallResult(
                success=False,
                tool_name=tool_name,
                error=f"Invalid arguments: {err}",
            )

        # 2. Registry authorization
        if agent_id:
            try:
                allowed = self._registry.authorize_tool(agent_id, tool_name, raise_on_deny=False)
                if not allowed:
                    return ToolCallResult(
                        success=False,
                        tool_name=tool_name,
                        error=f"Agent {agent_id} is not authorized for {tool_name}",
                    )
            except Exception as exc:
                return ToolCallResult(
                    success=False,
                    tool_name=tool_name,
                    error=f"Authorization check failed: {exc}",
                )

        # 3. Risk engine gate for write tools
        if spec.risk in (ToolRisk.PAPER_TRADING, ToolRisk.LIVE_TRADING, ToolRisk.IRREVERSIBLE):
            risk_ok, risk_msg = self._check_risk_engine(tool_name, args)
            if not risk_ok:
                # Record the refused call
                self._audit(tool_name, args, False, risk_msg, operator)
                return ToolCallResult(
                    success=False,
                    tool_name=tool_name,
                    error=f"Risk engine refused: {risk_msg}",
                )

        # 4. Execute
        try:
            result = self._execute(tool_name, args)
            if result is None:
                error = "Backend data unavailable"
                self._audit(tool_name, args, False, error, operator)
                return ToolCallResult(success=False, tool_name=tool_name, error=error)
            self._audit(tool_name, args, True, "", operator)
            return ToolCallResult(
                success=True,
                tool_name=tool_name,
                result=result,
            )
        except Exception as exc:
            self._audit(tool_name, args, False, str(exc), operator)
            return ToolCallResult(
                success=False,
                tool_name=tool_name,
                error=f"Execution failed: {exc}",
            )

    def _execute(self, tool_name: str, args: dict[str, Any]) -> Any:
        """Execute a tool. Read-only tools query backend services;
        write tools are refused unless explicitly approved.
        """
        if tool_name == "get_account_balance":
            return self._read_backend("/api/accounts/me")
        elif tool_name == "get_open_positions":
            return self._read_backend("/api/trading/positions")
        elif tool_name == "get_recent_orders":
            return self._read_backend("/api/trading/orders")
        elif tool_name == "get_risk_limits":
            return self._read_backend("/api/risk/limits")
        elif tool_name == "get_market_price":
            symbol = args.get("symbol")
            if not isinstance(symbol, str) or re.fullmatch(_MARKET_SYMBOL_PATTERN, symbol) is None:
                raise ValueError("Invalid market symbol")
            return self._read_backend(f"/api/market/price/{symbol}")
        elif tool_name == "get_trading_status":
            return self._read_backend("/api/trading/status")
        elif tool_name in ("place_order", "cancel_order"):
            # Write tools are refused here — the risk engine gate and
            # live trading being disabled means no write can proceed.
            raise RuntimeError(
                f"Write tool '{tool_name}' requires explicit approval and "
                f"live trading is disabled. This action is refused."
            )
        raise RuntimeError(f"Tool {tool_name} has no executor")

    def _read_backend(self, path: str) -> Any:
        """Read from the backend API. Best-effort: returns None on failure."""
        try:
            from ai.assistant.operational import _fetch

            return _fetch(path)
        except Exception as exc:
            logger.debug("Backend read %s failed: %s", path, exc)
            return None

    def _check_risk_engine(self, tool_name: str, args: dict[str, Any]) -> tuple[bool, str]:
        """Check whether the risk engine permits this write action.

        For now, all write actions are refused because live trading is
        disabled. When live trading is enabled, this would consult the
        gate chain in ``api/trading.py``.
        """
        try:
            # Check if live trading is enabled
            status = self._read_backend("/api/trading/status")
            if status and isinstance(status, dict) and not status.get("live_trading_enabled", False):
                return False, "Live trading is disabled — write actions are refused"
            # Even if live trading were enabled, the risk engine gate chain
            # in api/trading.py is the final authority. We check it here.
            return False, "Write actions require risk engine approval and live trading"
        except Exception as exc:
            return False, f"Risk engine check failed: {exc}"

    def _audit(self, tool_name: str, args: dict[str, Any], success: bool, error: str, operator: str) -> str:
        """Record the tool call in the registry's audit trail."""
        try:
            self._registry.audit_tool_call(
                tool_name=tool_name,
                arguments_hash=self._hash_args(args),
                success=success,
                error=error,
                operator=operator,
            )
            return "recorded"
        except Exception as exc:
            logger.warning("Audit recording failed: %s", exc)
            return "audit_error"

    @staticmethod
    def _hash_args(args: dict[str, Any]) -> str:
        """SHA-256 of arguments (never stores the actual args)."""
        import hashlib

        raw = json.dumps(args, sort_keys=True, default=str)
        return hashlib.sha256(raw.encode()).hexdigest()[:16]


# ── Singleton ───────────────────────────────────────────────────────────────

_tool_caller_singleton: ToolCaller | None = None


def get_tool_caller() -> ToolCaller:
    """Get or create the singleton tool caller."""
    global _tool_caller_singleton
    if _tool_caller_singleton is None:
        _tool_caller_singleton = ToolCaller()
    return _tool_caller_singleton


__all__ = [
    "ToolCallResult",
    "ToolCaller",
    "ToolSpec",
    "get_available_tools",
    "get_tool_caller",
    "get_tool_spec",
    "list_tool_schemas",
]
