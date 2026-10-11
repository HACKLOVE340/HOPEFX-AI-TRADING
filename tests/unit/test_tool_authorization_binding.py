from __future__ import annotations

from dataclasses import replace

import pytest

from core.ai_tool_permissions import (
    ApprovalInvocationContext,
    ApprovalRef,
    ToolPermission,
    ToolPermissionRegistry,
    ToolRisk,
    authorization_binding_hash,
)


def _registry() -> ToolPermissionRegistry:
    return ToolPermissionRegistry(
        [ToolPermission("live.order", "1.0.0", ToolRisk.LIVE_TRADING, requires_approval=True)],
        version="permissions-test",
    )


def _approval(registry: ToolPermissionRegistry) -> ApprovalRef:
    return registry.issue_approval(
        "live.order",
        parameters={"symbol": "XAUUSD", "quantity": 1.0},
        requester="operator-1",
        scope="account:paper",
    )


def test_requires_approval_is_enforced_even_when_permission_risk_is_paper() -> None:
    registry = ToolPermissionRegistry(
        [ToolPermission("paper.rebalance", "1.0.0", ToolRisk.PAPER_TRADING, requires_approval=True)],
        version="permissions-test",
    )
    assert registry.review("paper.rebalance").reason_codes == ("human_approval_required",)


def test_bare_boolean_approval_cannot_authorize_a_live_tool() -> None:
    assert _registry().review("live.order", approved=True, live_mode=True).reason_codes == ("human_approval_required",)


def test_approval_is_bound_to_exact_action_parameters_requester_and_scope() -> None:
    registry = _registry()
    approval = _approval(registry)
    common = {
        "approved": approval,
        "live_mode": True,
        "parameters": {"symbol": "XAUUSD", "quantity": 1.0},
        "requester": "operator-1",
        "scope": "account:paper",
    }
    assert registry.review("live.order", **common).allowed
    assert registry.review("other.order", **common).reason_codes == ("tool_not_registered",)
    assert registry.review(
        "live.order", **{**common, "parameters": {"symbol": "XAUUSD", "quantity": 2.0}}
    ).reason_codes == ("approval_binding_mismatch",)
    assert registry.review("live.order", **{**common, "requester": "operator-2"}).reason_codes == (
        "approval_binding_mismatch",
    )
    assert registry.review("live.order", **{**common, "scope": "account:other"}).reason_codes == (
        "approval_binding_mismatch",
    )


def test_bound_approval_does_not_enable_live_tool_when_live_mode_is_off() -> None:
    registry = _registry()
    approval = _approval(registry)
    assert registry.review(
        "live.order",
        approved=approval,
        live_mode=False,
        parameters={"symbol": "XAUUSD", "quantity": 1.0},
        requester="operator-1",
        scope="account:paper",
    ).reason_codes == ("live_tool_requires_live_mode",)


def test_forged_or_replayed_shape_is_not_an_approval() -> None:
    registry = _registry()
    approval = _approval(registry)
    forged = replace(
        approval,
        binding_hash=authorization_binding_hash(
            approval.action,
            {"symbol": "XAUUSD", "quantity": 999.0},
            approval.requester,
            approval.scope,
        ),
    )
    assert registry.review(
        "live.order",
        approved=forged,
        live_mode=True,
        parameters={"symbol": "XAUUSD", "quantity": 1.0},
        requester="operator-1",
        scope="account:paper",
    ).reason_codes == ("approval_binding_mismatch",)
    assert registry.review(
        "live.order",
        approved=ApprovalRef(
            ref="attacker-chosen-ref",
            action=approval.action,
            parameters_hash=approval.parameters_hash,
            requester=approval.requester,
            scope=approval.scope,
            binding_hash=approval.binding_hash,
        ),
        live_mode=True,
        parameters={"symbol": "XAUUSD", "quantity": 1.0},
        requester="operator-1",
        scope="account:paper",
    ).reason_codes == ("approval_binding_mismatch",)


def test_hashing_rejects_non_json_and_non_finite_parameter_values() -> None:
    registry = _registry()
    with pytest.raises((TypeError, ValueError)):
        registry.issue_approval("live.order", parameters={"quantity": object()}, requester="op", scope="s")
    with pytest.raises(ValueError):
        registry.issue_approval("live.order", parameters={"quantity": float("nan")}, requester="op", scope="s")


def test_tool_bus_binds_authenticated_context_and_consumes_the_approval_once(tmp_path) -> None:
    from ai.tools.bus import ToolBus, ToolDenied
    from persistence.approval_store import DurableApprovalStore

    action = "approved.test"
    scope = "account:paper"
    parameters = {"value": 3, "proposal_id": "proposal-7", "idempotency_key": "request-7"}
    registry = ToolPermissionRegistry(
        [ToolPermission(action, "1.0.0", ToolRisk.READ_ONLY, requires_approval=True)],
        version="bus-binding-test",
        approval_store=DurableApprovalStore(tmp_path / "bus-approvals.sqlite3"),
    )
    calls: list[dict[str, object]] = []
    bus = ToolBus(registry)
    bus.register(action, lambda **kwargs: calls.append(kwargs) or "executed")
    approval = registry.issue_approval(
        action,
        parameters=parameters,
        requester="operator-1",
        scope=scope,
    )

    def invoke(*, operator: str = "operator-1", approval_scope: str = scope, **kwargs: object):
        binding = ApprovalInvocationContext.from_parameters(
            requester=operator,
            scope=approval_scope,
            parameters=kwargs,
        )
        return bus.invoke(
            action,
            operator=operator,
            allowed_actions={action},
            approved=approval,
            approval_context=binding,
            **kwargs,
        )

    with pytest.raises(ToolDenied) as changed_parameters:
        invoke(**{**parameters, "value": 4})
    assert changed_parameters.value.reason_codes == ("approval_binding_mismatch",)
    with pytest.raises(ToolDenied) as changed_requester:
        invoke(operator="operator-2", **parameters)
    assert changed_requester.value.reason_codes == ("approval_binding_mismatch",)
    with pytest.raises(ToolDenied) as changed_scope:
        invoke(approval_scope="account:other", **parameters)
    assert changed_scope.value.reason_codes == ("approval_binding_mismatch",)

    result = invoke(**parameters)
    assert result.allowed is True
    assert result.value == "executed"
    assert len(calls) == 1
    with pytest.raises(ToolDenied):
        invoke(**parameters)
    assert len(calls) == 1, "a replayed approval must not dispatch the handler twice"


def test_tool_bus_live_mode_is_a_separate_gate_and_does_not_consume_on_refusal(tmp_path) -> None:
    from ai.tools.bus import ToolBus, ToolDenied
    from persistence.approval_store import DurableApprovalStore

    action = "live.order"
    scope = "account:paper"
    parameters = {"symbol": "XAUUSD", "quantity": 1.0, "proposal_id": "p-8", "idempotency_key": "k-8"}
    registry = ToolPermissionRegistry(
        [ToolPermission(action, "1.0.0", ToolRisk.LIVE_TRADING, requires_approval=True)],
        version="live-mode-independent-gate-test",
        approval_store=DurableApprovalStore(tmp_path / "live-mode-approvals.sqlite3"),
    )
    approval = registry.issue_approval(
        action,
        parameters=parameters,
        requester="operator-1",
        scope=scope,
    )
    calls: list[dict[str, object]] = []
    bus = ToolBus(registry, live_mode=False)
    bus.register(action, lambda **kwargs: calls.append(kwargs) or "executed")
    binding = ApprovalInvocationContext.from_parameters(
        requester="operator-1",
        scope=scope,
        parameters=parameters,
    )

    with pytest.raises(ToolDenied) as denied:
        bus.invoke(
            action,
            operator="operator-1",
            allowed_actions={action},
            approved=approval,
            approval_context=binding,
            **parameters,
        )

    assert denied.value.reason_codes == ("live_tool_requires_live_mode",)
    assert calls == []
    assert registry.verify_approval(
        action,
        parameters=parameters,
        requester="operator-1",
        scope=scope,
        approval=approval,
    ), "a live-mode refusal must not spend a human approval"
