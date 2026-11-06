"""Synthetic end-to-end lifecycle fault coverage; no broker or live provider is used."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest
from fastapi import HTTPException

from api.ai_memory import _storage_available, memory_correct
from core.ai_operations import HealthObservation, should_rollback
from core.ai_tool_permissions import ToolPermission, ToolPermissionRegistry, ToolRisk
from core.safety_kernel import AdmissionCode, SafetyAdmissionKernel, SafetyAdmissionRequest, TradingMode
from ml.model_eligibility import active_model_eligibility
from persistence.approval_store import DurableApprovalStore


def _paper(**overrides: object) -> SafetyAdmissionRequest:
    base = SafetyAdmissionRequest(
        symbol="XAUUSD",
        side="buy",
        quantity=1.0,
        mode=TradingMode.PAPER,
        evaluated_at=100.0,
        signal_at=99.0,
        freshness_ttl_seconds=5.0,
        quality_score=0.8,
        quality_verified=True,
        notional=100.0,
        exposure_before=100.0,
        exposure_after=200.0,
        max_exposure=1_000.0,
        max_notional=500.0,
        approval_present=False,
        approval_scope=None,
        approval_bound=False,
        idempotency_key=None,
        idempotency_seen=False,
        kill_switch_active=False,
        protective_orders_required=False,
        protective_orders_verified=True,
        reconciliation_verified=True,
    )
    return replace(base, **overrides)


def test_malformed_memory_request_fails_before_any_write() -> None:
    with pytest.raises(HTTPException) as raised:
        asyncio.run(memory_correct("synthetic-entry", {}))

    assert raised.value.status_code == 400
    assert "correction" in str(raised.value.detail)


def test_memory_dependency_failure_is_not_reported_as_empty_or_success() -> None:
    with pytest.raises(HTTPException) as raised:
        with _storage_available():
            raise RuntimeError("synthetic database outage")

    assert raised.value.status_code == 503
    assert "temporarily unavailable" in str(raised.value.detail)


def test_agent_paper_tool_requires_bound_human_approval_and_revocation_wins(tmp_path) -> None:
    registry = ToolPermissionRegistry(
        [ToolPermission("paper_order", "v1", ToolRisk.PAPER_TRADING, requires_approval=True)],
        "v1",
        approval_store=DurableApprovalStore(tmp_path / "approvals.sqlite3"),
    )
    parameters = {"symbol": "XAUUSD", "quantity": 1}

    denied = registry.review("paper_order", live_mode=False, parameters=parameters, requester="agent-a", scope="paper")
    approval = registry.issue_approval("paper_order", parameters=parameters, requester="agent-a", scope="paper")
    allowed = registry.review(
        "paper_order",
        approved=approval,
        live_mode=False,
        parameters=parameters,
        requester="agent-a",
        scope="paper",
    )
    assert not denied.allowed
    assert "human_approval_required" in denied.reason_codes
    assert allowed.allowed

    assert registry.revoke_approval(approval.ref, revoked_by="operator")
    revoked = registry.review(
        "paper_order",
        approved=approval,
        live_mode=False,
        parameters=parameters,
        requester="agent-a",
        scope="paper",
    )
    assert not revoked.allowed


def test_model_registry_dependency_failure_is_ineligible(monkeypatch) -> None:
    from ml import model_registry

    def unavailable():
        raise RuntimeError("synthetic registry outage")

    monkeypatch.setattr(model_registry, "get_registry", unavailable)

    result = active_model_eligibility("XAUUSD")

    assert not result.allowed
    assert result.code == "REGISTRY_UNAVAILABLE"


def test_paper_request_is_admitted_only_with_complete_proof() -> None:
    decision = SafetyAdmissionKernel().admit(_paper())

    assert decision.allowed
    assert decision.reason_codes == ()


def test_kill_switch_propagates_to_paper_admission_before_side_effect() -> None:
    decision = SafetyAdmissionKernel().admit(_paper(kill_switch_active=True))

    assert not decision.allowed
    assert AdmissionCode.KILL_SWITCH_ACTIVE in decision.reason_codes


def test_malformed_signal_and_stale_request_fail_closed() -> None:
    stale = SafetyAdmissionKernel().admit(_paper(signal_at=90.0))
    malformed = SafetyAdmissionKernel().admit(_paper(quantity=float("nan")))

    assert not stale.allowed
    assert AdmissionCode.STALE_SIGNAL in stale.reason_codes
    assert not malformed.allowed


def test_operations_rollback_is_selected_when_post_repair_health_regresses() -> None:
    baseline = HealthObservation("baseline", "healthy", ({"name": "runner", "status": "ok"},))
    degraded = HealthObservation("candidate", "critical", ({"name": "runner", "status": "down"},))

    decision = should_rollback(baseline, degraded)

    assert decision.action.value == "rollback"
    assert decision.status.value == "blocked"
    assert "post_repair_health_regressed" in decision.reason_codes


def test_operations_refuse_rollback_comparison_without_healthy_baseline() -> None:
    baseline = HealthObservation("baseline", "unknown", ({"name": "runner", "status": "unknown"},))
    candidate = HealthObservation("candidate", "healthy", ({"name": "runner", "status": "ok"},))

    with pytest.raises(ValueError, match="healthy baseline"):
        should_rollback(baseline, candidate)


def test_concurrent_identical_paper_admissions_are_deterministic_and_side_effect_free() -> None:
    kernel = SafetyAdmissionKernel()
    request = _paper()

    with ThreadPoolExecutor(max_workers=8) as pool:
        decisions = list(pool.map(kernel.admit, [request] * 32))

    assert all(decision.allowed for decision in decisions)
    assert {decision.reason_codes for decision in decisions} == {()}
