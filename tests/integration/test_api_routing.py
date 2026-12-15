# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
tests/integration/test_api_routing.py
======================================
API routing and endpoint integration tests.

Covers:
- All FastAPI routes in api/ and app.py (health, trading, signals, admin, etc.)
- GraphQL query/mutation endpoints
- WebSocket real-time connectivity
- Authentication, authorization, and rate limiting

Uses real FastAPI TestClient with real app — no mocks, no stubs.
"""

from __future__ import annotations

import json
import os
import time

import jwt
import pytest

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("SECURITY_JWT_SECRET", "test-only-jwt-secret-key-minimum-32-chars!!")
# Disable CSRF so integration tests can POST without a browser cookie flow.
os.environ.setdefault("CSRF_PROTECTION", "false")
# Disable startup gate — tests don't run the full lifespan startup sequence.
os.environ["STARTUP_GATE"] = "false"

try:
    from fastapi.testclient import TestClient
    from app import app

    _import_error = None
except (ImportError, ModuleNotFoundError, SystemExit) as e:
    _import_error = e

if _import_error is not None:
    pytest.skip(f"Skipping API routing tests: {_import_error}", allow_module_level=True)


def _get_jwt_secret() -> str:
    return os.environ.get("SECURITY_JWT_SECRET", "test-only-jwt-secret-key-minimum-32-chars!!")


# ── Token helpers ─────────────────────────────────────────────────────────────


def _mint_token(role: str = "user", sub: str = "test-user", exp_offset: int = 3600) -> str:
    return jwt.encode(
        {"sub": sub, "role": role, "type": "access", "exp": int(time.time()) + exp_offset},
        _get_jwt_secret(),
        algorithm="HS256",
    )


def _headers(role: str = "user") -> dict:
    return {"Authorization": f"Bearer {_mint_token(role)}"}


def _admin_headers() -> dict:
    return _headers("admin")


def _real_token(role: str = "user", sub: str = "test-user") -> str:
    """Mint the access token through the platform's own factory.

    `jwt.encode` with a hand-written claim set is what this file used everywhere, and
    `auth.jwt.decode_access_token` requires `sub, exp, iat, jti, type, iss, aud` — so every
    hand-minted token was *correctly* rejected. A test suite whose auth tokens never validate proves
    nothing about an authenticated route: it proves the 401 path works. Anything below that wants a
    session uses this.

    The asymmetry is deliberate and worth naming, because it is why some tests below still pass a
    hand-minted token on purpose: `api/auth.py::_decode_token` requires only `sub`+`exp` for general
    API routes and opts into the full `sub, exp, iat, jti, type, iss, aud` contract for the gateway
    (`require_gateway_claims=True`). `auth.jwt.decode_access_token` — which is what `/api/auth/me`,
    GraphQL and `/ws/live` use — is always strict, and it consults the revocation store whenever a
    `jti` is present. So a token without `jti` is accepted by the trading routes and refused by the
    gateway ones, and in this sandbox (no Redis) the strict path refuses *every* token, valid or not.
    """
    from auth.jwt import create_access_token

    return create_access_token({"sub": sub, "role": role})


# ── What "passing" means in this file ────────────────────────────────────────────────────────
# The expectations below are **measured**, at head 97f491a, by running this file under a TestClient
# probe that logs every request and the status it got, then pinning each test to that answer. They
# replace a file built on `assert r.status_code in (200, 503, 500)`, which is satisfied by a route
# that raises on every call: 66 of the 76 tests here could not fail on the numbers, and the numbers
# are the product. Two helpers carry the contract:
#
#   _answer(r, 200, "key", ...)   exact status + the payload keys that make an answer an answer
#   _refused(r, 503, ...)         exact status + the reason, because a refusal without a reason is
#                                 the defect this programme was written to remove
#
# Where a route legitimately refuses in this environment — no database, no broker, no Redis — the
# test says so and names the sentence the client must see, rather than accepting any 5xx.
def _answer(r, status, *keys):
    """Exact status, and the payload keys that make the answer an answer."""
    assert r.status_code == status, (
        f"{r.request.method} {r.request.url.path} answered {r.status_code}, expected {status}: {r.text[:220]}"
    )
    if not keys:
        return r.json() if "json" in r.headers.get("content-type", "") else r.text
    body = r.json()
    assert isinstance(body, dict), (
        f"{r.request.url.path} returned {type(body).__name__}, expected an object with {keys}"
    )
    missing = [k for k in keys if k not in body]
    assert not missing, f"{r.request.url.path} answered {status} without {missing}: {r.text[:220]}"
    return body


def _refused(r, status, *, control=None, says=None):
    """A refusal, plus the reason a client can act on. The status code alone is not the contract."""
    assert r.status_code == status, f"expected {status}, got {r.status_code}: {r.text[:220]}"
    detail = r.json()["detail"]
    if control is not None:
        assert isinstance(detail, dict), (
            f"a refusal that names its control carries the `unavailable_read` shape; got {detail!r}"
        )
        assert detail.get("measurement_status") == "unmeasured", detail
        assert detail.get("control") == control, detail
        assert str(detail.get("unavailable_reason", "")).strip(), f"refusal carries no reason: {detail}"
    if says is not None:
        text = json.dumps(detail).lower()
        assert says.lower() in text, f"{status} said {text[:220]!r}, which does not mention {says!r}"
    return detail


def _trader_headers() -> dict:
    return _headers("trader")


# ── Fixtures ──────────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def client():
    yield TestClient(app, raise_server_exceptions=False)
    # Reset in-memory auth rate-limit counters so subsequent test modules
    # (e.g. e2e tests) don't inherit exhausted windows from this module.
    try:
        from auth.router import reset_rate_limit_state

        reset_rate_limit_state()
    except Exception:
        pass


@pytest.fixture
def revocation_store_unreachable(monkeypatch):
    """Make the token-revocation store unreachable for one test, whatever the machine provides.

    Three tests below pin the fail-closed contract: a validly-minted token whose `jti` cannot be
    checked against the revocation store is refused. They used to rely on "no Redis in this
    environment", which held on a laptop and was false on hosted CI, where the `test` job runs a
    real `redis:7` service and exports `REDIS_URL=redis://localhost:6379/0`. There the store
    answered, the token was correctly accepted, and all three failed (3.12 shard 4, 2026-12-06) —
    the product was right and the precondition was the machine's, not the test's.

    The precondition is now forced: a fresh `auth.service._TokenBlacklist` (the process-wide one
    may already hold a live client, and it caches it) pointed at a port nothing listens on, with
    no password for it to inject. `monkeypatch` restores the real store afterwards. The reachable
    case is not asserted in this file; it was probed by hand on 2026-12-06 against a live Redis: a
    valid token was accepted on all three paths and a revoked one refused on all three.
    """
    import auth.service as auth_service

    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:1/0")
    monkeypatch.delenv("REDIS_PASSWORD", raising=False)
    store = auth_service._TokenBlacklist()
    monkeypatch.setattr(auth_service, "_blacklist", store)
    yield store
    assert store._redis is None, "the forced-unreachable revocation store connected to something"


# ── 1. Health and root endpoints ──────────────────────────────────────────────


@pytest.mark.integration
class TestHealthEndpoints:
    def test_root_returns_200(self, client):
        r = client.get("/")
        assert r.status_code == 200
        # Root may return HTML landing page or JSON service info
        assert len(r.content) > 0

    def test_health_endpoint_returns_200(self, client):
        _answer(client.get("/health"), 200, "status", "timestamp")

    def test_status_endpoint_returns_200(self, client):
        # `/status` serves the SPA shell, not a JSON health document — measured, and worth stating
        # because "status endpoint" reads like an ops surface. The ops surface is `/health`.
        r = client.get("/status")
        _answer(r, 200)
        assert len(r.content) > 0
        assert "html" in r.headers.get("content-type", "").lower(), r.headers.get("content-type")

    def test_docs_endpoint_accessible(self, client):
        # Swagger is served at /api/docs; /docs belongs to the React DocsPage.
        r = client.get("/api/docs")
        assert r.status_code == 200

    def test_openapi_schema_accessible(self, client):
        r = client.get("/openapi.json")
        assert r.status_code == 200
        schema = r.json()
        assert "paths" in schema
        assert "info" in schema


# ── 2. Authentication endpoints ───────────────────────────────────────────────


@pytest.mark.integration
class TestAuthEndpoints:
    def test_login_with_missing_credentials_returns_422(self, client):
        # Validation runs before the auth service is touched, so this is a 422 regardless of what
        # the store is doing — the field name is the useful half of the answer.
        body = _answer(client.post("/api/auth/login", json={}), 422, "detail")
        located = {tuple(e["loc"]) for e in body["detail"]}
        assert ("body", "password") in located, located
        # `username` is *not* in the errors, because the request model makes it optional and lets
        # `email` stand in — measured, and recorded here rather than asserted, so nobody reads this
        # test as proof that an empty login body is fully rejected. It reports the missing password;
        # a login with neither identifier nor password reaches the service and is refused there.
        assert ("body", "username") not in located, located

    def test_login_without_an_auth_service_refuses_rather_than_calling_the_credentials_wrong(self, client):
        """Renamed for what it measures: this is NOT a 401 test, and pretending otherwise hid it.

        The name said `returns_401`; the measured answer is 503 "Authentication service temporarily
        unavailable", because no user store is wired into the test app. A range of
        `(401, 400, 422, 404, 503)` passed for either, which is how a suite gets to believe it has
        tested credential rejection while it has only tested an outage. The 401-on-bad-password path
        belongs to `tests/integration/test_auth_flow.py`, where the store is stubbed and the verdict
        is the handler's; what belongs here is that an unavailable auth service is **not** reported
        as bad credentials.
        """
        _refused(
            client.post(
                "/api/auth/login",
                json={"username": "nonexistent@test.com", "password": "wrongpassword"},  # pragma: allowlist secret
            ),
            503,
            says="unavailable",
        )

    def test_register_with_missing_fields_returns_422(self, client):
        body = _answer(client.post("/api/auth/register", json={"email": "test@test.com"}), 422, "detail")
        located = {e["loc"][-1] for e in body["detail"]}
        assert {"username", "password"} <= located, f"registration must name what it needs: {located}"

    def test_me_endpoint_requires_auth(self, client):
        # HTTPBearer answers 401 "Not authenticated" when the header is absent; 403 is what it
        # answers for a present-but-unusable credential, so the two are asserted separately below
        # rather than merged into a range that neither of them can fail.
        _refused(client.get("/api/auth/me"), 401, says="not authenticated")

    def test_me_endpoint_with_a_well_formed_token_refuses_loudly_when_the_service_is_down(
        self, client, revocation_store_unreachable
    ):
        """A token that verifies, against a service that cannot answer, must not look like no token.

        The measured refusal names the actual cause — the token-revocation store is unreachable, so
        revocation cannot be verified — which is the wording a client needs: retry, do not sign out.
        This is the half of the contract the websocket path does not honour (see
        `tests/integration/test_ws_live_auth_outage_is_not_reported_as_a_bad_token`).

        The store's outage is forced by `revocation_store_unreachable`, not assumed: hosted CI runs a
        real Redis, and against a store that answers this valid token is accepted and the request
        reaches `_svc()`, which answers 503 "Auth service not initialised" (no lifespan here) — a
        different outage, so `says="revocation"` would fail for a reason that is not this contract's.
        The distinction is the whole point — a client
        that reads 401 will drop the session and send the user to the login screen, which is the wrong
        reaction to a server-side outage. `says=` is what pins it.
        """
        _refused(
            client.get("/api/auth/me", headers={"Authorization": f"Bearer {_real_token('user')}"}),
            503,
            says="revocation",
        )

    def test_a_hand_minted_expired_token_is_rejected_before_the_service_is_consulted(self, client):
        expired = jwt.encode(
            {"sub": "test-user", "role": "user", "type": "access", "exp": int(time.time()) - 3600},
            _get_jwt_secret(),
            algorithm="HS256",
        )
        _refused(client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired}"}), 401, says="expired")

    def test_malformed_token_returns_401(self, client):
        detail = _refused(client.get("/api/auth/me", headers={"Authorization": "Bearer not.a.jwt"}), 401)
        # Pinned as "this is a rejection, not an outage": the wording is the auth layer's choice, the
        # distinction is not. A client that cannot tell the two will sign users out over a Redis blip.
        assert "unavailable" not in json.dumps(detail).lower(), detail

    def test_missing_auth_header_returns_401(self, client):
        # The same request as `test_me_endpoint_requires_auth`, kept as a second case on purpose:
        # these two entry points (bare client and the module-scoped one) were the only difference
        # between a 401 and a 403 in an earlier draft, and a shared assertion would hide that.
        _refused(client.get("/api/auth/me"), 401, says="not authenticated")


# ── 3. Trading endpoints ───────────────────────────────────────────────────────


@pytest.mark.integration
class TestTradingEndpoints:
    def test_account_requires_auth(self, client):
        _refused(client.get("/api/trading/account"), 401, says="not authenticated")

    def test_account_with_trader_token(self, client):
        # The paper account is real state in this environment, so the fields are asserted rather than
        # the status range: a 200 with no `equity` is not an account.
        _answer(
            client.get("/api/trading/account", headers=_trader_headers()),
            200,
            "account_id",
            "balance",
            "equity",
            "margin_used",
        )

    def test_positions_requires_auth(self, client):
        _refused(client.get("/api/trading/positions"), 401, says="not authenticated")

    def test_positions_with_valid_token(self, client):
        # An empty list here means "this account holds nothing", and the route is one of the reads
        # that answers 503 when the broker cannot be asked. Both are asserted exactly, so neither can
        # be satisfied by the other's status code.
        body = _answer(client.get("/api/trading/positions", headers=_trader_headers()), 200)
        assert isinstance(body, list), f"/api/trading/positions must return a list, got {type(body).__name__}"
        assert body == [], (
            f"no position was opened by this suite before here, so a non-empty list means leaked state: {body}"
        )

    def test_place_order_requires_trader_role(self, client):
        r = client.post(
            "/api/trading/order",
            json={"symbol": "XAUUSD", "side": "BUY", "quantity": 0.01},
            headers=_headers("user"),  # user role, not trader
        )
        _refused(r, 403, says="role 'trader' required")

    def test_place_order_with_invalid_symbol_rejected(self, client):
        r = client.post(
            "/api/trading/order",
            json={"symbol": "INVALID_SYM", "side": "BUY", "quantity": 0.01},
            headers=_trader_headers(),
        )
        # 400 is the allowlist rejection; 422 would be a schema rejection. They mean different
        # things and the platform chose 400, which is what an operator is told to fix.
        _refused(r, 400, says="not permitted")

    def test_place_order_with_zero_quantity_rejected(self, client):
        r = client.post(
            "/api/trading/order",
            json={"symbol": "XAUUSD", "side": "BUY", "quantity": 0.0},
            headers=_trader_headers(),
        )
        body = _answer(r, 422, "detail")
        assert any(e["type"] == "greater_than" or "greater" in e["msg"].lower() for e in body["detail"]), (
            f"zero quantity must be refused by the model's own bound, not by a later check: {body}"
        )

    def test_signals_endpoint_returns_list(self, client):
        """`{"signals": []}` is a measured answer; the route's exemption from the sweep says why.

        `api/trading.py::get_trading_signals` is in ALREADY_HONEST because it reports the engine's
        own state alongside the list. This asserts the pairing, so a future version that answers an
        empty list with no engine state is a red test rather than a quiet lie.
        """
        _answer(client.get("/api/trading/signals", headers=_trader_headers()), 200, "signals")

    def test_risk_metrics_endpoint(self, client):
        _answer(
            client.get("/api/trading/risk", headers=_trader_headers()),
            200,
            "daily_pnl",
            "max_drawdown",
            "open_positions",
        )

    def test_emergency_stop_requires_trader_role(self, client):
        _refused(client.post("/api/trading/emergency-stop", headers=_headers("user")), 403, says="'admin' required")

    def test_emergency_stop_is_admin_only_even_for_a_trader(self, client):
        """Renamed: the old name promised a trader could stop trading, and the route says otherwise.

        Measured: 403 "Role 'admin' required, caller has 'trader'". Either the policy is wrong or the
        test was — the kill switch is admin-only by design, so a trader's emergency stop is refused and
        that is now the assertion. If the product ever decides a trader may halt, this test is the one
        to change, deliberately, with the route's docstring beside it.
        """
        _refused(client.post("/api/trading/emergency-stop", headers=_trader_headers()), 403, says="'admin' required")

    def test_trades_history_endpoint(self, client):
        body = _answer(
            client.get("/api/trading/trades", headers=_trader_headers()), 200, "trades", "count", "limit", "offset"
        )
        assert body["count"] == len(body["trades"]), f"count must describe the page it is attached to: {body}"

    def test_brain_state_endpoint(self, client):
        body = _answer(
            client.get("/api/trading/brain-state", headers=_trader_headers()),
            200,
            "status",
            "mode",
            "active_strategies",
        )
        assert body["mode"] in ("paper", "live"), f"the brain must name the venue it thinks it is in: {body['mode']}"

    def test_regime_endpoint(self, client):
        # 2026-12-07: measured from the platform's own spot bars or not at all. With no feed the
        # bundled history is days old, so nothing is measured: every figure is None and the reason
        # says why. It used to answer ranging / 0.5 / medium / neutral, which nobody measured.
        body = _answer(client.get("/api/trading/regime", headers=_trader_headers()), 200, "regime", "confidence")
        if body["data_source"] == "unavailable":
            assert body["confidence"] is None and body["regime"] is None, body
            assert str(body.get("reason") or "").strip(), body
        else:
            assert 0.0 <= float(body["confidence"]) <= 1.0, body["confidence"]

    def test_ohlcv_endpoint(self, client):
        # Route is /api/trading/ohlcv/{symbol}. Daily bars are the timeframe the bundled XAUUSD
        # history serves with no feed configured, so this is the positive control.
        r = client.get(
            "/api/trading/ohlcv/XAUUSD",
            params={"timeframe": "1d", "limit": 10},
            headers=_trader_headers(),
        )
        # Each bar carries its source: the difference between a bundled export and a live feed is the
        # difference between a chart and a lie, and the route says which it is per bar.
        bars = _answer(r, 200)
        assert isinstance(bars, list) and bars, f"10 bars of XAUUSD from the bundled export, got {bars!r:.80}"
        assert all({"timestamp", "open", "high", "low", "close", "source"} <= set(b) for b in bars), bars[0]
        assert bars[0]["high"] >= bars[0]["low"], bars[0]

    def test_ohlcv_at_1h_without_a_feed_refuses_and_names_what_history_can_serve(self, client, monkeypatch, tmp_path):
        """XAUUSD has no intraday source in the committed tree, and the route must say so, not invent one.

        This test used to ask for 1h and expect 200 "from the bundled export". That export was
        `data/approved_sources/ohlcv/XAUUSD_H1.csv.gz`, Dukascopy data, taken out of git by owner
        decision on 2026-11-30 (e3c773266: personal, non-commercial licence). A developer's local copy
        is gitignored and still served 1h, so the test passed on a machine that had one and failed on
        hosted CI's clean checkout, which measured the honest answer: 503 `ohlcv_unavailable`
        (3.12 shard 4, 2026-12-06). No environment variable or service made the difference — the
        untracked file did. The yfinance ticker for XAUUSD is deliberately empty and the other bundled
        history is daily/weekly, so the refusal is the contract. The part an operator acts on is
        `available_timeframes`, which tells a broken timeframe from a broken instrument.

        The committed tree's state is forced, not assumed: the approved-exports directory is pointed
        at an empty folder (a local Dukascopy copy must not decide the outcome), and the two sources a
        process can acquire at runtime — the price engine and the live tick store — are emptied.
        """
        from ml import approved_exports
        from api import trading

        monkeypatch.setattr(approved_exports, "APPROVED_DIR", tmp_path)
        monkeypatch.setattr(trading, "app_state", None)
        monkeypatch.setattr(trading, "_live_tick_bars", lambda *_a, **_k: [])
        detail = _refused(
            client.get(
                "/api/trading/ohlcv/XAUUSD",
                params={"timeframe": "1h", "limit": 10},
                headers=_trader_headers(),
            ),
            503,
        )
        assert detail["error"] == "ohlcv_unavailable", detail
        assert "1d" in detail["available_timeframes"], detail
        assert "1h" not in detail["available_timeframes"], detail

    def test_risk_metrics_alias_refuses_instead_of_answering_zeroes(self, client):
        """The alias route is the one this programme repaired; its contract is the refusal, not a 200.

        `/api/trading/risk-metrics` used to answer five zeros when the manager could not be reached.
        It now answers 503 with the `unavailable_read` vocabulary, and `control` names the function
        that failed, so an operator can grep for it. `/api/trading/risk` immediately above is the
        sibling that *can* answer, which is the positive control this file keeps pairing.
        """
        _refused(client.get("/api/trading/risk-metrics", headers=_trader_headers()), 503, control="get_risk_metrics")

    def test_prices_endpoint(self, client):
        body = _answer(client.get("/api/trading/prices", headers=_trader_headers()), 200)
        assert isinstance(body, dict), f"expected a symbol→price map, got {type(body).__name__}"
        for symbol, price in body.items():
            assert isinstance(price, (int, float)) and price > 0, f"{symbol} priced as {price!r}"


# ── 4. Kill switch endpoints ───────────────────────────────────────────────────


@pytest.mark.integration
class TestKillSwitchEndpoints:
    def test_kill_switch_status_reports_the_flag_file_it_reads(self, client):
        body = _answer(client.get("/api/kill-switch/status"), 200, "active", "reason", "activated_at")
        assert isinstance(body["active"], bool), body
        assert "flag_file" in body, f"status without the path it read is a claim, not a report: {sorted(body)}"

    def test_kill_switch_activate_requires_admin(self, client):
        r = client.post(
            "/api/kill-switch/activate",
            json={"reason": "test"},
            headers=_trader_headers(),
        )
        _refused(r, 403, says="'admin' required")

    def test_kill_switch_activate_with_admin(self, client):
        r = client.post(
            "/api/kill-switch/activate",
            json={"reason": "integration-test-activation"},
            headers=_admin_headers(),
        )
        body = _answer(r, 200, "status", "broker_cancel_confirmed", "reason")
        assert body["status"] == "activated", body
        # `broker_cancel_confirmed: false` is the honest half: the switch halted the platform and no
        # broker was told, because there is no broker in this environment. A route that claimed True
        # here would be the exact defect this programme is about, so the falseness is pinned, not
        # forgiven. The reason is attributed to the caller rather than left as the client's text.
        assert body["broker_cancel_confirmed"] is False, body
        assert "integration-test-activation" in body["reason"] and "test-user" in body["reason"], body["reason"]


# ── 5. Admin endpoints ────────────────────────────────────────────────────────


@pytest.mark.integration
class TestAdminEndpoints:
    def test_admin_status_requires_admin(self, client):
        _refused(client.get("/api/admin/status", headers=_trader_headers()), 403, says="'admin' required")

    def test_admin_status_with_admin_token(self, client):
        # With the startup gate off there is no initialised app to report, and the route says so with
        # 503 rather than inventing an empty status page.
        _refused(client.get("/api/admin/status", headers=_admin_headers()), 503, says="not initialized")

    def test_admin_audit_log_requires_admin(self, client):
        _refused(client.get("/api/admin/audit-log", headers=_trader_headers()), 403, says="'admin' required")

    def test_admin_audit_log_pages_and_says_what_the_whole_log_holds(self, client):
        """The count is the log; the list is the page. Conflating them is the bug.

        An earlier version of this test asserted `total == len(events)`, which held only because
        nothing else had written an audit row in that process — it failed the moment the suite was run
        in file order (69 events from other modules, `total=83 events=50`). A paginated endpoint
        that reported the *page* length as the total is the thing to forbid: an audit view reading
        "50 events" when the log holds 83 is a filtered view presented as a complete one, which is
        the same class of lie as the empty columns this route used to render.
        """
        body = _answer(
            client.get("/api/admin/audit-log", headers=_admin_headers()), 200, "events", "total", "page", "limit"
        )
        events, total, limit = body["events"], body["total"], body["limit"]
        assert isinstance(events, list), body
        assert body["page"] == 1 and limit > 0, body
        assert len(events) <= limit, f"a page longer than its own limit cannot be paged: {len(events)} > {limit}"
        assert total >= len(events), f"the count cannot be smaller than the page it describes: {total} < {len(events)}"
        if total > len(events):
            pages = -(-total // limit)  # ceil: what a client needs to fetch the rest
            assert pages >= 2, f"total={total} over limit={limit} claims more rows but no second page"
        # And every row is the shape the table was adopted to provide — the deployed page used to
        # print rows of `—`/`UNKNOWN` beside a correct total.
        for ev in events[:5]:
            assert {"id", "timestamp", "user_id", "event_type"} <= set(ev), sorted(ev)
            assert ev["timestamp"], ev

    def test_admin_audit_log_total_is_the_log_not_the_page(self, client):
        """`limit=1` must shrink the page and leave the count alone.

        The pair is the whole pagination contract in two requests; a route that recomputed `total`
        from the sliced rows would pass the test above whenever the log was empty.
        """
        whole = _answer(client.get("/api/admin/audit-log", headers=_admin_headers()), 200, "total")["total"]
        one = _answer(client.get("/api/admin/audit-log?limit=1", headers=_admin_headers()), 200, "events", "total")
        assert len(one["events"]) <= 1, one
        assert one["total"] == whole, f"the count moved with the page size: {one['total']} vs {whole}"

    def test_admin_audit_log_filters_reach_the_query(self, client):
        """A filter that is ignored answers 200 with unfiltered rows.

        `event_type` is asserted both ways: an impossible type must be empty *and* zero, because a
        route that accepted the parameter and dropped it would return the full page and 200.
        """
        body = _answer(
            client.get("/api/admin/audit-log?event_type=no.such_event_type", headers=_admin_headers()),
            200,
            "events",
            "total",
        )
        assert body["events"] == [] and body["total"] == 0, body

    def test_admin_feature_flags_requires_admin(self, client):
        _refused(client.get("/api/admin/feature-flags", headers=_trader_headers()), 403, says="'admin' required")

    def test_admin_feature_flags_with_admin_token(self, client):
        body = _answer(client.get("/api/admin/feature-flags", headers=_admin_headers()), 200, "flags", "total")
        assert body["total"] == len(body["flags"]), (
            f"the count must match the page: {body['total']} vs {len(body['flags'])}"
        )
        names = [f["name"] for f in body["flags"]]
        assert len(names) == len(set(names)), f"two flags with one name is a flag nobody can set: {names}"

    def test_admin_users_list_requires_admin(self, client):
        _refused(client.get("/api/admin/users", headers=_trader_headers()), 403, says="'admin' required")


# ── 6. GraphQL endpoint ───────────────────────────────────────────────────────


@pytest.mark.integration
class TestGraphQLEndpoints:
    def test_graphql_endpoint_exists(self, client):
        # Measured: the GraphiQL playground is served, not a 405 — so the feature flag is on in this
        # configuration and the HTML shell is the answer a browser depends on.
        r = client.get("/graphql")
        _answer(r, 200)
        assert "graphiql" in r.text.lower(), r.text[:120]

    def test_graphql_introspection_query(self, client):
        """Introspection is unauthenticated, so it can be pinned exactly — and it should be.

        This also asserts the fields this file's own queries use. Four of the five GraphQL tests below
        were querying `Position.quantity`, `Position.entryPrice`, `MLMetrics.accuracy` and
        `placeOrder(quantity:)`, none of which exist; the schema answered "Did you mean 'oosAccuracy'?"
        and the `in (200, 404, 403, 405)` range recorded it as a pass. A test suite that queries fields
        the schema does not have is testing the error formatter, not the API.
        """
        body = _answer(
            client.post(
                "/graphql",
                json={"query": "{ __schema { queryType { name fields { name } } } }"},
                headers={"Content-Type": "application/json"},
            ),
            200,
            "data",
        )
        assert body["data"]["__schema"]["queryType"]["name"] == "Query"
        fields = {f["name"] for f in body["data"]["__schema"]["queryType"]["fields"]}
        assert {"positions", "trades", "signals", "account", "mlMetrics", "riskStatus"} <= fields, fields

    def _graphql_errors(self, client, query: str) -> list[dict]:
        r = client.post(
            "/graphql",
            json={"query": query},
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {_real_token('trader')}"},
        )
        assert r.status_code == 200, (
            f"the GraphQL layer answers 200 and puts the fault in `errors`; a non-200 here means the "
            f"transport changed under it: {r.text[:200]}"
        )
        return r.json().get("errors") or []

    def test_graphql_protected_fields_refuse_as_unauthorized_not_internal_error(
        self, client, revocation_store_unreachable
    ):
        """A validly-minted token still cannot clear the GraphQL gate here, and must say UNAUTHORIZED.

        `api/graphql_schema.py::_get_current_user` goes through `auth.jwt.decode_access_token`, which
        consults the revocation store whenever the token carries a `jti` — and the platform's own
        factory always injects one. The `revocation_store_unreachable` fixture makes the store unable to
        answer (it is NOT the environment's absence of Redis: hosted CI runs one), so the token's
        revocation status is unknown and the request is refused. That fail-closed behaviour is
        the product contract; the *message* is the part that regressed historically, when a PyJWTError
        escaped the handler and `_format_error` labelled an expired or unverifiable session
        INTERNAL_ERROR. `code` is pinned against exactly that.
        """
        errors = self._graphql_errors(client, "{ positions { id symbol side lots openPrice } }")
        assert len(errors) == 1, errors
        assert errors[0]["message"] == "Authentication required", errors[0]
        assert errors[0]["extensions"]["error_code"] == "UNAUTHORIZED", errors[0]
        assert errors[0]["path"] == ["positions"], errors[0]

    def test_graphql_rejects_a_metrice_name_the_schema_does_not_publish(self, client):
        """Renamed: the old test asked for `accuracy`, which is not on `MLMetrics`, and passed.

        The schema's name is `oosAccuracy` — deliberately, because out-of-sample is the only accuracy
        worth publishing for a model that also adapts online. A GraphQL type that offered a bare
        `accuracy` would let a dashboard render in-sample fit as if it were a forward estimate, so the
        absence is asserted, with the schema's own suggestion string as the proof.
        """
        errors = self._graphql_errors(client, "{ mlMetrics { modelVersion accuracy } }")
        assert any("Cannot query field 'accuracy' on type 'MLMetrics'" in e["message"] for e in errors), errors
        assert any("oosAccuracy" in e["message"] for e in errors), f"the schema should point at the real name: {errors}"

    def test_graphql_place_order_mutation_uses_the_schema_that_exists(self, client):
        """The mutation as previously written had four wrong names and still passed; all four are pinned now.

        Schema truth, read by introspection rather than recalled: `placeOrder(symbol:, side:, lots:,
        orderType:, stopLoss:, takeProfit:)` returning `OrderResult { placed orderId symbol side lots
        fillPrice message }`. `quantity` and `status` do not exist on it. Both the rejection of the old
        names and the acceptance of the new ones are asserted, so the schema cannot drift from this
        file silently in either direction.
        """
        schema = _answer(
            client.post(
                "/graphql",
                json={
                    "query": """{ __schema {
                        mutationType { fields { name args { name } type { name ofType { name } } } }
                        types { name fields { name } }
                    } }"""
                },
                headers={"Content-Type": "application/json"},
            ),
            200,
            "data",
        )["data"]["__schema"]
        mutation = next(f for f in schema["mutationType"]["fields"] if f["name"] == "placeOrder")
        # `idempotencyKey` is the GraphQL form of REST's `Idempotency-Key` (api/graphql_schema.py),
        # added on trunk after this list was measured; the merged schema carries it, so it is pinned.
        assert {a["name"] for a in mutation["args"]} == {
            "symbol",
            "side",
            "lots",
            "orderType",
            "stopLoss",
            "takeProfit",
            "idempotencyKey",
        }, mutation["args"]
        result_name = mutation["type"]["ofType"]["name"]
        assert result_name == "OrderResult", mutation["type"]
        types = {t["name"]: {f["name"] for f in (t.get("fields") or [])} for t in schema["types"]}
        assert types["OrderResult"] == {"placed", "orderId", "symbol", "side", "lots", "fillPrice", "message"}, (
            f"the mutation result is what a client renders; `status` was never one of its fields: {sorted(types['OrderResult'])}"
        )
        errors = self._graphql_errors(
            client,
            'mutation { placeOrder(symbol: "XAUUSD", side: "BUY", quantity: 0.01) { status } }',
        )
        assert any("Unknown argument 'quantity'" in e["message"] for e in errors), errors
        assert any("Cannot query field 'status' on type 'OrderResult'" in e["message"] for e in errors), errors


# ── 7. WebSocket live stats endpoint ─────────────────────────────────────────


@pytest.mark.integration
class TestWebSocketStatsEndpoint:
    def test_ws_live_stats_endpoint(self, client):
        # Re-pinned on the merged tree: this asserted the gauge was public, which the owner's
        # anonymous-route decision T0-02 (2026-11-27, `api/ws_live.py::_stats_caller`) reversed.
        # So both halves are pinned: no token is refused, and a signed-in caller reads the gauge.
        _refused(client.get("/ws/live/stats"), 401, says="not authenticated")
        body = _answer(
            client.get("/ws/live/stats", headers=_trader_headers()), 200, "connections", "symbols", "timestamp"
        )
        assert body["connections"] == 0, (
            f"a leaked connection from this file's own tests making the gauge non-zero is a real bug: {body}"
        )
        assert isinstance(body["symbols"], list) and "XAU/USD" in body["symbols"], body["symbols"]


# ── 8. Rate limiting ──────────────────────────────────────────────────────────


@pytest.mark.integration
class TestRateLimiting:
    def test_rapid_requests_do_not_crash_server(self, client):
        """Ten sequential `/health` calls, each of which must answer 200 `{"status":"alive"}`.

        The old assertion accepted 429 and 503, so it was satisfied by the box falling over. Measured
        truth: `/health` is not rate limited and never 5xx'd. 429 is still listed as *allowed* — the
        limiter is in-process here and a shared Redis could throttle — but only with the `Retry-After`
        header that makes a throttle survivable, and the 5xx half of the old range is gone for good.
        """
        responses = [client.get("/health") for _ in range(10)]
        for r in responses:
            assert r.status_code in (200, 429), f"/health answered {r.status_code}: {r.text[:120]}"
            if r.status_code == 429:
                assert "retry-after" in {k.lower() for k in r.headers}, dict(r.headers)
            else:
                assert r.json()["status"] == "alive", r.text[:120]
        assert [r.status_code for r in responses[:3]] == [200, 200, 200], (
            f"the first three calls are before any limiter window closes, so they have no excuse: "
            f"{[r.status_code for r in responses]}"
        )

    def test_unauthenticated_rapid_requests(self, client):
        """Five anonymous hits on a trading route: the limiter must not turn an auth refusal into a 500.

        401 every time — asserted per response, not as a set — because a rate limiter that starts
        answering 429 *instead of* 401 changes what a client does on outage, and a 500 here would mean
        the unauthenticated path is doing real work before it checks the token.
        """
        for _ in range(5):
            _refused(client.get("/api/trading/account"), 401, says="not authenticated")


# ── 9. Portfolio and performance endpoints ────────────────────────────────────


@pytest.mark.integration
class TestPortfolioEndpoints:
    def test_performance_public_endpoint_explains_its_own_blind_spots(self, client):
        """The public rollup answers 200 with nulls *and* a `note` that says why.

        Measured: `{total_trades: null, equity_samples: 1, win_rate: null, avg_return_pct: 0.0,
        sharpe: null, max_drawdown_pct: 0.0, start_date, note: "The closed-trade store could not be
        read, so the recorded ..."}`. `total_trades: 0` would be the same lie as an empty position
        list read as "flat" — so null is correct here, and the test is that a null never travels
        without its explanation. If the note is ever dropped while the nulls remain, this fails.
        """
        body = _answer(
            client.get("/api/performance/public", headers=_trader_headers()),
            200,
            "total_trades",
            "win_rate",
            "sharpe",
            "note",
            "start_date",
        )
        nulls = [k for k in ("total_trades", "win_rate", "sharpe") if body.get(k) is None]
        if nulls:
            assert isinstance(body["note"], str) and len(body["note"]) > 20, (
                f"{nulls} are null with no note explaining the absence: {body}"
            )
        assert int(body["equity_samples"]) >= 1, body

    def test_performance_equity_curve_endpoint(self, client):
        points = _answer(client.get("/api/performance/equity-curve", headers=_trader_headers()), 200)
        assert isinstance(points, list) and points, f"an equity curve with no points draws nothing: {points!r:.80}"
        for point in points:
            assert {"timestamp", "equity", "drawdown", "balance"} <= set(point), point
            assert float(point["equity"]) > 0 and float(point["balance"]) > 0, point
            assert float(point["drawdown"]) <= 0.0, f"drawdown must be a non-positive deficit, got {point['drawdown']}"


# ── 10. Backtesting endpoints ─────────────────────────────────────────────────


@pytest.mark.integration
class TestBacktestingEndpoints:
    def test_backtest_run_requires_auth(self, client):
        _refused(client.post("/api/backtesting/run", json={}), 401, says="not authenticated")

    def test_backtest_run_is_plan_gated_before_it_is_validated(self, client):
        """Renamed: a trader token gets 403, not a queued run, and the payload names both plans.

        Measured: 403 `{error: "PLAN_LIMIT_EXCEEDED", required_plan: "professional", current_plan:
        "free", message: "This feature requires a Professional subscription or above. ..."}`. The
        eight-status range this test used to carry accepted a 202, which would have meant the gate had
        quietly moved behind the backtester and a free plan had started running jobs.
        """
        detail = _refused(
            client.post(
                "/api/backtesting/run",
                json={
                    "symbol": "XAUUSD",
                    "start_date": "2024-01-01",
                    "end_date": "2024-03-01",
                    "strategy": "ma_crossover",
                },
                headers=_trader_headers(),
            ),
            403,
            says="professional",
        )
        assert detail["error"] == "PLAN_LIMIT_EXCEEDED", detail
        assert detail["current_plan"] == "free", detail

    def test_backtest_strategies_list(self, client):
        """`strategies` is a list of bare strings, and the run request above names one that is absent from it.

        Worth pinning in both directions: the list contains `MovingAverageCrossover` while the request
        field is the registry key, so a reader must not assume a strategy *name* is a valid payload
        value. What the test asserts is that the catalogue is non-empty, deduplicated, and all strings —
        a list of dicts slipping in here would silently change the dashboard's picker.
        """
        body = _answer(client.get("/api/backtesting/strategies", headers=_trader_headers()), 200, "strategies")
        names = body["strategies"]
        assert names and all(isinstance(x, str) for x in names), f"expected strategy names, got {names[:2]!r}"
        assert len(names) == len(set(names)), f"duplicate strategy names make the picker ambiguous: {names}"


# ── 11. Signals router ────────────────────────────────────────────────────────


@pytest.mark.integration
class TestSignalsRouter:
    def test_signals_active_endpoint(self, client):
        # The disclaimer is asserted because it is the compliance surface of the route: a caller that
        # renders `signals` renders `disclaimer` beside it. "Empty list, no warning" was one of the
        # statuses the old range allowed, and it is the one that would have shipped.
        body = _answer(
            client.get("/api/signals/active", headers=_trader_headers()), 200, "signals", "count", "disclaimer"
        )
        assert body["count"] == len(body["signals"]), f"count must describe the list beside it: {body}"
        assert "RISK WARNING" in body["disclaimer"], body["disclaimer"][:90]

    def test_signals_latest_endpoint(self, client):
        body = _answer(
            client.get("/api/signals/latest", headers=_trader_headers()), 200, "signals", "count", "symbol_filter"
        )
        assert body["count"] == len(body["signals"]), body
        assert body["symbol_filter"] is None, (
            f"no symbol was requested, so no symbol may be reported as the filter: {body['symbol_filter']!r}"
        )

    def test_signals_history_endpoint(self, client):
        body = _answer(client.get("/api/signals/history", headers=_trader_headers()), 200, "signals", "count")
        assert body["count"] == len(body["signals"]), body

    def test_signals_engine_endpoint(self, client):
        # `phase1_mtf` is an object carrying `is_ready`, not a bare boolean: the difference between
        # "checked and not ready" and "never checked" is the entire content of a readiness flag. The
        # reader side is covered in tests/integration/test_signal_engine_readiness_honest.py; this is
        # the route side, and it fails if the wrapper is flattened back to a bool.
        body = _answer(client.get("/api/signals/engine", headers=_trader_headers()), 200, "engine")
        engine = body["engine"]
        for key in ("ml_available", "symbols", "auto_trade", "phase1_mtf"):
            assert key in engine, f"the engine snapshot lost `{key}`: {sorted(engine)}"
        assert isinstance(engine["phase1_mtf"], dict), engine["phase1_mtf"]
        assert isinstance(engine["phase1_mtf"].get("is_ready"), bool), engine["phase1_mtf"]


# ── 12. ML endpoints ──────────────────────────────────────────────────────────


@pytest.mark.integration
class TestMLEndpoints:
    def test_ml_health_endpoint(self, client):
        # `degraded` beside `model_loaded: true` is the honest pair, and it is the measured one: the
        # model answers, the freshness window has passed. A health route that said `ok` with a stale
        # `last_trained_at` is the exact failure class this programme exists to remove, so the pair is
        # pinned and `oos_accuracy` — out-of-sample, named — is required to be a probability.
        body = _answer(
            client.get("/api/ml/health", headers=_trader_headers()),
            200,
            "status",
            "model_loaded",
            "model_id",
            "feature_count",
            "oos_accuracy",
        )
        assert body["status"] in ("ok", "degraded"), body
        if body["status"] == "degraded":
            assert body["model_loaded"] is True, f"degraded *because* nothing loaded, or in spite of it? {body}"
        # Re-pinned on the merged tree, where the served pointer (xgb_horizon5_v3) is quarantined and
        # neither figure can be read: each is measured and valid, or None ("unmeasured") — never the
        # `feature_count: 0` this route used to fabricate — and an unmeasured figure cannot sit beside
        # `status: ok`.
        if body["feature_count"] is not None:
            assert int(body["feature_count"]) > 0, f"a measured feature count of zero is not a model: {body}"
        if body["oos_accuracy"] is not None:
            assert 0.0 <= float(body["oos_accuracy"]) <= 1.0, body
        if body["feature_count"] is None or body["oos_accuracy"] is None:
            assert body["status"] != "ok", f"`ok` beside an unmeasured figure claims health nobody measured: {body}"

    def test_ml_accuracy_endpoint(self, client):
        body = _answer(
            client.get("/api/ml/accuracy", headers=_trader_headers()),
            200,
            "model_id",
            "accuracy",
            "precision",
            "recall",
            "f1",
            "total_signals",
        )
        for key in ("accuracy", "precision", "recall", "f1"):
            assert body[key] is None or 0.0 <= float(body[key]) <= 1.0, f"{key}={body[key]!r} is not a probability"
        assert body["total_signals"] > 0 or body["accuracy"] is None, (
            f"an accuracy computed over {body['total_signals']} signals is not an accuracy: {body}"
        )
        if body.get("win_rate") is None:
            assert "note" in body, f"a metric the platform declined to compute needs its explanation: {sorted(body)}"

    def test_ml_models_endpoint(self, client):
        # A bare JSON array, unlike every sibling on this router — asserted as an array so a future
        # `{models: [...]}` wrapper is a deliberate change here rather than a silent break for the
        # admin page that walks the response.
        body = _answer(client.get("/api/ml/models", headers=_trader_headers()), 200)
        assert isinstance(body, list) and body, f"expected a non-empty list, got {type(body).__name__}"
        for m in body:
            assert {"model_id", "name", "available"} <= set(m), m
        ids = [m["model_id"] for m in body]
        assert len(ids) == len(set(ids)), f"two models sharing an id cannot be selected by id: {ids}"

    def test_ml_predict_endpoint(self, client):
        body = _answer(
            client.post("/api/ml/predict/XAUUSD", json={}, headers=_admin_headers()),
            200,
            "symbol",
            "direction",
            "confidence",
            "model_id",
            "entry_price",
        )
        assert body["direction"] in ("BUY", "SELL", "HOLD"), body
        # The fallback must decline, not guess: measured `model_id: "fallback"`, `direction: "HOLD"`,
        # `confidence: 0.0`, `entry_price: null`. That self-identification is the whole difference
        # between a degraded answer and a fabricated one, so all four are pinned together — a
        # fallback that expresses conviction, or that names itself as the trained model, fails here.
        if body["model_id"] == "fallback":
            assert body["direction"] == "HOLD" and float(body["confidence"]) == 0.0, (
                f"a fallback that expresses conviction is the bug every guard here exists for: {body}"
            )
            assert body["entry_price"] is None, f"a declined prediction cannot carry an entry price: {body}"

    def test_ml_engine_health_endpoint(self, client):
        # engine-health is admin-only; a trader is refused, and told which role was wanted. The name
        # promised any of five codes; the route has exactly one answer for this caller.
        _refused(client.get("/api/ml/engine-health", headers=_trader_headers()), 403, says="'admin' required")


# ── 13. Portfolio endpoints ───────────────────────────────────────────────────


@pytest.mark.integration
class TestPortfolioEndpoints2:
    def test_portfolio_rebalancer_status(self, client):
        # `available: true, running: false, strategies: []` — three different facts the route keeps
        # separate, and the combination the test pins. `available` is the subsystem, `running` is the
        # loop, `strategies` is the configuration. Reporting `running: true` beside an empty strategy
        # list is a loop over nothing, which is the shape of most P1 findings in this programme.
        body = _answer(
            client.get("/api/portfolio/rebalancer/status", headers=_trader_headers()),
            200,
            "available",
            "method",
            "strategies",
            "current_weights",
        )
        assert body["method"] == "risk_parity", body["method"]
        assert set(body["current_weights"]) <= set(body["strategies"]), (
            f"weights reported for strategies that are not configured: {sorted(body['current_weights'])}"
        )

    def test_portfolio_tick_feed_status(self, client):
        # Per-source detail, because "the feed is down" is not actionable and this is: which source,
        # how many failures, is the breaker open. Measured `OandaTickSource` and `FinnhubTickSource`,
        # each with its own counters. An aggregated boolean here would be a regression.
        body = _answer(
            client.get("/api/portfolio/tick-feed/status", headers=_trader_headers()),
            200,
            "available",
            "symbol",
            "running",
            "sources",
        )
        assert isinstance(body["sources"], list) and body["sources"], (
            f"a feed with no sources listed is unauditable: {body}"
        )
        for src in body["sources"]:
            assert {"source", "running", "fail_count", "circuit_open"} <= set(src), src
            assert int(src["fail_count"]) >= 0, src

    def test_portfolio_factor_status(self, client):
        body = _answer(
            client.get("/api/portfolio/factor/status", headers=_trader_headers()),
            200,
            "available",
            "running",
            "last_fit",
            "symbols_fitted",
            "interval_s",
        )
        if body["last_fit"] is None:
            assert body["symbols_fitted"] == [], (
                f"never fitted, yet {len(body['symbols_fitted'])} symbols report a fit: {body}"
            )
        assert int(body["interval_s"]) > 0, body


# ── 14. Role-based access control ────────────────────────────────────────────


@pytest.mark.integration
class TestRoleBasedAccess:
    def test_user_role_cannot_place_orders(self, client):
        r = client.post(
            "/api/trading/order",
            json={"symbol": "XAUUSD", "side": "BUY", "quantity": 0.01},
            headers=_headers("user"),
        )
        _refused(r, 403, says="role 'trader' required")

    def test_trader_role_can_access_trading(self, client):
        """Renamed and re-pinned: `not in (401, 403)` was satisfied by a 500.

        A trader reaching the account route gets *the account* — measured 200 with
        `account_id: "test-user"`, i.e. the caller's own `sub` echoed as the account, not a shared
        deployment book. That identity field is the security-relevant half of this response and the
        range assertion never looked at it: two callers reading the same `account_id` would be a
        cross-account leak that the old test could not see.
        """
        body = _answer(
            client.get("/api/trading/account", headers=_trader_headers()), 200, "account_id", "balance", "equity"
        )
        assert body["account_id"] == "test-user", f"the account must be the caller's own: {body['account_id']!r}"

    def test_admin_role_can_access_admin_routes(self, client):
        """The route this test was written against, `/api/admin/sessions`, does not exist.

        Measured: 404 `{"detail": "No route for GET /api/admin/sessions", ...}` from the catch-all, and
        `not in (401, 403) or == 404` passed on either branch — a test that asserts an admin can reach
        a route that was never mounted. The real admin surfaces are asserted here: `audit-log` answers
        200, and `status` answers 503 with the reason. The 404 for the phantom path is left asserted
        too, because "this path is not a route" is a fact worth holding: `/api/admin/sessions` appears
        in the superadmin UI's expectations and the absence is the product's, not the test's.
        """
        _answer(client.get("/api/admin/audit-log", headers=_admin_headers()), 200, "events", "total")
        _refused(client.get("/api/admin/status", headers=_admin_headers()), 503, says="not initialized")
        missing = client.get("/api/admin/sessions", headers=_admin_headers())
        assert missing.status_code == 404, missing.text[:200]
        assert "No route for" in missing.json()["detail"], missing.text[:200]

    def test_superadmin_token_is_accepted_by_the_trading_routes_that_skip_the_gateway_contract(self, client):
        """A hand-minted token with `sub, exp, type` and nothing else gets a 200 here — by design, and worth watching.

        Measured: 200 with `account_id: "superadmin"`. `api/auth.py::_decode_token` requires only
        `sub` + `exp` for general API callers and looks up the revocation store *when a `jti` is
        present*, so a token minted without `jti` is accepted and never checked against the blacklist.
        It cannot be exploited by itself — forging it still needs the signing secret, and every token
        the platform mints carries a `jti`, so a revoked token *is* looked up. But it is the reason a
        reader who expects `401` here is surprised, and it is why this file mints two kinds of token:
        the REST routes use the lax contract, and the two gates that use
        `auth.jwt.decode_access_token` — `/ws/live` and GraphQL — use the strict one and refuse the
        same string. Both halves are asserted below, so nobody has to trust the prose.
        """
        token = jwt.encode(
            {"sub": "superadmin", "role": "superadmin", "type": "access", "exp": int(time.time()) + 3600},
            _get_jwt_secret(),
            algorithm="HS256",
        )
        body = _answer(
            client.get("/api/trading/account", headers={"Authorization": f"Bearer {token}"}), 200, "account_id"
        )
        assert body["account_id"] == "superadmin", body
        # `/api/auth/me` decodes with the same lax helper, so it *accepts* this token and then fails
        # one layer down with 503 "Auth service not initialised" — measured, and the proof that the
        # 200 above is the auth layer's decision rather than an accident of this particular route.
        _refused(client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}), 503, says="not initialised")
        # The strict gates refuse it: see
        # `test_ws_live_refuses_a_valid_token_while_the_revocation_store_is_unreachable` and
        # `test_graphql_protected_fields_refuse_as_unauthorized_not_internal_error`, both above, which
        # is where `iat/jti/iss/aud` and the revocation lookup are actually enforced.


# ── 15. Error handling ────────────────────────────────────────────────────────


@pytest.mark.integration
class TestErrorHandling:
    def test_404_for_unknown_route(self, client):
        r = client.get("/api/nonexistent-endpoint-xyz")
        assert r.status_code == 404

    def test_method_not_allowed(self, client):
        # 405, not 404: the router knows `/health`, it only declines DELETE. The distinction is what
        # a client acts on — 404 says "wrong path", 405 says "right path, wrong verb".
        _refused(client.delete("/health"), 405, says="method not allowed")

    def test_invalid_json_body_returns_422(self, client):
        r = client.post(
            "/api/trading/order",
            content=b"not-valid-json",
            headers={
                "Content-Type": "application/json",
                **_trader_headers(),
            },
        )
        body = _answer(r, 422, "detail")
        assert body["detail"][0]["type"] == "json_invalid", body
        assert body["detail"][0]["loc"] == ["body", 0], body

    def test_a_request_that_reaches_a_real_handler_gets_an_http_answer(self, client):
        """Renamed from `test_global_exception_handler_returns_500_not_crash`, and its assertion replaced.

        `assert r.status_code != 0` cannot fail: every HTTP response has a non-zero status, so the one
        test in this file aimed at the exception handler had no criterion in it. What the handler
        actually owes a caller is measured here — a valid request to a real route answers 200 through
        the normal path, and the neighbouring tests above pin the 422/405/404 shapes, which together
        are the "we return an HTTP response, not a stack" contract. The 500 path itself, with a raised
        exception injected, belongs to `tests/integration/test_error_envelope*.py` where the failure
        can be caused on purpose; a routing test cannot conjure one, and pretending to try was worse
        than not testing it.
        """
        body = _answer(client.get("/api/trading/signals", headers=_trader_headers()), 200, "signals")
        assert isinstance(body["signals"], list), body


# ── 16. WebSocket connectivity test ──────────────────────────────────────────


@pytest.fixture(autouse=False)
def _reset_ws_limiter():
    """Reset the WebSocket connection limiter state before each WS test.

    The in-process limiter accumulates connection counts across tests because
    TestClient WS sessions may not trigger the handler's finally/release path.
    Clearing _open_conns and _rate_window ensures each test starts clean.
    """
    # Only the *import* is optional — a lean CI install without the limiter module. Once the module is
    # there, a failure to reach the limiter is a real problem and must say so: `except Exception: pass`
    # here used to leave the counters unreset while the test still reported a clean environment, which
    # is how a connection limit reached in test 1 becomes an unexplained 4001 in test 3.
    try:
        import rate_limiting.websocket_limiter as _wsl
    except ImportError:
        yield
        return
    limiter = _wsl.get_ws_limiter()
    limiter._open_conns.clear()
    limiter._rate_window.clear()
    yield
    limiter = _wsl.get_ws_limiter()
    limiter._open_conns.clear()
    limiter._rate_window.clear()


@pytest.mark.integration
class TestWebSocketConnectivity:
    def test_ws_live_opens_with_an_authenticated_handshake_then_closes_on_the_first_wrong_frame(
        self, client, _reset_ws_limiter
    ):
        """Rewritten: these three websocket tests had never asserted anything, and here is what the socket does.

        `ws.receive_text(timeout=5)` is not a thing — `WebSocketTestSession.receive_text()` takes no
        `timeout` argument. Every one of them raised `TypeError` on the first read, inside
        `try/except Exception: pass`, and passed. Seventy-six green tests in this file were written
        against a TestClient whose API they had misremembered, and three of them were structurally
        unable to reach a single assertion. What the measured protocol says is:

          1. the server greets you first — `{"type": "connected", "auth_required": true, ...}`;
          2. your first message must be `{"type": "auth", "token": ...}`;
          3. anything else earns an `AUTH_REQUIRED` error frame, then close code 4001.
        """
        from starlette.websockets import WebSocketDisconnect

        with client.websocket_connect("/ws/live") as ws:
            greeting = json.loads(ws.receive_text())
            assert greeting["type"] == "connected", greeting
            assert greeting["auth_required"] is True, greeting
            assert greeting["connection_id"], (
                f"a socket an operator cannot name is a socket nobody can trace: {greeting}"
            )
            ws.send_text(json.dumps({"type": "ping"}))
            refusal = json.loads(ws.receive_text())
            assert refusal["type"] == "error" and refusal["code"] == "AUTH_REQUIRED", refusal
            assert "auth" in refusal["message"].lower(), refusal
            with pytest.raises(WebSocketDisconnect) as exc:
                ws.receive_text()
            assert exc.value.code == 4001, f"expected the auth-failure close code, got {exc.value.code}"

    def test_ws_live_refuses_a_valid_token_while_the_revocation_store_is_unreachable(
        self, client, _reset_ws_limiter, revocation_store_unreachable
    ):
        """Fail-closed, and it must say so in a frame before it hangs up.

        `api/ws_live.py::_validate_ws_token` delegates to `auth.jwt.decode_access_token`, which
        consults the shared revocation store for the token's `jti`; the `revocation_store_unreachable`
        fixture makes the store unable to answer (hosted CI has a real Redis, so this is forced rather
        than assumed), the status is unknown, and an unknown status is a refusal. So the
        socket accepts the platform's own `create_access_token` output and still rejects it — measured
        `{"type": "error", "code": "AUTH_FAILED"}` then close 4001.

        Two things are pinned and both are load-bearing: that a *real* token is refused here (the
        fail-closed behaviour, which is the safe direction), and that the refusal arrives as a frame
        with a code rather than as a bare close, because a client that sees only 4001 will retry
        forever while one that sees AUTH_FAILED can ask the user to sign in. The authenticated
        `auth_ok` path is *not* covered in this environment: `tests/e2e/test_websocket_e2e.py` walks
        it, and skips here — it cannot obtain a token that clears the same store. That gap is recorded
        rather than papered over with a range.
        """
        from starlette.websockets import WebSocketDisconnect

        with client.websocket_connect("/ws/live") as ws:
            assert json.loads(ws.receive_text())["type"] == "connected"
            ws.send_text(json.dumps({"type": "auth", "token": _real_token("trader")}))
            refusal = json.loads(ws.receive_text())
            assert refusal["type"] == "error", f"a refusal must be a typed frame, not a silent hang-up: {refusal}"
            assert refusal["code"] == "AUTH_FAILED", refusal
            assert "invalid or expired" in refusal["message"].lower(), refusal
            with pytest.raises(WebSocketDisconnect) as exc:
                ws.receive_text()
            assert exc.value.code == 4001, exc.value.code

    def test_ws_live_ping_is_not_answered_before_authentication(self, client, _reset_ws_limiter):
        """Renamed from `test_ws_live_ping_pong`: there is no reachable pong for an unauthenticated socket.

        The old test authenticated with a hand-minted token, sent a ping, and accepted any of three
        frames — inside a `try/except Exception: pass` that swallowed the `TypeError` from
        `receive_text(timeout=3)` on its very first read, so it broke out of nothing and asserted
        nothing. Measured behaviour is the ordering guarantee instead, and it is the one worth pinning:
        the first frame the server reads must be the auth message, so a ping arriving first is answered
        `AUTH_REQUIRED` and the socket closes 4001 rather than being served a pong it has no session to
        associate it with. Answering a ping before authentication would also mean answering it for a
        connection that owns no channels.
        """
        from starlette.websockets import WebSocketDisconnect

        with client.websocket_connect("/ws/live") as ws:
            assert json.loads(ws.receive_text())["type"] == "connected"
            ws.send_text(json.dumps({"type": "ping"}))
            answer = json.loads(ws.receive_text())
            assert answer["code"] == "AUTH_REQUIRED", (
                f"an unauthenticated ping must be refused, not answered with a pong: {answer}"
            )
            assert answer["type"] == "error", answer
            with pytest.raises(WebSocketDisconnect) as exc:
                ws.receive_text()
            assert exc.value.code == 4001, exc.value.code
