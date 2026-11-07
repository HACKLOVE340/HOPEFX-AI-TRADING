from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ai.policy import roles as policy
from api.ai_core import router
from api.auth import TokenPayload, get_current_user


def _client(role: str = "superadmin") -> TestClient:  # AI Core is Super Admin only (owner decision 2026-10-20)
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="op-super", role=role)
    return TestClient(app)


def test_defensive_intelligence_contract_is_live_and_explicit(monkeypatch: pytest.MonkeyPatch) -> None:
    from ai import telemetry
    from ai.hub import capabilities

    monkeypatch.setattr(
        telemetry,
        "snapshot",
        lambda **_: {
            "host": {"cpu": {"value": 12.0}},
            "agents": {},
            "security": {},
            "neural_engine": {"reachable": True},
            "unmeasured": {"gpu": "probe unavailable"},
        },
    )
    monkeypatch.setattr(
        capabilities,
        "coverage",
        lambda: {
            "total": 2,
            "live": 1,
            "staged": 1,
            "planned": 0,
            "verified": 1,
            "checked": 2,
            "discrepancies": [],
            "readiness_measured": 1,
            "readiness_unknown_reachability": 1,
        },
    )
    monkeypatch.setattr(
        capabilities,
        "readiness_report",
        lambda: {
            "detector.sequence": {
                "declared_state": "staged",
                "implementation": "pass",
                "production_reachability": "unknown",
            },
        },
    )

    body = _client().get("/api/ai-core/defensive-intelligence").json()

    assert body["status"] in {"measured", "degraded", "unmeasured"}
    assert body["evidence"]["source"] == "ai-core-live-read-surface"
    assert body["unmeasured"]
    assert all(item["reason"] for item in body["unmeasured"])
    assert body["detectors"][0]["status"] == "unmeasured"
    assert body["capabilities"]["verified"] == 1
    assert body["agent"]["external_execution"] == "refused"
    assert "prompt" not in str(body).lower()


def test_defensive_intelligence_is_refused_below_admin() -> None:
    response = _client("trader").get("/api/ai-core/defensive-intelligence")
    assert response.status_code == 403


def test_new_route_has_a_declared_policy_row() -> None:
    capability = policy.capability_for("ai_core_defensive_intelligence")
    assert capability is not None
    assert capability.tier == policy.VIEW


def test_detector_rows_point_at_the_model_block_instead_of_repeating_an_unknown() -> None:
    """Drift and calibration are model properties, measured once.

    The panel printed "unmeasured" beside every one of 233 capability rows —
    466 identical unknowns, which is what a broken panel and a healthy one look
    like at the same time. The rows now say `not_applicable` and the endpoints
    says which model is in which state.
    """

    body = _client().get("/api/ai-core/defensive-intelligence").json()

    assert body["models"]["drift"]["status"]
    assert body["models"]["drift"]["reason"]
    assert body["models"]["calibration"]["status"] in {"measured", "unmeasured"}
    assert body["models"]["calibration"]["reason"]
    for row in body["detectors"]:
        assert row["drift"] == "not_applicable"
        assert row["calibration"] == "not_applicable"


def test_the_model_block_reports_each_monitored_model_and_why(monkeypatch: pytest.MonkeyPatch) -> None:
    from ml import drift_detector

    class _FakeDetector:
        def get_all_drift(self) -> dict:
            return {
                "drift_reports": [
                    {"model": "lstm_signal", "status": "reference_insufficient", "n_reference": 0, "n_window": 0},
                    {"model": "xgb_macro", "status": "stable", "n_reference": 250, "n_window": 120},
                ],
                "total": 2,
                "models_measured": 1,
                "models_unmeasured": 1,
                "models_drifted": 0,
                "status_counts": {"reference_insufficient": 1, "stable": 1},
                "overall_status": "reference_insufficient",
                "last_observation_at": "2026-11-03T00:00:00+00:00",
                "last_checked": "2026-11-03T00:00:00+00:00",
            }

    monkeypatch.setattr(drift_detector, "get_drift_detector", lambda: _FakeDetector())

    from ai.core import calibration

    monkeypatch.setattr(
        calibration, "summary", lambda: {"market_analyst": {"recorded": 12, "resolved": 9, "correct": 6}}
    )
    monkeypatch.setattr(calibration, "gaps", lambda **_: [{"agent": "market_analyst", "band": "0.6-0.7"}])

    body = _client().get("/api/ai-core/defensive-intelligence").json()
    drift = body["models"]["drift"]

    assert drift["status"] == "reference_insufficient"
    assert drift["models_monitored"] == 2
    assert drift["models_unmeasured"] == 1
    by_model = {row["model"]: row for row in drift["models"]}
    # A model with no reference says how far from one it is, in the tracker's own units.
    assert by_model["lstm_signal"]["status"] == "reference_insufficient"
    assert "100 needed" in by_model["lstm_signal"]["reason"]
    assert by_model["lstm_signal"]["reference_samples"] == 0
    assert by_model["xgb_macro"]["reason"] == "the live window matches the measured reference"

    calibration_block = body["models"]["calibration"]
    assert calibration_block["status"] == "measured"
    assert calibration_block["resolved_predictions"] == 9
    assert calibration_block["agents"]["market_analyst"]["correct"] == 6
    assert calibration_block["gaps"] == [{"agent": "market_analyst", "band": "0.6-0.7"}]


def test_a_drift_detector_that_raises_is_unmeasured_not_healthy(monkeypatch: pytest.MonkeyPatch) -> None:
    from ml import drift_detector

    def _explode() -> object:
        raise RuntimeError("no tracker in this process")

    monkeypatch.setattr(drift_detector, "get_drift_detector", _explode)

    body = _client().get("/api/ai-core/defensive-intelligence").json()

    assert body["models"]["drift"]["status"] == "unmeasured"
    assert "unavailable" in body["models"]["drift"]["reason"]
    assert body["status"] in {"degraded", "unmeasured"}


def test_calibration_with_nothing_resolved_is_unmeasured(monkeypatch: pytest.MonkeyPatch) -> None:
    from ai.core import calibration

    monkeypatch.setattr(calibration, "summary", lambda: {})
    monkeypatch.setattr(calibration, "gaps", lambda **_: [])

    body = _client().get("/api/ai-core/defensive-intelligence").json()

    assert body["models"]["calibration"]["status"] == "unmeasured"
    assert body["models"]["calibration"]["resolved_predictions"] == 0
    assert "no agent has resolved" in body["models"]["calibration"]["reason"]


@pytest.mark.parametrize(
    ("status", "reference", "window", "expected"),
    [
        ("reference_insufficient", 0, 0, "0 measured out-of-sample probabilities against the 100 needed"),
        ("reference_insufficient", 40, 0, "40 measured out-of-sample probabilities against the 100 needed"),
        ("warming_up", 200, 3, "3 live probabilities against the 30 needed"),
        ("evaluation_unavailable", 200, 100, "could not be evaluated"),
        ("stable", 200, 100, "matches the measured reference"),
        ("drift_detected", 200, 100, "no longer matches the measured reference"),
        ("not_monitored", 0, 0, "no drift tracker in this process"),
        ("something_new", 0, 0, "treated as unmeasured"),
    ],
)
def test_drift_reason_is_in_the_units_that_would_change_it(
    status: str, reference: int, window: int, expected: str
) -> None:
    from api.ai_core import _drift_reason

    assert expected in _drift_reason(status, reference_samples=reference, window_samples=window)
