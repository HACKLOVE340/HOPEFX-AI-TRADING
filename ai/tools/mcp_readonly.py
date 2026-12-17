"""Read-only Model Context Protocol surface over the AI Core tool bus.

Reference: OpenBB ships an MCP layer (Apache-2.0, pinned in
`docs/ai/research/REFERENCE_REPOSITORIES_2026-10-18.md`). This module
re-implements the MCP wire shape (JSON-RPC 2.0 with `initialize`, `tools/list`
and `tools/call`) in-house. No OpenBB code is copied.

Scope is deliberately narrow. A tool is listed and callable only when ALL hold:

* it is an implemented department action,
* its risk is ``ToolRisk.READ_ONLY``,
* it does not require approval, and
* its permission is enabled in the registry.

Every call still goes through ``ToolBus.invoke``, so the registry gate, the
invariant gate and the audit trail apply exactly as they do for in-process
callers. Money-path and approval-gated tools are never listed, so an MCP client
cannot place, cancel or propose an order through this surface.

Argument names that would collide with ``ToolBus.invoke``'s own keyword
parameters are refused, because they would otherwise change how the gate runs
(for example ``approved`` would be read as the approval flag).
"""

from __future__ import annotations

import concurrent.futures
import inspect
import json
import logging
from collections.abc import Iterable
from typing import Any

from ai.tools.bus import ToolDenied, _RESERVED_CONTEXT_KEYS
from core.ai_tool_permissions import ToolRisk

logger = logging.getLogger(__name__)

PROTOCOL_VERSION = "2025-06-18"
SERVER_NAME = "hopefx-ai-core-readonly"
SERVER_VERSION = "1"
#: Maximum serialized characters returned for a single MCP tool call result.
MAX_RESULT_CHARS = 65_536
#: Default wall-clock wait bound for one synchronous MCP tool call.
#: Note: Python threads cannot forcibly terminate a blocked C/CPU call; on
#: timeout the caller receives an explicit isError response immediately while
#: the daemon-style worker finishes in the background without blocking exit.
DEFAULT_TOOL_TIMEOUT_S = 20.0

ERR_PARSE = -32700
ERR_INVALID_REQUEST = -32600
ERR_METHOD_NOT_FOUND = -32601
ERR_INVALID_PARAMS = -32602
ERR_INTERNAL = -32603

#: Names `ToolBus.invoke` takes as its own keyword parameters. Passing one as a
#: tool argument would be read by the bus, not the handler.
_INVOKE_KEYWORDS: frozenset[str] = (
    frozenset({"operator", "allowed_actions", "approved", "approval_context"}) | _RESERVED_CONTEXT_KEYS
)


def exposed_tools(actions: Iterable[Any], registry: Any) -> dict[str, Any]:
    """The tools this surface may list and call, keyed by name."""
    exposed: dict[str, Any] = {}
    for action in actions:
        if action.handler is None:
            continue
        if action.risk != ToolRisk.READ_ONLY or action.requires_approval:
            continue
        permission = registry.permission(action.name)
        if permission is None or not permission.enabled:
            continue
        exposed[action.name] = action
    return exposed


def input_schema(handler: Any) -> dict[str, Any]:
    """A JSON Schema built from the handler's parameter names.

    Types are not declared, because the handlers do not declare them. The schema
    says so rather than guessing. `operator` is supplied by the server, not the
    client, so it is omitted.
    """
    properties: dict[str, Any] = {}
    required: list[str] = []
    parameters: list[tuple[str, inspect.Parameter]]
    try:
        parameters = list(inspect.signature(handler).parameters.items())
    except (TypeError, ValueError):
        parameters = []
    for name, param in parameters:
        if name == "operator" or param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
            continue
        properties[name] = {"description": "Handler parameter; type not declared by the handler."}
        if param.default is inspect.Parameter.empty:
            required.append(name)
    schema: dict[str, Any] = {"type": "object", "properties": properties, "additionalProperties": False}
    if required:
        schema["required"] = required
    return schema


def _error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def _result(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _text(text: str, *, is_error: bool) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def handle_message(
    message: Any,
    *,
    bus: Any,
    tools: dict[str, Any],
    operator: str,
    timeout_s: float = DEFAULT_TOOL_TIMEOUT_S,
) -> dict[str, Any] | None:
    """Answer one JSON-RPC message. Returns None for a notification."""
    if isinstance(message, list):
        return _error(None, ERR_INVALID_REQUEST, "batch requests are not supported")
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
        return _error(None, ERR_INVALID_REQUEST, "invalid JSON-RPC request")

    is_notification = "id" not in message
    req_id = message.get("id")
    method = message["method"]
    params = message.get("params") or {}
    if not isinstance(params, dict):
        return None if is_notification else _error(req_id, ERR_INVALID_PARAMS, "params must be an object")

    if method == "notifications/initialized":
        return None
    if is_notification:
        return None

    if method == "initialize":
        return _result(
            req_id,
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            },
        )
    if method == "ping":
        return _result(req_id, {})
    if method == "tools/list":
        listed = [
            {
                "name": name,
                "description": action.summary,
                "inputSchema": input_schema(action.handler),
                "annotations": {"readOnlyHint": True, "destructiveHint": False},
            }
            for name, action in sorted(tools.items())
        ]
        return _result(req_id, {"tools": listed})
    if method == "tools/call":
        return _call(req_id, params, bus=bus, tools=tools, operator=operator, timeout_s=timeout_s)
    return _error(req_id, ERR_METHOD_NOT_FOUND, f"method not found: {method}")


def _call(
    req_id: Any,
    params: dict[str, Any],
    *,
    bus: Any,
    tools: dict[str, Any],
    operator: str,
    timeout_s: float = DEFAULT_TOOL_TIMEOUT_S,
) -> dict[str, Any]:
    name = params.get("name")
    arguments = params.get("arguments", {})
    if not isinstance(name, str) or name not in tools:
        return _error(req_id, ERR_INVALID_PARAMS, "unknown or unexposed tool")
    if not isinstance(arguments, dict) or not all(isinstance(k, str) for k in arguments):
        return _error(req_id, ERR_INVALID_PARAMS, "arguments must be an object with string keys")
    collided = sorted(k for k in arguments if k in _INVOKE_KEYWORDS)
    if collided:
        return _error(req_id, ERR_INVALID_PARAMS, f"reserved argument name: {collided[0]}")

    pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    future = pool.submit(bus.invoke, name, operator=operator, **arguments)
    try:
        outcome = future.result(timeout=timeout_s)
    except concurrent.futures.TimeoutError:
        future.cancel()
        pool.shutdown(wait=False, cancel_futures=True)
        logger.warning("mcp: tool %s timed out after %.1fs", name, timeout_s)
        return _result(req_id, _text(f"tool timed out after {timeout_s:.1f}s", is_error=True))
    except ToolDenied as exc:
        pool.shutdown(wait=False)
        return _result(req_id, _text("denied: " + ", ".join(exc.reason_codes), is_error=True))
    except Exception as exc:  # the handler's internals never reach the client
        pool.shutdown(wait=False)
        logger.warning("mcp: tool %s failed (%s)", name, type(exc).__name__)
        return _result(req_id, _text("tool failed", is_error=True))
    else:
        pool.shutdown(wait=False)

    try:
        body = json.dumps(outcome.value, default=str, sort_keys=True)
    except (TypeError, ValueError):
        body = str(outcome.value)
    if len(body) > MAX_RESULT_CHARS:
        body = (
            body[:MAX_RESULT_CHARS]
            + f"\n... [truncated: {len(body)} chars exceeded MAX_RESULT_CHARS={MAX_RESULT_CHARS}]"
        )
    return _result(req_id, _text(body, is_error=False))
