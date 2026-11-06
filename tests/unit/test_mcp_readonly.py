"""Tests for the read-only MCP surface (ai/tools/mcp_readonly.py).

The safety property under test: an MCP client can list and call only read-only,
approval-free actions. Order placement, cancellation, proposals and deploy
controls are never listed or callable through this surface.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest

from ai.departments import DepartmentAction, all_actions, implemented_actions, permission_registry
from ai.tools import mcp_readonly as mcp
from ai.tools.bus import ToolDenied, ToolResult
from core.ai_tool_permissions import ToolRisk


@dataclass
class _Perm:
    enabled: bool = True


class _Registry:
    def __init__(self, enabled: dict[str, bool] | None = None) -> None:
        self._enabled = enabled or {}

    def permission(self, name: str) -> _Perm | None:
        if name not in self._enabled:
            return None
        return _Perm(enabled=self._enabled[name])


class _Bus:
    def __init__(self, behaviour: Any = None) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self._behaviour = behaviour

    def invoke(self, tool: str, *, operator: str, **context: Any) -> ToolResult:
        self.calls.append((tool, {"operator": operator, **context}))
        if callable(self._behaviour):
            return self._behaviour(tool, context)
        return ToolResult(tool=tool, allowed=True, value={"ok": True, "tool": tool})


def _read(name: str, handler: Any) -> DepartmentAction:
    return DepartmentAction(name=name, risk=ToolRisk.READ_ONLY, summary=f"{name} summary", handler=handler)


def _sample_handler(symbol: str, limit: int = 5) -> dict[str, Any]:
    return {"symbol": symbol, "limit": limit}


TOOLS_FIXTURE = {"read_thing": _read("read_thing", _sample_handler)}


def _call(bus: _Bus, params: dict[str, Any], tools: dict[str, Any] | None = None) -> dict[str, Any] | None:
    return mcp.handle_message(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params},
        bus=bus,
        tools=TOOLS_FIXTURE if tools is None else tools,
        operator="op-1",
    )


class TestProtocol:
    def test_initialize_reports_protocol_and_tools_capability(self):
        reply = mcp.handle_message(
            {"jsonrpc": "2.0", "id": 7, "method": "initialize"}, bus=_Bus(), tools={}, operator="o"
        )
        assert reply["id"] == 7
        assert reply["result"]["protocolVersion"] == mcp.PROTOCOL_VERSION
        assert "tools" in reply["result"]["capabilities"]

    def test_notifications_get_no_reply(self):
        assert (
            mcp.handle_message(
                {"jsonrpc": "2.0", "method": "notifications/initialized"}, bus=_Bus(), tools={}, operator="o"
            )
            is None
        )
        assert mcp.handle_message({"jsonrpc": "2.0", "method": "ping"}, bus=_Bus(), tools={}, operator="o") is None

    def test_tools_list_names_only_exposed_tools_with_read_only_hint(self):
        reply = mcp.handle_message(
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, bus=_Bus(), tools=TOOLS_FIXTURE, operator="o"
        )
        listed = reply["result"]["tools"]
        assert [t["name"] for t in listed] == ["read_thing"]
        assert listed[0]["annotations"] == {"readOnlyHint": True, "destructiveHint": False}
        assert listed[0]["inputSchema"]["required"] == ["symbol"]
        assert "operator" not in listed[0]["inputSchema"]["properties"]

    def test_unknown_method_is_method_not_found(self):
        reply = mcp.handle_message(
            {"jsonrpc": "2.0", "id": 3, "method": "resources/list"}, bus=_Bus(), tools={}, operator="o"
        )
        assert reply["error"]["code"] == mcp.ERR_METHOD_NOT_FOUND

    @pytest.mark.parametrize(
        "message",
        [
            "not an object",
            {"id": 1, "method": "ping"},
            {"jsonrpc": "1.0", "id": 1, "method": "ping"},
            {"jsonrpc": "2.0", "id": 1},
        ],
    )
    def test_malformed_request_is_invalid(self, message):
        reply = mcp.handle_message(message, bus=_Bus(), tools={}, operator="o")
        assert reply["error"]["code"] == mcp.ERR_INVALID_REQUEST

    def test_batch_is_refused(self):
        reply = mcp.handle_message([{"jsonrpc": "2.0", "id": 1, "method": "ping"}], bus=_Bus(), tools={}, operator="o")
        assert reply["error"]["code"] == mcp.ERR_INVALID_REQUEST


class TestCalls:
    def test_successful_call_returns_json_text_through_the_bus(self):
        bus = _Bus()
        reply = _call(bus, {"name": "read_thing", "arguments": {"symbol": "EURUSD"}})
        assert reply["result"]["isError"] is False
        assert reply["result"]["content"][0]["text"] == '{"ok": true, "tool": "read_thing"}'
        assert bus.calls == [("read_thing", {"operator": "op-1", "symbol": "EURUSD"})]

    def test_operator_is_the_authenticated_subject_not_a_client_argument(self):
        bus = _Bus()
        _call(bus, {"name": "read_thing", "arguments": {"symbol": "X"}})
        assert bus.calls[0][1]["operator"] == "op-1"

    def test_unexposed_tool_is_refused_before_the_bus(self):
        bus = _Bus()
        reply = _call(bus, {"name": "place_order", "arguments": {}})
        assert reply["error"]["code"] == mcp.ERR_INVALID_PARAMS
        assert bus.calls == []

    @pytest.mark.parametrize(
        "name", ["approved", "operator", "allowed_actions", "approval_context", "tool", "approved_by"]
    )
    def test_reserved_argument_names_are_refused_before_the_bus(self, name):
        bus = _Bus()
        reply = _call(bus, {"name": "read_thing", "arguments": {"symbol": "X", name: True}})
        assert reply["error"]["code"] == mcp.ERR_INVALID_PARAMS
        assert bus.calls == []

    def test_non_object_arguments_are_refused(self):
        bus = _Bus()
        reply = _call(bus, {"name": "read_thing", "arguments": ["x"]})
        assert reply["error"]["code"] == mcp.ERR_INVALID_PARAMS

    def test_denied_call_reports_reason_codes_as_tool_error(self):
        def deny(tool, context):
            raise ToolDenied(("tool_disabled",), "read_thing: tool_disabled")

        reply = _call(_Bus(deny), {"name": "read_thing", "arguments": {"symbol": "X"}})
        assert reply["result"]["isError"] is True
        assert reply["result"]["content"][0]["text"] == "denied: tool_disabled"

    def test_handler_failure_does_not_leak_internals(self):
        def boom(tool, context):
            raise RuntimeError("SENTINEL_INTERNAL_DETAIL_9f3")

        reply = _call(_Bus(boom), {"name": "read_thing", "arguments": {"symbol": "X"}})
        assert reply["result"]["isError"] is True
        assert reply["result"]["content"][0]["text"] == "tool failed"
        assert "SENTINEL_INTERNAL_DETAIL" not in str(reply)


class TestExposedSet:
    def test_real_surface_exposes_some_read_only_tools(self):
        exposed = mcp.exposed_tools(implemented_actions(), permission_registry())
        assert exposed, "the read-only surface must not be empty"
        for _name, action in exposed.items():
            assert action.risk == ToolRisk.READ_ONLY
            assert action.requires_approval is False

    @pytest.mark.parametrize(
        "forbidden",
        [
            "markets_execution.place_order",
            "markets_execution.cancel_order",
            "risk_compliance.block_deploy",
            "risk_compliance.propose_derisk",
            "platform_engineering.propose_fix",
        ],
    )
    def test_money_path_and_proposal_actions_are_never_exposed(self, forbidden):
        names = {a.name for a in all_actions()}
        assert forbidden in names, "the test must name a real action, or it proves nothing"
        exposed = mcp.exposed_tools(all_actions(), permission_registry())
        assert forbidden not in exposed

    def test_no_non_read_only_risk_is_ever_exposed(self):
        exposed = mcp.exposed_tools(all_actions(), permission_registry())
        assert all(a.risk == ToolRisk.READ_ONLY for a in exposed.values())

    def test_unimplemented_read_only_action_is_not_exposed(self):
        actions = [DepartmentAction(name="stub", risk=ToolRisk.READ_ONLY, summary="s", handler=None)]
        assert mcp.exposed_tools(actions, _Registry({"stub": True})) == {}

    def test_disabled_permission_is_not_exposed(self):
        actions = [_read("read_thing", _sample_handler)]
        assert mcp.exposed_tools(actions, _Registry({"read_thing": False})) == {}

    def test_missing_permission_is_not_exposed(self):
        actions = [_read("read_thing", _sample_handler)]
        assert mcp.exposed_tools(actions, _Registry({"other": True})) == {}

    def test_injected_defect_unfiltered_listing_would_expose_a_live_order(self):
        """Gate evidence. A live-trading action that IS implemented must still be refused.

        No live action is implemented today, so the test supplies one with a
        handler, as an implemented `place_order` would be. The defect lists it
        (asserted, so the injection applied); the real filter refuses it.
        """
        live = DepartmentAction(
            name="markets_execution.place_order",
            risk=ToolRisk.LIVE_TRADING,
            summary="injected live order",
            handler=_sample_handler,
            requires_approval=True,
        )

        def unfiltered(actions):
            return {a.name: a for a in actions if a.handler is not None}

        defect = unfiltered([live])
        assert "markets_execution.place_order" in defect
        assert mcp.exposed_tools([live], _Registry({"markets_execution.place_order": True})) == {}

    def test_injected_defect_ignoring_approval_would_expose_a_gated_read(self):
        gated = DepartmentAction(
            name="risk_compliance.propose_derisk",
            risk=ToolRisk.READ_ONLY,
            summary="read-risk but approval-gated",
            handler=_sample_handler,
            requires_approval=True,
        )
        defect = {a.name: a for a in [gated] if a.handler is not None}
        assert "risk_compliance.propose_derisk" in defect
        assert mcp.exposed_tools([gated], _Registry({"risk_compliance.propose_derisk": True})) == {}


class TestSchema:
    def test_required_and_optional_parameters(self):
        schema = mcp.input_schema(_sample_handler)
        assert schema["required"] == ["symbol"]
        assert set(schema["properties"]) == {"symbol", "limit"}
        assert schema["additionalProperties"] is False

    def test_operator_and_var_args_are_omitted(self):
        def handler(operator: str, symbol: str, *args: Any, **kwargs: Any) -> None:
            return None

        schema = mcp.input_schema(handler)
        assert set(schema["properties"]) == {"symbol"}
