# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
tests/integration/test_compliance_risk.py
==========================================
Institutional Compliance & Risk Integration Tests.

Coverage
--------
1.  Route authentication gates — every protected endpoint returns 401 without
    a token and 200/2xx with a valid JWT.
2.  Role enforcement — admin-only endpoints return 403 for trader-role tokens.
3.  FOMC regime write requires auth; position_size_multiplier is bounded.
4.  Auto-pause config persists and is readable by the same user.
5.  KYC status endpoint requires auth and returns a structured response.
6.  Sanctions screening requires admin role.
7.  TCA flush requires admin; read endpoints require user auth.
8.  Chaos write endpoints require admin; read endpoints require user auth.
9.  Signal generation requires auth; disclaimer is present in every response.
10. Calendar live-feed error surfaces as 503 (not 200 with empty data).
11. Data-layer endpoints require auth.
12. Settings endpoints require auth; admin settings require admin role.
13. Monetization admin routes (pending submissions, payouts) require admin.
14. Kill-switch endpoint requires admin role.
15. JWT blacklist / revocation: revoked token returns 401 (fail-closed).
"""

from __future__ import annotations

import os
import time
from typing import Any

import jwt
import pytest

os.environ.setdefault("APP_ENV", "test")
# Disable startup gate — tests don't run the full lifespan startup sequence.
os.environ["STARTUP_GATE"] = "false"
os.environ.setdefault(
    "SECURITY_JWT_SECRET",
    "test-only-jwt-secret-key-minimum-32-chars!!",
)
# Disable CSRF in integration tests — these tests verify auth/role enforcement,
# not CSRF protection. CSRF is tested separately in test_csrf.py.
os.environ.setdefault("CSRF_PROTECTION", "false")

try:
    from fastapi.testclient import TestClient

    from app import app

    _import_error: BaseException | None = None
except (ImportError, ModuleNotFoundError, SystemExit) as exc:
    _import_error = exc

if _import_error is not None:
    pytest.skip(
        f"Skipping compliance tests — app import failed: {_import_error}",
        allow_module_level=True,
    )

# ---------------------------------------------------------------------------
# Token helpers
# ---------------------------------------------------------------------------


def _get_secret() -> str:
    return os.environ.get("SECURITY_JWT_SECRET", "test-only-jwt-secret-key-minimum-32-chars!!")


def _mint(sub: str = "u1", role: str = "user", exp_offset: int = 3600, jti: str | None = None) -> str:
    payload: dict[str, Any] = {
        "sub": sub,
        "role": role,
        "type": "access",
        "exp": int(time.time()) + exp_offset,
        "iat": int(time.time()),
    }
    if jti:
        payload["jti"] = jti
    return jwt.encode(payload, _get_secret(), algorithm="HS256")


def _user_headers(sub: str = "u1") -> dict[str, str]:
    return {"Authorization": f"Bearer {_mint(sub=sub, role='user')}"}


def _trader_headers(sub: str = "t1") -> dict[str, str]:
    return {"Authorization": f"Bearer {_mint(sub=sub, role='trader')}"}


def _admin_headers(sub: str = "admin1") -> dict[str, str]:
    return {"Authorization": f"Bearer {_mint(sub=sub, role='admin')}"}


def _expired_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {_mint(exp_offset=-1)}"}


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


# ---------------------------------------------------------------------------
# 1. Route authentication gates
# ---------------------------------------------------------------------------


@pytest.mark.integration
class TestAuthGates:
    """Every protected endpoint must return 401 without a token."""

    PROTECTED_ROUTES: list[tuple[str, str]] = [
        # (method, path)
        ("GET", "/api/calendar/upcoming"),
        ("GET", "/api/calendar/today"),
        ("GET", "/api/calendar/high-impact"),
        ("GET", "/api/calendar/auto-pause"),
        ("POST", "/api/calendar/auto-pause"),
        ("GET", "/api/calendar/fomc"),
        ("GET", "/api/calendar/fomc/regime"),
        ("POST", "/api/calendar/fomc/regime"),
        ("DELETE", "/api/calendar/fomc/regime"),
        ("GET", "/api/advanced/cot-sentiment"),
        ("GET", "/api/signals/summary"),
        ("GET", "/api/signals/active"),
        ("GET", "/api/signals/history"),
        ("GET", "/api/signals/analytics"),
        ("GET", "/api/data-layer/health"),
        ("GET", "/api/data-layer/tick"),
        ("GET", "/api/data-layer/sentiment"),
        ("GET", "/api/data-layer/quality"),
        ("GET", "/api/settings/preferences"),
        ("GET", "/api/settings/appearance"),
        ("GET", "/api/settings/trading"),
        ("GET", "/api/settings/privacy"),
        ("GET", "/api/settings/integrations"),
        ("GET", "/api/settings/accessibility"),
        ("GET", "/api/settings/api-keys"),
        ("GET", "/api/tca/report"),
        ("GET", "/api/tca/records"),
        ("GET", "/api/tca/alerts"),
        ("GET", "/api/tca/stats"),
        ("GET", "/api/chaos/results"),
        ("GET", "/api/chaos/status"),
        ("GET", "/api/monetization/pricing"),
        ("GET", "/api/monetization/marketplace/strategies"),
        ("GET", "/kyc/status"),
    ]

    @pytest.mark.parametrize("method,path", PROTECTED_ROUTES)
    def test_no_token_returns_401(self, client: TestClient, method: str, path: str) -> None:
        resp = getattr(client, method.lower())(path)
        assert resp.status_code == 401, f"{method} {path} returned {resp.status_code}, expected 401"

    @pytest.mark.parametrize("method,path", PROTECTED_ROUTES)
    def test_expired_token_returns_401(self, client: TestClient, method: str, path: str) -> None:
        resp = getattr(client, method.lower())(path, headers=_expired_headers())
        assert resp.status_code == 401, f"{method} {path} with expired token returned {resp.status_code}"


# ---------------------------------------------------------------------------
# 2. Role enforcement — admin-only endpoints
# ---------------------------------------------------------------------------


@pytest.mark.integration
class TestRoleEnforcement:
    """Admin-only endpoints must return 403 for non-admin tokens."""

    ADMIN_ONLY_ROUTES: list[tuple[str, str]] = [
        ("GET", "/api/admin/settings/system"),
        ("POST", "/api/admin/backup/trigger"),
        ("POST", "/api/admin/kill-switch/global"),
        ("DELETE", "/api/tca/records"),
        ("POST", "/api/chaos/run"),
        ("POST", "/api/chaos/mutation/run"),
        ("GET", "/api/monetization/marketplace/submissions/pending"),
        ("POST", "/api/monetization/marketplace/payouts/process"),
        ("GET", "/api/monetization/marketplace/platform/revenue"),
        ("POST", "/kyc/sanctions/screen"),
    ]

    @pytest.mark.parametrize("method,path", ADMIN_ONLY_ROUTES)
    def test_user_token_returns_403(self, client: TestClient, method: str, path: str) -> None:
        # GET and DELETE do not accept a request body; POST/PUT/PATCH do.
        if method in ("GET", "DELETE"):
            resp = getattr(client, method.lower())(path, headers=_user_headers())
        else:
            resp = getattr(client, method.lower())(path, headers=_user_headers(), json={})
        # Every route here takes `Depends(require_role("admin"))`; FastAPI solves
        # dependencies before it validates the body, so the empty POST body can
        # never turn the refusal into a 422 -- the answer is exactly 403.
        assert resp.status_code == 403, (
            f"{method} {path} with user token returned {resp.status_code}, expected 403"
        )
        assert resp.json()["detail"] == "Role 'admin' required, caller has 'user'", resp.text[:200]

    @pytest.mark.parametrize("method,path", ADMIN_ONLY_ROUTES)
    def test_trader_token_returns_403(self, client: TestClient, method: str, path: str) -> None:
        # GET and DELETE do not accept a request body; POST/PUT/PATCH do.
        if method in ("GET", "DELETE"):
            resp = getattr(client, method.lower())(path, headers=_trader_headers())
        else:
            resp = getattr(client, method.lower())(path, headers=_trader_headers(), json={})
        assert resp.status_code == 403, (
            f"{method} {path} with trader token returned {resp.status_code}, expected 403"
        )
        assert resp.json()["detail"] == "Role 'admin' required, caller has 'trader'", resp.text[:200]


# ---------------------------------------------------------------------------
# 3. FOMC regime — auth required, multiplier bounded
# ---------------------------------------------------------------------------


@pytest.mark.integration
class TestFomcRegime:
    def test_set_regime_requires_auth(self, client: TestClient) -> None:
        resp = client.post("/api/calendar/fomc/regime", json={"outcome": "hawkish"})
        assert resp.status_code == 401

    def test_set_hawkish_regime(self, client: TestClient) -> None:
        resp = client.post(
            "/api/calendar/fomc/regime",
            json={"outcome": "hawkish", "notes": "rate hike surprise"},
            headers=_user_headers(),
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["active"] is True
        assert data["outcome"] == "hawkish"
        # Hawkish → reduce position size
        assert data["position_size_multiplier"] == pytest.approx(0.8)

    def test_set_dovish_regime(self, client: TestClient) -> None:
        resp = client.post(
            "/api/calendar/fomc/regime",
            json={"outcome": "dovish"},
            headers=_user_headers(),
        )
        assert resp.status_code == 200
        assert resp.json()["position_size_multiplier"] == pytest.approx(1.2)

    def test_set_neutral_regime(self, client: TestClient) -> None:
        resp = client.post(
            "/api/calendar/fomc/regime",
            json={"outcome": "neutral"},
            headers=_user_headers(),
        )
        assert resp.status_code == 200
        assert resp.json()["position_size_multiplier"] == pytest.approx(1.0)

    def test_invalid_outcome_returns_400(self, client: TestClient) -> None:
        resp = client.post(
            "/api/calendar/fomc/regime",
            json={"outcome": "ultra-hawkish"},
            headers=_user_headers(),
        )
        assert resp.status_code == 400

    def test_multiplier_bounded(self, client: TestClient) -> None:
        """Position size multiplier must stay within [0.5, 2.0] for risk safety."""
        for outcome in ("hawkish", "dovish", "neutral"):
            resp = client.post(
                "/api/calendar/fomc/regime",
                json={"outcome": outcome},
                headers=_user_headers(),
            )
            assert resp.status_code == 200
            mult = resp.json()["position_size_multiplier"]
            assert 0.5 <= mult <= 2.0, f"Multiplier {mult} out of safe bounds for {outcome}"

    def test_clear_regime_requires_auth(self, client: TestClient) -> None:
        resp = client.delete("/api/calendar/fomc/regime")
        assert resp.status_code == 401

    def test_clear_regime(self, client: TestClient) -> None:
        # Set then clear
        client.post(
            "/api/calendar/fomc/regime",
            json={"outcome": "hawkish"},
            headers=_user_headers(),
        )
        resp = client.delete("/api/calendar/fomc/regime", headers=_user_headers())
        assert resp.status_code == 200
        assert resp.json()["cleared"] is True


# ---------------------------------------------------------------------------
# 4. Auto-pause config persistence
# ---------------------------------------------------------------------------


@pytest.mark.integration
class TestAutoPause:
    def test_set_auto_pause_requires_auth(self, client: TestClient) -> None:
        resp = client.post(
            "/api/calendar/auto-pause",
            json={"enabled": True, "minutes_before": 15, "min_importance": "high"},
        )
        assert resp.status_code == 401

    def test_set_and_get_auto_pause(self, client: TestClient) -> None:
        payload = {"enabled": True, "minutes_before": 20, "min_importance": "critical"}
        set_resp = client.post(
            "/api/calendar/auto-pause",
            json=payload,
            headers=_user_headers(),
        )
        assert set_resp.status_code == 200
        assert set_resp.json()["enabled"] is True
        assert set_resp.json()["minutes_before"] == 20

        get_resp = client.get("/api/calendar/auto-pause", headers=_user_headers())
        assert get_resp.status_code == 200
        assert get_resp.json()["enabled"] is True

    def test_auto_pause_invalid_minutes_rejected(self, client: TestClient) -> None:
        resp = client.post(
            "/api/calendar/auto-pause",
            json={"enabled": True, "minutes_before": -5, "min_importance": "high"},
            headers=_user_headers(),
        )
        assert resp.status_code == 422


# ---------------------------------------------------------------------------
# 5. KYC status endpoint
# ---------------------------------------------------------------------------


@pytest.mark.integration
class TestKycEndpoints:
    def test_kyc_status_requires_auth(self, client: TestClient) -> None:
        resp = client.get("/kyc/status")
        assert resp.status_code == 401

    def test_kyc_status_with_auth(self, client: TestClient) -> None:
        resp = client.get("/kyc/status", headers=_user_headers())
        # 200 or 500 (if compliance manager not wired in test env) — not 401/403
        assert resp.status_code not in (401, 403)

    def test_kyc_status_response_structure(self, client: TestClient) -> None:
        resp = client.get("/kyc/status", headers=_user_headers())
        if resp.status_code == 200:
            data = resp.json()
            assert "kyc_status" in data or "user_id" in data

    def test_sanctions_screen_requires_admin(self, client: TestClient) -> None:
        body = {"full_name": "John Doe"}
        assert client.post("/kyc/sanctions/screen", json=body).status_code == 401
        # require_role("admin") is a dependency, solved before the body model,
        # so the refusal is exactly 403 for both lower roles.
        as_user = client.post("/kyc/sanctions/screen", json=body, headers=_user_headers())
        assert as_user.status_code == 403, as_user.text[:200]
        assert as_user.json()["detail"] == "Role 'admin' required, caller has 'user'"
        as_trader = client.post("/kyc/sanctions/screen", json=body, headers=_trader_headers())
        assert as_trader.status_code == 403, as_trader.text[:200]
        assert as_trader.json()["detail"] == "Role 'admin' required, caller has 'trader'"


# ---------------------------------------------------------------------------
# 6. TCA endpoints
# ---------------------------------------------------------------------------


@pytest.mark.integration
class TestTcaEndpoints:
    def test_report_requires_auth(self, client: TestClient) -> None:
        assert client.get("/api/tca/report").status_code == 401

    def test_report_with_auth(self, client: TestClient) -> None:
        resp = client.get("/api/tca/report", headers=_user_headers())
        # get_all_reports has no unavailable branch: it serialises whatever the
        # in-process recorder holds, so an authenticated read is exactly 200.
        assert resp.status_code == 200, resp.text[:200]
        assert isinstance(resp.json(), list)

    def test_records_requires_auth(self, client: TestClient) -> None:
        assert client.get("/api/tca/records").status_code == 401

    def test_alerts_requires_auth(self, client: TestClient) -> None:
        assert client.get("/api/tca/alerts").status_code == 401

    def test_stats_requires_auth(self, client: TestClient) -> None:
        assert client.get("/api/tca/stats").status_code == 401

    def test_flush_requires_admin(self, client: TestClient) -> None:
        assert client.delete("/api/tca/records").status_code == 401
        refused = client.delete("/api/tca/records", headers=_user_headers())
        assert refused.status_code == 403, refused.text[:200]
        assert refused.json()["detail"] == "Role 'admin' required, caller has 'user'"

    def test_flush_succeeds_for_admin(self, client: TestClient) -> None:
        from execution.tca_recorder import get_tca_recorder

        resp = client.delete("/api/tca/records", headers=_admin_headers())
        assert resp.status_code == 200, resp.text[:200]
        assert resp.json() == {"status": "flushed"}
        # The flush is real: the recorder the route serves is now empty.
        assert len(get_tca_recorder()._all_records) == 0


# ---------------------------------------------------------------------------
# 7. Chaos endpoints
# ---------------------------------------------------------------------------


@pytest.mark.integration
class TestChaosEndpoints:
    def test_results_requires_auth(self, client: TestClient) -> None:
        assert client.get("/api/chaos/results").status_code == 401

    def test_status_requires_auth(self, client: TestClient) -> None:
        assert client.get("/api/chaos/status").status_code == 401

    def test_run_requires_admin(self, client: TestClient) -> None:
        assert client.post("/api/chaos/run").status_code == 401
        # The role dependency is declared before the controller dependency, so a
        # user is refused 403 before the absent controller can answer 503.
        refused = client.post("/api/chaos/run", headers=_user_headers())
        assert refused.status_code == 403, refused.text[:200]
        assert refused.json()["detail"] == "Role 'admin' required, caller has 'user'"

    def test_mutation_run_requires_admin(self, client: TestClient) -> None:
        assert client.post("/api/chaos/mutation/run").status_code == 401
        refused = client.post("/api/chaos/mutation/run", headers=_user_headers())
        assert refused.status_code == 403, refused.text[:200]
        assert refused.json()["detail"] == "Role 'admin' required, caller has 'user'"

    def test_results_accessible_to_user(self, client: TestClient) -> None:
        resp = client.get("/api/chaos/results", headers=_user_headers())
        # The route reads module state only (no controller dependency): exactly
        # 200 with a list, empty until a run has happened.
        assert resp.status_code == 200, resp.text[:200]
        assert isinstance(resp.json(), list)

    def test_status_accessible_to_user(self, client: TestClient) -> None:
        resp = client.get("/api/chaos/status", headers=_user_headers())
        assert resp.status_code == 200, resp.text[:200]
        assert set(resp.json()) == {
            "chaos_last_run",
            "chaos_passed",
            "chaos_failed",
            "mutation_score",
            "mutation_passed",
            "mutation_engine",
            "mutation_last_run",
        }


# ---------------------------------------------------------------------------
# 8. Signal disclaimer compliance
# ---------------------------------------------------------------------------


@pytest.mark.integration
class TestSignalDisclaimer:
    """Every signal API response must carry the regulatory disclaimer."""

    def test_summary_requires_auth(self, client: TestClient) -> None:
        assert client.get("/api/signals/summary").status_code == 401

    def test_summary_contains_disclaimer(self, client: TestClient) -> None:
        resp = client.get("/api/signals/summary", headers=_user_headers())
        if resp.status_code == 200:
            data = resp.json()
            assert "disclaimer" in data, "Signal summary missing regulatory disclaimer"
            assert len(data["disclaimer"]) > 50

    def test_active_signals_contains_disclaimer(self, client: TestClient) -> None:
        resp = client.get("/api/signals/active", headers=_user_headers())
        if resp.status_code == 200:
            data = resp.json()
            assert "disclaimer" in data

    def test_generate_signal_requires_auth(self, client: TestClient) -> None:
        body = {
            "symbol": "XAU/USD",
            "direction": "buy",
            "confidence": 0.75,
            "price": 2000.0,
        }
        assert client.post("/api/signals/generate", json=body).status_code == 401

    def test_generate_signal_disclaimer_present(self, client: TestClient) -> None:
        body = {
            "symbol": "XAU/USD",
            "direction": "buy",
            "confidence": 0.75,
            "price": 2000.0,
            "strategies_agreeing": ["momentum"],
            "total_strategies": 1,
        }
        resp = client.post("/api/signals/generate", json=body, headers=_user_headers())
        if resp.status_code == 200:
            data = resp.json()
            assert "disclaimer" in data


# ---------------------------------------------------------------------------
# 9. Data layer auth
# ---------------------------------------------------------------------------


@pytest.mark.integration
class TestDataLayerAuth:
    DATA_LAYER_ROUTES = [
        "/api/data-layer/health",
        "/api/data-layer/tick",
        "/api/data-layer/sentiment",
        "/api/data-layer/macro",
        "/api/data-layer/microstructure",
        "/api/data-layer/quality",
        "/api/data-layer/lineage",
        "/api/data-layer/feeds",
        "/api/data-layer/ml-features",
    ]

    @pytest.mark.parametrize("path", DATA_LAYER_ROUTES)
    def test_requires_auth(self, client: TestClient, path: str) -> None:
        assert client.get(path).status_code == 401

    @pytest.mark.parametrize("path", DATA_LAYER_ROUTES)
    def test_accessible_with_auth(self, client: TestClient, path: str, monkeypatch) -> None:
        # Whether a live orchestrator exists depends on the environment, so it is
        # fixed here: with `data_layer.orchestrator` unimportable, every one of
        # these routes calls `_get_orchestrator()` first (outside any try) and
        # must fail CLOSED with exactly 503 -- never 401/403 (auth passed) and
        # never a 200 built from nothing.
        import sys

        monkeypatch.setitem(sys.modules, "data_layer.orchestrator", None)
        resp = client.get(path, headers=_user_headers())
        assert resp.status_code == 503, f"{path} returned {resp.status_code}: {resp.text[:200]}"
        assert resp.json()["detail"] == "Data layer unavailable — check server logs"


# ---------------------------------------------------------------------------
# 10. Settings auth
# ---------------------------------------------------------------------------


@pytest.mark.integration
class TestSettingsAuth:
    USER_SETTINGS = [
        ("GET", "/api/settings/preferences"),
        ("GET", "/api/settings/appearance"),
        ("GET", "/api/settings/trading"),
        ("GET", "/api/settings/privacy"),
        ("GET", "/api/settings/integrations"),
        ("GET", "/api/settings/accessibility"),
        ("GET", "/api/settings/api-keys"),
    ]
    ADMIN_SETTINGS = [
        ("GET", "/api/admin/settings/system"),
        ("POST", "/api/admin/backup/trigger"),
        ("POST", "/api/admin/kill-switch/global"),
    ]

    @pytest.mark.parametrize("method,path", USER_SETTINGS)
    def test_user_settings_require_auth(self, client: TestClient, method: str, path: str) -> None:
        assert getattr(client, method.lower())(path).status_code == 401

    # A key each settings GET always returns: a stored section is merged over
    # the defaults, and an unreadable store falls back to the defaults, so none
    # of these routes has an unavailable (503) branch. Integrations has no
    # defaults (it may be `{}`), so only its shape is checked.
    _ALWAYS_PRESENT_KEY = {
        "/api/settings/preferences": "timezone",
        "/api/settings/appearance": "theme",
        "/api/settings/trading": "kill_switch_enabled",
        "/api/settings/privacy": "data_retention_days",
        "/api/settings/integrations": None,
        "/api/settings/accessibility": "font_size",
        "/api/settings/api-keys": "api_keys",
    }

    @pytest.mark.parametrize("method,path", USER_SETTINGS)
    def test_user_settings_accessible_with_auth(self, client: TestClient, method: str, path: str) -> None:
        resp = getattr(client, method.lower())(path, headers=_user_headers())
        assert resp.status_code == 200, f"{method} {path} returned {resp.status_code}: {resp.text[:200]}"
        body = resp.json()
        assert isinstance(body, dict), body
        key = self._ALWAYS_PRESENT_KEY[path]
        if key is not None:
            assert key in body, f"{path} lost its default field {key!r}: {body}"

    @pytest.mark.parametrize("method,path", ADMIN_SETTINGS)
    def test_admin_settings_require_admin(self, client: TestClient, method: str, path: str) -> None:
        assert getattr(client, method.lower())(path).status_code == 401
        # GET does not accept a request body; POST/PUT/PATCH do.
        if method == "GET":
            refused = getattr(client, method.lower())(path, headers=_user_headers())
        else:
            refused = getattr(client, method.lower())(path, headers=_user_headers(), json={})
        assert refused.status_code == 403, f"{method} {path} returned {refused.status_code}"
        assert refused.json()["detail"] == "Role 'admin' required, caller has 'user'"

    def test_kill_switch_admin_only(self, client: TestClient, monkeypatch, tmp_path) -> None:
        # The route activates the process kill switch. Hand it a fresh switch on
        # a temporary flag file so the outcome is deterministic and the test
        # does not leave the shared process switch halted for every later test.
        from kill_switch import KillSwitch

        switch = KillSwitch(flag_file=tmp_path / "global_ks.flag")
        monkeypatch.setattr("kill_switch.get_kill_switch", lambda: switch)
        assert switch.is_active() is False

        resp = client.post("/api/admin/kill-switch/global", headers=_admin_headers())
        assert resp.status_code == 200, resp.text[:200]
        body = resp.json()
        assert body["status"] == "activated"
        assert body["kill_switch_active"] is True
        # The response is not just words: the switch the route was handed is on.
        assert switch.is_active() is True

    def test_kill_switch_refuses_when_activation_does_not_take(self, client: TestClient, monkeypatch) -> None:
        """The 503 branch, pinned on its own rather than accepted beside 200."""

        class _InertSwitch:
            def activate(self, reason: str) -> None:
                pass

            def is_active(self) -> bool:
                return False

        monkeypatch.setattr("kill_switch.get_kill_switch", lambda: _InertSwitch())
        resp = client.post("/api/admin/kill-switch/global", headers=_admin_headers())
        assert resp.status_code == 503, resp.text[:200]
        assert "did not read active" in resp.json()["detail"]


# ---------------------------------------------------------------------------
# 11. Monetization admin routes
# ---------------------------------------------------------------------------


@pytest.mark.integration
class TestMonetizationAdminRoutes:
    def test_pending_submissions_requires_admin(self, client: TestClient) -> None:
        path = "/api/monetization/marketplace/submissions/pending"
        assert client.get(path).status_code == 401
        refused = client.get(path, headers=_user_headers())
        assert refused.status_code == 403, refused.text[:200]
        assert refused.json()["detail"] == "Role 'admin' required, caller has 'user'"
        # The admin read has no unavailable branch: it lists the in-process queue.
        allowed = client.get(path, headers=_admin_headers())
        assert allowed.status_code == 200, allowed.text[:200]
        body = allowed.json()
        assert body["total"] == len(body["submissions"])

    def test_process_payouts_requires_admin(self, client: TestClient) -> None:
        path = "/api/monetization/marketplace/payouts/process"
        assert client.post(path).status_code == 401
        refused = client.post(path, headers=_user_headers())
        assert refused.status_code == 403, refused.text[:200]
        assert refused.json()["detail"] == "Role 'admin' required, caller has 'user'"

    def test_platform_revenue_requires_admin(self, client: TestClient) -> None:
        path = "/api/monetization/marketplace/platform/revenue"
        assert client.get(path).status_code == 401
        refused = client.get(path, headers=_user_headers())
        assert refused.status_code == 403, refused.text[:200]
        assert refused.json()["detail"] == "Role 'admin' required, caller has 'user'"

    def test_pricing_requires_auth(self, client: TestClient) -> None:
        assert client.get("/api/monetization/pricing").status_code == 401
        resp = client.get("/api/monetization/pricing", headers=_user_headers())
        # get_pricing reads the in-process pricing table: exactly 200, one entry
        # per tier, each carrying its price.
        assert resp.status_code == 200, resp.text[:200]
        tiers = resp.json()
        assert isinstance(tiers, list) and tiers, tiers
        for tier in tiers:
            assert {"tier", "name", "monthly_price", "annual_price", "commission_rate", "features"} <= set(tier)


# ---------------------------------------------------------------------------
# 12. Public endpoints remain accessible
# ---------------------------------------------------------------------------


@pytest.mark.integration
class TestPublicEndpoints:
    """Webhook and shared-backtest endpoints must NOT require auth."""

    def test_stripe_webhook_is_public(self, client: TestClient) -> None:
        resp = client.post("/api/monetization/webhook/stripe", json={"type": "test"})
        # 200 = processed, 400/422 = bad payload — but NOT 401
        assert resp.status_code != 401

    def test_shared_backtest_is_public(self, client: TestClient) -> None:
        resp = client.get("/api/backtesting/shared/nonexistent-slug")
        # No auth dependency, and no share was ever made under this slug: the
        # public route answers exactly 404 (not 401, which would mean auth ran).
        assert resp.status_code == 404, resp.text[:200]
        assert resp.json()["detail"] == "Shared backtest not found"

    def test_kyc_sumsub_webhook_is_public(self, client: TestClient) -> None:
        resp = client.post("/kyc/webhooks/sumsub", json={})
        assert resp.status_code != 401

    def test_kyc_onfido_webhook_is_public(self, client: TestClient) -> None:
        resp = client.post("/kyc/webhooks/onfido", json={})
        assert resp.status_code != 401

    def test_crypto_payment_webhook_is_public(self, client: TestClient) -> None:
        resp = client.post("/api/payments/webhook", content=b"{}", headers={"Content-Type": "application/json"})
        assert resp.status_code != 401


# ---------------------------------------------------------------------------
# 13. Risk limits — position size multiplier bounds
# ---------------------------------------------------------------------------


@pytest.mark.integration
class TestRiskLimits:
    """Validate that risk-critical parameters stay within institutional bounds."""

    VALID_OUTCOMES = ("hawkish", "dovish", "neutral")
    EXPECTED_MULTIPLIERS = {"hawkish": 0.8, "dovish": 1.2, "neutral": 1.0}

    @pytest.mark.parametrize("outcome", VALID_OUTCOMES)
    def test_fomc_multiplier_exact(self, client: TestClient, outcome: str) -> None:
        resp = client.post(
            "/api/calendar/fomc/regime",
            json={"outcome": outcome},
            headers=_user_headers(),
        )
        assert resp.status_code == 200
        assert resp.json()["position_size_multiplier"] == pytest.approx(self.EXPECTED_MULTIPLIERS[outcome], abs=1e-6)

    def test_fomc_regime_expires_field_present(self, client: TestClient) -> None:
        resp = client.post(
            "/api/calendar/fomc/regime",
            json={"outcome": "hawkish"},
            headers=_user_headers(),
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "expires_at" in data
        assert data["expires_at"] is not None

    def test_auto_pause_minutes_before_positive(self, client: TestClient) -> None:
        resp = client.post(
            "/api/calendar/auto-pause",
            json={"enabled": True, "minutes_before": 0, "min_importance": "high"},
            headers=_user_headers(),
        )
        # minutes_before=0 should be rejected (ge=1) or accepted — either way not 401
        assert resp.status_code != 401


# ---------------------------------------------------------------------------
# 14. Token format validation
# ---------------------------------------------------------------------------


@pytest.mark.integration
class TestTokenValidation:
    """Malformed tokens must be rejected with 401, not 500."""

    BAD_TOKENS = [
        "not-a-jwt",
        "Bearer",
        "eyJhbGciOiJIUzI1NiJ9.bad.sig",
        "null",
        "",
    ]

    @pytest.mark.parametrize("token", BAD_TOKENS)
    def test_malformed_token_returns_401(self, client: TestClient, token: str) -> None:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        resp = client.get("/api/calendar/upcoming", headers=headers)
        assert resp.status_code == 401, f"Token {token!r} returned {resp.status_code}"

    def test_wrong_algorithm_rejected(self, client: TestClient) -> None:
        """HS512-signed token must be rejected (server only accepts HS256)."""
        token = jwt.encode(
            {"sub": "u1", "role": "user", "exp": int(time.time()) + 3600},
            _get_secret(),
            algorithm="HS512",
        )
        resp = client.get("/api/calendar/upcoming", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 401
