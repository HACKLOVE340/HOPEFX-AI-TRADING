"""T0-05 (owner decision 2026-11-27, directive 33): every leaderboard performance
figure carries its provenance (backtest / paper / live-verified), taken from data
the platform already has, never invented.

The live leaderboard ranks each trader's own account. When that account is a
``PaperTradingBroker`` the figures are paper trading and say so. Any other account
is not "live-verified" just because it is not paper (nothing verifies it), so its
source is ``None`` and the frontend shows "not available" for it.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from api import profiles
import api.social_feed as feed
from api import trading
from brokers.paper_trading import PaperTradingBroker


def _trades():
    now = datetime.now(UTC)
    return [SimpleNamespace(exit_time=now, realized_pnl=p) for p in (10.0, -4.0, 6.0)]


@pytest.fixture
def two_traders(monkeypatch):
    paper = PaperTradingBroker.__new__(PaperTradingBroker)  # identity only; never called
    other = SimpleNamespace()
    brokers = {"t-paper": paper, "t-other": other}

    monkeypatch.setattr(
        profiles,
        "list_traders_for_ranking",
        lambda limit: [{"trader_id": "t-paper", "username": "p"}, {"trader_id": "t-other", "username": "o"}],
    )
    monkeypatch.setattr(profiles, "_relation_counts", lambda trader_id: (0, 0))

    async def call(user_id, method, *a, **k):
        return _trades()

    async def resolve(user_id):
        return SimpleNamespace(broker=brokers[user_id], isolated=True)

    monkeypatch.setattr(trading, "_user_broker_call", call)
    monkeypatch.setattr(trading, "_resolve_account", resolve)


def test_each_ranked_row_states_its_source(two_traders):
    rows = {r["id"]: r for r in asyncio.run(feed._ranked_traders("all", 10))}

    assert rows["t-paper"]["source"] == "paper"
    assert rows["t-other"]["source"] is None, "a non-paper account is not verified live"
