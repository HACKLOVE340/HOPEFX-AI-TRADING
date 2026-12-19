"""Tests for the read-only MCP surface (ai/tools/mcp_readonly.py).

The safety property under test: an MCP client can list and call only read-only,
approval-free actions. Order placement, cancellation, proposals and deploy
controls are never listed or callable through this surface.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

import pytest

from ai.departments import DepartmentAction, all_actions, implemented_actions, permission_registry
from ai.tools import mcp_readonly as mcp
from ai.tools.bus import ToolDenied, ToolResult
from core.ai_tool_permissions import ToolRisk


@dataclass
class _Perm:
    enabled: bool = True
    risk: ToolRisk = ToolRisk.READ_ONLY
    requires_approval: bool = False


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

    @pytest.mark.parametrize(
        "permission",
        [
            _Perm(risk=ToolRisk.PAPER_TRADING),
            _Perm(risk=ToolRisk.LIVE_TRADING),
            _Perm(risk=ToolRisk.IRREVERSIBLE),
            _Perm(requires_approval=True),
            object(),  # incomplete registry response fails closed
        ],
    )
    def test_registry_mismatch_or_incomplete_permission_is_not_exposed(self, permission):
        class Registry:
            def permission(self, name):
                return permission

        action = _read("read_thing", _sample_handler)
        assert mcp.exposed_tools([action], Registry()) == {}

    def test_injected_defect_ignoring_registry_risk_would_expose_higher_risk(self):
        action = _read("read_thing", _sample_handler)
        permission = _Perm(risk=ToolRisk.PAPER_TRADING)

        class Registry:
            def permission(self, name):
                return permission

        # Reproduce the previous filter: it used only action metadata and the
        # registry's enabled bit, so it would advertise this action as a read.
        defective_accepts = (
            action.handler is not None
            and action.risk == ToolRisk.READ_ONLY
            and not action.requires_approval
            and permission.enabled
        )
        assert defective_accepts is True
        assert mcp.exposed_tools([action], Registry()) == {}

    def test_consistent_read_only_permission_is_exposed(self):
        action = _read("read_thing", _sample_handler)
        assert mcp.exposed_tools([action], _Registry({action.name: True})) == {action.name: action}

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


class TestAdvertisedSchemaEnforcement:
    @pytest.mark.parametrize("params", [None, [], False, 0, ""])
    def test_falsey_non_object_params_are_not_treated_as_empty(self, params):
        bus = _Bus()
        reply = mcp.handle_message(
            {"jsonrpc": "2.0", "id": 1, "method": "ping", "params": params},
            bus=bus,
            tools=TOOLS_FIXTURE,
            operator="o",
        )
        assert reply["error"]["code"] == mcp.ERR_INVALID_PARAMS
        assert bus.calls == []

    @pytest.mark.parametrize("arguments", [{}, {"limit": 3}, {"symbol": "X", "unexpected": 1}])
    def test_arguments_violating_advertised_schema_do_not_reach_bus(self, arguments):
        bus = _Bus()
        reply = _call(bus, {"name": "read_thing", "arguments": arguments})
        assert reply["error"]["code"] == mcp.ERR_INVALID_PARAMS
        assert bus.calls == []

    def test_optional_and_required_advertised_arguments_reach_bus(self):
        bus = _Bus()
        reply = _call(bus, {"name": "read_thing", "arguments": {"symbol": "X", "limit": 3}})
        assert reply["result"]["isError"] is False
        assert bus.calls == [("read_thing", {"operator": "op-1", "symbol": "X", "limit": 3})]


def test_test_runner_is_not_admitted_even_if_registry_labels_it_read_only():
    action = _read("platform_engineering.run_tests", _sample_handler)
    exposed = mcp.exposed_tools([action], _Registry({action.name: True}))
    assert action.name not in exposed


def test_test_runner_is_refused_even_with_a_forged_exposed_set():
    action = _read("platform_engineering.run_tests", _sample_handler)
    bus = _Bus()
    reply = _call(bus, {"name": action.name, "arguments": {"symbol": "X"}}, tools={action.name: action})
    assert reply["error"]["code"] == mcp.ERR_INVALID_PARAMS
    assert bus.calls == []


@pytest.mark.parametrize("name", ["platform_engineering.check_broken_imports", "platform_engineering.walk_code"])
def test_unbounded_code_scanners_are_not_listed_or_callable_on_mcp(name):
    action = _read(name, _sample_handler)
    assert name not in mcp.exposed_tools([action], _Registry({name: True}))
    bus = _Bus()
    reply = _call(bus, {"name": name, "arguments": {"symbol": "X"}}, tools={name: action})
    assert reply["error"]["code"] == mcp.ERR_INVALID_PARAMS
    assert bus.calls == []


def test_backtest_with_process_global_guard_is_not_listed_or_callable():
    name = "research_intelligence.run_backtest"
    real_action = next(action for action in implemented_actions() if action.name == name)
    assert real_action.risk == ToolRisk.IRREVERSIBLE
    assert real_action.requires_approval is True
    assert real_action.handler is not None
    assert name not in mcp.exposed_tools([real_action], permission_registry())
    # Defense in depth: stale read-only metadata must still not expose it.
    stale = replace(real_action, risk=ToolRisk.READ_ONLY, requires_approval=False)
    assert name not in mcp.exposed_tools([stale], _Registry({name: True}))
    bus = _Bus()
    reply = _call(bus, {"name": name, "arguments": {"strategy": "ml"}}, tools={name: stale})
    assert reply["error"]["code"] == mcp.ERR_INVALID_PARAMS
    assert bus.calls == []


def test_timed_out_worker_keeps_capacity_until_it_finishes(monkeypatch):
    import threading

    started = threading.Event()
    finish = threading.Event()
    released = threading.Event()

    class TrackingSlots:
        def __init__(self):
            self._semaphore = threading.BoundedSemaphore(1)

        def acquire(self, *, blocking):
            return self._semaphore.acquire(blocking=blocking)

        def release(self):
            self._semaphore.release()
            released.set()

    def block(tool, context):
        started.set()
        assert finish.wait(5), "test did not release the worker"
        return ToolResult(tool=tool, allowed=True, value={"ok": True})

    monkeypatch.setattr(mcp, "_IN_FLIGHT_CALLS", TrackingSlots())
    bus = _Bus(block)
    message = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": "read_thing", "arguments": {"symbol": "X"}},
    }
    try:
        first = mcp.handle_message(message, bus=bus, tools=TOOLS_FIXTURE, operator="op", timeout_s=0.05)
        assert started.is_set()
        assert first["result"]["isError"] is True
        assert "timed out" in first["result"]["content"][0]["text"]
        second = mcp.handle_message(message, bus=bus, tools=TOOLS_FIXTURE, operator="op", timeout_s=0.05)
        assert second["result"]["content"][0]["text"] == "tool capacity exhausted"
        assert len(bus.calls) == 1
    finally:
        finish.set()
        assert released.wait(5), "worker did not release its capacity"
    third = mcp.handle_message(message, bus=_Bus(), tools=TOOLS_FIXTURE, operator="op", timeout_s=1)
    assert third["result"]["isError"] is False


def test_executor_start_failure_returns_capacity(monkeypatch):
    import threading

    slots = threading.BoundedSemaphore(1)
    monkeypatch.setattr(mcp, "_IN_FLIGHT_CALLS", slots)

    def fail_start(*args, **kwargs):
        raise RuntimeError("private executor failure")

    monkeypatch.setattr(mcp.concurrent.futures, "ThreadPoolExecutor", fail_start)
    bus = _Bus()
    reply = _call(bus, {"name": "read_thing", "arguments": {"symbol": "X"}})
    assert reply["result"]["content"][0]["text"] == "tool unavailable"
    assert "private executor failure" not in str(reply)
    assert bus.calls == []
    assert slots.acquire(blocking=False)
    slots.release()


@pytest.mark.parametrize(
    ("name", "adapter_id"),
    [
        ("redteam.map_attack_surface", "redteam.penetration_assessment"),
        ("redteam.validate_vulnerability", "redteam.penetration_assessment"),
        ("redteam.check_secret_leakage", "redteam.cryptography_secrets"),
        ("redteam.validate_key_lifecycle", "redteam.cryptography_secrets"),
        ("redteam.check_certificate_config", "redteam.cryptography_secrets"),
        ("redteam.verify_secret_redaction", "redteam.cryptography_secrets"),
        ("redteam.check_secret_resolution", "redteam.cryptography_secrets"),
        ("redteam.test_key_rotation", "redteam.cryptography_secrets"),
        ("redteam.test_geolocation_leakage", "redteam.geospatial_camera"),
    ],
)
def test_approval_required_redteam_adapters_are_not_exposed_on_mcp(name, adapter_id):
    import ast
    import inspect

    from ai.departments import redteam

    assert redteam._registry[adapter_id].spec.requires_approval is True
    action = next(a for a in implemented_actions() if a.name == name)
    calls = ast.walk(ast.parse(inspect.getsource(action.handler)))
    assert any(
        isinstance(call, ast.Call)
        and isinstance(call.func, ast.Name)
        and call.func.id == "_execute"
        and call.args
        and isinstance(call.args[0], ast.Constant)
        and call.args[0].value == adapter_id
        for call in calls
    )
    assert name not in mcp.exposed_tools([action], permission_registry())
    bus = _Bus()
    reply = _call(bus, {"name": name, "arguments": {}}, tools={name: action})
    assert reply["error"]["code"] == mcp.ERR_INVALID_PARAMS
    assert bus.calls == []


@pytest.mark.parametrize(
    "name",
    [
        "redteam.map_attack_surface",
        "redteam.validate_vulnerability",
        "redteam.check_secret_leakage",
        "redteam.validate_key_lifecycle",
        "redteam.check_certificate_config",
        "redteam.verify_secret_redaction",
        "redteam.check_secret_resolution",
        "redteam.test_key_rotation",
        "redteam.test_geolocation_leakage",
        "redteam.assess_iam",
        "redteam.check_secrets_exposure",
        "redteam.check_image_integrity",
        "redteam.assess_rbac",
        "redteam.assess_tls",
        "redteam.check_exposed_services",
    ],
)
@pytest.mark.parametrize("approved", [False, True])
def test_shared_tool_bus_refuses_without_durable_approval(name, approved, monkeypatch):
    from ai.tools.bus import ToolBus

    registry = permission_registry()
    permission = registry.permission(name)
    assert permission.risk == ToolRisk.PAPER_TRADING
    assert permission.requires_approval is True
    assert registry.approval_required(name)
    bus = ToolBus(registry)
    dispatched = []
    bus.register(name, lambda **kwargs: dispatched.append(kwargs))
    # Isolate the approval check; the actual kill switch remains enforced in production.
    monkeypatch.setattr(bus, "_kill_switch_refusal", lambda tool: None)
    monkeypatch.setattr(bus, "_record", lambda *args: None)
    with pytest.raises(ToolDenied) as denied:
        bus.invoke(name, operator="test-user", approved=approved, allowed_actions={name})
    assert "human_approval_required" in denied.value.reason_codes
    assert dispatched == []


def test_direct_redteam_adapter_calls_never_downgrade_required_approval():
    """Guard the direct, constant-adapter pattern; indirect calls need separate review."""
    import ast
    import inspect
    import textwrap

    from ai.departments import redteam

    registry = permission_registry()
    examined = 0
    for action in implemented_actions():
        if not action.name.startswith("redteam."):
            continue
        try:
            tree = ast.parse(textwrap.dedent(inspect.getsource(action.handler)))
        except (OSError, TypeError, IndentationError) as exc:
            pytest.fail(f"cannot inspect {action.name}: {exc}")
        for call in ast.walk(tree):
            if not (
                isinstance(call, ast.Call)
                and isinstance(call.func, ast.Name)
                and call.func.id == "_execute"
                and call.args
                and isinstance(call.args[0], ast.Constant)
                and isinstance(call.args[0].value, str)
            ):
                continue
            adapter = redteam._registry.get(call.args[0].value)
            assert adapter is not None, f"{action.name}: unknown adapter"
            if adapter.spec.requires_approval:
                examined += 1
                assert registry.approval_required(action.name), action.name
                assert action.risk != ToolRisk.READ_ONLY, action.name
    assert examined >= 15


def test_shared_bus_consumes_a_bound_approval_once_for_reclassified_action(monkeypatch):
    from types import SimpleNamespace

    import invariants.enforcement
    from ai.tools.bus import ToolBus
    from core.ai_tool_permissions import ApprovalInvocationContext, ToolPermissionRegistry

    class MemoryStore:
        def __init__(self):
            self.record = None

        def issue(self, **record):
            self.record = record

        def is_active(self, **record):
            return self.record is not None and all(
                self.record[key] == value for key, value in record.items() if key != "now"
            )

        def consume(self, **record):
            if not self.is_active(**record):
                return False
            self.record = None
            return True

    name = "redteam.map_attack_surface"
    permission = permission_registry().permission(name)
    registry = ToolPermissionRegistry([permission], version="test", approval_store=MemoryStore())
    bus = ToolBus(registry)
    dispatched = []
    bus.register(name, lambda **kwargs: dispatched.append(kwargs) or "ok")
    monkeypatch.setattr(bus, "_kill_switch_refusal", lambda tool: None)
    monkeypatch.setattr(bus, "_record", lambda *args: None)
    monkeypatch.setattr(bus, "_emit_execute_tool_span", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        invariants.enforcement, "enforce_agent_action", lambda request: SimpleNamespace(blocking=False, allowed=True)
    )
    params = {"target": "test-target"}
    approval = registry.issue_approval(name, parameters=params, requester="test-user", scope="test-scope")
    context = ApprovalInvocationContext.from_parameters(requester="test-user", scope="test-scope", parameters=params)
    result = bus.invoke(
        name, operator="test-user", approved=approval, approval_context=context, allowed_actions={name}, **params
    )
    assert result.value == "ok"
    assert dispatched == [params]
    with pytest.raises(ToolDenied):
        bus.invoke(
            name, operator="test-user", approved=approval, approval_context=context, allowed_actions={name}, **params
        )
    assert dispatched == [params]


@pytest.mark.parametrize("state,expected", [(True, "kill_switch_active"), (None, "kill_switch_unreadable")])
@pytest.mark.parametrize(
    "name",
    [
        "redteam.assess_iam",
        "redteam.check_secrets_exposure",
        "redteam.check_image_integrity",
        "redteam.assess_rbac",
        "redteam.assess_tls",
        "redteam.check_exposed_services",
    ],
)
def test_reclassified_approval_required_actions_obey_kill_switch(name, state, expected, monkeypatch):
    from types import SimpleNamespace

    import kill_switch
    from ai.tools.bus import ToolBus

    bus = ToolBus(permission_registry())
    calls = []
    bus.register(name, lambda **kwargs: calls.append(kwargs))
    monkeypatch.setattr(bus, "_record", lambda *args: None)
    monkeypatch.setattr(kill_switch, "get_kill_switch", lambda: SimpleNamespace(is_active=lambda: state))
    with pytest.raises(ToolDenied) as denied:
        bus.invoke(name, operator="test-user", approved=True, allowed_actions={name})
    assert expected in denied.value.reason_codes
    assert calls == []
