# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
tests/unit/test_ai_strategy_is_open_to_the_plan_it_is_sold_at.py
=================================================================
§A23, decided 2026-10-02: ``/ai-strategy`` is sold on the ``professional``
plan (``navConfig.ts``) and ``POST /api/brain/generate-strategy`` required role
``admin``. A paying professional trader opened the page and every generation
answered 403 "Role 'admin' required".

The route is now gated by what bounds every other AI route that spends money:

* the PLAN (``monetization.subscription.require_plan("professional")``) — the
  thing the page is sold at;
* the per-user daily AI quota (``core.ai_quota``), charged 3 units because one
  generation is up to three model calls, in the same ``chat`` bucket as chat,
  so the two share one allowance;
* the gateway's per-operator spend ceiling (``ai.gateway.budget.check``) —
  which could not bound a user before, because generation was billed to the
  shared operator ``"strategy-agent"``. It is now billed to the user's ``sub``,
  as chat already was, and checked BEFORE the first call;
* one compliance-chain audit entry per generation request: who, which chain
  role, which provider/model served it, what it cost, and the outcome.

``deploy-strategy`` is untouched here: it stays admin-only (§A24 is its own
gate).
"""

from __future__ import annotations

import os
import time
import uuid
from types import SimpleNamespace

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

pytestmark = pytest.mark.unit

_SECRET = "test-only-jwt-secret-key-minimum-32-chars!!"  # pragma: allowlist secret


def _token(role: str, sub: str) -> dict:
    payload = {"sub": sub, "role": role, "exp": int(time.time()) + 3600, "iat": int(time.time()), "type": "access"}
    return {"Authorization": f"Bearer {jwt.encode(payload, _SECRET, algorithm='HS256')}"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("SECURITY_JWT_SECRET", _SECRET)
    monkeypatch.setenv("AI_QUOTA_ENABLED", "true")
    from api.brain import router

    app = FastAPI()
    app.include_router(router)
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


@pytest.fixture
def plans(monkeypatch):
    """sub -> plan tier, read by require_plan through the subscription manager."""
    from monetization import subscription

    table: dict[str, str] = {}

    def _get(user_id):
        tier = table.get(user_id)
        if tier is None:
            return None
        return SimpleNamespace(tier=tier, is_active=lambda: True)

    monkeypatch.setattr(subscription.subscription_manager, "get_user_subscription", _get)
    return table


@pytest.fixture
def audit_sink(monkeypatch):
    """Stand-in compliance manager on app state — the single hash-chain writer."""
    from core.app_state import app_state

    entries: list[tuple[str, dict]] = []
    fake = SimpleNamespace(log_ai_strategy_request=lambda actor, data: entries.append((actor, data)))
    monkeypatch.setattr(app_state, "compliance_manager", fake, raising=False)
    return entries


@pytest.fixture
def fake_generator(monkeypatch):
    """Replace the model with a recorder, keeping the route's real gates."""
    from ai.assistant import routing

    monkeypatch.setattr(routing, "can_answer", lambda role: True)
    seen: dict = {}

    class _Agent:
        def __init__(self, *args, **kwargs):
            seen["operator"] = kwargs.get("operator")
            self.spent_usd = 0.042
            self.model_calls = 2

        async def generate_strategy(self, **kw):
            return SimpleNamespace(
                success=True,
                strategy_name="RsiReversion",
                strategy_code="class GeneratedStrategy: pass",
                backtest=None,
                iterations=2,
                error=None,
                execution="static_only",
                notice=None,
                served_by="anthropic",
                served_model="claude-test",
            )

    from brain import llm_agent

    monkeypatch.setattr(llm_agent, "LLMAgent", _Agent)
    monkeypatch.setattr("api.brain._save_strategies", lambda *a, **k: None)
    monkeypatch.setattr("api.brain._load_strategies", lambda *a, **k: [])
    return seen


def _sub() -> str:
    return f"pro-{uuid.uuid4().hex[:8]}"


def _generate(client, headers):
    return client.post("/api/brain/generate-strategy", json={"prompt": "RSI mean reversion on gold"}, headers=headers)


def test_a_professional_trader_can_generate(client, plans, fake_generator, audit_sink):
    sub = _sub()
    plans[sub] = "professional"
    resp = _generate(client, _token("trader", sub))
    assert resp.status_code == 200, resp.text
    assert resp.json()["success"] is True


def test_a_free_trader_is_refused_by_plan_not_by_role(client, plans, fake_generator, audit_sink):
    resp = _generate(client, _token("trader", _sub()))
    assert resp.status_code == 403
    detail = resp.json()["detail"]
    assert isinstance(detail, dict) and detail.get("error") == "PLAN_LIMIT_EXCEEDED", detail
    assert detail.get("required_plan") == "professional"


def test_generation_is_billed_to_the_person_not_a_shared_operator(client, plans, fake_generator, audit_sink):
    sub = _sub()
    plans[sub] = "professional"
    assert _generate(client, _token("trader", sub)).status_code == 200
    assert fake_generator["operator"] == sub


def test_the_daily_quota_bounds_generation_at_three_units_each(client, plans, fake_generator, audit_sink, monkeypatch):
    monkeypatch.setenv("AI_DAILY_LIMIT_PER_USER", "5")
    sub = _sub()
    plans[sub] = "professional"
    first = _generate(client, _token("trader", sub))
    second = _generate(client, _token("trader", sub))
    assert first.status_code == 200, first.text
    assert second.status_code == 429, "3 + 3 units exceed a limit of 5: the second generation must be refused"


def test_an_exhausted_spend_ceiling_refuses_before_any_model_call(
    client, plans, fake_generator, audit_sink, monkeypatch
):
    from ai.gateway import budget

    sub = _sub()
    plans[sub] = "professional"
    monkeypatch.setattr(
        budget, "check", lambda operator, est=0.0: (False, "operator budget exhausted: 10.00 of 10.00 USD this month")
    )
    resp = _generate(client, _token("trader", sub))
    assert resp.status_code == 429
    assert "budget" in resp.json()["detail"].lower()
    assert "operator" not in fake_generator, "the model was constructed although the ceiling was exhausted"
    # The refusal is a generation request too, and is audited.
    assert audit_sink and audit_sink[-1][1]["outcome"] == "refused_budget"


def test_every_generation_request_is_audited_with_who_model_and_cost(client, plans, fake_generator, audit_sink):
    sub = _sub()
    plans[sub] = "professional"
    assert _generate(client, _token("trader", sub)).status_code == 200
    assert len(audit_sink) == 1
    actor, data = audit_sink[0]
    assert actor == sub
    assert data["chain_role"] == "reasoning"
    assert data["provider"] == "anthropic" and data["model"] == "claude-test"
    assert data["cost_usd"] == pytest.approx(0.042)
    assert data["model_calls"] == 2
    assert data["outcome"] == "generated"
    assert "prompt" not in data, "the audit chain holds no prompt text"


def test_admins_still_generate(client, plans, fake_generator, audit_sink):
    assert _generate(client, _token("admin", _sub())).status_code == 200


def test_deploy_stays_admin_only(client, plans):
    sub = _sub()
    plans[sub] = "professional"
    resp = client.post(
        "/api/brain/deploy-strategy",
        json={"strategy_name": "X", "strategy_code": "pass"},
        headers=_token("trader", sub),
    )
    assert resp.status_code == 403


def test_the_compliance_manager_exposes_the_writer():
    """The route calls a real method on the real single-chain writer."""
    from compliance.compliance_manager import ComplianceManager

    mgr = ComplianceManager.__new__(ComplianceManager)
    captured = []
    mgr._log_audit = lambda category, actor, action, data: captured.append((category, actor, action, data))
    mgr.log_ai_strategy_request("u-1", {"outcome": "generated"})
    assert captured == [("AI_STRATEGY", "u-1", "generate_strategy", {"outcome": "generated"})]


os.environ.setdefault("SECURITY_JWT_SECRET", _SECRET)
