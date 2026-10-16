# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""`/api/trading/regime` must never answer about a different instrument (F-195).

The defect, measured at `1c763ed`: `get_regime_status` carried its own copy of the
symbol → Yahoo ticker table with a `"GC=F"` default. `US30` was not in that copy,
so asking for the Dow's regime returned a regime computed from **gold's** bars —
and so did every unrecognised symbol, including a typo (`US300`) and an index the
table never listed (`GER40`). The entries the copy did hold mapped the indices to
`ES=F`/`NQ=F`, futures the feed config records as delisted, and `XAUUSD` (the
route's own default) to `GC=F` — COMEX futures quoted as spot gold, the mapping
`CLAUDE.md` forbids and five other modules had already removed.

Every test below fails against that code. The first one is the planted form of the
recorded defect: it asserts *which ticker the route asks for*, because the harm was
never an exception — it was a plausible regime about the wrong instrument.
"""

from __future__ import annotations

import sys

import pandas as pd
import pytest

from api.trading import get_regime_status

pytestmark = pytest.mark.unit


def _frame(rows: int = 60, base: float = 1.0) -> pd.DataFrame:
    """A frame shaped like the frame yfinance hands back."""
    closes = [base + i * 0.001 for i in range(rows)]
    return pd.DataFrame({"Close": closes, "High": [c * 1.001 for c in closes], "Low": [c * 0.999 for c in closes]})


class _RecordingYFinance:
    """Stands in for the yfinance module and records every ticker asked for."""

    def __init__(self, seen: list[str], frame: pd.DataFrame | None = None) -> None:
        self._seen = seen
        self._frame = frame if frame is not None else _frame()

    def Ticker(self, symbol: str):
        self._seen.append(symbol)
        frame = self._frame

        class _T:
            def history(self, **_kwargs) -> pd.DataFrame:
                return frame

        return _T()


@pytest.fixture
def live_env(monkeypatch):
    """A non-test environment, so the remote-fetch guard does not short-circuit first."""
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.setenv("ENVIRONMENT", "production")
    return monkeypatch


@pytest.mark.parametrize(
    ("symbol", "expected_ticker"),
    [
        # The indices the old copy either got wrong (futures, delisted) or did not
        # have at all (`US30` → gold).
        ("US30", "^DJI"),
        ("US500", "^GSPC"),
        ("NAS100", "^NDX"),
        ("EURUSD", "EURUSD=X"),
        ("BTCUSD", "BTC-USD"),
    ],
)
@pytest.mark.asyncio
async def test_the_regime_asks_yahoo_for_the_configs_ticker(live_env, symbol, expected_ticker):
    seen: list[str] = []
    live_env.setitem(sys.modules, "yfinance", _RecordingYFinance(seen))

    out = await get_regime_status(symbol=symbol, user=object())

    assert seen == [expected_ticker], f"{symbol} asked Yahoo for {seen}, not {expected_ticker}"
    assert out["data_source"] == f"yfinance:{expected_ticker}"
    assert out["bars_analyzed"] == 60


@pytest.mark.asyncio
async def test_an_unrecognised_symbol_does_not_get_gold(live_env):
    """The dangerous half of the defect: no error, just another instrument's numbers."""
    seen: list[str] = []
    live_env.setitem(sys.modules, "yfinance", _RecordingYFinance(seen))

    for symbol in ("US300", "GER40", "NOTASYMBOL"):
        out = await get_regime_status(symbol=symbol, user=object())
        assert "GC=F" not in seen, f"{symbol} was answered with gold futures"
        assert not out["data_source"].startswith("yfinance"), f"{symbol} claimed a Yahoo source"
        assert out["data_source"] == "fallback", f"{symbol} reported a source it does not have"
        assert out["bars_analyzed"] == 0, f"{symbol} produced bars from nowhere"


@pytest.mark.asyncio
async def test_spot_gold_comes_from_committed_history_and_says_so(live_env):
    """The config blanks Yahoo for spot gold on purpose: the proxies are other instruments.

    So the measured source is the platform's own committed file, and the answer
    carries its provenance, its interval and the caveat that the ATR band was
    calibrated on hourly bars. `yfinance` is not imported on this path at all.
    """
    seen: list[str] = []
    live_env.setitem(sys.modules, "yfinance", _RecordingYFinance(seen))

    out = await get_regime_status(symbol="XAUUSD", user=object())

    assert seen == [], "gold must not be fetched from Yahoo"
    assert out["data_source"].startswith("repo_csv:"), out["data_source"]
    assert out["data_interval"] == "1d"
    assert out["bars_analyzed"] > 0, "the committed file exists and holds decades of bars"
    assert "calibrated for 1h bars" in out["data_note"]
    assert "MODELLED" not in out["data_note"], "committed gold bars are measured, not modelled"


@pytest.mark.asyncio
async def test_a_symbol_spelled_the_way_the_platform_spells_it_resolves_too(live_env):
    """`XAU/USD` and `XAU_USD` are the same instrument, and the route normalises them."""
    seen: list[str] = []
    live_env.setitem(sys.modules, "yfinance", _RecordingYFinance(seen))

    for spelling in ("XAU/USD", "XAU_USD", "xauusd"):
        out = await get_regime_status(symbol=spelling, user=object())
        assert out["data_source"].startswith("repo_csv:"), f"{spelling} → {out['data_source']}"
    assert seen == [], "no spelling of spot gold may reach Yahoo"


@pytest.mark.asyncio
async def test_the_refusal_path_is_still_a_refusal_not_a_guess(live_env):
    """When the committed history cannot be served, the answer says so.

    `allow_generated=False` is what makes this true: a modelled series may
    exercise plumbing and may never be the basis of a regime that selects a
    strategy. Planted here by removing the symbol from the resolver's committed
    table, because the real condition (a missing CSV) is not available in CI.
    """
    import backtesting.symbol_history as history_mod

    seen: list[str] = []
    live_env.setitem(sys.modules, "yfinance", _RecordingYFinance(seen))
    live_env.delitem(history_mod.REPO_HISTORY, "XAUUSD")
    live_env.setattr(history_mod, "_provider_unavailable", True)

    out = await get_regime_status(symbol="XAUUSD", user=object())

    assert out["data_source"] == "fallback"
    assert out["bars_analyzed"] == 0
    assert out["description"] == "Insufficient data for regime detection"
    assert seen == [], "the refusal path must not quietly reach for a substitute"
