# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The council's market reading is about the platform, not about gold.

The panel said `XAUUSD is UNKNOWN (confidence 0%, 0 bars in it) — position size
stays on the detector's fallback scale`. Two defects in one line: the detector had
no bars (so nothing was measured, and a warning was raised anyway), and the
question had been narrowed to a single instrument when eight approved exports sit
in the tree.

These cases pin the replacement: the reading covers every approved export, it
separates "no bars" (a gap) from "bars and no regime" (a result), it names the
date the data ends so an offline read cannot be mistaken for a live one, and it
never consults the live router — a regime computed from a file that ends in
October must not move a position in November.
"""

from __future__ import annotations

import csv
import gzip
import math
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ai.council.session import interpret
from ai.departments.research import score_regime
from ml import approved_exports

HEADER = ["timestamp_utc", "symbol", "source", "source_symbol", "open", "high", "low", "close", "volume"]


def _write_export(directory: pathlib.Path, symbol: str, closes: list[float], timeframe: str = "H1") -> None:
    path = directory / f"{symbol}_{timeframe}.csv.gz"
    with gzip.open(path, "wt", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(HEADER)
        for index, close in enumerate(closes):
            stamp = f"2026-10-{1 + index // 24:02d}T{index % 24:02d}:00:00Z"
            writer.writerow([stamp, symbol, "test", symbol.lower(), close, close * 1.001, close * 0.999, close, 1.0])


def _trend(start: float = 100.0, step: float = 0.35, n: int = 220) -> list[float]:
    return [start + step * i for i in range(n)]


@pytest.fixture()
def approved(tmp_path, monkeypatch):
    """Three approved exports: two that trend, one that is flat enough to be rangy."""
    _write_export(tmp_path, "XAUUSD", _trend(2000.0, 6.0))
    _write_export(tmp_path, "EURUSD", _trend(1.10, 0.0005))
    _write_export(tmp_path, "USDJPY", _trend(150.0, 0.02))
    monkeypatch.setattr(approved_exports, "APPROVED_DIR", tmp_path)
    return tmp_path


# ── the reading covers the universe ─────────────────────────────────────────


def test_the_survey_measures_every_approved_symbol(approved) -> None:
    out = score_regime()
    assert out["available"] is True
    assert out["scope"] == "approved_universe"
    assert out["measured_count"] == 3
    assert {row["symbol"] for row in out["regimes"]} == {"XAUUSD", "EURUSD", "USDJPY"}
    assert all(row["regime"] != "unknown" for row in out["regimes"])


def test_it_says_the_data_is_an_observation_and_ends_on_a_date(approved) -> None:
    out = score_regime()
    assert out["observation_only"] is True
    assert out["as_of"].startswith("2026-10-")
    reading = interpret("research_intelligence", "score_regime", out)
    assert "data to 2026-10-" in reading.summary
    assert reading.stance == "clear", reading.summary


def test_the_summary_counts_regimes_rather_than_naming_one_symbol(approved) -> None:
    reading = interpret("research_intelligence", "score_regime", score_regime())
    assert "3 of 3 approved symbols classified at H1" in reading.summary
    assert "×" in reading.summary, "the shape of the book is a tally, not a single instrument"


# ── measured-and-unclassifiable is not the same as never-looked ─────────────


def test_bars_without_a_regime_is_a_concern_that_names_the_symbol(approved, monkeypatch) -> None:
    import strategies.regime_router as router

    real = router.detect_regime
    monkeypatch.setattr(
        router,
        "detect_regime",
        lambda frame, lookback=50: (router.REGIME_UNKNOWN, 0.3) if True else real(frame, lookback),
    )
    out = score_regime()
    assert out["available"] is False or out["unclassified"]
    reading = interpret("research_intelligence", "score_regime", out)
    assert reading.stance in {"concern", "unknown"}
    assert "UNKNOWN" in reading.summary or "no regime" in reading.summary


def test_one_unclassifiable_symbol_among_measured_ones_is_a_warning(approved, monkeypatch) -> None:
    import strategies.regime_router as router

    real = router.detect_regime

    def fake(frame, lookback=50):
        if frame is not None and len(frame) and float(frame.close.iloc[-1]) < 50.0:
            return router.REGIME_UNKNOWN, 0.3
        return real(frame, lookback)

    monkeypatch.setattr(router, "detect_regime", fake)
    _write_export(approved, "AUDUSD", _trend(1.0, 0.0001))
    out = score_regime()
    reading = interpret("research_intelligence", "score_regime", out)
    assert reading.stance == "concern"
    assert "AUDUSD" in reading.summary
    assert "fallback" in reading.summary


def test_no_exports_at_all_is_unmeasured_not_clear(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(approved_exports, "APPROVED_DIR", tmp_path)
    out = score_regime()
    assert out["available"] is False
    reading = interpret("research_intelligence", "score_regime", out)
    assert reading.stance == "unknown"
    assert reading.summary.startswith("not measured")


# ── the live router is not consulted, and cannot be moved by this ───────────


def test_the_survey_never_touches_the_live_router(approved, monkeypatch) -> None:
    import core.regime_router as live

    def explode(*_a, **_k):
        raise AssertionError("the council survey must not read the live router")

    monkeypatch.setattr(live, "get_current_regime", explode)
    monkeypatch.setattr(live, "_detect_now", explode)
    assert score_regime()["measured_count"] == 3


def test_an_explicit_symbol_still_asks_the_live_router(monkeypatch) -> None:
    import core.regime_router as live

    seen = {}

    def fake(symbol):
        seen["symbol"] = symbol
        return {"regime": "trending_up", "confidence": 0.6, "duration": 12, "symbol": symbol}

    monkeypatch.setattr(live, "get_current_regime", fake)
    out = score_regime(symbol="XAUUSD")
    assert seen["symbol"] == "XAUUSD"
    assert out["regime"]["regime"] == "trending_up"
    assert interpret("research_intelligence", "score_regime", out).stance == "clear"


# ── the single-symbol UNKNOWN distinction that started this ────────────────


def test_a_router_that_never_had_bars_is_not_a_warning_about_the_market() -> None:
    value = {
        "available": True,
        "symbol": "XAUUSD",
        "regime": {
            "regime": "unknown",
            "confidence": 0.0,
            "duration": 0,
            "symbol": "XAUUSD",
            "detection": {"ran": False, "reason": "0 bars available, 50 needed"},
        },
    }
    reading = interpret("research_intelligence", "score_regime", value)
    assert reading.stance == "unknown"
    assert "0 bars available" in reading.summary
    assert "fallback scale" not in reading.summary, "a missing feed is not a market condition"


def test_a_router_that_had_bars_and_said_unknown_is_a_warning() -> None:
    value = {
        "available": True,
        "symbol": "XAUUSD",
        "regime": {
            "regime": "unknown",
            "confidence": 0.3,
            "duration": 0,
            "detection": {"ran": True, "bars": 200},
        },
    }
    reading = interpret("research_intelligence", "score_regime", value)
    assert reading.stance == "concern"
    assert "fallback scale" in reading.summary


# ── the reader itself ───────────────────────────────────────────────────────


def test_the_tail_reader_returns_only_the_tail_and_names_a_missing_file(tmp_path) -> None:
    _write_export(tmp_path, "XAUUSD", _trend(100.0, 0.01, n=500))
    frame, reason = approved_exports.tail_bars("XAUUSD", bars=120, root=tmp_path)
    assert reason == ""
    assert len(frame) == 120
    assert list(frame.columns) == ["open", "high", "low", "close", "volume"]
    assert frame.index.is_monotonic_increasing
    missing, why = approved_exports.tail_bars("NZDUSD", root=tmp_path)
    assert missing is None
    assert "no approved export" in why


def test_the_tail_reader_refuses_a_non_positive_count(tmp_path) -> None:
    _write_export(tmp_path, "XAUUSD", _trend())
    frame, reason = approved_exports.tail_bars("XAUUSD", bars=0, root=tmp_path)
    assert frame is None
    assert "positive" in reason


def test_a_tail_with_a_broken_row_is_dropped_rather_than_averaged_in(tmp_path) -> None:
    path = tmp_path / "XAUUSD_H1.csv.gz"
    with gzip.open(path, "wt", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(HEADER)
        writer.writerow(["2026-10-01T00:00:00Z", "XAUUSD", "t", "x", "100", "101", "99", "100", "1"])
        writer.writerow(["2026-10-01T01:00:00Z", "XAUUSD", "t", "x", "nan", "nan", "nan", "nan", "1"])
        writer.writerow(["2026-10-01T02:00:00Z", "XAUUSD", "t", "x", "101", "102", "100", "101", "1"])
    frame, reason = approved_exports.tail_bars("XAUUSD", bars=10, root=tmp_path)
    assert reason == ""
    assert len(frame) == 2
    assert not any(math.isnan(v) for v in frame.close.to_numpy())
