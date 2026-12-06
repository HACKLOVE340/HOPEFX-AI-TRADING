"""The live-order gates must look at the broker the order will reach, not at env vars.

Greptile P2 on PR 420: ``_check_authority_ladder`` and ``_check_synthetic_data_source``
decided "live" from ``BROKER_TYPE`` / ``LIVE_TRADING_ENABLED``. The idempotency gate in the
same lifecycle resolves the caller's account and treats any broker that is not a
``PaperTradingBroker`` as live, because env state can drift from what the registry hands
out. With ``BROKER_TYPE`` left at ``paper`` and an account that resolves to a real venue,
the order reached the venue with no approval token and no synthetic-data check.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from api import trading


@pytest.fixture(autouse=True)
def _env_says_paper(monkeypatch):
    monkeypatch.setenv("BROKER_TYPE", "paper")
    monkeypatch.setenv("LIVE_TRADING_ENABLED", "false")


def _user():
    return SimpleNamespace(sub="u1", role="trader", claims={}, mfa=False)


def test_authority_ladder_demands_approval_when_the_resolved_broker_is_live_despite_paper_env():
    order = SimpleNamespace(symbol="XAUUSD", approval_token=None)
    with pytest.raises(HTTPException) as refusal:
        trading._check_authority_ladder(_user(), order, force_live=True)
    assert refusal.value.status_code == 403
    assert "Authority ladder" in str(refusal.value.detail)


def test_authority_ladder_still_exempts_a_genuinely_paper_account(monkeypatch):
    monkeypatch.setenv("BROKER_TYPE", "paper")
    order = SimpleNamespace(symbol="XAUUSD", approval_token=None)
    # no approval token and no second factor, yet no refusal: the paper exemption returned first
    assert trading._check_authority_ladder(_user(), order) is None
    with pytest.raises(HTTPException) as refusal:
        trading._check_authority_ladder(_user(), order, force_live=True)
    assert refusal.value.status_code == 403


def test_synthetic_data_is_refused_when_the_resolved_broker_is_live_despite_paper_env(monkeypatch):
    from data_layer.orchestrator import orchestrator

    monkeypatch.setattr(
        orchestrator, "get_latest_tick", lambda symbol: SimpleNamespace(is_synthetic=True), raising=False
    )
    with pytest.raises(HTTPException) as refusal:
        trading._check_synthetic_data_source(symbol="XAUUSD", force_live=True)
    assert refusal.value.status_code == 503
    trading._check_synthetic_data_source(symbol="XAUUSD")  # paper account: synthetic prices are fine


class _LiveBroker:
    """Not a PaperTradingBroker: any other adapter is treated as live."""


@pytest.mark.asyncio
async def test_an_account_that_resolves_to_a_non_paper_broker_is_live(monkeypatch):
    async def resolve(_uid):
        return SimpleNamespace(broker=_LiveBroker(), isolated=False)

    monkeypatch.setattr(trading, "_resolve_account", resolve)
    assert await trading._account_is_live("u1") is True


@pytest.mark.asyncio
async def test_a_paper_account_is_not_live(monkeypatch):
    from brokers.paper_trading import PaperTradingBroker

    async def resolve(_uid):
        return SimpleNamespace(broker=PaperTradingBroker.__new__(PaperTradingBroker), isolated=True)

    monkeypatch.setattr(trading, "_resolve_account", resolve)
    assert await trading._account_is_live("u1") is False


@pytest.mark.asyncio
async def test_an_account_that_cannot_be_resolved_is_treated_as_live(monkeypatch):
    async def resolve(_uid):
        raise RuntimeError("registry down")

    monkeypatch.setattr(trading, "_resolve_account", resolve)
    assert await trading._account_is_live("u1") is True


@pytest.mark.asyncio
async def test_the_lifecycle_passes_the_resolved_liveness_to_every_gate(monkeypatch):
    """End of the chain: place_order_for_user must hand force_live to the three gates."""
    seen: dict[str, bool] = {}

    async def live(_uid):
        return True

    monkeypatch.setattr(trading, "_account_is_live", live)
    for name in ("_check_subscription_gate", "_check_kill_switch", "_check_trading_paused"):
        monkeypatch.setattr(trading, name, lambda *a, **k: None)
    monkeypatch.setattr(trading, "_record_refusal", lambda *a, **k: "dec-1")
    monkeypatch.setattr(trading, "_with_decision_header", lambda exc, _d: exc)

    def record(name):
        def gate(*a, **k):
            seen[name] = bool(k.get("force_live"))
            raise HTTPException(status_code=403, detail="stop here")

        return gate

    monkeypatch.setattr(trading, "_check_synthetic_data_source", record("synthetic"))
    order = SimpleNamespace(symbol="XAUUSD", model_dump=lambda: {}, approval_token=None)
    with pytest.raises(HTTPException):
        await trading.place_order_for_user(order, _user(), idempotency_key=None, source="test")
    assert seen == {"synthetic": True}
