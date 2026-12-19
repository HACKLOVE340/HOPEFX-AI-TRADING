"""Governance paths of ``ai.assistant.toolcalling.ToolCaller``.

Covers registry authorization, the risk-engine refusal, executor routing for
every read tool, and the best-effort / audit failure branches. The network is
never touched: ``ai.assistant.operational._fetch`` is replaced by a fake.
"""

from __future__ import annotations

import pytest

from ai.assistant import toolcalling
from ai.assistant.toolcalling import ToolCaller, ToolSpec
from core.ai_tool_permissions import ToolRisk

pytestmark = pytest.mark.unit


class FakeRegistry:
    """Minimal stand-in for AgentRegistry recording audit calls."""

    def __init__(self, allowed=True, authorize_exc=None, audit_exc=None):
        self.allowed = allowed
        self.authorize_exc = authorize_exc
        self.audit_exc = audit_exc
        self.authorized = []
        self.audited = []

    def authorize_tool(self, agent_id, tool_name, raise_on_deny=False):
        self.authorized.append((agent_id, tool_name, raise_on_deny))
        if self.authorize_exc:
            raise self.authorize_exc
        return self.allowed

    def audit_tool_call(self, **kwargs):
        if self.audit_exc:
            raise self.audit_exc
        self.audited.append(kwargs)


@pytest.fixture
def fetched(monkeypatch):
    """Replace the backend fetch; returns the list of requested paths."""
    paths: list[str] = []
    payload = {"live_trading_enabled": False}

    def fake_fetch(path, token=""):
        paths.append(path)
        return payload

    monkeypatch.setattr("ai.assistant.operational._fetch", fake_fetch)
    return paths


class TestValidateArgsEdges:
    def test_wrong_type_is_named(self):
        spec = ToolSpec(
            name="t",
            description="d",
            parameters={"type": "object", "properties": {"n": {"type": "integer"}}, "required": []},
            risk=ToolRisk.READ_ONLY,
        )
        ok, err = spec.validate_args({"n": "five"})
        assert ok is False
        assert err == "Parameter 'n' must be integer"

    def test_untyped_property_accepts_anything(self):
        spec = ToolSpec(
            name="t",
            description="d",
            parameters={"type": "object", "properties": {"x": {}}, "required": []},
            risk=ToolRisk.READ_ONLY,
        )
        assert spec.validate_args({"x": object()}) == (True, "")


class TestRegistryAuthorization:
    def test_denied_agent_is_refused_and_nothing_executes(self, fetched):
        reg = FakeRegistry(allowed=False)
        res = ToolCaller(registry=reg).call("get_trading_status", {}, agent_id="agent-1")
        assert res.success is False
        assert res.error == "Agent agent-1 is not authorized for get_trading_status"
        assert reg.authorized == [("agent-1", "get_trading_status", False)]
        assert fetched == []
        assert reg.audited == []

    def test_authorization_exception_is_reported_not_raised(self, fetched):
        reg = FakeRegistry(authorize_exc=RuntimeError("registry down"))
        res = ToolCaller(registry=reg).call("get_trading_status", {}, agent_id="a")
        assert res.success is False
        assert res.error == "Authorization check failed: registry down"
        assert fetched == []

    def test_authorized_agent_executes_and_is_audited(self, fetched):
        reg = FakeRegistry(allowed=True)
        res = ToolCaller(registry=reg).call("get_trading_status", {}, agent_id="a", operator="op")
        assert res.success is True
        assert fetched == ["/api/trading/status"]
        assert len(reg.audited) == 1
        entry = reg.audited[0]
        assert entry["tool_name"] == "get_trading_status"
        assert entry["success"] is True
        assert entry["operator"] == "op"


class TestExecutorRouting:
    @pytest.mark.parametrize(
        ("tool", "args", "path"),
        [
            ("get_account_balance", {}, "/api/accounts/me"),
            ("get_open_positions", {}, "/api/trading/positions"),
            ("get_recent_orders", {}, "/api/trading/orders"),
            ("get_risk_limits", {}, "/api/risk/limits"),
            ("get_market_price", {"symbol": "XAUUSD"}, "/api/market/price/XAUUSD"),
            ("get_trading_status", {}, "/api/trading/status"),
        ],
    )
    def test_read_tool_hits_its_endpoint(self, fetched, tool, args, path):
        res = ToolCaller(registry=FakeRegistry()).call(tool, args)
        assert res.success is True
        assert res.result == {"live_trading_enabled": False}
        assert fetched == [path]

    def test_read_failure_is_reported_and_audited_as_unavailable(self, monkeypatch):
        def boom(path, token=""):
            raise OSError("unreachable")

        monkeypatch.setattr("ai.assistant.operational._fetch", boom)
        registry = FakeRegistry()
        res = ToolCaller(registry=registry).call("get_account_balance", {})
        assert res.success is False
        assert res.result is None
        assert res.error == "Backend data unavailable"
        assert registry.audited[0]["success"] is False

    def test_spec_without_executor_fails_cleanly(self, monkeypatch):
        spec = ToolSpec(
            name="orphan",
            description="d",
            parameters={"type": "object", "properties": {}, "required": []},
            risk=ToolRisk.READ_ONLY,
        )
        monkeypatch.setitem(toolcalling._TOOL_SPECS, "orphan", spec)
        reg = FakeRegistry()
        res = ToolCaller(registry=reg).call("orphan", {})
        assert res.success is False
        assert res.error == "Execution failed: Tool orphan has no executor"
        assert reg.audited[0]["success"] is False


class TestRiskGate:
    def test_write_tool_refused_when_live_trading_disabled(self, fetched):
        reg = FakeRegistry()
        res = ToolCaller(registry=reg).call("place_order", {"symbol": "XAUUSD", "side": "buy", "quantity": 1.0})
        assert res.success is False
        assert res.error == "Risk engine refused: Live trading is disabled — write actions are refused"
        # The refused call is audited as a failure, and the executor never ran.
        assert reg.audited[0]["success"] is False
        assert reg.audited[0]["tool_name"] == "place_order"
        assert fetched == ["/api/trading/status"]

    def test_write_tool_still_refused_when_status_unreadable(self, monkeypatch):
        monkeypatch.setattr("ai.assistant.operational._fetch", lambda path, token="": None)
        ok, msg = ToolCaller(registry=FakeRegistry())._check_risk_engine("cancel_order", {})
        assert ok is False
        assert msg == "Write actions require risk engine approval and live trading"

    def test_write_tool_refused_even_if_status_claims_live(self, monkeypatch):
        monkeypatch.setattr("ai.assistant.operational._fetch", lambda path, token="": {"live_trading_enabled": True})
        ok, msg = ToolCaller(registry=FakeRegistry())._check_risk_engine("place_order", {})
        assert ok is False
        assert "risk engine approval" in msg

    def test_risk_check_exception_fails_closed(self, monkeypatch):
        caller = ToolCaller(registry=FakeRegistry())

        def boom(path):
            raise RuntimeError("kaput")

        monkeypatch.setattr(caller, "_read_backend", boom)
        ok, msg = caller._check_risk_engine("place_order", {})
        assert ok is False
        assert msg == "Risk engine check failed: kaput"

    def test_executor_refuses_write_tools_directly(self):
        with pytest.raises(RuntimeError, match="Write tool 'place_order' requires explicit approval"):
            ToolCaller(registry=FakeRegistry())._execute("place_order", {})


class TestAudit:
    def test_audit_failure_is_swallowed(self):
        reg = FakeRegistry(audit_exc=RuntimeError("disk full"))
        assert ToolCaller(registry=reg)._audit("t", {}, True, "", "op") == "audit_error"

    def test_audit_never_stores_arguments_only_a_hash(self):
        reg = FakeRegistry()
        caller = ToolCaller(registry=reg)
        assert caller._audit("t", {"secret": "hunter2"}, True, "", "op") == "recorded"  # pragma: allowlist secret
        stored = reg.audited[0]
        assert "hunter2" not in repr(stored)
        assert stored["arguments_hash"] == ToolCaller._hash_args({"secret": "hunter2"})
        assert len(stored["arguments_hash"]) == 16

    def test_hash_is_order_independent(self):
        assert ToolCaller._hash_args({"a": 1, "b": 2}) == ToolCaller._hash_args({"b": 2, "a": 1})


class TestInvalidArgumentsFailClosed:
    @pytest.mark.parametrize("args", [None, [], "not-an-object", 42])
    def test_non_object_arguments_are_refused_without_execution(self, monkeypatch, args):
        caller = ToolCaller(registry=FakeRegistry())
        executed = []
        monkeypatch.setattr(caller, "_execute", lambda *a: executed.append(a))
        result = caller.call("get_trading_status", args)
        assert not result.success
        assert result.error == "Invalid arguments: Arguments must be an object"
        assert executed == []

    @pytest.mark.parametrize("quantity", [True, False, float("nan"), float("inf"), float("-inf")])
    def test_invalid_quantity_is_refused_before_authorization_or_execution(self, monkeypatch, quantity):
        registry = FakeRegistry()
        caller = ToolCaller(registry=registry)
        executed = []
        monkeypatch.setattr(caller, "_execute", lambda *a: executed.append(a))
        result = caller.call("place_order", {"symbol": "XAUUSD", "side": "buy", "quantity": quantity}, agent_id="a")
        assert not result.success
        assert result.error.startswith("Invalid arguments:")
        assert registry.authorized == []
        assert executed == []

    @pytest.mark.parametrize("field,value", [("side", "hold"), ("order_type", "unknown")])
    def test_order_enum_is_enforced_before_authorization_or_execution(self, monkeypatch, field, value):
        registry = FakeRegistry()
        caller = ToolCaller(registry=registry)
        executed = []
        monkeypatch.setattr(caller, "_execute", lambda *a: executed.append(a))
        args = {"symbol": "XAUUSD", "side": "buy", "quantity": 1, field: value}
        result = caller.call("place_order", args, agent_id="a")
        assert not result.success
        assert "allowed values" in result.error
        assert registry.authorized == []
        assert executed == []

    def test_boolean_is_not_an_integer_argument(self):
        spec = toolcalling.get_tool_spec("get_recent_orders")
        assert spec is not None
        assert spec.validate_args({"limit": True}) == (False, "Parameter 'limit' must be integer")
        assert spec.validate_args({"limit": 5}) == (True, "")


@pytest.mark.parametrize(
    "symbol",
    [
        "../admin",
        "XAUUSD/../../admin",
        "XAUUSD?next=/admin",
        "XAUUSD#fragment",
        "XAUUSD%2fadmin",
        "XAUUSD\\admin",
        "XAUUSD\n",
        "",
        "X" * 41,
    ],
)
def test_market_symbol_cannot_change_backend_url(symbol, monkeypatch):
    caller = ToolCaller(registry=FakeRegistry())
    fetched = []
    monkeypatch.setattr(caller, "_read_backend", lambda path: fetched.append(path))
    result = caller.call("get_market_price", {"symbol": symbol})
    assert not result.success
    assert "Invalid arguments" in result.error
    assert fetched == []
    with pytest.raises(ValueError, match="Invalid market symbol"):
        caller._execute("get_market_price", {"symbol": symbol})
    assert fetched == []


@pytest.mark.parametrize("symbol", ["XAUUSD", "EUR_USD", "BTC-USD", "BRK.B"])
def test_safe_market_symbols_remain_single_path_segments(symbol, monkeypatch):
    caller = ToolCaller(registry=FakeRegistry())
    fetched = []
    monkeypatch.setattr(caller, "_read_backend", lambda path: fetched.append(path) or {"ok": True})
    result = caller.call("get_market_price", {"symbol": symbol})
    assert result.success
    assert fetched == [f"/api/market/price/{symbol}"]


@pytest.mark.parametrize("value", [{}, [], 0, False, ""])
def test_falsy_but_present_backend_data_is_not_reported_as_missing(monkeypatch, value):
    registry = FakeRegistry()
    caller = ToolCaller(registry=registry)
    monkeypatch.setattr(caller, "_read_backend", lambda path: value)
    result = caller.call("get_trading_status", {})
    assert result.success is True
    assert result.result == value
    assert registry.audited[0]["success"] is True


def test_explicit_null_backend_data_is_unavailable_and_does_not_claim_success(monkeypatch):
    registry = FakeRegistry()
    caller = ToolCaller(registry=registry)
    monkeypatch.setattr(caller, "_read_backend", lambda path: None)
    result = caller.call("get_trading_status", {})
    assert result.success is False
    assert result.error == "Backend data unavailable"
    assert registry.audited[0]["success"] is False
