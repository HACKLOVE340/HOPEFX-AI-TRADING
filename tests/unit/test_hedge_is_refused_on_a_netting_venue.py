# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""``POST /positions/{id}/hedge`` is refused on a netting venue (owner decision, 2026-11-24).

A hedge is an equal-and-opposite order. On a venue that NETS positions per
symbol, that order does not open a second leg: it closes the position it was
meant to protect. The route said "hedged" for what was really a close, and the
caller was left believing they held two offsetting legs while the venue held
nothing.

Which venues net is read from the code, not assumed:

* ``brokers.paper_trading.PaperTradingBroker`` keys ``positions`` by symbol, and
  ``_update_position`` reduces / closes / reverses an existing position on an
  opposite-side fill (pinned by ``test_account_isolation.py``).
* the OANDA adapters (``brokers.oanda.OANDABroker`` == ``AsyncOANDAConnector``,
  ``brokers.oanda.OANDAConnector``, ``brokers.oanda_broker.OandaBroker`` and
  ``brokers.OANDABroker``): ``OANDABroker.get_positions`` sums the long and short
  legs of an instrument into ONE net position ("Hedged accounts are netted").

On those venues the route now refuses with 409 BEFORE any broker call (even the
position read), before the idempotency claim and before any ledger posting. A
venue the code cannot classify is unchanged.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.auth import TokenPayload, get_current_user, require_role

pytestmark = pytest.mark.unit

USER = "hedge-netting-trader"
KEY = "hedge-netting-key-1"


@pytest.fixture(autouse=True)
def _clean():
    import api.trading as trading_mod
    from core import idempotency

    idempotency.reset_for_testing()
    trading_mod._reset_order_rl_cache()
    yield
    trading_mod._reset_order_rl_cache()
    idempotency.reset_for_testing()


def _paper():
    from brokers.paper_trading import PaperTradingBroker

    return PaperTradingBroker(initial_balance=100_000.0, slippage_model="zero")


def _oanda_async():
    from brokers.oanda import OANDABroker

    return OANDABroker(api_key="t" * 32, account_id="101-001-1234567-001")


def _oanda_sync():
    from brokers.oanda import OANDAConnector

    return OANDAConnector({"api_key": "t" * 32, "account_id": "101-001-1234567-001"})


def _oanda_profile():
    from brokers.oanda_broker import OandaBroker

    return OandaBroker({"api_key": "t" * 32, "account_id": "101-001-1234567-001"})


def _oanda_legacy():
    import brokers

    return brokers.OANDABroker(api_key="t" * 32, account_id="101-001-1234567-001")


NETTING = [_paper, _oanda_async, _oanda_sync, _oanda_profile, _oanda_legacy]


def _position():
    from brokers.base import Position

    return Position(
        symbol="XAUUSD",
        side="long",
        quantity=2.0,
        entry_price=2000.0,
        current_price=2001.0,
        unrealized_pnl=0.0,
        id="pos-1",
    )


def _hedge(broker):
    """POST the hedge with every pre-trade gate permitted, so only the venue decides."""
    import api.trading as trading_mod
    import finance.fill_posting as fp
    import fakeredis
    from brokers.base import MarketOrderResult

    broker.get_positions = AsyncMock(return_value=[_position()])
    broker.place_market_order = AsyncMock(
        return_value=MarketOrderResult(order_id="H-1", status="filled", filled_quantity=2.0, average_fill_price=2001.0)
    )
    writer = MagicMock(return_value=("posted", None))
    patches = [
        patch.object(trading_mod._idem, "_redis", return_value=fakeredis.FakeRedis(decode_responses=True)),
        patch.object(trading_mod, "app_state", SimpleNamespace(broker=broker)),
        patch.object(
            trading_mod, "_resolve_account", AsyncMock(return_value=SimpleNamespace(broker=broker, isolated=True))
        ),
        patch.object(trading_mod, "_check_kill_switch", return_value=None),
        patch.object(trading_mod, "_check_live_deployment_gates", return_value=None),
        patch.object(trading_mod, "_check_subscription_gate", return_value=None),
        patch.object(trading_mod, "_check_trading_paused", return_value=None),
        patch.object(trading_mod, "_check_synthetic_data_source", return_value=None),
        patch.object(trading_mod, "_check_authority_ladder", return_value=None),
        patch.object(trading_mod, "_admit_order_safety", AsyncMock(return_value=None)),
        patch.object(trading_mod, "_validate_order", AsyncMock(return_value=None)),
        patch.object(trading_mod, "_apply_risk_checks", AsyncMock(return_value=None)),
        patch.object(trading_mod, "_record_decision", return_value="dec-1"),
        patch.object(trading_mod, "_log_compliance", return_value=None),
        patch.object(trading_mod, "_journal_write_order_intent", return_value=None),
        patch.object(trading_mod, "_notify_paper_gate_and_online_learner", return_value=None),
        patch.object(trading_mod, "_find_open_position_by_symbol", AsyncMock(return_value=None)),
        patch.object(fp, "record_fill_in_one_transaction", writer),
    ]
    app = FastAPI()
    user = TokenPayload(sub=USER, role="trader")
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[require_role("trader")] = lambda: user
    app.include_router(trading_mod.router)
    for p in patches:
        p.start()
    try:
        resp = TestClient(app, raise_server_exceptions=False).post(
            "/api/trading/positions/pos-1/hedge", headers={"Idempotency-Key": KEY}
        )
    finally:
        for p in reversed(patches):
            p.stop()
    return resp, broker, writer


def _key_is_unclaimed() -> bool:
    from core import idempotency

    return idempotency._get(idempotency._full_key(USER, KEY)) is None


@pytest.mark.parametrize("make", NETTING, ids=lambda f: f.__name__.lstrip("_"))
def test_a_hedge_on_a_netting_venue_is_refused_before_anything_happens(make):
    resp, broker, writer = _hedge(make())

    assert resp.status_code == 409, resp.text
    detail = resp.json()["detail"].lower()
    assert "netting venue" in detail and "close the position instead" in detail, detail
    broker.get_positions.assert_not_awaited()
    broker.place_market_order.assert_not_awaited()
    writer.assert_not_called()
    assert _key_is_unclaimed(), "a refused hedge must not claim its Idempotency-Key"


def test_a_venue_the_code_cannot_classify_still_hedges():
    """Control: an adapter that is neither paper nor OANDA keeps today's behaviour."""
    resp, broker, writer = _hedge(MagicMock())

    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "ok"
    broker.place_market_order.assert_awaited_once()
    assert broker.place_market_order.await_args.kwargs["side"] == "sell"
    writer.assert_called_once()


def _hedge_split(shared, account):
    """The shared (process-wide) broker and the executing per-user account differ."""
    import api.trading as trading_mod
    import fakeredis
    from brokers.base import MarketOrderResult

    for b in (shared, account):
        b.get_positions = AsyncMock(return_value=[_position()])
        b.place_market_order = AsyncMock(
            return_value=MarketOrderResult(
                order_id="H-1", status="filled", filled_quantity=2.0, average_fill_price=2001.0
            )
        )
    writer = MagicMock(return_value=("posted", None))
    import finance.fill_posting as fp

    patches = [
        patch.object(trading_mod._idem, "_redis", return_value=fakeredis.FakeRedis(decode_responses=True)),
        patch.object(trading_mod, "app_state", SimpleNamespace(broker=shared)),
        patch.object(
            trading_mod, "_resolve_account", AsyncMock(return_value=SimpleNamespace(broker=account, isolated=True))
        ),
        patch.object(trading_mod, "_check_kill_switch", return_value=None),
        patch.object(trading_mod, "_check_live_deployment_gates", return_value=None),
        patch.object(trading_mod, "_check_subscription_gate", return_value=None),
        patch.object(trading_mod, "_check_trading_paused", return_value=None),
        patch.object(trading_mod, "_check_synthetic_data_source", return_value=None),
        patch.object(trading_mod, "_check_authority_ladder", return_value=None),
        patch.object(trading_mod, "_admit_order_safety", AsyncMock(return_value=None)),
        patch.object(trading_mod, "_validate_order", AsyncMock(return_value=None)),
        patch.object(trading_mod, "_apply_risk_checks", AsyncMock(return_value=None)),
        patch.object(trading_mod, "_record_decision", return_value="dec-1"),
        patch.object(trading_mod, "_log_compliance", return_value=None),
        patch.object(trading_mod, "_journal_write_order_intent", return_value=None),
        patch.object(trading_mod, "_notify_paper_gate_and_online_learner", return_value=None),
        patch.object(trading_mod, "_find_open_position_by_symbol", AsyncMock(return_value=None)),
        patch.object(fp, "record_fill_in_one_transaction", writer),
    ]
    app = FastAPI()
    user = TokenPayload(sub=USER, role="trader")
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[require_role("trader")] = lambda: user
    app.include_router(trading_mod.router)
    for p in patches:
        p.start()
    try:
        resp = TestClient(app, raise_server_exceptions=False).post(
            "/api/trading/positions/pos-1/hedge", headers={"Idempotency-Key": KEY}
        )
    finally:
        for p in reversed(patches):
            p.stop()
    return resp, writer


def test_the_classification_is_read_from_the_executing_account_not_the_shared_broker():
    """The order runs on the RESOLVED account, so that account decides.

    (a) a netting SHARED broker beside an unclassified per-user account: the
        hedge proceeds on the per-user account. (b) is the next test.
    """
    shared, account = _paper(), MagicMock()
    resp, writer = _hedge_split(shared=shared, account=account)
    assert resp.status_code == 200, resp.text
    account.place_market_order.assert_awaited_once()
    shared.place_market_order.assert_not_awaited()
    writer.assert_called_once()


def test_a_netting_executing_account_refuses_even_beside_an_unclassified_shared_broker():
    """(b) an unclassified shared broker beside a netting per-user account: refused."""
    shared, account = MagicMock(), _paper()
    resp, writer = _hedge_split(shared=shared, account=account)
    assert resp.status_code == 409, resp.text
    assert "netting venue" in resp.json()["detail"].lower()
    account.get_positions.assert_not_awaited()
    account.place_market_order.assert_not_awaited()
    shared.place_market_order.assert_not_awaited()
    writer.assert_not_called()
    assert _key_is_unclaimed()


def test_the_venue_classification():
    """Only venues the code proves net are classified as netting; a MagicMock (whose
    every attribute is truthy) and a missing broker are not."""
    import api.trading as trading_mod

    assert trading_mod._venue_nets_positions(_paper()) is True
    assert trading_mod._venue_nets_positions(_oanda_async()) is True
    assert trading_mod._venue_nets_positions(MagicMock()) is False
    assert trading_mod._venue_nets_positions(None) is False
