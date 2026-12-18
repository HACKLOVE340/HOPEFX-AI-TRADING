"""Research observations report measured, unavailable and stale-data states honestly."""

from types import SimpleNamespace

import pandas as pd
import pytest

from ai.departments import research
import core.regime_router as live_regime
import ml.approved_exports as exports
import news.economic_calendar as calendar
import strategies.regime_router as detector


def frame(rows=60):
    return pd.DataFrame({"close": [1.0] * rows}, index=pd.date_range("2024-01-01", periods=rows, freq="h"))


def test_universe_no_exports_is_unavailable(monkeypatch):
    monkeypatch.setattr(exports, "approved_symbols", lambda timeframe: [])
    result = research.score_regime()
    assert not result["available"] and "no_regimes_measured" in result["reason"]


def test_universe_preserves_unmeasured_and_unknown_separately(monkeypatch):
    monkeypatch.setattr(exports, "approved_symbols", lambda timeframe: ["GOOD", "SHORT", "MISSING", "UNKNOWN"])

    def tail(symbol, **kwargs):
        if symbol == "MISSING":
            return None, "missing export"
        return frame(5 if symbol == "SHORT" else 60), ""

    monkeypatch.setattr(exports, "tail_bars", tail)
    # Give one symbol a distinct frame to exercise the measured branch.
    original = exports.tail_bars
    monkeypatch.setattr(
        exports, "tail_bars", lambda symbol, **kw: (frame(61), "") if symbol == "GOOD" else original(symbol, **kw)
    )
    monkeypatch.setattr(
        detector, "detect_regime", lambda bars: ("trend", 0.8) if len(bars) == 61 else (detector.REGIME_UNKNOWN, 0.1)
    )
    result = research.score_regime()
    assert result["available"] and result["observation_only"] and result["measured_count"] == 1
    assert result["regimes"][0]["symbol"] == "GOOD"
    assert set(result["unmeasured"]) == {"SHORT", "MISSING"}
    assert "UNKNOWN" in result["unclassified"]


def test_universe_with_only_unknown_is_not_available(monkeypatch):
    monkeypatch.setattr(exports, "approved_symbols", lambda timeframe: ["UNKNOWN"])
    monkeypatch.setattr(exports, "tail_bars", lambda *a, **kw: (frame(), ""))
    monkeypatch.setattr(detector, "detect_regime", lambda bars: (detector.REGIME_UNKNOWN, 0.1))
    result = research.score_regime()
    assert not result["available"] and "UNKNOWN" in result["unclassified"]


def test_symbol_regime_success_missing_and_error(monkeypatch):
    monkeypatch.setattr(live_regime, "get_current_regime", lambda symbol: {"regime": "trend"})
    assert research.score_regime(symbol="XAUUSD")["regime"] == {"regime": "trend"}
    monkeypatch.setattr(live_regime, "get_current_regime", lambda symbol: None)
    assert "no_regime_for_symbol" in research.score_regime(symbol="XAUUSD")["reason"]

    def broken(symbol):
        raise RuntimeError("offline")

    monkeypatch.setattr(live_regime, "get_current_regime", broken)
    assert "regime_lookup_failed" in research.score_regime(symbol="XAUUSD")["reason"]


def test_news_success_and_failure(monkeypatch):
    monkeypatch.setattr(
        calendar, "fetch_live_calendar", lambda days_ahead: SimpleNamespace(events=[SimpleNamespace(title="CPI")])
    )
    result = research.fetch_market_news(days_ahead=3)
    assert result["available"] and result["events"] == ["CPI"] and result["days_ahead"] == 3

    def broken(**kwargs):
        raise RuntimeError("offline")

    monkeypatch.setattr(calendar, "fetch_live_calendar", broken)
    assert "calendar_fetch_failed" in research.fetch_market_news()["reason"]


def test_walk_forward_requires_symbol_and_available_export(monkeypatch):
    monkeypatch.setattr(exports, "approved_symbols", lambda: ["XAUUSD"])
    result = research.walk_forward_validate()
    assert not result["available"] and result["symbols"] == ["XAUUSD"] and result["observation_only"]
    monkeypatch.setattr(exports, "tail_bars", lambda *args, **kwargs: (None, "not approved"))
    assert "no_approved_export" in research.walk_forward_validate(symbol="OTHER")["reason"]


@pytest.mark.parametrize(
    "result,available", [({"n_folds_completed": 1}, True), ({"n_folds_completed": 0, "error": "short"}, False)]
)
def test_walk_forward_requires_completed_folds(monkeypatch, result, available):
    calls = []
    monkeypatch.setattr(exports, "tail_bars", lambda symbol, bars: (calls.append((symbol, bars)) or frame(), ""))
    monkeypatch.setattr(
        research.importlib,
        "import_module",
        lambda name: SimpleNamespace(walk_forward_validate=lambda frame, n_splits: result),
    )
    output = research.walk_forward_validate(symbol="XAUUSD", bars=20, n_splits=2)
    assert calls == [("XAUUSD", 200)] and output["available"] is available and output["observation_only"]
    if available:
        assert output["result"] is result and output["data_to"].startswith("2024-01")
    else:
        assert "walk_forward_no_folds" in output["reason"]


def test_walk_forward_exceptions_are_unavailable(monkeypatch):
    monkeypatch.setattr(exports, "tail_bars", lambda *a, **kw: (frame(), ""))

    def broken(*args, **kwargs):
        raise RuntimeError("training failed")

    monkeypatch.setattr(research.importlib, "import_module", lambda name: SimpleNamespace(walk_forward_validate=broken))
    assert "walk_forward_failed" in research.walk_forward_validate(symbol="XAUUSD")["reason"]
