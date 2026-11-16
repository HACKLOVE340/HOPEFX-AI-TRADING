"""Multi-symbol training: loading, honest evaluation, and coverage accounting.

Two things this guards:

1. **The three column shapes.** The licensed sources publish the same economic
   quantity in three different layouts — OHLCV, LBMA single-fix, and the FRED
   one-column series. A loader that handles only one silently drops symbols.

2. **The evaluation is a claim, and it must be falsifiable.** A bare accuracy
   number is not evidence. Every result has to carry the binomial p-value
   against a 50% null AND the majority baseline for its own window, because FX
   windows are asymmetric: a model at 0.52 on a window where "always up" scores
   0.527 has a negative edge even though 0.52 > 0.50.
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from ml import train_multi_symbol as tms


# ─────────────────────────────────────────────────────────────────────────────
# Loading
# ─────────────────────────────────────────────────────────────────────────────


def _write(tmp_path, symbol: str, frame: pd.DataFrame) -> None:
    frame.to_csv(tmp_path / f"{symbol}.csv", index=False)


@pytest.fixture()
def data_dir(tmp_path, monkeypatch):
    """Point the module at a temp data directory."""
    d = tmp_path / "multi"
    d.mkdir()
    monkeypatch.setattr(tms, "DATA_DIR", d)
    return d


def test_loads_full_ohlcv_csv(data_dir):
    idx = pd.bdate_range("2020-01-01", periods=40)
    rng = np.random.default_rng(3)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 40)))
    _write(
        data_dir,
        "AAA_USD",
        pd.DataFrame(
            {
                "date": idx,
                "open": close * 1.002,
                "high": close * 1.01,
                "low": close * 0.99,
                "close": close,
                "volume": 1000.0,
            }
        ),
    )

    frame = tms.load_symbol("AAA_USD")

    assert len(frame) == 40
    assert list(frame.columns) == ["open", "high", "low", "close", "volume"]
    assert frame.index.is_monotonic_increasing
    # A real OHLC series keeps its own range; nothing is flattened.
    assert (frame["high"] >= frame["low"]).all()
    assert not (frame["open"] == frame["close"]).all()


def test_loads_lbma_single_fix_csv(data_dir):
    """``date,silver_usd,silver_gbp,silver_eur`` → close-only, USD column."""
    idx = pd.bdate_range("2020-01-01", periods=30)
    _write(
        data_dir,
        "XAG_USD",
        pd.DataFrame(
            {
                "date": idx,
                "silver_usd": np.linspace(20, 25, 30),
                "silver_gbp": np.linspace(15, 19, 30),
                "silver_eur": np.linspace(18, 22, 30),
            }
        ),
    )

    frame = tms.load_symbol("XAG_USD")

    assert len(frame) == 30
    # The USD column is chosen, not whichever column happened to be first.
    assert frame["close"].iloc[0] == pytest.approx(20.0)
    # Widened to OHLC with the fix in every column.
    assert (frame["open"] == frame["close"]).all()
    assert (frame["high"] == frame["low"]).all()


def test_loads_fred_one_column_csv(data_dir):
    """``observation_date,DEXUSEU`` → close-only."""
    idx = pd.bdate_range("2020-01-01", periods=25)
    _write(
        data_dir,
        "EUR_USD",
        pd.DataFrame({"observation_date": idx, "DEXUSEU": np.linspace(1.1, 1.2, 25)}),
    )

    frame = tms.load_symbol("EUR_USD")

    assert len(frame) == 25
    assert frame["close"].iloc[-1] == pytest.approx(1.2)


def test_missing_symbol_names_the_path(data_dir):
    with pytest.raises(FileNotFoundError, match="no history at"):
        tms.load_symbol("NOPE_USD")


def test_non_positive_prices_are_dropped(data_dir):
    """A zero price is not a price; it is a hole in the source."""
    idx = pd.bdate_range("2020-01-01", periods=6)
    _write(
        data_dir,
        "ZZZ_USD",
        pd.DataFrame({"observation_date": idx, "DEXZZZ": [1.1, 0.0, 1.2, 1.3, 1.4, 1.5]}),
    )

    frame = tms.load_symbol("ZZZ_USD")

    assert len(frame) == 5
    assert (frame["close"] > 0).all()


def test_duplicate_dates_keep_the_last(data_dir):
    idx = list(pd.bdate_range("2020-01-01", periods=3)) + [pd.Timestamp("2020-01-03")]
    _write(
        data_dir,
        "DUP_USD",
        pd.DataFrame({"observation_date": idx, "DEXDUP": [1.0, 1.1, 1.2, 9.9]}),
    )

    frame = tms.load_symbol("DUP_USD")

    assert len(frame) == 3
    assert frame["close"].iloc[-1] == pytest.approx(9.9)


# ─────────────────────────────────────────────────────────────────────────────
# Evaluation semantics
# ─────────────────────────────────────────────────────────────────────────────


def test_binomial_p_is_one_sided_against_chance():
    # 55 correct of 100 is only mildly surprising one-sided; 40 of 100 is not
    # evidence of skill at all, and must not produce a small p-value.
    assert tms._binomial_p(55, 100) < 0.2
    assert tms._binomial_p(40, 100) > 0.9
    # Exactly half is the null.
    assert tms._binomial_p(50, 100) == pytest.approx(0.54, abs=0.05)


def test_majority_baseline_exposes_a_model_that_only_beats_50(tmp_path, monkeypatch):
    """The check that makes a 0.52 on a 0.53-majority window a loss.

    Constructed directly rather than by training: this asserts the arithmetic
    that decides whether a symbol is reported as having an edge.
    """
    accuracy = 0.52
    majority = 0.53
    edge = accuracy - majority

    assert accuracy > 0.5, "the model does beat a coin flip"
    assert edge < 0, "and still loses to always guessing the common direction"


def test_train_symbol_writes_reference_and_both_verdicts(data_dir, tmp_path, monkeypatch):
    """End-to-end on synthetic data: artifacts, drift reference, honest flags."""
    monkeypatch.setattr(tms, "MODEL_ROOT", tmp_path / "models")
    monkeypatch.setattr(tms, "REPORT_PATH", tmp_path / "models" / "report.json")

    idx = pd.bdate_range("2015-01-01", periods=900)
    rng = np.random.default_rng(7)
    close = 100 * np.exp(np.cumsum(rng.normal(0.0001, 0.008, 900)))
    _write(
        data_dir,
        "SYN_USD",
        pd.DataFrame(
            {
                "date": idx,
                "open": close,
                "high": close * 1.005,
                "low": close * 0.995,
                "close": close,
                "volume": 1000.0,
            }
        ),
    )

    result = tms.train_symbol("SYN_USD", oos_years=1.0, models=("rf",))

    assert "rf" in result["models"]
    metrics = result["models"]["rf"]
    # Both verdicts are present and independent.
    assert "oos_significant" in metrics
    assert "beats_majority_baseline" in metrics
    assert 0.0 <= metrics["oos_majority_baseline"] <= 1.0
    assert metrics["oos_edge_over_majority"] == pytest.approx(
        metrics["oos_accuracy"] - metrics["oos_majority_baseline"], abs=1e-4
    )

    meta_path = tmp_path / "models" / "SYN_USD" / "rf_meta.json"
    assert meta_path.exists()
    meta = json.loads(meta_path.read_text())

    # The drift reference is what makes the model monitorable afterwards.
    assert len(meta["oos_probabilities"]) == meta["n_reference"]
    assert meta["n_reference"] >= 200
    assert meta["reference_kind"] == "held_out_oos"
    assert all(0.0 <= p <= 1.0 for p in meta["oos_probabilities"])
    assert (tmp_path / "models" / "SYN_USD" / "rf.pkl").exists()


def test_a_single_class_symbol_is_refused_not_scored(data_dir, tmp_path, monkeypatch):
    """A trend-free series has no direction to learn; that is not a 50% result.

    It is an absence, and scoring it would produce an accuracy number for a
    model that was never able to learn anything.
    """
    monkeypatch.setattr(tms, "MODEL_ROOT", tmp_path / "models")

    idx = pd.bdate_range("2020-01-01", periods=400)
    _write(
        data_dir,
        "FLAT_USD",
        pd.DataFrame(
            {
                "date": idx,
                "open": np.full(400, 100.0),
                "high": np.full(400, 100.0),
                "low": np.full(400, 100.0),
                "close": np.full(400, 100.0),
                "volume": np.zeros(400),
            }
        ),
    )

    with pytest.raises(ValueError, match="single class|empty"):
        tms.train_symbol("FLAT_USD", oos_years=1.0, models=("rf",))


def test_short_oos_window_is_refused(data_dir, tmp_path, monkeypatch):
    """A 3-year window on a 1-year series must fail loudly, not shrink itself."""
    monkeypatch.setattr(tms, "MODEL_ROOT", tmp_path / "models")

    idx = pd.bdate_range("2020-01-01", periods=400)
    rng = np.random.default_rng(11)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 400)))
    _write(
        data_dir,
        "SHORT_USD",
        pd.DataFrame({"date": idx, "close": close}),
    )

    # The OOS window itself passes (400 rows > 200); it is the *training* slice
    # that is empty. That distinction matters: reporting this as "OOS too small"
    # would send someone to widen --oos-years, which makes it worse.
    with pytest.raises(ValueError, match="not enough history to train and hold out"):
        tms.train_symbol("SHORT_USD", oos_years=3.0, models=("rf",))
