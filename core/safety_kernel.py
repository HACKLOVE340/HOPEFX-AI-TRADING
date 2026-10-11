"""Canonical deterministic admission kernel for trading order intents.

This module is deliberately side-effect free: it does not read environment
variables, clocks, brokers, databases, or secrets.  Callers must provide an
explicit, typed snapshot of every proof required for admission.  A missing or
malformed proof is a refusal, never an implicit default to safe.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import math
from typing import Final


class TradingMode(str, Enum):
    PAPER = "paper"
    SHADOW = "shadow"
    LIVE = "live"


class AdmissionCode(str, Enum):
    INVALID_INTENT = "invalid_intent"
    MODE_NOT_ALLOWED = "mode_not_allowed"
    STALE_SIGNAL = "stale_signal"
    QUALITY_NOT_PROVEN = "quality_not_proven"
    EXPOSURE_LIMIT = "exposure_limit"
    RISK_LIMIT = "risk_limit"
    APPROVAL_REQUIRED = "approval_required"
    IDEMPOTENCY_REQUIRED = "idempotency_required"
    DUPLICATE_INTENT = "duplicate_intent"
    KILL_SWITCH_ACTIVE = "kill_switch_active"
    PROTECTION_NOT_PROVEN = "protection_not_proven"
    RECONCILIATION_NOT_PROVEN = "reconciliation_not_proven"


@dataclass(frozen=True)
class SafetyAdmissionRequest:
    """All facts needed to admit one order, captured at one evaluation point."""

    symbol: str
    side: str
    quantity: float
    mode: TradingMode
    evaluated_at: float
    signal_at: float | None
    freshness_ttl_seconds: float
    quality_score: float | None
    quality_verified: bool
    notional: float | None
    exposure_before: float | None
    exposure_after: float | None
    max_exposure: float | None
    max_notional: float | None
    approval_present: bool
    approval_scope: str | None
    approval_bound: bool
    idempotency_key: str | None
    idempotency_seen: bool
    kill_switch_active: bool | None
    protective_orders_required: bool
    protective_orders_verified: bool
    reconciliation_verified: bool


@dataclass(frozen=True)
class SafetyAdmissionDecision:
    """Stable, machine-readable result of one kernel evaluation."""

    allowed: bool
    reason_codes: tuple[AdmissionCode, ...]
    details: tuple[str, ...] = ()

    @property
    def reason(self) -> str:
        return "; ".join(self.details) if self.details else "; ".join(c.value for c in self.reason_codes)


class SafetyAdmissionKernel:
    """Evaluate a complete order proof without performing side effects."""

    _VALID_MODES: Final[frozenset[TradingMode]] = frozenset(TradingMode)
    _VALID_SIDES: Final[frozenset[str]] = frozenset({"buy", "sell"})

    def admit(self, request: SafetyAdmissionRequest) -> SafetyAdmissionDecision:
        failures: list[tuple[AdmissionCode, str]] = []

        def fail(code: AdmissionCode, detail: str) -> None:
            failures.append((code, detail))

        if request.mode not in self._VALID_MODES:
            fail(AdmissionCode.MODE_NOT_ALLOWED, "unknown trading mode")
        if not isinstance(request.symbol, str) or not request.symbol.strip():
            fail(AdmissionCode.INVALID_INTENT, "symbol is required")
        if request.side not in self._VALID_SIDES:
            fail(AdmissionCode.INVALID_INTENT, "side must be buy or sell")
        if not _finite_positive(request.quantity):
            fail(AdmissionCode.INVALID_INTENT, "quantity must be finite and greater than zero")
        if not _finite_nonnegative(request.evaluated_at):
            fail(AdmissionCode.INVALID_INTENT, "evaluation time is not proven")
        if not _finite_positive(request.freshness_ttl_seconds):
            fail(AdmissionCode.STALE_SIGNAL, "freshness TTL is not proven")
        if request.signal_at is None or not _finite_nonnegative(request.signal_at):
            fail(AdmissionCode.STALE_SIGNAL, "signal timestamp is missing")
        elif (
            request.signal_at > request.evaluated_at
            or request.evaluated_at - request.signal_at > request.freshness_ttl_seconds
        ):
            fail(AdmissionCode.STALE_SIGNAL, "signal is stale or from the future")

        if not request.quality_verified or request.quality_score is None or not math.isfinite(request.quality_score):
            fail(AdmissionCode.QUALITY_NOT_PROVEN, "signal quality proof is missing")
        elif request.quality_score < 0.0 or request.quality_score > 1.0:
            fail(AdmissionCode.QUALITY_NOT_PROVEN, "signal quality is outside [0, 1]")

        numeric = (
            (request.notional, "notional"),
            (request.exposure_before, "current exposure"),
            (request.exposure_after, "post-order exposure"),
            (request.max_exposure, "exposure limit"),
            (request.max_notional, "notional limit"),
        )
        for value, label in numeric:
            if value is None or not math.isfinite(value) or value < 0:
                fail(AdmissionCode.EXPOSURE_LIMIT, f"{label} is not proven")
        if all(value is not None and math.isfinite(value) and value >= 0 for value, _ in numeric):
            assert request.notional is not None
            assert request.exposure_before is not None
            assert request.exposure_after is not None
            assert request.max_exposure is not None
            assert request.max_notional is not None
            if request.notional > request.max_notional:
                fail(AdmissionCode.RISK_LIMIT, "order notional exceeds limit")
            if request.exposure_after > request.max_exposure:
                fail(AdmissionCode.EXPOSURE_LIMIT, "post-order exposure exceeds limit")
            if request.exposure_after < request.exposure_before:
                fail(AdmissionCode.INVALID_INTENT, "post-order exposure regresses unexpectedly")

        if request.mode is TradingMode.LIVE:
            if not request.approval_present or request.approval_scope != "live" or not request.approval_bound:
                fail(AdmissionCode.APPROVAL_REQUIRED, "live approval is absent or not bound to this order")
            if not request.idempotency_key or not request.idempotency_key.strip():
                fail(AdmissionCode.IDEMPOTENCY_REQUIRED, "live orders require an idempotency key")
            elif request.idempotency_seen:
                fail(AdmissionCode.DUPLICATE_INTENT, "idempotency key was already used")
            if request.protective_orders_required and not request.protective_orders_verified:
                fail(AdmissionCode.PROTECTION_NOT_PROVEN, "protective orders were not proven before admission")
            if not request.reconciliation_verified:
                fail(AdmissionCode.RECONCILIATION_NOT_PROVEN, "broker reconciliation is not proven")
        elif request.idempotency_key and request.idempotency_seen:
            fail(AdmissionCode.DUPLICATE_INTENT, "idempotency key was already used")

        # A kill-switch read is itself a proof obligation.  ``None`` means the
        # caller could not establish the state and is therefore not safe.
        if request.kill_switch_active is not False:
            fail(AdmissionCode.KILL_SWITCH_ACTIVE, "kill-switch state is active or unavailable")
        if request.protective_orders_required and not request.protective_orders_verified:
            fail(AdmissionCode.PROTECTION_NOT_PROVEN, "protective orders were not proven")
        if not request.reconciliation_verified and request.mode is not TradingMode.LIVE:
            fail(AdmissionCode.RECONCILIATION_NOT_PROVEN, "reconciliation proof is missing")

        if failures:
            return SafetyAdmissionDecision(
                allowed=False,
                reason_codes=tuple(code for code, _ in failures),
                details=tuple(detail for _, detail in failures),
            )
        return SafetyAdmissionDecision(allowed=True, reason_codes=(), details=())


def _finite_positive(value: object) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
        and float(value) > 0
    )


def _finite_nonnegative(value: object) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
        and float(value) >= 0
    )


__all__ = [
    "AdmissionCode",
    "SafetyAdmissionDecision",
    "SafetyAdmissionKernel",
    "SafetyAdmissionRequest",
    "TradingMode",
]
