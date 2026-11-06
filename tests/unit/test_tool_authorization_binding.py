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
    parameters_hash,
)
from persistence.approval_store import DurableApprovalStore


def _registry(tmp_path) -> ToolPermissionRegistry:
    return ToolPermissionRegistry(
        [ToolPermission("live.order", "1.0.0", ToolRisk.LIVE_TRADING, requires_approval=True)],
        version="permissions-test",
        approval_store=DurableApprovalStore(tmp_path / "approvals.sqlite3"),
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


def test_bare_boolean_approval_cannot_authorize_a_live_tool(tmp_path) -> None:
    assert _registry(tmp_path).review("live.order", approved=True, live_mode=True).reason_codes == (
        "human_approval_required",
    )


def test_approval_is_bound_to_exact_action_parameters_requester_and_scope(tmp_path) -> None:
    registry = _registry(tmp_path)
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


def test_bound_approval_does_not_enable_live_tool_when_live_mode_is_off(tmp_path) -> None:
    registry = _registry(tmp_path)
    approval = _approval(registry)
    assert registry.review(
        "live.order",
        approved=approval,
        live_mode=False,
        parameters={"symbol": "XAUUSD", "quantity": 1.0},
        requester="operator-1",
        scope="account:paper",
    ).reason_codes == ("live_tool_requires_live_mode",)


def test_forged_or_replayed_shape_is_not_an_approval(tmp_path) -> None:
    registry = _registry(tmp_path)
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


def test_direct_review_rejects_every_altered_approval_metadata_field(tmp_path) -> None:
    registry = _registry(tmp_path)
    approval = _approval(registry)
    common = {
        "approved": approval,
        "live_mode": True,
        "parameters": {"symbol": "XAUUSD", "quantity": 1.0},
        "requester": "operator-1",
        "scope": "account:paper",
    }
    altered = (
        replace(approval, action="other.order"),
        replace(approval, parameters_hash="0" * 64),
        replace(approval, requester="operator-2"),
        replace(approval, scope="account:other"),
        replace(approval, binding_hash="0" * 64),
        replace(approval, expires_at=approval.expires_at + 1.0),
    )

    for forged in altered:
        assert not registry.review("live.order", **{**common, "approved": forged}).allowed


def test_blank_approval_scope_is_rejected_at_all_authority_boundaries(tmp_path) -> None:
    registry = _registry(tmp_path)
    parameters = {"symbol": "XAUUSD", "quantity": 1.0}

    with pytest.raises(ValueError):
        registry.issue_approval("live.order", parameters=parameters, requester="operator-1", scope=" ")
    with pytest.raises(ValueError):
        authorization_binding_hash("live.order", parameters, "operator-1", "")
    with pytest.raises(ValueError):
        ApprovalRef(
            ref="forged-ref",
            action="live.order",
            parameters_hash=parameters_hash(parameters),
            requester="operator-1",
            scope="",
            binding_hash="0" * 64,
        )

    approval = _approval(registry)
    review = registry.review(
        "live.order",
        approved=approval,
        live_mode=True,
        parameters=parameters,
        requester="operator-1",
        scope="\t",
    )
    assert review.allowed is False
    assert review.reason_codes == ("approval_binding_required",)


def test_hashing_rejects_non_json_and_non_finite_parameter_values(tmp_path) -> None:
    registry = _registry(tmp_path)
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


def test_duplicate_tool_registration_is_rejected(tmp_path):
    from ai.tools.bus import ToolBus

    bus = ToolBus(_registry(tmp_path))
    bus.register("live.order", lambda **kwargs: kwargs)
    with pytest.raises(ValueError, match="duplicate tool registration"):
        bus.register("live.order", lambda **kwargs: kwargs)


def test_expired_approval_is_refused_and_never_replayed(tmp_path):
    from ai.tools.bus import ToolBus, ToolDenied
    from persistence.approval_store import DurableApprovalStore

    now = [100.0]
    store = DurableApprovalStore(tmp_path / "expiry.sqlite3", clock=lambda: now[0])
    registry = ToolPermissionRegistry(
        [ToolPermission("approved.test", "1.0.0", ToolRisk.READ_ONLY, requires_approval=True)],
        version="expiry-test",
        approval_store=store,
        clock=lambda: now[0],
    )
    approval = registry.issue_approval(
        "approved.test", parameters={"value": 1}, requester="operator-1", scope="account:paper", ttl_seconds=1
    )
    now[0] = 101.0
    assert not registry.verify_approval(
        "approved.test", parameters={"value": 1}, requester="operator-1", scope="account:paper", approval=approval
    )
    bus = ToolBus(registry)
    called = []
    bus.register("approved.test", lambda **kwargs: called.append(kwargs))
    binding = ApprovalInvocationContext.from_parameters(
        requester="operator-1", scope="account:paper", parameters={"value": 1}
    )
    with pytest.raises(ToolDenied):
        bus.invoke(
            "approved.test",
            operator="operator-1",
            allowed_actions={"approved.test"},
            approved=approval,
            approval_context=binding,
            value=1,
        )
    assert called == []


def test_tool_bus_audit_uses_the_existing_durable_writer(monkeypatch):
    from ai.gateway import audit
    from ai.tools.bus import ToolBus

    seen = []

    def writer(entry):
        seen.append(entry)
        return True

    audit.reset_for_testing()
    audit.set_durable_sink(writer)
    try:
        bus = ToolBus(
            ToolPermissionRegistry(
                [ToolPermission("read.test", "1.0.0", ToolRisk.READ_ONLY)],
                version="audit-test",
            )
        )
        bus.register("read.test", lambda **kwargs: {"ok": True})
        bus.invoke("read.test", operator="operator-1", allowed_actions={"read.test"})
        assert seen and seen[-1]["role"] == "tool"
        assert seen[-1]["served_by"] == "tool_bus"
    finally:
        audit.reset_for_testing()
