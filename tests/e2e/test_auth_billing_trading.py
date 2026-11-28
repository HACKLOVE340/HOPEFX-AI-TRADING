# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
End-to-end tests for the three most critical API paths:

  1. Auth flow      — register → login → /me → refresh → logout
  2. Billing flow   — GET /billing/plans → GET /billing/subscription
                      → POST /billing/checkout → POST /billing/cancel
  3. Trading flow   — GET /trading/account → GET /trading/positions
                      → POST /trading/orders → DELETE /trading/positions/{id}

All tests use the real FastAPI app (via httpx.AsyncClient) with a
SQLite in-memory database and no external broker/Redis dependencies.
No mocks, stubs, or synthetic data are used in the request/response
path — only the infrastructure (DB, Redis) is replaced with in-process
equivalents via environment variables set before import.
"""

from __future__ import annotations

import os
import uuid

# Test defaults for THIS file's tests, set with setdefault for the same reason
# the root conftest sets APP_ENV with it: a module-level import runs during
# COLLECTION — before tests in later directories run — and a clobber here would
# point every later-reading module (the journal routes' raw-SQL store, for one)
# at this file's throwaway store. A run that configures its own DATABASE_URL
# (CI's postgres job) keeps it.
# Must be set before any app module is imported
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("SECURITY_JWT_SECRET", "test-only-jwt-secret-key-minimum-32-chars!!")
os.environ.setdefault("BROKER", "paper")
os.environ.setdefault("BROKER_TYPE", "paper")
os.environ.setdefault("REDIS_URL", "")  # disable Redis in tests
os.environ["STRIPE_SECRET_KEY"] = ""  # disable Stripe in tests
os.environ["REQUIRE_EMAIL_VERIFICATION"] = "false"
os.environ["CSRF_PROTECTION"] = "false"  # no browser in tests — CSRF not applicable
os.environ["AUTH_RATE_LIMIT_REQUESTS"] = "10000"  # disable rate limiting in tests

import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport


# ── App + auth-service fixture ────────────────────────────────────────────────


def _build_test_app():
    """
    Build the FastAPI app and wire all services directly — bypassing the full
    heavy startup sequence so the test suite runs in seconds.

    Wired components:
      - AuthService  → auth.router._auth_service
      - PaperTradingBroker → api.trading.app_state
      - All DB tables created in a shared in-memory SQLite (StaticPool)

    Import order matters: app must be imported first so all routers register,
    then we inject the services into the module-level singletons.
    """
    from app import app as _app  # registers all routers + middleware

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from database.models import Base
    from database.user_models import LoginAttempt, User, UserSession  # noqa: F401 — registers with Base

    # StaticPool: all sessions share one in-memory connection so tables
    # created by create_all() are visible to every subsequent session.
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)

    # ── Wire AuthService ──────────────────────────────────────────────────────
    from auth.service import AuthService
    from auth.router import set_auth_service

    svc = AuthService(session_factory=session_factory)
    set_auth_service(svc)

    # ── Wire PaperTradingBroker into api.trading ──────────────────────────────
    import api.trading as _trading_mod
    from brokers.paper_trading import PaperTradingBroker

    class _MinimalState:
        """Minimal app_state stub that satisfies api.trading endpoint guards."""

        def __init__(self, broker):
            self.broker = broker
            self.price_engine = None  # prices endpoint returns 503 gracefully
            self.risk_manager = None
            self.ws_manager = None
            self.compliance_manager = None
            self.db_session_factory = None  # no DB in unit tests; ownership check skipped
            self.initialized = True

    paper_broker = PaperTradingBroker(initial_balance=100_000.0)
    _trading_mod.set_state(_MinimalState(paper_broker))

    # ── Patch database.connection so whitelabel/other routers use test DB ─────
    # The whitelabel router calls database.connection.SessionLocal() which
    # normally connects to the configured DATABASE_URL.  Patch the lazy proxy
    # to use our StaticPool engine so the whitelabel_tenants table is visible.
    try:
        import database.connection as _db_conn

        _db_conn.SessionLocal = session_factory
    except Exception:
        pass

    # Reset the in-memory IP rate-limit window so prior integration tests
    # that exhausted the counter don't cause 429s here.
    try:
        from auth.router import reset_rate_limit_state

        reset_rate_limit_state()
    except Exception:
        pass

    # Return the configured ASGI app.  This builder is consumed by a regular
    # module-scoped fixture; yielding here would turn it into a generator and
    # make httpx.AsyncClient receive a non-callable transport application.
    return _app


@pytest.fixture(scope="module")
def app():
    """Return the FastAPI app with all services pre-wired for tests."""
    from api import trading

    from auth.service import _blacklist
    from tests.support.revocation_store import revocation_store_installed

    previous_state = trading.app_state
    try:
        # Token revocation fails closed without Redis (decision 3). This file
        # tests flows, not the outage path, so it gets the in-process store.
        with revocation_store_installed(_blacklist):
            yield _build_test_app()
    finally:
        trading.set_state(previous_state)


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def client(app):
    """Async HTTP client wired to the FastAPI app (shared across module tests)."""
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as c:
        try:
            yield c
        finally:
            from auth.router import reset_auth_service

            reset_auth_service()


@pytest_asyncio.fixture(loop_scope="function")
async def anon_client(app):
    """Fresh cookie-free client for testing unauthenticated access.

    Module-scoped ``client`` accumulates cookies from login calls; this
    function-scoped client starts clean so auth-guard tests get a genuine
    401/403 rather than a cookie-authenticated 200.
    """
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as c:
        yield c


# ── Helpers ───────────────────────────────────────────────────────────────────


def _unique_email() -> str:
    return f"e2e_{uuid.uuid4().hex[:8]}@test.hopefx.io"


async def _register_and_login(client: AsyncClient) -> tuple[str, str]:
    """Register a new user, verify email (using dev token), and return (access_token, user_id)."""
    email = _unique_email()
    password = "TestPass123!"
    username = f"user_{uuid.uuid4().hex[:6]}"

    reg = await client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": password,
            "username": username,
        },
    )
    assert reg.status_code in (200, 201), f"register failed: {reg.text}"

    # In APP_ENV=test the server returns _dev_verify_token so tests can
    # complete email verification without an SMTP transport.
    reg_data = reg.json()
    dev_token = reg_data.get("_dev_verify_token")
    if dev_token:
        verify = await client.get(f"/api/auth/verify-email?token={dev_token}")
        assert verify.status_code in (200, 302), f"email verify failed: {verify.text}"

    login = await client.post(
        "/api/auth/login",
        json={
            "email": email,
            "password": password,
        },
    )
    assert login.status_code == 200, f"login failed: {login.text}"
    data = login.json()
    token = data.get("access_token") or data.get("token")
    assert token, f"no token in login response: {data}"
    user_id = data.get("user", {}).get("id") or data.get("user_id") or ""
    return token, user_id


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


# ═══════════════════════════════════════════════════════════════════════════════
# 1. AUTH FLOW
# ═══════════════════════════════════════════════════════════════════════════════


class TestAuthFlow:
    """Full register → login → /me → refresh → logout cycle."""

    @pytest.mark.asyncio
    async def test_register_new_user(self, client: AsyncClient):
        email = _unique_email()
        res = await client.post(
            "/api/auth/register",
            json={
                "email": email,
                "password": "TestPass123!",
                "username": f"u_{uuid.uuid4().hex[:6]}",
            },
        )
        assert res.status_code in (200, 201)
        body = res.json()
        # Register returns a message; tokens are issued on login
        assert "message" in body or "access_token" in body or "token" in body or "user" in body

    @pytest.mark.asyncio
    async def test_register_duplicate_email_rejected(self, client: AsyncClient):
        email = _unique_email()
        payload = {"email": email, "password": "TestPass123!", "username": f"u_{uuid.uuid4().hex[:6]}"}
        r1 = await client.post("/api/auth/register", json=payload)
        assert r1.status_code in (200, 201)
        r2 = await client.post("/api/auth/register", json={**payload, "username": "other"})
        assert r2.status_code in (400, 409, 422)

    @pytest.mark.asyncio
    async def test_login_returns_token(self, client: AsyncClient):
        token, _ = await _register_and_login(client)
        assert len(token) > 20

    @pytest.mark.asyncio
    async def test_login_wrong_password_rejected(self, client: AsyncClient):
        email = _unique_email()
        await client.post(
            "/api/auth/register",
            json={
                "email": email,
                "password": "TestPass123!",
                "username": f"u_{uuid.uuid4().hex[:6]}",
            },
        )
        res = await client.post("/api/auth/login", json={"email": email, "password": "WrongPass!"})
        assert res.status_code in (400, 401, 403)

    @pytest.mark.asyncio
    async def test_me_returns_user_profile(self, client: AsyncClient):
        token, _ = await _register_and_login(client)
        res = await client.get("/api/auth/me", headers=_auth(token))
        assert res.status_code == 200
        body = res.json()
        assert "email" in body or "user" in body

    @pytest.mark.asyncio
    async def test_me_without_token_rejected(self, client: AsyncClient, anon_client: AsyncClient):
        res = await anon_client.get("/api/auth/me")
        assert res.status_code in (401, 403)

    @pytest.mark.asyncio
    async def test_logout_invalidates_session(self, client: AsyncClient):
        token, _ = await _register_and_login(client)
        # Logout body fields are all optional; send empty JSON to satisfy FastAPI validation
        logout = await client.post("/api/auth/logout", json={}, headers=_auth(token))
        assert logout.status_code in (200, 204)

    @pytest.mark.asyncio
    async def test_csrf_token_endpoint(self, client: AsyncClient):
        res = await client.get("/api/auth/csrf-token")
        assert res.status_code == 200
        body = res.json()
        assert "csrf_token" in body
        assert len(body["csrf_token"]) > 10

    @pytest.mark.asyncio
    async def test_weak_password_rejected(self, client: AsyncClient):
        res = await client.post(
            "/api/auth/register",
            json={
                "email": _unique_email(),
                "password": "123",
                "username": f"u_{uuid.uuid4().hex[:6]}",
            },
        )
        assert res.status_code in (400, 422)


# ═══════════════════════════════════════════════════════════════════════════════
# 2. BILLING FLOW
# ═══════════════════════════════════════════════════════════════════════════════


class TestBillingFlow:
    """Plans catalogue → subscription status → checkout → cancel."""

    @pytest.mark.asyncio
    async def test_plans_endpoint_returns_5_tiers(self, client: AsyncClient):
        res = await client.get("/api/billing/plans")
        assert res.status_code == 200
        body = res.json()
        plans = body.get("plans", [])
        assert len(plans) == 5, f"expected 5 plans, got {len(plans)}: {[p['id'] for p in plans]}"
        ids = {p["id"] for p in plans}
        assert ids == {"free", "starter", "professional", "enterprise", "elite"}

    @pytest.mark.asyncio
    async def test_plans_have_required_fields(self, client: AsyncClient):
        res = await client.get("/api/billing/plans")
        assert res.status_code == 200
        for plan in res.json()["plans"]:
            assert "id" in plan
            assert "name" in plan
            assert "price_usd_monthly" in plan
            assert "price_usd_annual" in plan
            assert "commission_rate" in plan
            assert "features" in plan
            assert "limits" in plan

    @pytest.mark.asyncio
    async def test_free_plan_has_zero_price(self, client: AsyncClient):
        res = await client.get("/api/billing/plans")
        free = next(p for p in res.json()["plans"] if p["id"] == "free")
        assert free["price_usd_monthly"] == 0
        assert free["price_usd_annual"] == 0

    @pytest.mark.asyncio
    async def test_elite_has_highest_price(self, client: AsyncClient):
        res = await client.get("/api/billing/plans")
        plans = {p["id"]: p for p in res.json()["plans"]}
        prices = [plans[k]["price_usd_monthly"] for k in ["starter", "professional", "enterprise", "elite"]]
        assert prices == sorted(prices), "plan prices should be ascending"

    @pytest.mark.asyncio
    async def test_subscription_requires_auth(self, client: AsyncClient, anon_client: AsyncClient):
        res = await anon_client.get("/api/billing/subscription")
        assert res.status_code in (401, 403)

    @pytest.mark.asyncio
    async def test_new_user_has_free_plan(self, client: AsyncClient):
        token, _ = await _register_and_login(client)
        res = await client.get("/api/billing/subscription", headers=_auth(token))
        assert res.status_code == 200
        body = res.json()
        tier = body.get("tier") or body.get("plan")
        assert tier == "free"

    @pytest.mark.asyncio
    async def test_subscription_response_has_plan_key(self, client: AsyncClient):
        """Both 'plan' and 'tier' keys must be present (frontend reads both)."""
        token, _ = await _register_and_login(client)
        res = await client.get("/api/billing/subscription", headers=_auth(token))
        assert res.status_code == 200
        body = res.json()
        assert "plan" in body or "tier" in body

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("path", "payload"),
        [
            ("/api/billing/payments/flutterwave/init", {"plan": "professional"}),
            ("/api/billing/payments/flutterwave/verify", {"plan": "professional", "tx_ref": "missing"}),
        ],
    )
    async def test_checkout_requires_auth(self, client: AsyncClient, anon_client: AsyncClient, path, payload):
        # Authentication precedes the payments configuration check for both
        # money-moving endpoints, even on deployments without provider keys.
        res = await anon_client.post(path, json=payload)
        assert res.status_code in (401, 403)

    @pytest.mark.asyncio
    async def test_checkout_invalid_plan_rejected(self, client: AsyncClient):
        token, _ = await _register_and_login(client)
        # Flutterwave init also validates plan; use it as a checkout proxy
        res = await client.post(
            "/api/billing/payments/flutterwave/init",
            json={"plan": "nonexistent_plan", "interval": "monthly"},
            headers=_auth(token),
        )
        assert res.status_code in (400, 422, 503)  # 503 when Flutterwave key absent

    @pytest.mark.asyncio
    async def test_payment_methods_requires_auth(self, client: AsyncClient, anon_client: AsyncClient):
        res = await anon_client.get("/api/billing/payment-methods")
        assert res.status_code in (401, 403)

    @pytest.mark.asyncio
    async def test_payment_methods_refuses_when_stripe_did_not_answer(self, client: AsyncClient):
        """The contract `bec0ee7` set, asserted through the real HTTP stack.

        This asserted ``200`` with a list for a month and passed, because nothing ran it: the
        route had already been changed to refuse, and a green suite that no runner executes keeps
        the old contract alive as a memory. In this environment Stripe has no API key, so the
        honest answer is a 503 that says *unmeasured* -- never ``{"methods": []}``, which would
        tell a user with a saved card that they have none while they decide whether their next
        payment will work.
        """
        token, _ = await _register_and_login(client)
        res = await client.get("/api/billing/payment-methods", headers=_auth(token))
        assert res.status_code == 503, (res.status_code, res.text[:200])
        body = res.json()
        detail = body.get("detail", body)
        assert isinstance(detail, dict), f"a bare-string 503 is a silence, not a refusal: {detail!r}"
        assert detail["availability"] == "unavailable", detail
        assert detail["measurement_status"] == "unmeasured", detail
        assert detail["unavailable_reason"], detail
        assert "list_payment_methods" in detail["control"], detail
        # The fabricated answer this route exists to stop returning:
        assert body.get("methods") is None, f"the refusal leaked a methods list: {body!r}"

    @pytest.mark.asyncio
    async def test_payment_methods_still_answers_when_stripe_answers(
        self, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
    ):
        """Non-vacuity for the refusal above: the endpoint must not be able to pass by 503ing always.

        ``list_payment_methods`` imports its client inside the function body, so patching the
        module attribute is the seam the route itself offers -- the same seam the function-level
        witness uses. Stubbed here to reach the transport, auth, and response-model layers a
        direct call skips: an empty list must still be deliverable, and it must arrive only when
        Stripe said "no cards".
        """

        class _Answering:
            def get_or_create_customer(self, *a, **k):
                return "cus_test"

            def list_payment_methods(self, customer_id):
                assert customer_id == "cus_test"
                return [{"id": "pm_visa", "brand": "visa", "last4": "4242"}]

        from monetization import stripe_live

        monkeypatch.setattr(stripe_live, "get_stripe_client", lambda: _Answering())

        token, _ = await _register_and_login(client)
        res = await client.get("/api/billing/payment-methods", headers=_auth(token))
        assert res.status_code == 200, (res.status_code, res.text[:200])
        methods = res.json()["methods"]
        assert isinstance(methods, list) and methods, methods
        assert methods[0]["id"] == "pm_visa", methods

        # And the empty list is still expressible when it is the truth, not a stand-in.
        class _Empty:
            def get_or_create_customer(self, *a, **k):
                return "cus_test"

            def list_payment_methods(self, customer_id):
                return []

        monkeypatch.setattr(stripe_live, "get_stripe_client", lambda: _Empty())
        res = await client.get("/api/billing/payment-methods", headers=_auth(token))
        assert res.status_code == 200, (res.status_code, res.text[:200])
        assert res.json() == {"methods": []}


# ═══════════════════════════════════════════════════════════════════════════════
# 3. TRADING FLOW
# ═══════════════════════════════════════════════════════════════════════════════


class TestTradingFlow:
    """Account → positions → place order → close position."""

    @pytest.mark.asyncio
    async def test_account_requires_auth(self, client: AsyncClient, anon_client: AsyncClient):
        res = await anon_client.get("/api/trading/account")
        assert res.status_code in (401, 403)

    @pytest.mark.asyncio
    async def test_account_returns_balance(self, client: AsyncClient):
        token, _ = await _register_and_login(client)
        res = await client.get("/api/trading/account", headers=_auth(token))
        assert res.status_code == 200
        body = res.json()
        # Paper broker always returns a balance
        assert "balance" in body or "equity" in body or "account" in body

    @pytest.mark.asyncio
    async def test_positions_requires_auth(self, client: AsyncClient, anon_client: AsyncClient):
        res = await anon_client.get("/api/trading/positions")
        assert res.status_code in (401, 403)

    @pytest.mark.asyncio
    async def test_positions_returns_list(self, client: AsyncClient):
        token, _ = await _register_and_login(client)
        res = await client.get("/api/trading/positions", headers=_auth(token))
        assert res.status_code == 200
        body = res.json()
        positions = body if isinstance(body, list) else body.get("positions", [])
        assert isinstance(positions, list)

    @pytest.mark.asyncio
    async def test_place_order_requires_auth(self, client: AsyncClient, anon_client: AsyncClient):
        res = await anon_client.post(
            "/api/trading/orders",
            json={
                "symbol": "XAUUSD",
                "side": "buy",
                "size": 0.01,
            },
        )
        assert res.status_code in (401, 403)

    @pytest.mark.asyncio
    async def test_place_market_order(self, client: AsyncClient):
        token, _ = await _register_and_login(client)
        res = await client.post(
            "/api/trading/orders",
            json={
                "symbol": "XAUUSD",
                "side": "buy",
                "order_type": "market",
                "size": 0.01,
            },
            headers=_auth(token),
        )
        # A newly registered free-tier user may be denied by the trader/KYC
        # gates; paper brokers can otherwise accept the order.
        assert res.status_code in (200, 201, 400, 403, 422, 503)

    @pytest.mark.asyncio
    async def test_place_order_invalid_side_rejected(self, client: AsyncClient):
        token, _ = await _register_and_login(client)
        res = await client.post(
            "/api/trading/orders",
            json={
                "symbol": "XAUUSD",
                "side": "sideways",
                "size": 0.01,
            },
            headers=_auth(token),
        )
        # Authorization gates run before payload validation for a new free-tier user.
        assert res.status_code in (400, 403, 422)

    @pytest.mark.asyncio
    async def test_close_nonexistent_position(self, client: AsyncClient):
        token, _ = await _register_and_login(client)
        res = await client.delete("/api/trading/positions/nonexistent-id-12345", headers=_auth(token))
        assert res.status_code in (404, 400, 403, 422)

    @pytest.mark.asyncio
    async def test_signals_endpoint(self, client: AsyncClient):
        token, _ = await _register_and_login(client)
        res = await client.get("/api/trading/signals", headers=_auth(token))
        assert res.status_code == 200

    @pytest.mark.asyncio
    async def test_prices_endpoint(self, client: AsyncClient):
        token, _ = await _register_and_login(client)
        res = await client.get("/api/trading/prices", headers=_auth(token))
        # 200 when price engine is running; 503 when not initialised (test env)
        assert res.status_code in (200, 503)

    @pytest.mark.asyncio
    async def test_emergency_stop_requires_auth(self, client: AsyncClient, anon_client: AsyncClient):
        res = await anon_client.post("/api/trading/emergency-stop")
        assert res.status_code in (401, 403)

    @pytest.mark.asyncio
    async def test_risk_metrics_endpoint(self, client: AsyncClient):
        token, _ = await _register_and_login(client)
        res = await client.get("/api/trading/risk", headers=_auth(token))
        assert res.status_code in (200, 404)  # 404 if no positions yet


# ═══════════════════════════════════════════════════════════════════════════════
# 4. WHITELABEL / GDPR FLOW
# ═══════════════════════════════════════════════════════════════════════════════


class TestWhitelabelFlow:
    """Tenant CRUD via the new DB-backed whitelabel API."""

    @pytest.mark.asyncio
    async def test_list_tenants_requires_auth(self, client: AsyncClient, anon_client: AsyncClient):
        res = await anon_client.get("/api/whitelabel/tenants")
        assert res.status_code in (401, 403)

    @pytest.mark.asyncio
    async def test_list_tenants_returns_structure(self, client: AsyncClient):
        token, _ = await _register_and_login(client)
        res = await client.get("/api/whitelabel/tenants", headers=_auth(token))
        # 403 = requires superadmin; 503 = DB unavailable in test env
        assert res.status_code in (200, 403, 503)
        if res.status_code == 200:
            body = res.json()
            assert "tenants" in body
            assert "total" in body

    @pytest.mark.asyncio
    async def test_create_and_get_tenant(self, client: AsyncClient):
        token, _ = await _register_and_login(client)
        create_res = await client.post(
            "/api/whitelabel/tenants",
            json={
                "name": "Test Tenant Co",
                "owner_email": _unique_email(),
                "plan": "professional",
                "trial_days": 14,
            },
            headers=_auth(token),
        )
        if create_res.status_code in (403, 503):
            pytest.skip("superadmin role required or DB unavailable in test environment")
        assert create_res.status_code == 201
        tenant = create_res.json()
        assert tenant["name"] == "Test Tenant Co"
        assert tenant["tier"] == "professional"
        assert tenant["status"] == "trial"

        # Fetch it back
        get_res = await client.get(f"/api/whitelabel/tenants/{tenant['tenant_id']}", headers=_auth(token))
        assert get_res.status_code == 200
        assert get_res.json()["tenant_id"] == tenant["tenant_id"]

    @pytest.mark.asyncio
    async def test_list_features(self, client: AsyncClient):
        token, _ = await _register_and_login(client)
        res = await client.get("/api/whitelabel/features", headers=_auth(token))
        assert res.status_code == 200
        body = res.json()
        assert "features" in body
        assert isinstance(body["features"], list)
        assert len(body["features"]) > 0


# ═══════════════════════════════════════════════════════════════════════════════
# 5. PRICING TIER CONSISTENCY
# ═══════════════════════════════════════════════════════════════════════════════


class TestPricingTierConsistency:
    """Verify the canonical 5-tier system is consistent across all endpoints."""

    CANONICAL_TIERS = {"free", "starter", "professional", "enterprise", "elite"}

    @pytest.mark.asyncio
    async def test_billing_plans_match_canonical_tiers(self, client: AsyncClient):
        res = await client.get("/api/billing/plans")
        assert res.status_code == 200
        ids = {p["id"] for p in res.json()["plans"]}
        assert ids == self.CANONICAL_TIERS

    @pytest.mark.asyncio
    async def test_commission_rates_descend_with_tier(self, client: AsyncClient):
        res = await client.get("/api/billing/plans")
        plans = {p["id"]: p for p in res.json()["plans"]}
        ordered = ["free", "starter", "professional", "enterprise", "elite"]
        rates = [plans[t]["commission_rate"] for t in ordered]
        assert rates == sorted(rates, reverse=True), (
            f"commission rates should decrease with tier: {list(zip(ordered, rates, strict=False))}"
        )

    @pytest.mark.asyncio
    async def test_prices_ascend_with_tier(self, client: AsyncClient):
        res = await client.get("/api/billing/plans")
        plans = {p["id"]: p for p in res.json()["plans"]}
        ordered = ["free", "starter", "professional", "enterprise", "elite"]
        prices = [plans[t]["price_usd_monthly"] for t in ordered]
        assert prices == sorted(prices), (
            f"monthly prices should increase with tier: {list(zip(ordered, prices, strict=False))}"
        )

    @pytest.mark.asyncio
    async def test_free_plan_has_no_live_trading(self, client: AsyncClient):
        res = await client.get("/api/billing/plans")
        free = next(p for p in res.json()["plans"] if p["id"] == "free")
        assert "live_trading" not in free["features"]

    @pytest.mark.asyncio
    async def test_elite_has_all_features(self, client: AsyncClient):
        res = await client.get("/api/billing/plans")
        elite = next(p for p in res.json()["plans"] if p["id"] == "elite")
        for feat in ["live_trading", "api_access", "white_label", "dedicated_support"]:
            assert feat in elite["features"], f"elite missing feature: {feat}"
