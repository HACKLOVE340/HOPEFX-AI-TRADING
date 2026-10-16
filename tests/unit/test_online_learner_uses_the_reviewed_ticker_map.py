# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The online learner must fetch bars for the instrument it is named after (F-196).

Measured at `1c763ed`: `api/online_learner.py::_fetch_bars` held its own
`ticker_map` — `"XAU_USD": "GC=F", "XAUUSD": "GC=F"` — that mapped **spot gold to
a COMEX futures contract**, and defaulted to the symbol itself for anything it did
not recognise, i.e. handed an internal name to Yahoo as if it were a ticker. Both
paths end the same way: `learner.partial_fit(bars)` trains a model that keeps the
name, the counters and the persisted path of one instrument while its coefficients
come from another.

The tests assert the *request that goes out* and the *refusal that comes back*,
because the harm was never an exception — it was a successful fit on the wrong
market.
"""

from __future__ import annotations

import sys

import pandas as pd
import pytest
from fastapi import HTTPException

from api.online_learner import _fetch_bars

pytestmark = pytest.mark.unit


class _RecordingYFinance:
    """Stands in for yfinance and records every ticker asked for."""

    def __init__(self, seen: list[str]) -> None:
        self._seen = seen

    def download(self, ticker: str, **_kwargs) -> pd.DataFrame:
        self._seen.append(ticker)
        rows = 10
        return pd.DataFrame(
            {
                "Open": [1.0] * rows,
                "High": [1.1] * rows,
                "Low": [0.9] * rows,
                "Close": [1.0] * rows,
                "Volume": [0.0] * rows,
            }
        )


def test_spot_gold_is_refused_rather_than_fetched_as_futures(monkeypatch):
    """The recorded defect: `XAUUSD`/`XAU_USD` became `GC=F` and the fit proceeded."""
    seen: list[str] = []
    monkeypatch.setitem(sys.modules, "yfinance", _RecordingYFinance(seen))

    for spelling in ("XAUUSD", "XAU_USD", "XAU/USD"):
        with pytest.raises(HTTPException) as excinfo:
            _fetch_bars(spelling)
        assert excinfo.value.status_code == 502
        assert "multi_source_feed.yaml" in excinfo.value.detail, "the refusal must name where the knob is"

    assert seen == [], f"spot gold reached Yahoo as {seen}"


def test_an_unrecognised_symbol_is_refused_rather_than_guessed(monkeypatch):
    """`ticker_map.get(symbol.upper(), symbol)` sent the internal name to Yahoo."""
    seen: list[str] = []
    monkeypatch.setitem(sys.modules, "yfinance", _RecordingYFinance(seen))

    for symbol in ("US300", "NOTASYMBOL", "GER40"):
        with pytest.raises(HTTPException) as excinfo:
            _fetch_bars(symbol)
        assert symbol in excinfo.value.detail
        assert excinfo.value.status_code == 502

    assert seen == [], "an unconfigured symbol must not become a Yahoo request"


def test_a_served_symbol_asks_for_the_configs_ticker(monkeypatch):
    """The reviewed map is the authority, so `US500` is the index and not `ES=F`."""
    seen: list[str] = []
    monkeypatch.setitem(sys.modules, "yfinance", _RecordingYFinance(seen))

    frame = _fetch_bars("US500")
    assert seen == ["^GSPC"], f"US500 asked for {seen}"
    assert list(frame.columns) == ["open", "high", "low", "close", "volume"]

    _fetch_bars("EUR_USD")
    assert seen == ["^GSPC", "EURUSD=X"], "the slash/underscore spelling must resolve, not be guessed"


def test_the_refusal_never_reaches_the_fit(monkeypatch):
    """A refusal is not a degraded success: `partial_fit` must not be called at all.

    Asserted through the route's own body rather than by inspection: the fetch
    raises before `learner.partial_fit` is reached, so no counters move.
    """
    seen: list[str] = []
    monkeypatch.setitem(sys.modules, "yfinance", _RecordingYFinance(seen))

    import api.online_learner as module

    fitted: list[object] = []

    class _Learner:
        def partial_fit(self, bars):
            fitted.append(bars)
            return True

    monkeypatch.setattr(module, "_get_learner", lambda _symbol: _Learner())

    import asyncio

    from api.online_learner import PartialFitRequest, partial_fit

    with pytest.raises(HTTPException):
        asyncio.run(partial_fit(PartialFitRequest(symbol="XAUUSD", lookback=50), user=object()))

    assert fitted == [], "a refused fetch still fitted the learner"
