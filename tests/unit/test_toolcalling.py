"""Tests for governed tool-calling module."""

from ai.assistant.toolcalling import (
    ToolCaller,
    ToolCallResult,
    get_available_tools,
    get_tool_caller,
    get_tool_spec,
    list_tool_schemas,
)
from core.ai_tool_permissions import ToolRisk


class TestToolSpec:
    def test_get_tool_spec(self):
        spec = get_tool_spec("get_account_balance")
        assert spec is not None
        assert spec.name == "get_account_balance"
        assert spec.risk == ToolRisk.READ_ONLY

    def test_get_unknown_tool_spec(self):
        assert get_tool_spec("nonexistent_tool") is None

    def test_schema_format(self):
        spec = get_tool_spec("get_market_price")
        s = spec.schema()
        assert s["name"] == "get_market_price"
        assert s["description"] != ""
        assert s["parameters"]["type"] == "object"
        assert "risk_tier" in s
        assert "version" in s

    def test_validate_args_missing_required(self):
        spec = get_tool_spec("get_market_price")
        is_valid, err = spec.validate_args({})
        assert is_valid is False
        assert "symbol" in err

    def test_validate_args_ok(self):
        spec = get_tool_spec("get_market_price")
        is_valid, err = spec.validate_args({"symbol": "XAUUSD"})
        assert is_valid is True

    def test_validate_args_unknown_param(self):
        spec = get_tool_spec("get_market_price")
        is_valid, err = spec.validate_args({"symbol": "XAUUSD", "bogus": 1})
        assert is_valid is False
        assert "bogus" in err

    def test_validate_args_type_check(self):
        spec = get_tool_spec("place_order")
        is_valid, err = spec.validate_args({"symbol": "XAUUSD", "side": "buy", "quantity": "not-a-number"})
        assert is_valid is False


class TestToolSchemas:
    def test_list_all_schemas(self):
        schemas = list_tool_schemas()
        assert len(schemas) >= 6
        names = [s["name"] for s in schemas]
        assert "get_account_balance" in names
        assert "get_open_positions" in names
        assert "place_order" in names

    def test_get_available_read_only(self):
        schemas = get_available_tools(max_risk=ToolRisk.READ_ONLY)
        names = [s["name"] for s in schemas]
        assert "get_account_balance" in names
        assert "place_order" not in names

    def test_get_available_paper_trading(self):
        schemas = get_available_tools(max_risk=ToolRisk.PAPER_TRADING)
        names = [s["name"] for s in schemas]
        assert "get_account_balance" in names
        assert "place_order" in names


class TestToolCaller:
    def test_caller_singleton(self):
        c1 = get_tool_caller()
        c2 = get_tool_caller()
        assert c1 is c2

    def test_call_unknown_tool(self):
        caller = ToolCaller()
        result = caller.call("nonexistent_tool", {})
        assert result.success is False
        assert "Unknown tool" in result.error

    def test_call_invalid_args(self):
        caller = ToolCaller()
        result = caller.call("get_market_price", {})  # missing required symbol
        assert result.success is False
        assert "Invalid arguments" in result.error

    def test_call_read_only_tool_no_agent(self, monkeypatch):
        """A successful read-only tool returns actual backend data."""
        caller = ToolCaller()
        monkeypatch.setattr(caller, "_read_backend", lambda path: {"enabled": False})
        result = caller.call("get_trading_status", {})
        assert result.success is True
        assert result.result == {"enabled": False}
        assert result.tool_name == "get_trading_status"

    def test_call_write_tool_refused(self):
        """Write tools must be refused — live trading is disabled."""
        caller = ToolCaller()
        result = caller.call("place_order", {"symbol": "XAUUSD", "side": "buy", "quantity": 1.0})
        assert result.success is False
        assert "Risk engine refused" in result.error or "requires explicit approval" in result.error

    def test_call_cancel_order_refused(self):
        caller = ToolCaller()
        result = caller.call("cancel_order", {"order_id": "ord-123"})
        assert result.success is False

    def test_call_records_audit(self):
        """Tool calls should be recorded in the registry audit trail."""
        caller = ToolCaller()
        registry = caller._registry
        before = len(registry.audit())
        caller.call("get_trading_status", {})
        after = len(registry.audit())
        assert after > before

    def test_call_audit_contains_tool_name(self):
        caller = ToolCaller()
        caller.call("get_trading_status", {}, operator="test-user")
        entries = caller._registry.audit()
        # The last entry should be the tool call
        tool_entries = [e for e in entries if e.action.startswith("tool_call:")]
        assert len(tool_entries) > 0
        assert any("get_trading_status" in e.action for e in tool_entries)

    def test_call_result_to_dict(self):
        result = ToolCallResult(
            success=True,
            tool_name="test",
            result={"data": "value"},
            audit_id="rec-1",
        )
        d = result.to_dict()
        assert d["success"] is True
        assert d["tool_name"] == "test"
        assert d["result"] == {"data": "value"}
        assert d["audit_id"] == "rec-1"

    def test_no_bypass_path(self):
        """There is no method to execute a tool bypassing the registry."""
        # The ToolCaller._execute is private and always called via call()
        # which checks authorization and risk. Verify that write tools
        # are refused even when called with valid args and no agent.
        caller = ToolCaller()
        result = caller.call("place_order", {"symbol": "XAUUSD", "side": "buy", "quantity": 1.0})
        assert result.success is False
