"""Each algo child re-runs the router's own pre-route gate and the FIA throttle.

Defect 6 of the SmartRouter algo audit: nothing was re-read per child. The kill
switch and halt are pinned in test_algo_children_are_risk_approved_one_by_one.py.
This file pins the two router gates on the FRESH tick, and that a check raising
before the send is a refusal, not an unknown outcome.
"""

from __future__ import annotations

import asyncio

import pytest

from tests.unit.test_algo_children_are_risk_approved_one_by_one import MODES, _child_call, _parent, _wired

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _clean_tokens():
    from risk import approval_tokens

    approval_tokens.reset_for_testing()
    yield
    approval_tokens.reset_for_testing()


def _send(router, parent):
    parent.algo_id = "a-1"
    return asyncio.run(
        _child_call(
            router,
            {"symbol": parent.symbol, "side": "BUY", "quantity": 1.2, "algo_id": "a-1", "strategy_id": parent.key},
        )
    )


@pytest.mark.parametrize("mode", MODES)
def test_a_wide_spread_on_the_fresh_tick_refuses_the_child(monkeypatch, mode):
    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", mode)
    router, venue, _rm, orch = _wired()
    real = orch.get_latest_tick

    def wide(symbol="XAU_USD"):
        tick = real(symbol)
        tick.bid, tick.ask, tick.mid = 2380.0, 2420.0, 2400.0  # ~167 bps
        return tick

    orch.get_latest_tick = wide

    result = _send(router, _parent(router))

    assert result["status"] == "rejected"
    assert result["reason"].startswith("algo_child:spread_too_wide")
    assert venue.calls == []


@pytest.mark.parametrize("mode", MODES)
def test_the_fia_throttle_refuses_the_child(monkeypatch, mode):
    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", mode)
    router, venue, _rm, _orch = _wired()
    monkeypatch.setattr(router._throttler, "can_send", lambda order_type="order": False)

    result = _send(router, _parent(router))

    assert result["status"] == "rejected"
    assert result["reason"].startswith("algo_child:fia_throttle")
    assert venue.calls == []


@pytest.mark.parametrize("where", ["tick", "sizing"])
def test_a_check_that_raises_before_the_send_is_a_refusal(where):
    router, venue, rm, orch = _wired()

    def boom(*a, **k):
        raise KeyError("broken dependency")

    if where == "tick":
        orch.get_latest_tick = boom
    else:
        rm.size_order = boom

    result = _send(router, _parent(router))

    assert result["status"] == "rejected"
    assert result["reason"] == "algo_child:check_failed:KeyError"
    assert venue.calls == []
