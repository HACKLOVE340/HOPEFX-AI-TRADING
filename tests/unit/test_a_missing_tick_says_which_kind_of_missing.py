# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""`available: false` is four different situations, and they need four answers.

An operator who has just set an API key and still sees no price cannot act on
"Live feed not started": that body was returned when no provider was configured,
when one was configured but had not polled yet, when a tick arrived and was
rejected as stale, and when the feed was not running at all. Three of those mean
"wait or fix the key", one means "the feed never started", and the response did
not say which.

The tick endpoint now carries a diagnosis: a reason code, the sources that could
price the symbol, the age of the last tick, and — when the fix is a credential —
the name of the variable to set. And the live socket reads the same quote surface
the feed writes to, because the feed was running and the UI still could not see it.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from api.data_layer import _tick_diagnosis
from tests.unit._local_market_data import requires_local_dukascopy

pytestmark = pytest.mark.unit

UTC = timezone.utc


def _patch_status(monkeypatch, status: dict):
    import data_feed.multi_source_feed as msf

    monkeypatch.setattr(msf, "get_feed_status", lambda *a, **k: status)


def test_no_provider_configured_names_the_variables_to_set(monkeypatch):
    _patch_status(
        monkeypatch,
        {
            "running": True,
            "symbols": {"EURUSD": {"serviceable_sources": [], "last_update": None, "fresh": False}},
            "max_stale_seconds": 30,
        },
    )
    d = _tick_diagnosis("EUR/USD")
    assert d["reason_code"] == "no_source_configured"
    assert "TWELVE_API_KEY" in d["reason"]
    assert d["hint"] == "TWELVE_API_KEY / ALPHA_VANTAGE_KEY"


def test_configured_but_silent_is_not_the_same_as_unconfigured(monkeypatch):
    _patch_status(
        monkeypatch,
        {
            "running": True,
            "symbols": {"BTCUSD": {"serviceable_sources": ["twelve_data"], "last_update": None, "fresh": False}},
            "max_stale_seconds": 30,
        },
    )
    d = _tick_diagnosis("BTCUSD")
    assert d["reason_code"] == "configured_but_silent"
    assert "twelve_data" in d["reason"]
    assert d["sources"] == ["twelve_data"]


def test_a_stale_tick_reports_its_age(monkeypatch):
    stamp = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
    _patch_status(
        monkeypatch,
        {
            "running": True,
            "symbols": {"XAUUSD": {"serviceable_sources": ["twelve_data"], "last_update": stamp, "fresh": False}},
            "max_stale_seconds": 30,
        },
    )
    d = _tick_diagnosis("XAUUSD")
    assert d["reason_code"] == "stale"
    assert d["last_tick_age_s"] >= 290
    assert "30s staleness threshold" in d["reason"]


def test_a_feed_that_is_not_running_says_so_before_anything_else(monkeypatch):
    _patch_status(monkeypatch, {"running": False, "symbols": {}, "max_stale_seconds": 30})
    d = _tick_diagnosis("EURUSD")
    assert d["reason_code"] == "feed_not_started"
    assert "not running" in d["reason"]


def test_an_unreadable_status_does_not_take_the_endpoint_down(monkeypatch):
    import data_feed.multi_source_feed as msf

    def boom(*_a, **_k):
        raise RuntimeError("status exploded")

    monkeypatch.setattr(msf, "get_feed_status", boom)
    d = _tick_diagnosis("EURUSD")
    assert d["reason_code"] == "feed_not_started"
    assert "feed status unavailable" in d["reason"]


def test_the_live_socket_reads_the_feed_quote_surface(monkeypatch):
    """The feed can be healthy and the UI frozen if no chain level reads it."""
    import sys

    import api.ws_live as ws
    from data_layer.quotes import Quote

    orch_mod = sys.modules["data_layer.orchestrator"]

    monkeypatch.setattr(ws, "_fed_broker_price", lambda *_a, **_k: None, raising=False)
    monkeypatch.setattr(
        orch_mod,
        "get_market_quote",
        lambda symbol: Quote(symbol, datetime.now(UTC).timestamp(), 1.09, 1.0902, 1.0901, "twelve_data"),
        raising=True,
    )

    # No price engine, no broker price, no Redis: level 1.5 is the only source.
    from core.app_state import app_state

    monkeypatch.setattr(app_state, "price_engine", None, raising=False)
    monkeypatch.setattr(app_state, "broker", None, raising=False)

    price = ws._get_live_price("EUR/USD")
    assert price == pytest.approx(1.0901)


def test_the_socket_still_says_nothing_rather_than_inventing_a_price(monkeypatch):
    """Level 1.5 must not become a fabrication path."""
    import sys

    import api.ws_live as ws
    from core.app_state import app_state

    orch_mod = sys.modules["data_layer.orchestrator"]

    monkeypatch.setattr(orch_mod, "get_market_quote", lambda symbol: None, raising=True)
    monkeypatch.setattr(app_state, "price_engine", None, raising=False)
    monkeypatch.setattr(app_state, "broker", None, raising=False)
    monkeypatch.setattr(ws, "_fed_broker_price", lambda *_a, **_k: None, raising=False)

    assert ws._get_live_price("EUR/USD") is None


# ── the whole chain: a feed tick reaches the surfaces the UI reads ──────────


def test_a_tick_in_the_feed_reaches_the_quote_surface_and_the_socket(monkeypatch):
    """Configured provider → tick in the feed → quote → live socket price.

    Each link existed before and two of them were disconnected: the feed was never
    started, and the socket's price chain never asked the feed anything. This walks
    the chain in one test so a future break in any link fails here rather than in
    an operator's screenshot.
    """
    from data_feed import multi_source_feed as msf
    from data_layer.orchestrator import get_market_quote
    from api.ws_live import _get_live_price
    from core.app_state import app_state

    feed = msf.get_multi_source_feed()
    state = feed._states["EURUSD"]
    monkeypatch.setattr(state, "current_price", 1.0912, raising=False)
    monkeypatch.setattr(state, "last_update", datetime.now(UTC), raising=False)
    monkeypatch.setattr(state, "active_source", "twelve_data", raising=False)

    quote = get_market_quote("EURUSD")
    assert quote is not None, "the feed holds a fresh price and the quote surface did not see it"
    assert quote.mid == pytest.approx(1.0912)
    assert quote.market_live is True
    assert quote.source == "twelve_data"

    monkeypatch.setattr(app_state, "price_engine", None, raising=False)
    monkeypatch.setattr(app_state, "broker", None, raising=False)
    assert _get_live_price("EUR/USD") == pytest.approx(1.0912)


# ── the history menu is the data's menu ────────────────────────────────────


# The Dukascopy FX/gold exports are local-only since the owner decision of
# 2026-11-30 (e3c773266); only the Coinbase crypto exports are committed. The
# assertions that need the local copy are gated on it; the rest run everywhere.
_COMMITTED_SYMBOLS = ("BTCUSD", "ETHUSD")


def _history_coverage() -> dict:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from api.auth import TokenPayload, get_current_user
    from api.data_layer import router

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="op", role="superadmin")
    return TestClient(app).get("/api/data-layer/history-coverage").json()


def test_history_coverage_lists_what_the_deployment_can_actually_draw():
    """The chart's menu should be the files' menu, not the feed config's wishes."""
    body = _history_coverage()
    for symbol in _COMMITTED_SYMBOLS:
        assert "H1" in body["symbols"][symbol], f"{symbol} lost its hourly export"
    assert body["symbol_count"] >= len(_COMMITTED_SYMBOLS)
    assert {"1h", "1d", "1w", "1M"} <= set(body["chart_timeframes"])
    assert body["minutes_available"] is False, "the exports contain no minutes and must not claim to"
    assert "not live bars" in body["note"]


@requires_local_dukascopy
def test_history_coverage_lists_the_local_dukascopy_exports_too():
    """With the local (uncommitted, licence-restricted) copy present, the full menu."""
    body = _history_coverage()
    assert body["symbol_count"] >= 8
    for symbol in ("XAUUSD", "EURUSD", "BTCUSD", "USDJPY"):
        assert "H1" in body["symbols"][symbol], f"{symbol} lost its hourly export"


def _unavailable_detail_for_xagusd(monkeypatch) -> dict:
    from api import trading
    from api.auth import ALLOWED_SYMBOLS

    monkeypatch.setattr(trading, "ALLOWED_SYMBOLS", ALLOWED_SYMBOLS | {"XAGUSD"}, raising=False)
    monkeypatch.setattr(trading, "_yf_ticker_map", lambda: {"XAGUSD": ""}, raising=False)
    return trading._ohlcv_unavailable_detail("XAGUSD", "1h")


def test_a_chart_symbol_with_no_history_is_told_which_ones_have_it(monkeypatch):
    detail = _unavailable_detail_for_xagusd(monkeypatch)
    assert detail["available_timeframes"] == []
    for symbol in _COMMITTED_SYMBOLS:
        assert symbol in detail["symbols_with_history"]
    assert "no bundled history for XAGUSD" in detail["message"]


@requires_local_dukascopy
def test_a_chart_symbol_with_no_history_is_pointed_at_gold_when_gold_is_local(monkeypatch):
    detail = _unavailable_detail_for_xagusd(monkeypatch)
    assert "XAUUSD" in detail["symbols_with_history"]
