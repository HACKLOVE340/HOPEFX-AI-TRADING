"""Negative coverage for the canonical trading safety admission kernel."""

from __future__ import annotations

from dataclasses import replace

from core.safety_kernel import (
    AdmissionCode,
    SafetyAdmissionKernel,
    SafetyAdmissionRequest,
    TradingMode,
)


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


def test_complete_paper_proof_is_admitted() -> None:
    decision = SafetyAdmissionKernel().admit(_paper())
    assert decision.allowed
    assert decision.reason_codes == ()


def test_stale_signal_is_rejected_before_submission() -> None:
    decision = SafetyAdmissionKernel().admit(_paper(signal_at=90.0))
    assert not decision.allowed
    assert AdmissionCode.STALE_SIGNAL in decision.reason_codes


def test_unverified_quality_is_fail_closed() -> None:
    decision = SafetyAdmissionKernel().admit(_paper(quality_score=None, quality_verified=False))
    assert not decision.allowed
    assert AdmissionCode.QUALITY_NOT_PROVEN in decision.reason_codes


def test_exposure_and_notional_limits_are_enforced() -> None:
    decision = SafetyAdmissionKernel().admit(_paper(notional=600.0, exposure_after=1_001.0))
    assert not decision.allowed
    assert AdmissionCode.RISK_LIMIT in decision.reason_codes
    assert AdmissionCode.EXPOSURE_LIMIT in decision.reason_codes


def test_live_requires_bound_approval_idempotency_protection_and_reconciliation() -> None:
    decision = SafetyAdmissionKernel().admit(
        _paper(
            mode=TradingMode.LIVE,
            signal_at=100.0,
            approval_present=False,
            idempotency_key=None,
            protective_orders_required=True,
            protective_orders_verified=False,
            reconciliation_verified=False,
        )
    )
    assert not decision.allowed
    assert {
        AdmissionCode.APPROVAL_REQUIRED,
        AdmissionCode.IDEMPOTENCY_REQUIRED,
        AdmissionCode.PROTECTION_NOT_PROVEN,
        AdmissionCode.RECONCILIATION_NOT_PROVEN,
    }.issubset(set(decision.reason_codes))


def test_duplicate_idempotency_key_and_active_kill_switch_are_rejected() -> None:
    decision = SafetyAdmissionKernel().admit(
        _paper(idempotency_key="already-used", idempotency_seen=True, kill_switch_active=True)
    )
    assert not decision.allowed
    assert AdmissionCode.DUPLICATE_INTENT in decision.reason_codes
    assert AdmissionCode.KILL_SWITCH_ACTIVE in decision.reason_codes


def test_missing_reconciliation_proof_is_rejected_even_for_paper() -> None:
    decision = SafetyAdmissionKernel().admit(_paper(reconciliation_verified=False))
    assert not decision.allowed
    assert AdmissionCode.RECONCILIATION_NOT_PROVEN in decision.reason_codes
