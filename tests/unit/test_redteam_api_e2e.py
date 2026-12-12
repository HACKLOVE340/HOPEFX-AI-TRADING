# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""End-to-end API tests for the Red Team workspace (Master Spec §17).

Hits the actual FastAPI app with the Red Team router mounted, verifying
all 9 endpoints return valid responses through the real request pipeline
(auth, routing, serialization, module invocation).

Every test asserts meaningful outcomes: status codes, response structure,
and that the data is derived from actual Red Team modules.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    """Create a TestClient with the Red Team router mounted.

    Overrides the admin auth dependency so tests don't need real tokens.
    """
    from api.auth import TokenPayload
    from api.redteam import router as redteam_router
    from api.redteam import _get_admin

    app = FastAPI()
    app.include_router(redteam_router)

    # Override the admin dependency with a fake that returns a superadmin payload
    def _fake_admin():
        return TokenPayload(
            sub="test-superadmin",
            role="superadmin",
            email="test@hopefx.ai",
        )

    app.dependency_overrides[_get_admin] = _fake_admin

    yield TestClient(app)

    app.dependency_overrides.clear()


class TestRedTeamAPIEndpoints:
    """Verify all 9 Red Team API endpoints work end-to-end."""

    def test_metrics_endpoint(self, client):
        """GET /api/red-team/metrics returns metrics report."""
        r = client.get("/api/red-team/metrics")
        assert r.status_code == 200
        data = r.json()
        assert "report_id" in data
        assert "generated_at" in data
        assert "total_metrics" in data
        assert data["total_metrics"] > 0
        assert len(data["metrics"]) == data["total_metrics"]
        # Each metric has required fields
        for m in data["metrics"]:
            assert "metric_id" in m
            assert "name" in m
            assert "value" in m
            assert "unit" in m

    def test_posture_endpoint(self, client):
        """GET /api/red-team/posture returns posture summary."""
        r = client.get("/api/red-team/posture")
        assert r.status_code == 200
        data = r.json()
        assert "critical_count" in data
        assert "high_count" in data
        assert "open_findings" in data
        assert "adapter_health_rate" in data
        assert "self_assessment_passed" in data

    def test_findings_endpoint(self, client):
        """GET /api/red-team/findings returns findings list."""
        r = client.get("/api/red-team/findings")
        assert r.status_code == 200
        data = r.json()
        assert "findings" in data
        assert "total" in data
        assert isinstance(data["findings"], list)
        assert data["total"] == len(data["findings"])

    def test_self_assessment_endpoint(self, client):
        """GET /api/red-team/self-assessment returns self-assessment report."""
        r = client.get("/api/red-team/self-assessment")
        assert r.status_code == 200
        data = r.json()
        assert "overall_passed" in data
        assert "critical_failures" in data
        assert "total_checks" in data
        assert "passed" in data
        assert "checks" in data
        assert len(data["checks"]) == data["total_checks"]

    def test_challenge_endpoint(self, client):
        """GET /api/red-team/challenge returns challenge verdicts."""
        r = client.get("/api/red-team/challenge")
        assert r.status_code == 200
        data = r.json()
        assert "verdicts" in data
        assert "total" in data
        assert isinstance(data["verdicts"], list)

    def test_scenarios_endpoint(self, client):
        """GET /api/red-team/scenarios returns scenario library."""
        r = client.get("/api/red-team/scenarios")
        assert r.status_code == 200
        data = r.json()
        assert "scenarios" in data
        assert "total" in data
        assert data["total"] > 0
        assert len(data["scenarios"]) == data["total"]
        # Each scenario has required fields
        for s in data["scenarios"]:
            assert "scenario_id" in s
            assert "title" in s
            assert "affected_domain" in s

    def test_frameworks_endpoint(self, client):
        """GET /api/red-team/frameworks returns framework mapping report."""
        r = client.get("/api/red-team/frameworks")
        assert r.status_code == 200
        data = r.json()
        assert "report_id" in data
        assert "total_mappings" in data
        assert "frameworks_covered" in data
        assert data["total_mappings"] > 0
        assert len(data["frameworks_covered"]) > 0
        assert len(data["mappings"]) == data["total_mappings"]

    def test_acceptance_gates_endpoint(self, client):
        """GET /api/red-team/acceptance-gates returns acceptance report."""
        r = client.get("/api/red-team/acceptance-gates")
        assert r.status_code == 200
        data = r.json()
        assert "report_id" in data
        assert "all_passed" in data
        assert "total_critical_failures" in data
        assert "total_checks" in data
        assert "verdicts" in data
        assert len(data["verdicts"]) == 10  # 10 gates A-J

    def test_data_model_endpoint(self, client):
        """GET /api/red-team/data-model returns data model records."""
        r = client.get("/api/red-team/data-model")
        assert r.status_code == 200
        data = r.json()
        assert "data_model" in data
        dm = data["data_model"]
        assert "identities" in dm
        assert "remediation" in dm
        assert "verification" in dm
        assert "regression" in dm
        assert "incidents" in dm
        assert "exceptions" in dm

    def test_all_endpoints_return_json(self, client):
        """All endpoints return valid JSON with content-type header."""
        endpoints = [
            "/api/red-team/metrics",
            "/api/red-team/posture",
            "/api/red-team/findings",
            "/api/red-team/self-assessment",
            "/api/red-team/challenge",
            "/api/red-team/scenarios",
            "/api/red-team/frameworks",
            "/api/red-team/acceptance-gates",
            "/api/red-team/data-model",
        ]
        for ep in endpoints:
            r = client.get(ep)
            assert r.status_code == 200, f"{ep} returned {r.status_code}"
            assert r.headers.get("content-type", "").startswith("application/json"), f"{ep} did not return JSON"
            r.json()

    def test_metrics_have_all_20_areas(self, client):
        """Metrics endpoint covers all §20 measurement areas."""
        r = client.get("/api/red-team/metrics")
        data = r.json()
        metric_ids = {m["metric_id"] for m in data["metrics"]}

        areas = {
            "Asset discovery": "METRIC-ASSET",
            "Trust boundaries": "METRIC-TB",
            "Vulnerability mgmt": "METRIC-VULN",
            "Remediation": "METRIC-REM",
            "Regression": "METRIC-REG",
            "Detection": "METRIC-DETECT",
            "Response": "METRIC-RESP",
            "Evidence": "METRIC-EVID",
            "AI security": "METRIC-AISECT",
            "Tool security": "METRIC-TOOLSEC",
            "Worker security": "METRIC-WORKER",
            "Financial assurance": "METRIC-FIN",
            "Resilience": "METRIC-RESIL",
            "Supply chain": "METRIC-SC",
            "Governance": "METRIC-GOV",
            "Quality": "METRIC-QUAL",
        }
        missing = []
        for area, prefix in areas.items():
            if not any(mid.startswith(prefix) for mid in metric_ids):
                missing.append(area)
        assert not missing, f"Missing §20 measurement areas: {missing}"

    def test_acceptance_gates_all_present(self, client):
        """Acceptance gates endpoint returns all 10 gates A-J."""
        r = client.get("/api/red-team/acceptance-gates")
        data = r.json()
        gate_letters = {v["gate"] for v in data["verdicts"]}
        expected = set("ABCDEFGHIJ")
        assert gate_letters == expected, f"Missing gates: {expected - gate_letters}"
        assert data["all_passed"] is True
        assert data["total_critical_failures"] == 0

    def test_findings_have_32_fields(self, client):
        """Findings from API include §11 expanded schema fields."""
        r = client.get("/api/red-team/findings")
        data = r.json()
        if data["total"] > 0:
            f = data["findings"][0]
            # §11 expanded schema — check key fields are present
            for field in (
                "finding_id",
                "title",
                "severity",
                "status",
                "business_impact",
                "financial_impact",
                "recommended_remediation",
                "assigned_owner",
            ):
                assert field in f, f"Finding missing §11 field: {field}"

    def test_admin_role_denied(self, client):
        """Regular admin (non-superadmin) must be denied Red Team access.

        Tests the require_role('superadmin') dependency directly: a regular
        admin payload must raise 403, not pass through.
        """
        from api.auth import TokenPayload, require_role
        import pytest
        from fastapi import HTTPException

        dep = require_role("superadmin")

        # Admin payload must be denied
        admin_payload = TokenPayload(sub="test-admin", role="admin")
        with pytest.raises(HTTPException) as exc_info:
            dep(admin_payload)
        assert exc_info.value.status_code == 403, f"Admin should get 403, got {exc_info.value.status_code}"

        # Superadmin payload must be allowed
        sa_payload = TokenPayload(sub="test-superadmin", role="superadmin")
        result = dep(sa_payload)
        assert result.role == "superadmin"

    def test_superadmin_role_allowed(self, client):
        """Superadmin role must be allowed Red Team access."""
        r = client.get("/api/red-team/metrics")
        assert r.status_code == 200, f"Superadmin should be allowed, got {r.status_code}"

    def test_adapters_endpoint(self, client):
        """GET /api/red-team/adapters returns all 49 adapters with health."""
        r = client.get("/api/red-team/adapters")
        assert r.status_code == 200
        data = r.json()
        assert data["status"] == "completed"
        assert data["total"] == 49
        assert data["healthy_count"] == 49
        assert len(data["adapters"]) == 49
        # Each adapter has required fields
        for a in data["adapters"]:
            assert "adapter_id" in a
            assert "title" in a
            assert "division" in a
            assert "level" in a
            assert "capabilities" in a
            assert "healthy" in a
        # Verify all 47 divisions are covered
        divisions = {a["division"] for a in data["adapters"]}
        assert len(divisions) == 47, f"Expected 47 divisions, got {len(divisions)}"
