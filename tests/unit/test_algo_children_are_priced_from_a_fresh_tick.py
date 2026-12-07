"""Every algo child is priced from a fresh tick, or refused, in every invariant mode.

Owner decision, step B: each child reads ``get_latest_tick(symbol)`` from the data
orchestrator. The child is refused if the tick is missing, older than
risk.manager's staleness budget (``RISK_MAX_TICK_STALENESS_S``, default 5s), or
dated more than 1s in the future (the tolerance ``invariants.constitution.verify_tick``
uses).

The staleness check inside ``size_order`` (``enforce_pre_trade``) only refuses in
``enforce`` mode. In ``off`` and ``monitor`` a stale tick was sized and sent, and a
future-dated tick passed in every mode, because a negative age is never "older
than" the budget.
"""

from __future__ import annotations

import asyncio

import pytest

from tests.unit.test_algo_children_are_risk_approved_one_by_one import MODES, _child_call, _parent, _wired

pytestmark = pytest.mark.unit


def _child(router, parent, qty=1.2):
    parent.algo_id = "a-1"
    return asyncio.run(
        _child_call(
            router,
            {"symbol": parent.symbol, "side": "BUY", "quantity": qty, "algo_id": "a-1", "strategy_id": parent.key},
        )
    )


@pytest.fixture(autouse=True)
def _clean_tokens():
    from risk import approval_tokens

    approval_tokens.reset_for_testing()
    yield
    approval_tokens.reset_for_testing()


@pytest.mark.parametrize("mode", MODES)
def test_a_fresh_tick_prices_the_child(monkeypatch, mode):
    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", mode)
    router, venue, _rm, _orch = _wired()

    result = _child(router, _parent(router))

    assert result["status"] == "filled"
    sent = venue.calls[0]
    assert (sent["bid"], sent["ask"], sent["mid_price"]) == (2399.9, 2400.1, 2400.0)


@pytest.mark.parametrize("mode", MODES)
def test_a_stale_tick_refuses_the_child(monkeypatch, mode):
    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", mode)
    router, venue, _rm, orch = _wired()
    orch.age_s = 30.0

    result = _child(router, _parent(router))

    assert result["status"] == "rejected"
    assert result["reason"].startswith("algo_child:tick:stale")
    assert venue.calls == []


@pytest.mark.parametrize("mode", MODES)
def test_the_staleness_budget_is_risk_managers(monkeypatch, mode):
    import risk.manager as rm_module

    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", mode)
    monkeypatch.setattr(rm_module, "_MAX_TICK_STALENESS_S", 60.0)
    router, venue, _rm, orch = _wired()
    orch.age_s = 30.0  # stale at the default 5s, fresh at 60s

    result = _child(router, _parent(router))

    assert result["status"] == "filled"


@pytest.mark.parametrize("mode", MODES)
def test_a_future_dated_tick_refuses_the_child(monkeypatch, mode):
    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", mode)
    router, venue, _rm, orch = _wired()
    orch.age_s = -30.0

    result = _child(router, _parent(router))

    assert result["status"] == "rejected"
    assert result["reason"].startswith("algo_child:tick:future")
    assert venue.calls == []


@pytest.mark.parametrize("mode", MODES)
def test_a_missing_tick_refuses_the_child(monkeypatch, mode):
    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", mode)
    router, venue, _rm, orch = _wired()
    orch.get_latest_tick = lambda symbol="XAU_USD": None

    result = _child(router, _parent(router))

    assert result["status"] == "rejected"
    assert result["reason"] == "algo_child:tick:missing"
    assert venue.calls == []


def test_the_child_asks_for_its_own_symbol():
    router, _venue, _rm, orch = _wired()
    asked: list[str] = []
    real = orch.get_latest_tick

    def spy(symbol="XAU_USD"):
        asked.append(symbol)
        return real(symbol)

    orch.get_latest_tick = spy

    _child(router, _parent(router))

    assert "XAU_USD" in asked
