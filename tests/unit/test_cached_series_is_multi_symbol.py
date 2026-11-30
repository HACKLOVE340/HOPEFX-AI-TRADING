"""The cached-series loader serves every symbol that has usable daily OHLC on disk.

Owner rule (2026-11-29): data and ML plans are multi-symbol, not XAUUSD-only.
XAUUSD stays first-class and its training window must not move by one byte.
Each symbol gets its own clean-since date, measured by
``scripts/measure_symbol_data.py`` and recorded in
``docs/audit/evidence/symbol-data-quality-2026-11-29.json``.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "docs" / "audit" / "evidence" / "symbol-data-quality-2026-11-29.json"

FX_AND_METALS = ("EURUSD", "GBPUSD", "USDJPY", "USDCHF", "AUDUSD")
CRYPTO = ("BTCUSD", "ETHUSD")

# The XAUUSD h=1 training set. Deliberately re-pinned 2026-11-29 when gold took the
# frozen-test-split cutoff (owner decision); before that it was da018b4c215bacfc,
# a window that reached 2026-10-30; then 8d34e790fc98adff until flat (close-only)
# bars were excluded the same day (tests/unit/test_flat_bars_are_excluded_from_training.py).
XAUUSD_H1_DATASET_SHA256_PREFIX = "5ec222e5cdee04dd"  # pragma: allowlist secret


def _local_only_absent(symbol: str) -> None:
    """Dukascopy FX is local-only (owner 2026-11-30). Absent here, skip with the
    restore instruction; tests/unit/test_dukascopy_data_is_not_committed.py
    covers the absent state itself."""
    from ml import cached_series as cs

    hint = cs.LOCAL_ONLY_HINT.get(symbol)
    if hint and not any((cs._DATA / name).exists() for name in cs.DEFAULT_FILES[symbol]):
        pytest.skip(f"{symbol} local data absent: {hint}")


@pytest.mark.parametrize("symbol", ("XAUUSD", *FX_AND_METALS, *CRYPTO))
def test_every_symbol_with_daily_ohlc_has_a_clean_since_date(symbol):
    from ml.cached_series import clean_since

    assert isinstance(clean_since(symbol), dt.date)


@pytest.mark.parametrize("spelling", ("EUR_USD", "eurusd", "EUR/USD"))
def test_clean_since_accepts_every_spelling_the_loader_accepts(spelling):
    from ml.cached_series import clean_since

    assert clean_since(spelling) == clean_since("EURUSD")


def test_an_unknown_symbol_has_no_clean_window_rather_than_a_borrowed_one():
    from ml.cached_series import clean_since

    with pytest.raises(KeyError):
        clean_since("ZZZUSD")


def test_xauusd_keeps_its_recorded_window():
    from ml.cached_series import CLEAN_SINCE, clean_since

    assert CLEAN_SINCE["XAUUSD"] == dt.date(2020, 1, 1)
    assert clean_since("XAU_USD") == dt.date(2020, 1, 1)


@pytest.mark.parametrize("symbol", (*FX_AND_METALS, *CRYPTO))
def test_each_symbol_loads_real_bars_from_its_registered_file(symbol):
    _local_only_absent(symbol)
    from ml.cached_series import clean_since, load_cached_daily

    series = load_cached_daily(symbol, since=clean_since(symbol))
    assert len(series.frame) > 1000
    assert series.frame.index[0].date() >= clean_since(symbol)
    assert series.integrity.clean, series.integrity.summary()


@pytest.mark.parametrize("symbol", FX_AND_METALS)
def test_a_weekday_market_carries_no_weekend_bars(symbol):
    _local_only_absent(symbol)
    # Dukascopy's daily export carries a short Sunday-open stub every week from
    # 2003; the frozen XAUUSD file removed the same kind of bar
    # (data/frozen/XAUUSD_40Y_frozen.manifest.json, step drop_weekend_bars).
    from ml.cached_series import load_cached_daily

    series = load_cached_daily(symbol)
    assert (series.frame.index.dayofweek >= 5).sum() == 0
    assert series.off_session_dropped > 0


@pytest.mark.parametrize("symbol", CRYPTO)
def test_a_seven_day_market_keeps_its_weekends(symbol):
    from ml.cached_series import load_cached_daily

    series = load_cached_daily(symbol)
    assert (series.frame.index.dayofweek >= 5).sum() > 0
    assert series.off_session_dropped == 0


def test_the_xauusd_training_set_is_the_pinned_development_window():
    from ml.trainers.direction import DirectionDataset

    ds = DirectionDataset.from_cached("XAUUSD", horizon=1)
    assert ds.content_sha256.startswith(XAUUSD_H1_DATASET_SHA256_PREFIX)


@pytest.mark.parametrize("symbol", ("XAUUSD", "EURUSD", "BTCUSD"))
def test_the_direction_trainer_builds_a_dataset_for_other_symbols(symbol):
    _local_only_absent(symbol)
    from ml.trainers.direction import DirectionDataset

    from ml.benchmark.data import FROZEN_TEST_START

    ds = DirectionDataset.from_cached(symbol, horizon=1)
    assert len(ds.y) > 1000
    # Gate C is not approved: no bar of the frozen test split reaches a trainer.
    assert dt.date.fromisoformat(ds.data_end) < FROZEN_TEST_START


def test_a_close_only_series_is_refused_not_given_invented_ohlc():
    # data/real/multi/XAG_USD.csv is the LBMA silver fix: one price a day.
    from ml.cached_series import load_cached_daily

    with pytest.raises(FileNotFoundError, match="close-only"):
        load_cached_daily("XAGUSD")


def test_clean_since_agrees_with_the_measured_evidence():
    from ml.cached_series import CLEAN_SINCE

    evidence = json.loads(EVIDENCE.read_text())
    for symbol, row in evidence["symbols"].items():
        if row.get("clean_since") is None:
            assert symbol not in CLEAN_SINCE, f"{symbol} has a window the evidence does not support"
            continue
        assert CLEAN_SINCE[symbol].isoformat() == row["clean_since"], symbol
