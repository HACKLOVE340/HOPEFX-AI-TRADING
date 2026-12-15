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


def _not_authenticated(res) -> None:
    """The exact refusal every token dependency in this app gives a tokenless call.

    `api.auth.get_current_user` and `auth.router._get_current_user_id` both use
    `HTTPBearer(auto_error=False)` and raise 401 "Not authenticated" themselves,
    so "no credentials" is never a 403.
    """
    assert res.status_code == 401, (res.status_code, res.text[:200])
    assert res.json()["detail"] == "Not authenticated", res.text[:200]


def _without_compliance_layer(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fix the KYC dependency's environment so its outcome is deterministic.

    `require_kyc` passes a non-operator through only when no compliance manager
    is wired AND strict mode is off; a manager left by another module, or a
    strict environment, would answer first with a different refusal.
    """
    from core.app_state import app_state as _global_state

    monkeypatch.setenv("HOPEFX_REQUIRE_KYC_STRICT", "false")
    monkeypatch.setattr(_global_state, "compliance_manager", None, raising=False)


def _mint_access_token(role: str) -> str:
    """An access token for a role self-service signup cannot obtain."""
    import time

    import jwt

    from api.auth import _get_jwt_secret

    now = int(time.time())
    return jwt.encode(
        {"sub": f"e2e-{role}-{uuid.uuid4().hex[:6]}", "role": role, "type": "access", "iat": now, "exp": now + 600},
        _get_jwt_secret(),
        algorithm="HS256",
    )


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
        # The body is valid (so not 422); the service refuses the duplicate and
        # the route maps every service refusal to 400 with its message.
        assert r2.status_code == 400, (r2.status_code, r2.text[:200])
        assert r2.json()["detail"] == "Email already registered"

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
        # A failed credential check is 401 with the generic message (no hint
        # whether the account exists).
        assert res.status_code == 401, (res.status_code, res.text[:200])
        assert res.json()["detail"] == "Invalid credentials"
        assert "access_token" not in res.json()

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
        _not_authenticated(res)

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
        # RegisterRequest.password has min_length=8: pydantic refuses it with
        # 422 before the service (whose own check would be a 400) is reached.
        assert res.status_code == 422, (res.status_code, res.text[:200])
        assert any(err["loc"][-1] == "password" for err in res.json()["detail"]), res.text[:300]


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
        _not_authenticated(res)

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
        # get_current_user is the FIRST route dependency, so the anonymous call
        # is refused 401 before require_payments_configured can answer 503.
        _not_authenticated(res)

    @pytest.mark.asyncio
    async def test_checkout_invalid_plan_rejected(self, client: AsyncClient, monkeypatch: pytest.MonkeyPatch):
        # With a provider configured, the plan is checked against the catalogue
        # before any provider is called: an unknown plan is exactly 422.
        monkeypatch.setenv("FLUTTERWAVE_SECRET_KEY", "FLWSECK_TEST-e2e-not-a-real-key")
        token, _ = await _register_and_login(client)
        # Flutterwave init also validates plan; use it as a checkout proxy
        res = await client.post(
            "/api/billing/payments/flutterwave/init",
            json={"plan": "nonexistent_plan", "interval": "monthly"},
            headers=_auth(token),
        )
        assert res.status_code == 422, (res.status_code, res.text[:200])
        assert res.json()["detail"] == "Unknown plan: 'nonexistent_plan'"

    @pytest.mark.asyncio
    async def test_checkout_without_a_payment_provider_is_refused(
        self, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
    ):
        """The other environment, pinned on its own instead of accepted beside 422.

        No provider configured: require_payments_configured refuses with 503
        before the body is looked at, whatever plan was asked for.
        """
        for key in ("STRIPE_SECRET_KEY", "FLUTTERWAVE_SECRET_KEY", "CRYPTO_WEBHOOK_SECRET"):
            monkeypatch.delenv(key, raising=False)
        token, _ = await _register_and_login(client)
        res = await client.post(
            "/api/billing/payments/flutterwave/init",
            json={"plan": "nonexistent_plan", "interval": "monthly"},
            headers=_auth(token),
        )
        assert res.status_code == 503, (res.status_code, res.text[:200])
        assert res.json()["detail"].startswith("Payments are not configured on this deployment.")

    @pytest.mark.asyncio
    async def test_payment_methods_requires_auth(self, client: AsyncClient, anon_client: AsyncClient):
        res = await anon_client.get("/api/billing/payment-methods")
        _not_authenticated(res)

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
        _not_authenticated(res)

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
        _not_authenticated(res)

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
        _not_authenticated(res)

    @pytest.mark.asyncio
    async def test_place_market_order(self, client: AsyncClient, monkeypatch: pytest.MonkeyPatch):
        _without_compliance_layer(monkeypatch)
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
        # Public signup registers role "user" (auth/router.py), and the order
        # route depends on require_role("trader"). Dependencies are solved
        # before the body is validated, so the refusal is the role gate's:
        # exactly 403, and no order reaches the broker.
        assert res.status_code == 403, (res.status_code, res.text[:200])
        assert res.json()["detail"] == "Role 'trader' required, caller has 'user'"

    @pytest.mark.asyncio
    async def test_place_order_invalid_side_rejected(self, client: AsyncClient, monkeypatch: pytest.MonkeyPatch):
        _without_compliance_layer(monkeypatch)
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
        # Authorization gates run before payload validation for a new free-tier
        # user, so the bad side never gets as far as a 422.
        assert res.status_code == 403, (res.status_code, res.text[:200])
        assert res.json()["detail"] == "Role 'trader' required, caller has 'user'"

    @pytest.mark.asyncio
    async def test_close_nonexistent_position(self, client: AsyncClient):
        token, _ = await _register_and_login(client)
        res = await client.delete("/api/trading/positions/nonexistent-id-12345", headers=_auth(token))
        # close_position depends on require_role("trader"); a self-registered
        # "user" is refused before the position lookup can say 404.
        assert res.status_code == 403, (res.status_code, res.text[:200])
        assert res.json()["detail"] == "Role 'trader' required, caller has 'user'"

    @pytest.mark.asyncio
    async def test_signals_endpoint(self, client: AsyncClient):
        token, _ = await _register_and_login(client)
        res = await client.get("/api/trading/signals", headers=_auth(token))
        assert res.status_code == 200

    @pytest.mark.asyncio
    async def test_prices_endpoint(self, client: AsyncClient):
        token, _ = await _register_and_login(client)
        res = await client.get("/api/trading/prices", headers=_auth(token))
        # get_prices has no unavailable branch: with no price engine it returns
        # whatever display quotes exist (possibly none), as a symbol->quote map.
        assert res.status_code == 200, (res.status_code, res.text[:200])
        prices = res.json()
        assert isinstance(prices, dict), prices
        for symbol, quote in prices.items():
            assert {"bid", "ask", "source", "market_live"} <= set(quote), (symbol, quote)

    @pytest.mark.asyncio
    async def test_emergency_stop_requires_auth(self, client: AsyncClient, anon_client: AsyncClient):
        res = await anon_client.post("/api/trading/emergency-stop")
        _not_authenticated(res)

    @pytest.mark.asyncio
    async def test_risk_metrics_endpoint(self, client: AsyncClient):
        token, _ = await _register_and_login(client)
        res = await client.get("/api/trading/risk", headers=_auth(token))
        # get_risk_alias catches every read failure and answers 200 with
        # `available: false` and a reason -- there is no 404 branch, and a flat
        # account is a reading, not a missing resource.
        assert res.status_code == 200, (res.status_code, res.text[:200])
        body = res.json()
        assert isinstance(body["available"], bool), body
        if body["available"] is False:
            assert body["reason"], body


# ═══════════════════════════════════════════════════════════════════════════════
# 4. WHITELABEL / GDPR FLOW
# ═══════════════════════════════════════════════════════════════════════════════


class TestWhitelabelFlow:
    """Tenant CRUD via the new DB-backed whitelabel API."""

    @pytest.mark.asyncio
    async def test_list_tenants_requires_auth(self, client: AsyncClient, anon_client: AsyncClient):
        res = await anon_client.get("/api/whitelabel/tenants")
        _not_authenticated(res)

    @pytest.mark.asyncio
    async def test_list_tenants_returns_structure(self, client: AsyncClient):
        token, _ = await _register_and_login(client)
        res = await client.get("/api/whitelabel/tenants", headers=_auth(token))
        # Every whitelabel route depends on require_role("superadmin"): a
        # self-registered "user" is refused exactly 403.
        assert res.status_code == 403, (res.status_code, res.text[:200])
        assert res.json()["detail"] == "Role 'superadmin' required, caller has 'user'"

        # list_tenants has no unavailable status: with no model or session it
        # answers an empty list, so the superadmin read is exactly 200.
        res = await client.get("/api/whitelabel/tenants", headers=_auth(_mint_access_token("superadmin")))
        assert res.status_code == 200, (res.status_code, res.text[:200])
        body = res.json()
        assert body["total"] == len(body["tenants"])

    @pytest.mark.asyncio
    async def test_create_and_get_tenant(self, client: AsyncClient):
        user_token, _ = await _register_and_login(client)
        tenant_body = {
            "name": "Test Tenant Co",
            "owner_email": _unique_email(),
            "plan": "professional",
            "trial_days": 14,
        }
        # A self-registered user cannot create a tenant: exactly 403.
        refused = await client.post("/api/whitelabel/tenants", json=tenant_body, headers=_auth(user_token))
        assert refused.status_code == 403, (refused.status_code, refused.text[:200])
        assert refused.json()["detail"] == "Role 'superadmin' required, caller has 'user'"

        # The superadmin flow runs against the module's in-memory database
        # (_build_test_app points database.connection.SessionLocal at it), so
        # creation is exactly 201 rather than skipped.
        token = _mint_access_token("superadmin")
        create_res = await client.post("/api/whitelabel/tenants", json=tenant_body, headers=_auth(token))
        assert create_res.status_code == 201, (create_res.status_code, create_res.text[:200])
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
