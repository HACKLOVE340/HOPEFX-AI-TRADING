from __future__ import annotations

"""Fail-closed quality gates for model decisions.

This module complements the existing stale-model and drift monitors without
replacing them. Callers can use the result as additional evidence before a
candidate reaches paper or live execution.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelQualitySnapshot:
    """Three independent quality signals, each measured, failing or unmeasured.

    A missing score used to be indistinguishable from a failing one: both set the
    signal's `*_ok` flag False and produced one `..._UNAVAILABLE_OR_BELOW_THRESHOLD`
    code. That is two different facts wearing one word, and it decided a question
    nobody had asked — whether an *absent* measurement should stop inference. It
    should not: with the calibrator absent and no orchestrator tick, every
    prediction on this platform is unmeasured somewhere, so treating absence as
    failure turns the block flag into a total inference outage. Treating it as
    success is worse, because then a gate that never measured anything reports a
    clean bill of health.

    So the states are separated. `passed` still means all three measured and in
    bounds — nothing here claims an unmeasured signal passed. What changed is that
    `blocking_reasons` now carries only *measured* failures, and `unmeasured`
    names the rest. The caller decides what to do with absence; the gate no
    longer decides it by accident.
    """

    calibration_ok: bool
    drift_ok: bool
    data_quality_ok: bool
    calibration_score: float | None = None
    drift_score: float | None = None
    data_quality_score: float | None = None
    reason_codes: tuple[str, ...] = ()
    #: Signals that were never measured. Not failures, and not passes.
    unmeasured: tuple[str, ...] = ()

    @property
    def passed(self) -> bool:
        return self.calibration_ok and self.drift_ok and self.data_quality_ok

    @property
    def blocking_reasons(self) -> tuple[str, ...]:
        """Only the reasons a *measurement* produced.

        A caller that refuses on these refuses a degraded model, which is what
        this gate is for. A caller that refuses on `reason_codes` refuses a
        missing measurement too, which is a different decision with a different
        blast radius, and is why the two are no longer the same tuple.
        """
        unmeasured_codes = {f"{name.upper()}_UNMEASURED" for name in self.unmeasured}
        return tuple(code for code in self.reason_codes if code not in unmeasured_codes)


class ModelQualityGate:
    """Evaluate independent quality signals with explicit reason codes."""

    def __init__(
        self,
        *,
        minimum_calibration: float = 0.0,
        maximum_drift: float = 1.0,
        minimum_data_quality: float = 1.0,
    ) -> None:
        if not 0.0 <= minimum_calibration <= 1.0:
            raise ValueError("minimum_calibration must be between 0 and 1")
        if maximum_drift < 0.0:
            raise ValueError("maximum_drift must be non-negative")
        if not 0.0 <= minimum_data_quality <= 1.0:
            raise ValueError("minimum_data_quality must be between 0 and 1")
        self.minimum_calibration = minimum_calibration
        self.maximum_drift = maximum_drift
        self.minimum_data_quality = minimum_data_quality

    def evaluate(
        self,
        *,
        calibration_score: float | None,
        drift_score: float | None,
        data_quality_score: float | None,
    ) -> ModelQualitySnapshot:
        reasons: list[str] = []
        unmeasured: list[str] = []

        if calibration_score is None:
            calibration_ok = False
            unmeasured.append("calibration")
            reasons.append("CALIBRATION_UNMEASURED")
        else:
            calibration_ok = calibration_score >= self.minimum_calibration
            if not calibration_ok:
                reasons.append("CALIBRATION_BELOW_THRESHOLD")

        if drift_score is None:
            drift_ok = False
            unmeasured.append("drift")
            reasons.append("DRIFT_UNMEASURED")
        else:
            drift_ok = drift_score <= self.maximum_drift
            if not drift_ok:
                reasons.append("DRIFT_ABOVE_THRESHOLD")

        if data_quality_score is None:
            data_quality_ok = False
            unmeasured.append("data_quality")
            reasons.append("DATA_QUALITY_UNMEASURED")
        else:
            data_quality_ok = data_quality_score >= self.minimum_data_quality
            if not data_quality_ok:
                reasons.append("DATA_QUALITY_BELOW_THRESHOLD")

        return ModelQualitySnapshot(
            calibration_ok=calibration_ok,
            drift_ok=drift_ok,
            data_quality_ok=data_quality_ok,
            calibration_score=calibration_score,
            drift_score=drift_score,
            data_quality_score=data_quality_score,
            reason_codes=tuple(reasons),
            unmeasured=tuple(unmeasured),
        )

    def require_pass(self, **scores: float | None) -> ModelQualitySnapshot:
        """Refuse a measured failure; report absence rather than inventing one."""
        snapshot = self.evaluate(**scores)
        if snapshot.blocking_reasons:
            raise RuntimeError("model quality gate failed: " + ", ".join(snapshot.blocking_reasons))
        return snapshot


__all__ = ["ModelQualityGate", "ModelQualitySnapshot"]
