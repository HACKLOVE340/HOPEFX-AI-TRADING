"""Critical readiness and model checks must fail closed on unknown state."""

import json
import sys
from types import ModuleType, SimpleNamespace

import pytest

from api import health


@pytest.mark.parametrize(
    ("status", "expected_http"),
    [("healthy", 200), ("degraded", 503), ("down", 503), ("unknown", 503)],
)
async def test_readiness_requires_every_critical_check_to_be_healthy(
    monkeypatch: pytest.MonkeyPatch, status: str, expected_http: int
) -> None:
    async def checks() -> list[health.ComponentStatus]:
        return [health.ComponentStatus(name="critical", status=status, critical=True)]

    monkeypatch.setattr(health, "_run_all_checks", checks)
    response = await health.readiness()

    assert response.status_code == expected_http
    body = json.loads(response.body)
    assert body["ready"] is (status == "healthy")
    assert body["failed_critical"] == ([] if status == "healthy" else ["critical"])


@pytest.mark.parametrize(
    ("predictor", "promoted", "expected_status"),
    [
        (None, None, "degraded"),
        (SimpleNamespace(_model=None, version="not-loaded"), None, "degraded"),
        # A loaded model is not a promoted one: this is the paper substitute.
        (SimpleNamespace(_model=object(), version="verified-v1"), None, "degraded"),
        (SimpleNamespace(_model=object(), version="verified-v1"), "verified-v1", "healthy"),
    ],
)
async def test_model_health_requires_a_loaded_predictor(
    monkeypatch: pytest.MonkeyPatch, predictor: object | None, promoted: str | None, expected_status: str
) -> None:
    fake_live_inference = ModuleType("ml.live_inference")
    fake_live_inference._predictor = predictor  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "ml.live_inference", fake_live_inference)
    monkeypatch.setattr(health.os.path, "isfile", lambda _path: True)
    monkeypatch.setattr(health.os.path, "getsize", lambda _path: 1024)
    # The registry's answer, stubbed: "loaded" and "promoted" are different facts,
    # and the probe must not report the first as the second.
    monkeypatch.setattr(
        health,
        "_model_serving_state",
        lambda: {
            "promoted": promoted,
            "summary": "promoted model: verified-v1" if promoted else "no model is promoted",
        },
    )

    status = await health._check_ml_model()

    assert status.status == expected_status
    assert status.critical is True
    loaded = predictor is not None and getattr(predictor, "_model", None) is not None
    if expected_status == "healthy":
        assert "does not exercise inference" in status.detail
    elif loaded:
        # Loaded from a paper substitute: the caveat is in the status, not a log.
        assert "under a paper caveat" in status.detail
    else:
        assert "inference is unverified" in status.detail
