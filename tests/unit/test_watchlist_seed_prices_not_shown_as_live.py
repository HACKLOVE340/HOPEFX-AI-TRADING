# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The watchlist must not present a paper-broker seed price as a live quote.

``PaperBroker.market_prices`` starts with a hardcoded table (gold at 3300, against
a spot price nearer 4400). ``api/watchlist.py::_get_price`` used to read that table
directly and return it with a fresh timestamp, so the watchlist showed a frozen,
wrong number as live. The rule is the one ``PaperBroker.has_live_price`` documents:
only a value a feed has written, and that is still fresh, may be shown as live.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture
def watchlist(monkeypatch):
    from api import watchlist as module

    return module


def _paper_broker():
    from brokers.paper_trading import PaperTradingBroker

    return PaperTradingBroker()


def test_a_seed_price_is_not_returned_as_a_live_quote(watchlist, monkeypatch):
    broker = _paper_broker()
    assert broker.market_prices["XAUUSD"] == 3300.0  # the seed is present...
    assert broker.has_live_price("XAUUSD") is False  # ...and no feed has written it
    monkeypatch.setattr(watchlist, "app_state", SimpleNamespace(price_engine=None, broker=broker))

    assert watchlist._get_price("XAUUSD") is None


def test_a_fed_price_is_returned_as_a_live_quote(watchlist, monkeypatch):
    broker = _paper_broker()
    broker.update_market_price("XAUUSD", 4400.0)
    monkeypatch.setattr(watchlist, "app_state", SimpleNamespace(price_engine=None, broker=broker))

    quote = watchlist._get_price("XAUUSD")

    assert quote is not None
    assert quote["mid"] == pytest.approx(4400.0)


def test_a_broker_without_the_checker_keeps_its_previous_behaviour(watchlist, monkeypatch):
    # Mirrors api/ws_live.py: a broker that is not the paper broker has no
    # has_live_price(), and its cache is read as before.
    broker = SimpleNamespace(market_prices={"EURUSD": 1.08})
    monkeypatch.setattr(watchlist, "app_state", SimpleNamespace(price_engine=None, broker=broker))

    quote = watchlist._get_price("EURUSD")

    assert quote is not None
    assert quote["mid"] == pytest.approx(1.08)
