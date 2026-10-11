from __future__ import annotations

from dataclasses import replace

import pytest

from core.ai_tool_permissions import (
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
    assert _registry().review("live.order", approved=True, live_mode=True).reason_codes == (
        "human_approval_required",
    )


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
    assert registry.review("live.order", **{**common, "parameters": {"symbol": "XAUUSD", "quantity": 2.0}}).reason_codes == (
        "approval_binding_mismatch",
    )
    assert registry.review("live.order", **{**common, "requester": "operator-2"}).reason_codes == (
        "approval_binding_mismatch",
    )
    assert registry.review("live.order", **{**common, "scope": "account:other"}).reason_codes == (
        "approval_binding_mismatch",
    )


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
