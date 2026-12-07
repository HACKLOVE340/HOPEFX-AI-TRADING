# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The first symbol a user adds must not delete the four they were already looking at.

``GET /api/watchlist`` answers with ``DEFAULT_SYMBOLS`` while the ``watchlists`` table has no rows
for that user. ``POST /api/watchlist/{symbol}`` then wrote **only** the new symbol, so the very next
read found a non-empty table, skipped the defaults, and returned one symbol. A user who had four
instruments on screen and added a fifth ended up with one — on the board and in the table below it.

The browser proof caught this on the live stack (4 → 1 symbols after adding AUDUSD). These tests
pin the repair: seed the visible defaults before the first write, and refuse a duplicate add instead
of silently persisting a symbol that was only ever a default.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

pytestmark = pytest.mark.unit

LEGACY_DEFAULTS = ["XAUUSD", "EURUSD", "GBPUSD", "BTCUSD"]


@pytest.fixture
def watchlist():
    from api import watchlist as module

    return module


def _user(user_id: str = "u-watch") -> SimpleNamespace:
    return SimpleNamespace(sub=user_id)


def _empty_table(monkeypatch, watchlist):
    """A reachable database whose watchlists table has no row for this user."""
    rows: list[str] = []
    monkeypatch.setattr(watchlist, "_db_load", lambda _uid: list(rows))

    def fake_seed(_uid: str, symbols: list[str]) -> bool:
        rows.extend(symbols)
        return True

    def fake_add(_uid: str, symbol: str) -> bool:
        if symbol in rows:
            raise HTTPException(status_code=409, detail=f"{symbol} already in watchlist")
        rows.append(symbol)
        return True

    monkeypatch.setattr(watchlist, "_db_seed", fake_seed, raising=False)
    monkeypatch.setattr(watchlist, "_db_add", fake_add)
    watchlist._watchlists.clear()
    return rows


def test_the_first_add_keeps_the_defaults_and_appends(watchlist, monkeypatch):
    rows = _empty_table(monkeypatch, watchlist)

    result = asyncio.run(watchlist.add_symbol("AUDUSD", _user()))

    assert result["persisted"] is True
    assert rows == [*LEGACY_DEFAULTS, "AUDUSD"]
    # And the list the API returns next agrees with what was written.
    assert watchlist._load_watchlist("u-watch") == [*LEGACY_DEFAULTS, "AUDUSD"]


def test_adding_a_symbol_already_on_the_default_board_says_so(watchlist, monkeypatch):
    rows = _empty_table(monkeypatch, watchlist)

    with pytest.raises(HTTPException) as raised:
        asyncio.run(watchlist.add_symbol("XAUUSD", _user()))

    assert raised.value.status_code == 409
    assert rows == []  # nothing was written for a symbol that was already visible


def test_a_memory_only_deployment_still_adds(watchlist, monkeypatch):
    monkeypatch.setattr(watchlist, "_db_load", lambda _uid: None)
    monkeypatch.setattr(watchlist, "_db_add", lambda _uid, _sym: False)
    watchlist._watchlists.clear()

    result = asyncio.run(watchlist.add_symbol("AUDUSD", _user()))

    assert result["persisted"] is False
    assert watchlist._watchlists["u-watch"] == [*LEGACY_DEFAULTS, "AUDUSD"]
