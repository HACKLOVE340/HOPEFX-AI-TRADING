# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""An unsigned Stripe event must never be treated as a verified one outside development.

Found by the route authorization matrix (``test_route_authorization_matrix.py``
sends every webhook a forged signature): ``POST /api/billing/webhook/stripe``
answered **200** to a forged ``payment_intent.succeeded``.

``monetization/stripe_live.py::StripeProductionClient.verify_webhook`` refused
only when ``APP_ENV == "production"``. On every other value — ``staging``,
``paper``, ``test``, a typo — a missing ``STRIPE_WEBHOOK_SECRET`` made it parse
the raw body and return it as a VERIFIED event, and so did a configured secret
with the ``stripe`` package absent. The route then credits the depositor's
wallet from that event (ADR 0021, ``_credit_confirmed_deposit``), so anyone who
could reach a staging or paper deployment could mint a balance with one POST.
That is finding S6-03's class (an unset secret must disable the webhook, not
make it publicly signable) on the one webhook that credits money.

The rule now: without a verifiable signature the event is refused, everywhere,
unless the deployment is ``APP_ENV=development`` AND sets
``STRIPE_WEBHOOK_ALLOW_UNSIGNED=true`` — a local convenience that has to be
asked for by name and cannot be reached by a misspelt environment.
"""

from __future__ import annotations

import json

import pytest

pytestmark = pytest.mark.unit

_FORGED = json.dumps(
    {
        "id": "evt_forged",
        "type": "payment_intent.succeeded",
        "data": {"object": {"id": "pi_forged", "amount_received": 10_000_000, "metadata": {"user_id": "attacker"}}},
    }
).encode()


def _client(monkeypatch, *, env: str, secret: str = "", allow_unsigned: str | None = None, stripe_available=None):
    from monetization.stripe_live import StripeProductionClient

    monkeypatch.setenv("APP_ENV", env)
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", secret)
    if allow_unsigned is None:
        monkeypatch.delenv("STRIPE_WEBHOOK_ALLOW_UNSIGNED", raising=False)
    else:
        monkeypatch.setenv("STRIPE_WEBHOOK_ALLOW_UNSIGNED", allow_unsigned)
    client = StripeProductionClient()
    if stripe_available is not None:
        client._stripe_available = stripe_available
    return client


@pytest.mark.parametrize("env", ["staging", "paper", "test", "prod", "Production-EU", ""])
def test_no_secret_means_no_verified_event_outside_development(monkeypatch, env):
    client = _client(monkeypatch, env=env)
    assert client.verify_webhook(_FORGED, "t=1,v1=" + "0" * 64) is None, (
        f"APP_ENV={env!r}: an unsigned body was returned as a verified Stripe event"
    )


def test_development_alone_does_not_accept_unsigned_events(monkeypatch):
    client = _client(monkeypatch, env="development")
    assert client.verify_webhook(_FORGED, "") is None


def test_development_with_the_explicit_opt_in_parses_the_body(monkeypatch):
    client = _client(monkeypatch, env="development", allow_unsigned="true")
    event = client.verify_webhook(_FORGED, "")
    assert event is not None and event["id"] == "evt_forged"


def test_the_opt_in_is_ignored_outside_development(monkeypatch):
    client = _client(monkeypatch, env="staging", allow_unsigned="true")
    assert client.verify_webhook(_FORGED, "") is None


def test_a_secret_without_the_stripe_package_does_not_skip_verification(monkeypatch):
    client = _client(monkeypatch, env="staging", secret="whsec_test_" + "a" * 24, stripe_available=False)
    assert client.verify_webhook(_FORGED, "t=1,v1=" + "0" * 64) is None


def test_production_without_a_secret_still_fails_loudly(monkeypatch):
    client = _client(monkeypatch, env="production")
    with pytest.raises(RuntimeError):
        client.verify_webhook(_FORGED, "")


def test_the_route_refuses_a_forged_deposit_and_credits_nothing(monkeypatch):
    """End to end through the real route: 400, and the wallet-credit path never runs."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from monetization import stripe_live
    from api import billing

    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "")
    monkeypatch.delenv("STRIPE_WEBHOOK_ALLOW_UNSIGNED", raising=False)
    monkeypatch.setattr(stripe_live, "_client", None, raising=False)
    credited: list[dict] = []
    monkeypatch.setattr(billing, "_credit_confirmed_deposit", lambda obj: credited.append(obj) or {"credited": True})

    app = FastAPI()
    app.include_router(billing.router)
    response = TestClient(app, raise_server_exceptions=False).post(
        "/api/billing/webhook/stripe",
        content=_FORGED,
        headers={"Stripe-Signature": "t=1700000000,v1=" + "0" * 64, "Content-Type": "application/json"},
    )

    assert response.status_code == 400, response.text
    assert credited == [], "a forged payment_intent.succeeded reached the wallet-credit path"
