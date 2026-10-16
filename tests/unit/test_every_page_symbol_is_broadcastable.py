# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
tests/unit/test_ws_price_symbol_coverage.py
===========================================
Every symbol the UI lets you select must be one the price channel can broadcast.

The live WebSocket broadcaster iterated a hardcoded six-entry ``_SYMBOLS`` dict
while ``config/multi_source_feed.yaml`` configured twelve symbols and
``Trade.tsx`` let you select all twelve. The missing six — XPT/USD, USD/CHF,
AUD/USD, USD/CAD, NZD/USD, ETH/USD — were fetched by the feed, validated,
range-checked and cached, and then never sent to a browser. Selecting one
showed "No feed" permanently, and Watchlist showed live prices for five of its
ten symbols.

Nothing in the type system or the wiring connected the two lists, so they
drifted silently. This test is that connection.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
FEED_CONFIG = REPO / "config" / "multi_source_feed.yaml"
HOOK = REPO / "frontend" / "src" / "hooks" / "useTradeableSymbols.ts"
LANDING_PAGE = REPO / "frontend" / "src" / "pages" / "LandingPage.tsx"


def _slash(compact: str) -> str:
    """Normalise a symbol the way the platform does.

    This helper used to carry its own copy of the rule (`len == 6`), which is how
    it reported the broadcaster's missing Nasdaq entry as ``NAS/100`` — the same
    bug the frontend's three copies had. Normalising through the product's own
    function means the test cannot disagree with the thing it is testing;
    ``test_the_spelling_rule_leaves_index_codes_alone`` pins the rule itself.
    """
    from api.ws_live import _to_slash

    return _to_slash(compact)


def _feed_symbols_compact() -> set[str]:
    """Symbols declared in the multi-source feed config, compact form."""
    return set(re.findall(r"^    ([A-Z0-9]{3,8}):", FEED_CONFIG.read_text(), re.M))


def _feed_symbols() -> set[str]:
    """Symbols declared in the multi-source feed config, in slash form."""
    return {_slash(s) for s in _feed_symbols_compact()}


def _ts_string_list(path: Path, const: str) -> set[str]:
    """Extract a `const NAME = [ '...', ... ]` array from a .tsx/.ts file."""
    src = path.read_text()
    m = re.search(rf"const {const}[^=]*=\s*\[(.*?)\n\];", src, re.S) or re.search(
        rf"const {const}\s*=\s*\[(.*?)\]", src, re.S
    )
    assert m, f"{const} not found in {path.name}"
    return set(re.findall(r"'([^']+)'", m.group(1)))


def _frontend_universe() -> set[str]:
    """Every symbol the UI can offer, in slash form.

    Sixteen pages used to hold their own array of five to eight symbols (the
    trading page's twelve, the watchlist's ten, the chart grid's six), and this
    test read the trading page's copy. The universe has one declaration now —
    ``BUILTIN_CATALOGUE`` in ``useTradeableSymbols.ts``, whose offline fallback is
    pinned to ``api/trading.py::_SYMBOL_CATALOGUE`` by
    ``test_instrument_specs_match_the_frontend.py`` — so this reads that, and the
    assertion below covers every page at once instead of one page per array.
    """
    src = HOOK.read_text()
    m = re.search(r"const BUILTIN_CATALOGUE[^=]*=\s*\[(.*?)\n\];", src, re.S)
    assert m, "BUILTIN_CATALOGUE not found in useTradeableSymbols.ts"
    compact = set(re.findall(r"\[\s*'([A-Z0-9]+)'", m.group(1)))
    assert compact, "BUILTIN_CATALOGUE parsed empty — the table's shape changed"
    return {_slash(s) for s in compact}


def test_broadcaster_covers_every_configured_feed_symbol():
    """A symbol the feed fetches must be one the browser can receive."""
    from api.ws_live import _SYMBOLS

    missing = _feed_symbols() - set(_SYMBOLS)

    assert not missing, (
        "config/multi_source_feed.yaml configures these symbols but the price "
        f"broadcaster will never send them: {sorted(missing)}. They are fetched "
        "and cached, then dropped."
    )


def test_every_symbol_the_ui_offers_is_broadcastable():
    """Every symbol any page can select must be one the price channel sends.

    This replaces a per-page pair of assertions (the trading page's twelve, the
    watchlist's ten). The UI offers the catalogue now, so one assertion covers
    every page — and it caught five symbols the pages never used to offer at all:
    US30, US500, NAS100, USOIL and UKOIL were tradeable by the API and invisible
    in the UI, and the price channel had no entry for any of them. Making them
    selectable without this repair would have shown five dead tiles.
    """
    from api.ws_live import _SYMBOLS

    missing = _frontend_universe() - set(_SYMBOLS)

    assert not missing, (
        f"the UI lets the user select {sorted(missing)}, which the price "
        "channel never broadcasts — the tile shows 'No feed' for ever."
    )


def test_the_ui_universe_is_the_servers_catalogue():
    """The page-side table is not a second opinion: it is the catalogue."""
    from api.trading import _SYMBOL_CATALOGUE

    assert _frontend_universe() == {_slash(s) for s in _SYMBOL_CATALOGUE}, (
        "useTradeableSymbols.ts offers a different universe from "
        "api/trading.py::_SYMBOL_CATALOGUE — one of the two is stale"
    )


def test_the_feed_configures_every_symbol_the_ui_offers():
    """The feed is the thing that makes a tile live rather than plausible."""
    configured = _feed_symbols()

    missing = _frontend_universe() - configured

    assert not missing, (
        f"config/multi_source_feed.yaml does not configure {sorted(missing)}, so "
        "those panes can only ever show the fallback price"
    )


def test_the_public_ticker_carries_the_public_universe():
    """The marketing ticker is the same list the public socket publishes.

    ``LandingPage.tsx`` held six of the eight symbols ``api/ws_public.py``
    publishes, so USD/CHF and AUD/USD were dropped from the front page. The array
    is an offline default — the page now takes the live list from the socket's
    ``subscribed`` frame and from ``GET /api/public/prices`` — and it may not
    disagree with the server's.
    """
    from api.ws_public import PUBLIC_SYMBOLS as SERVER_PUBLIC_SYMBOLS

    assert _ts_string_list(LANDING_PAGE, "PUBLIC_SYMBOLS") == set(SERVER_PUBLIC_SYMBOLS), (
        "the public ticker's offline default differs from api/ws_public.py::PUBLIC_SYMBOLS"
    )


def test_the_spelling_rule_leaves_index_codes_alone():
    """Six ALPHABETIC characters is a pair; six characters is not.

    ``NAS100`` is the catalogue entry that exposed it: the rule split it into
    ``NAS/100``, so the tick was keyed under a symbol no page looks up. The
    frontend's copies are pinned in
    ``frontend/src/test/symbol_spelling_rule.test.ts``; this is the server's.
    """
    from api.ws_live import _to_slash

    expected = {
        "XAUUSD": "XAU/USD",  # 6-char pair
        "XAU/USD": "XAU/USD",  # already normalised
        "XAU_USD": "XAU/USD",  # underscore form (ML_SYMBOLS, ws_public)
        "EURUSD=X": "EUR/USD",  # Yahoo FX suffix
        "BTC-USD": "BTC/USD",  # Yahoo crypto dash form
        "US30": "US30",  # index, 4 chars
        "NAS100": "NAS100",  # index, 6 chars but not alphabetic
        "US500": "US500",
        "UKOIL": "UKOIL",
        "USOIL": "USOIL",
    }

    wrong = {k: (_to_slash(k), v) for k, v in expected.items() if _to_slash(k) != v}

    assert not wrong, f"symbol spelling rule disagrees with the table: {wrong}"


def test_every_symbol_has_a_usable_spread():
    """`_make_tick` derives bid/ask from the mid using the spread."""
    from api.ws_live import _SYMBOLS, _spread_for

    for symbol, cfg in _SYMBOLS.items():
        spread = _spread_for(symbol, float(cfg["price"]))
        assert spread > 0, f"{symbol} has a non-positive spread"
        # A spread wider than 1% of the mid would render a nonsensical book.
        assert spread < float(cfg["price"]) * 0.01, f"{symbol} spread is implausibly wide"


def test_spread_falls_back_for_an_unknown_symbol():
    """A symbol arriving from the price engine alone is still quotable."""
    from api.ws_live import _spread_for

    spread = _spread_for("XYZ/USD", 100.0)
    assert spread == pytest.approx(0.02)  # 2 bps of 100


def test_broker_key_does_not_keep_the_slash():
    """`BTC/USD` used to map to `BTC/USD`, unlike every other entry.

    Levels 1 and 2 of the price chain key on the compact form ("BTCUSD", as
    used in the feed config), so Bitcoin missed the two freshest sources and
    fell through to Redis or yfinance.
    """
    from api.ws_live import _BROKER_KEY, _get_live_price  # noqa: F401

    for slash_symbol, broker_key in _BROKER_KEY.items():
        assert "/" not in broker_key, (
            f"{slash_symbol} maps to {broker_key!r}, which keeps the slash — "
            "the price engine and broker both key on the compact form."
        )


def test_yfinance_fallback_never_quotes_a_proxy_for_spot_platinum():
    """The feed config is explicit that no Yahoo instrument may stand in for XPT.

    GLD trades near $390 against spot gold near $4,070; quoting one as the
    other is worse than quoting nothing.
    """
    from api.ws_live import _YF_SYMBOL_MAP

    assert "XPT/USD" not in _YF_SYMBOL_MAP


def test_broadcastable_symbols_includes_the_base_set():
    """With no price engine attached, the base set is still broadcast."""
    from api.ws_live import _SYMBOLS, _broadcastable_symbols

    resolved = set(_broadcastable_symbols())
    assert set(_SYMBOLS) <= resolved


def test_broadcastable_symbols_picks_up_engine_symbols(monkeypatch):
    """A symbol the engine carries is broadcast without editing _SYMBOLS."""
    from core.app_state import app_state

    class _Engine:
        symbols = ["USDSEK", "XAU/USD"]

    monkeypatch.setattr(app_state, "price_engine", _Engine(), raising=False)

    from api.ws_live import _broadcastable_symbols

    resolved = set(_broadcastable_symbols())
    assert "USD/SEK" in resolved, "engine symbols must be normalised and included"
    assert "XAU/USD" in resolved


def test_broadcastable_symbols_survives_a_broken_engine(monkeypatch):
    """A failure reading the engine must not stop the base set broadcasting."""
    from core.app_state import app_state

    class _Exploding:
        @property
        def symbols(self):
            raise RuntimeError("engine down")

    monkeypatch.setattr(app_state, "price_engine", _Exploding(), raising=False)

    from api.ws_live import _SYMBOLS, _broadcastable_symbols

    assert set(_SYMBOLS) <= set(_broadcastable_symbols())
