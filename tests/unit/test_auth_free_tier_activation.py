# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""/api/auth/activate-free-tier must act on the caller, not on a body field.

Three defects, only two of which were visible from reading the handler:

1. `user_id` came from the request body and there was no authentication on
   the route at all. The endpoint creates subscriptions *and* attributes
   affiliate referrals, so any anonymous caller could grant a subscription
   to any user id they could enumerate — or farm commission against one.
2. The failure path returned `{"tier": "free", "message": "Free tier
   activated."}` regardless of whether anything was granted, so a caller
   could not tell success from failure and nothing ever retried.
3. The delegation to `api.billing.activate_free_tier` never worked. That
   handler takes `user: TokenPayload = Depends(get_current_user)`, and
   FastAPI only resolves a `Depends` when it dispatches the route. Called
   directly, `user` is the `Depends` object and `user.sub` raises
   `AttributeError` — so the first branch failed every single time and the
   fallback ran instead.

The third one is the interesting one, because it was invisible: the route
looked like it delegated to a tested implementation while actually running
a second, divergent one that granted a different product (FREE rather than
a STARTER trial) and never tracked a referral at all. The only working
referral attribution on this route was the one an attacker supplied.

The repair extracts the trial grant into one plain coroutine that both
routers call, takes the account from the access token, and reports failure
as failure.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

import auth.router as router_mod

USER = "user-42"


class _OldBody(BaseModel):
    """The pre-repair request body — the account came from here.

    Defined at module scope on purpose: FastAPI resolves parameter annotations
    through the endpoint's module globals, so a class declared inside a test
    function is invisible to it and the parameter silently degrades into a
    query parameter (which then 422s).
    """

    user_id: str
    ref_code: str | None = None


@pytest.fixture
def client():
    """An authenticated caller — the only kind this route should serve."""
    app = FastAPI()
    app.include_router(router_mod.router)
    app.dependency_overrides[router_mod._get_current_user_id] = lambda: USER
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def anon_client():
    """No token, no cookie — the caller the route used to serve happily."""
    app = FastAPI()
    app.include_router(router_mod.router)
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def mgr(monkeypatch):
    m = MagicMock()
    m.get_user_subscription.return_value = None
    sub = MagicMock()
    sub.tier.value = "starter"
    m.create_subscription.return_value = sub
    monkeypatch.setattr("api.billing._get_subscription_manager", lambda: m)
    return m


@pytest.fixture
def affiliate(monkeypatch):
    a = MagicMock()
    monkeypatch.setattr("api.billing._get_affiliate_manager", lambda: a)
    return a


# ── authentication ──────────────────────────────────────────────────────────


def test_an_unauthenticated_caller_is_refused(anon_client, mgr):
    r = anon_client.post("/api/auth/activate-free-tier", json={})

    assert r.status_code in (401, 403), "this route creates subscriptions; it must know who is asking"
    mgr.create_subscription.assert_not_called()


def test_an_unauthenticated_caller_cannot_grant_to_a_chosen_user(anon_client, mgr):
    r = anon_client.post("/api/auth/activate-free-tier", json={"user_id": "victim-999"})

    assert r.status_code in (401, 403)
    mgr.create_subscription.assert_not_called()


# ── the account comes from the token ────────────────────────────────────────


def test_a_body_supplied_user_id_is_ignored(client, mgr):
    r = client.post("/api/auth/activate-free-tier", json={"user_id": "victim-999"})

    assert r.status_code == 201
    assert mgr.create_subscription.call_args.args[0] == USER, "the grant follows the token, not the body"


def test_the_grant_goes_to_the_caller_when_no_user_id_is_sent(client, mgr):
    r = client.post("/api/auth/activate-free-tier", json={"ref_code": "REF123"})

    assert r.status_code == 201
    assert mgr.create_subscription.call_args.args[0] == USER


def test_the_referral_is_attributed_to_the_caller(client, mgr, affiliate):
    """The legitimate referral path has to work, not just the fraudulent one.

    The old fallback created the subscription directly and never touched the
    affiliate manager, so a genuine signup never produced an attribution.
    """
    r = client.post("/api/auth/activate-free-tier", json={"user_id": "victim-999", "ref_code": "REF123"})

    assert r.status_code == 201
    affiliate.create_referral.assert_called_once()
    assert affiliate.create_referral.call_args.kwargs["referred_user_id"] == USER


# ── failing closed ──────────────────────────────────────────────────────────


def test_a_failed_activation_is_not_reported_as_success(client, monkeypatch):
    def _boom():
        raise RuntimeError("subscription store unreachable")

    monkeypatch.setattr("api.billing._get_subscription_manager", _boom)

    r = client.post("/api/auth/activate-free-tier", json={})

    assert r.status_code >= 500, "no subscription was created; 201 would be a lie"
    assert r.json().get("message") != "Free tier activated."
    assert r.json().get("tier") != "free"


def test_the_failure_says_nothing_was_granted(client, monkeypatch):
    def _boom():
        raise RuntimeError("subscription store unreachable")

    monkeypatch.setattr("api.billing._get_subscription_manager", _boom)

    detail = client.post("/api/auth/activate-free-tier", json={}).json()["detail"]

    assert "no subscription" in detail.lower()


# ── controls ───────────────────────────────────────────────────────────────


def test_a_successful_activation_grants_the_same_trial_as_the_billing_route(client, mgr, affiliate):
    """Control: the two routes must not hand out different products."""
    r = client.post("/api/auth/activate-free-tier", json={"ref_code": "REF123"})

    assert r.status_code == 201
    body = r.json()
    assert body["tier"] == "starter"
    assert body["trial"] is True


def test_an_existing_subscription_is_not_duplicated(client, mgr, affiliate):
    """Control: idempotence survives the repair."""
    mgr.get_user_subscription.return_value = MagicMock(tier=MagicMock(value="starter"))

    r = client.post("/api/auth/activate-free-tier", json={})

    assert r.status_code == 201
    mgr.create_subscription.assert_not_called()


# ── Rule 1 ─────────────────────────────────────────────────────────────────


def test_the_refusal_comes_from_the_repair(monkeypatch):
    """Restore the old handler and an anonymous caller grants to anyone.

    This is the defect, restated as a test: no token, a `user_id` plucked
    from the body, and a subscription created against it.
    """

    old_app = FastAPI()

    @old_app.post("/api/auth/activate-free-tier", status_code=201)
    async def _old_route(body: _OldBody):
        """The pre-repair shape: no auth dependency, body-supplied account."""
        try:
            from api.billing import activate_free_tier as _billing

            class _Proxy(BaseModel):
                user_id: str
                ref_code: str | None = None

            # Always raises AttributeError — `user` is an unresolved Depends —
            # so this branch never once succeeded in production.
            return await _billing(_Proxy(user_id=body.user_id, ref_code=body.ref_code))
        except Exception:
            from monetization.subscription import SubscriptionManager, SubscriptionTier

            m = SubscriptionManager()
            if m.get_user_subscription(body.user_id):
                return {"tier": "free", "message": "Subscription already active.", "features": []}
            m.create_subscription(body.user_id, SubscriptionTier.FREE)
            return {"tier": "free", "message": "Free tier activated.", "features": ["paper_trading"]}

    # The old fallback built its own SubscriptionManager rather than going
    # through api.billing's factory, so that is the one to watch.
    old_mgr = MagicMock()
    old_mgr.get_user_subscription.return_value = None
    old_mgr.create_subscription.return_value = MagicMock(tier=MagicMock(value="free"))
    monkeypatch.setattr("monetization.subscription.SubscriptionManager", lambda: old_mgr)

    anon = TestClient(old_app, raise_server_exceptions=False)
    r = anon.post("/api/auth/activate-free-tier", json={"user_id": "victim-999"})

    assert r.status_code == 201, "the old route served anonymous callers"
    assert old_mgr.create_subscription.call_args.args[0] == "victim-999", "and acted on the id the caller chose"

    # The repaired route, same anonymous caller, same body:
    repaired = FastAPI()
    repaired.include_router(router_mod.router)
    r2 = TestClient(repaired, raise_server_exceptions=False).post(
        "/api/auth/activate-free-tier", json={"user_id": "victim-999"}
    )
    assert r2.status_code in (401, 403)
