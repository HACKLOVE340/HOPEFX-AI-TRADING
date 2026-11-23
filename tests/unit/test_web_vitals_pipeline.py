# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""tests/unit/test_web_vitals_pipeline.py

Master mission (R-15 from technology dossier): Browser Web Vitals
collection and reporting pipeline.

Verifies that the Web Vitals backend endpoint:
- Accepts valid metric reports (LCP, INP, CLS, TTFB, FCP)
- Rejects invalid metric names
- Rejects implausible values
- Stores None values as None (never as zero)
- Aggregates metrics correctly (mean, min, max, p75, ratings)
- Reports unavailable metrics as unavailable (not as healthy zeros)
- Handles batch reporting
- Health endpoint reports operational status
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


def _get_router():
    """Get the web_vitals router directly for testing."""
    from api.web_vitals import router

    return router


def _sign_in(app, role: str = "starter"):
    """Authenticate every request to ``app`` as a user of ``role``.

    Reporting requires a signed-in user (owner decision 2026-11-23, "Require
    login"), so the tests that exercise validation and storage sign in as the
    lowest real role. The refusal itself is pinned by the two
    ``..._refuses_an_anonymous_caller`` tests below, which do not sign in.
    """
    from api.auth import TokenPayload, get_current_user

    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="test-user", role=role)


def _anonymous_client():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from api.web_vitals import router

    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_report_refuses_an_anonymous_caller():
    """POST /report without a token is 401 and stores nothing."""
    from api.web_vitals import _buffer, _buffer_lock

    with _buffer_lock:
        _buffer.clear()

    response = _anonymous_client().post(
        "/api/web-vitals/report",
        json={"metric": "LCP", "value": 1200.5, "rating": "good"},
    )

    assert response.status_code == 401, response.text
    with _buffer_lock:
        assert len(_buffer) == 0


def test_report_batch_refuses_an_anonymous_caller():
    """POST /report-batch without a token is 401 and stores nothing."""
    from api.web_vitals import _buffer, _buffer_lock

    with _buffer_lock:
        _buffer.clear()

    response = _anonymous_client().post(
        "/api/web-vitals/report-batch",
        json={"reports": [{"metric": "LCP", "value": 1000, "rating": "good"}]},
    )

    assert response.status_code == 401, response.text
    with _buffer_lock:
        assert len(_buffer) == 0


def test_the_lowest_real_role_may_report():
    """A ``starter`` account (the free tier) is enough: this is telemetry, not a privilege."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from api.web_vitals import _buffer, _buffer_lock, router

    with _buffer_lock:
        _buffer.clear()

    app = FastAPI()
    app.include_router(router)
    _sign_in(app, role="starter")
    response = TestClient(app).post(
        "/api/web-vitals/report",
        json={"metric": "TTFB", "value": 80, "rating": "good"},
    )

    assert response.status_code == 200, response.text
    with _buffer_lock:
        assert len(_buffer) == 1


def test_report_accepts_valid_metric():
    """A valid metric report is accepted and stored."""
    from api.web_vitals import _buffer, _buffer_lock

    # Clear buffer
    with _buffer_lock:
        _buffer.clear()

    from fastapi.testclient import TestClient
    from api.web_vitals import router
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(router)
    _sign_in(app)
    client = TestClient(app)

    response = client.post(
        "/api/web-vitals/report",
        json={
            "metric": "LCP",
            "value": 1200.5,
            "rating": "needs-improvement",
            "id": "test-lcp-1",
            "routing": "/dashboard",
            "device": "desktop",
            "connection": "4g",
        },
    )

    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert response.json()["metric"] == "LCP"

    with _buffer_lock:
        assert len(_buffer) == 1
        assert _buffer[0]["metric"] == "LCP"
        assert _buffer[0]["value"] == 1200.5
        assert _buffer[0]["rating"] == "needs-improvement"


def test_report_accepts_cls_metric():
    """CLS (unitless) is accepted."""
    from api.web_vitals import _buffer, _buffer_lock

    with _buffer_lock:
        _buffer.clear()

    from fastapi.testclient import TestClient
    from api.web_vitals import router
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(router)
    _sign_in(app)
    client = TestClient(app)

    response = client.post(
        "/api/web-vitals/report",
        json={"metric": "CLS", "value": 0.05, "rating": "good"},
    )

    assert response.status_code == 200
    assert response.json()["metric"] == "CLS"


def test_report_rejects_invalid_metric_name():
    """An invalid metric name is rejected with 400."""
    from fastapi.testclient import TestClient
    from api.web_vitals import router
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(router)
    _sign_in(app)
    client = TestClient(app)

    response = client.post(
        "/api/web-vitals/report",
        json={"metric": "FOP", "value": 100},
    )

    assert response.status_code == 400
    assert "Invalid metric name" in response.json()["detail"]


def test_report_rejects_implausible_value():
    """An implausibly large value is rejected."""
    from fastapi.testclient import TestClient
    from api.web_vitals import router
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(router)
    _sign_in(app)
    client = TestClient(app)

    response = client.post(
        "/api/web-vitals/report",
        json={"metric": "LCP", "value": 99999999.0},
    )

    assert response.status_code == 400
    assert "Invalid LCP value" in response.json()["detail"]


def test_report_rejects_negative_value():
    """A negative value is rejected."""
    from fastapi.testclient import TestClient
    from api.web_vitals import router
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(router)
    _sign_in(app)
    client = TestClient(app)

    response = client.post(
        "/api/web-vitals/report",
        json={"metric": "INP", "value": -5.0},
    )

    assert response.status_code == 400


def test_report_stores_none_as_none():
    """A missing value is stored as None, not as zero."""
    from api.web_vitals import _buffer, _buffer_lock

    with _buffer_lock:
        _buffer.clear()

    from fastapi.testclient import TestClient
    from api.web_vitals import router
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(router)
    _sign_in(app)
    client = TestClient(app)

    response = client.post(
        "/api/web-vitals/report",
        json={"metric": "FCP", "value": None, "rating": None},
    )

    assert response.status_code == 200

    with _buffer_lock:
        assert len(_buffer) == 1
        assert _buffer[0]["value"] is None  # None stays None, never zero
        assert _buffer[0]["rating"] is None


def test_metrics_aggregation_excludes_none():
    """Aggregation excludes None values from statistics."""
    from api.web_vitals import _buffer, _buffer_lock

    with _buffer_lock:
        _buffer.clear()

    from fastapi.testclient import TestClient
    from api.web_vitals import router
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(router)
    _sign_in(app)
    client = TestClient(app)

    # Report some valid and some None values
    for v in [100, 200, 300]:
        client.post("/api/web-vitals/report", json={"metric": "LCP", "value": v, "rating": "good"})
    client.post("/api/web-vitals/report", json={"metric": "LCP", "value": None})

    # Get metrics (need auth — use a mock dependency override)
    from api.auth import TokenPayload

    def _override_get_current_user():
        return TokenPayload(sub="test-user", role="user")

    app.dependency_overrides[__import__("api.auth", fromlist=["get_current_user"]).get_current_user] = (
        _override_get_current_user
    )
    app.dependency_overrides[__import__("api.auth", fromlist=["require_role"]).require_role] = lambda *args, **kwargs: (
        _override_get_current_user()
    )

    response = client.get("/api/web-vitals/metrics")

    assert response.status_code == 200
    metrics = response.json()["metrics"]
    lcp = metrics["LCP"]

    assert lcp["available"] is True
    assert lcp["count"] == 3  # None excluded from count
    assert lcp["mean"] == 200.0
    assert lcp["min"] == 100.0
    assert lcp["max"] == 300.0


def test_metrics_reports_unavailable_for_no_data():
    """Metrics with no data are reported as unavailable, not as zeros."""
    from api.web_vitals import _buffer, _buffer_lock

    with _buffer_lock:
        _buffer.clear()

    from fastapi.testclient import TestClient
    from api.web_vitals import router
    from fastapi import FastAPI
    from api.auth import TokenPayload, get_current_user

    app = FastAPI()
    app.include_router(router)
    _sign_in(app)
    client = TestClient(app)

    def _override_user():
        return TokenPayload(sub="test-user", role="user")

    app.dependency_overrides[get_current_user] = _override_user

    response = client.get("/api/web-vitals/metrics")

    assert response.status_code == 200
    metrics = response.json()["metrics"]

    for metric_name in ["LCP", "INP", "CLS", "TTFB", "FCP"]:
        assert metrics[metric_name]["available"] is False
        assert metrics[metric_name]["count"] == 0
        assert metrics[metric_name]["mean"] is None  # None, not zero


def test_batch_report():
    """Batch reporting accepts valid reports and rejects invalid ones."""
    from api.web_vitals import _buffer, _buffer_lock

    with _buffer_lock:
        _buffer.clear()

    from fastapi.testclient import TestClient
    from api.web_vitals import router
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(router)
    _sign_in(app)
    client = TestClient(app)

    response = client.post(
        "/api/web-vitals/report-batch",
        json={
            "reports": [
                {"metric": "LCP", "value": 1000, "rating": "good"},
                {"metric": "INVALID", "value": 100},  # rejected
                {"metric": "CLS", "value": 0.1, "rating": "good"},
            ]
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["ok"] is True
    assert data["accepted"] == 2
    assert data["rejected"] == 1


def test_health_endpoint():
    """The health endpoint reports operational status, to an anonymous caller.

    It stays open on purpose: it returns only the buffer's size and capacity,
    the same class as ``/ws/live/stats``. Not signed in here so that a gate
    added to it later is noticed rather than masked by the fixture.
    """
    from fastapi.testclient import TestClient
    from api.web_vitals import router
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)

    response = client.get("/api/web-vitals/health")

    assert response.status_code == 200
    data = response.json()
    assert data["pipeline"] == "web_vitals"
    assert data["status"] == "operational"
    assert "buffered_reports" in data


def test_router_registered_in_registry():
    """The web_vitals router is registered in the router registry."""
    import inspect

    import core.router_registry as rr

    source = inspect.getsource(rr)
    assert "from api.web_vitals import router" in source
    assert "web_vitals_router" in source
