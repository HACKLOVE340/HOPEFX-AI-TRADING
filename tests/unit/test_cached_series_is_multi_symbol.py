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
# frozen-test-split cutoff (owner decision); before that its content_sha256 began
# da018b4c215bacfc, a window that reached 2026-10-30; then 8d34e790fc98adff until
# flat (close-only) bars were excluded the same day
# (tests/unit/test_flat_bars_are_excluded_from_training.py); then 5ec222e5cdee04dd.
#
# That sha256 covers the float64 feature bytes, and the np.log return features
# (columns 0-5) differ by 1 ULP in 222 cells between CPUs with and without
# AVX-512 (numpy dispatches log by CPU feature; reproduce with
# NPY_DISABLE_CPU_FEATURES="X86_V4 AVX512_ICL AVX512_SPR", which gives
# e5b586986d9a58e6...). The window was identical in both. So the pin is now what
# is invariant across hardware: the window bounds, the hashed source OHLC (raw
# values, no transcendental), the hashed labels, and the features against a
# committed reference at rtol=1e-12 (1 ULP is ~2.2e-16).
XAUUSD_H1_DATA_END = "2024-07-09"
XAUUSD_H1_SOURCE_START = "2020-01-02"
XAUUSD_H1_SOURCE_ROWS = 1090
XAUUSD_H1_FIRST_ROW = "2020-03-16"
XAUUSD_H1_LAST_ROW = "2024-07-08"
XAUUSD_H1_SHAPE = (1040, 15)
# sha256 of the ISO dates joined by "\n" then the open/high/low/close values as
# contiguous little-endian float64.
XAUUSD_H1_SOURCE_OHLC_SHA256 = (
    "7d592d9852d535616c099ff9f80dadf64d169c950132a08c3b53b0ca198a98e0"  # pragma: allowlist secret
)
# sha256 of ds.y as little-endian int64.
XAUUSD_H1_LABELS_SHA256 = "181dee62d01323f97b2c85f6f2d4178dbbbdb5e4c975997f7c4433d068847036"  # pragma: allowlist secret
# Generated 2026-12-06 from this tree with .local_ci/venvs/py3.12 (numpy 2.4.6,
# AVX-512 available) as np.savez_compressed(path, X=ds.X) for
# DirectionDataset.from_cached("XAUUSD", horizon=1). Regenerate ONLY with a
# deliberate, owner-approved change of the training window.
XAUUSD_H1_FEATURES_REFERENCE = Path(__file__).resolve().parent / "fixtures" / "xauusd_h1_direction_features.npz"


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


def _xauusd_h1_source_frame():
    """The OHLC frame DirectionDataset.from_cached("XAUUSD") builds from.

    The test below asserts that from_frame on this frame reproduces from_cached
    exactly, so this copy of the loading steps cannot drift from the real one
    unnoticed."""
    from ml.benchmark.data import FROZEN_TEST_START_TS
    from ml.cached_series import clean_since, load_cached_daily

    series = load_cached_daily("XAUUSD", since=clean_since("XAUUSD"), exclude_flat=True)
    return series.frame[series.frame.index < FROZEN_TEST_START_TS]


def _ohlc_sha256(frame) -> str:
    import hashlib

    import numpy as np

    h = hashlib.sha256()
    h.update("\n".join(ts.strftime("%Y-%m-%d") for ts in frame.index).encode())
    h.update(np.ascontiguousarray(frame[["open", "high", "low", "close"]].to_numpy("<f8")).tobytes())
    return h.hexdigest()


def test_the_xauusd_training_set_is_the_pinned_development_window():
    import hashlib

    import numpy as np

    from ml.trainers.direction import DirectionDataset

    ds = DirectionDataset.from_cached("XAUUSD", horizon=1)

    # The window: where it ends, where it starts, how many rows.
    assert ds.data_end == XAUUSD_H1_DATA_END
    assert ds.index[0].date().isoformat() == XAUUSD_H1_FIRST_ROW
    assert ds.index[-1].date().isoformat() == XAUUSD_H1_LAST_ROW
    assert ds.X.shape == XAUUSD_H1_SHAPE
    assert ds.y.shape == (XAUUSD_H1_SHAPE[0],)
    assert len(ds.index) == XAUUSD_H1_SHAPE[0]

    # The source bars, byte for byte (raw values: no transcendental function).
    frame = _xauusd_h1_source_frame()
    assert len(frame) == XAUUSD_H1_SOURCE_ROWS
    assert frame.index[0].date().isoformat() == XAUUSD_H1_SOURCE_START
    assert frame.index[-1].date().isoformat() == XAUUSD_H1_DATA_END
    assert _ohlc_sha256(frame) == XAUUSD_H1_SOURCE_OHLC_SHA256
    # ...and that frame is the one the dataset was built from.
    rebuilt = DirectionDataset.from_frame(frame, horizon=1)
    assert rebuilt.data_end == ds.data_end
    assert np.array_equal(rebuilt.y, ds.y)
    assert np.array_equal(rebuilt.X, ds.X)

    # The labels, exactly (comparisons, not transcendental).
    assert hashlib.sha256(ds.y.astype("<i8").tobytes()).hexdigest() == XAUUSD_H1_LABELS_SHA256

    # The features, to within rounding of np.log across CPU feature tiers.
    with np.load(XAUUSD_H1_FEATURES_REFERENCE, allow_pickle=False) as ref_file:
        ref = ref_file["X"]
    assert ref.dtype == np.float64
    assert ref.shape == ds.X.shape == XAUUSD_H1_SHAPE
    assert ds.X.dtype == np.float64
    assert np.isfinite(ds.X).all()
    worst = np.abs(ds.X - ref) / np.maximum(np.abs(ref), np.finfo(float).tiny)
    assert np.allclose(ds.X, ref, rtol=1e-12, atol=0), f"max relative deviation per column: {worst.max(axis=0)}"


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
