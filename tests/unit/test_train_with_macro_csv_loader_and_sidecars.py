# HOPEFX-AI-TRADING
"""Fast, focused tests for ml/train_with_macro.py's CSV loader and drift sidecars.

The loader (``load_gold_ohlcv_from_csv``) and ``_write_drift_reference_sidecars``
are pure file-in / file-out code. The existing paired suites reach them only
through slow end-to-end trainers; these tests drive them directly with small
synthetic files under ``tmp_path`` (nothing is written under ml/saved_models).
"""

from __future__ import annotations

import json
import logging

import numpy as np
import pandas as pd
import pytest

pytestmark = pytest.mark.unit


def _daily(n: int = 200, seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    close = 2000.0 + np.cumsum(rng.normal(0, 4, n))
    open_ = close + rng.normal(0, 2, n)
    high = np.maximum(close, open_) + rng.uniform(0.5, 3, n)
    low = np.minimum(close, open_) - rng.uniform(0.5, 3, n)
    idx = pd.date_range("2022-01-03", periods=n, freq="B")
    return pd.DataFrame(
        {"open": open_, "high": high, "low": low, "close": close, "volume": rng.uniform(1e3, 5e3, n)},
        index=idx,
    )


def _load(path):
    from ml.train_with_macro import load_gold_ohlcv_from_csv

    return load_gold_ohlcv_from_csv(str(path))


def test_iso_datetime_comma_csv_round_trips(tmp_path):
    src = _daily()
    p = tmp_path / "g.csv"
    out = src.copy()
    out.index = out.index.strftime("%Y-%m-%dT%H:%M:%S+00:00")
    out.index.name = "datetime"
    out.to_csv(p)
    got = _load(p)
    assert list(got.columns) == ["open", "high", "low", "close", "volume"]
    assert len(got) == len(src)
    assert got.index.tz is None
    np.testing.assert_allclose(got["close"].to_numpy(), src["close"].to_numpy())


def test_semicolon_delimiter_and_dotted_dates_are_parsed(tmp_path):
    src = _daily()
    p = tmp_path / "g.csv"
    out = src.copy()
    out.insert(0, "date", out.index.strftime("%Y.%m.%d 00:00"))
    out.reset_index(drop=True).to_csv(p, sep=";", index=False)
    got = _load(p)
    assert len(got) == len(src)
    assert got.index[0] == pd.Timestamp(src.index[0].date())


def test_epoch_millisecond_column_is_accepted(tmp_path):
    src = _daily()
    p = tmp_path / "g.csv"
    out = src.copy()
    out.insert(0, "timestamp", src.index.as_unit("ms").asi8)
    out.reset_index(drop=True).to_csv(p, index=False)
    got = _load(p)
    assert len(got) == len(src)
    assert got.index[0] == src.index[0]


def test_missing_time_column_is_refused_naming_what_was_found(tmp_path):
    p = tmp_path / "g.csv"
    pd.DataFrame({"foo": [1], "close": [2.0]}).to_csv(p, index=False)
    with pytest.raises(ValueError, match="no datetime column") as exc:
        _load(p)
    assert "foo" in str(exc.value)


def test_missing_close_column_is_refused(tmp_path):
    p = tmp_path / "g.csv"
    pd.DataFrame({"date": ["2022-01-03"], "open": [1.0]}).to_csv(p, index=False)
    with pytest.raises(ValueError, match="no close"):
        _load(p)


def test_close_only_fix_series_sets_ohlc_equal_to_the_fix(tmp_path, caplog):
    src = _daily(260)
    p = tmp_path / "pm.csv"
    pd.DataFrame({"date": src.index.strftime("%Y-%m-%d"), "gold_pm_usd": src["close"].to_numpy()}).to_csv(
        p, index=False
    )
    with caplog.at_level(logging.INFO, logger="ml.train_with_macro"):
        got = _load(p)
    assert (got["open"] == got["close"]).all() and (got["high"] == got["close"]).all()
    assert (got["volume"] == 0.0).all()
    assert any("close-only series" in r.getMessage() for r in caplog.records)


def test_duplicates_and_nonpositive_closes_are_dropped_with_warnings(tmp_path, caplog):
    src = _daily()
    out = src.copy()
    out.index = out.index.strftime("%Y-%m-%d")
    out.index.name = "date"
    out = out.reset_index()
    out.loc[10, "close"] = -1.0
    out.loc[10, ["open", "high", "low"]] = [2000.0, 2001.0, 1999.0]
    dup = out.iloc[[20]].copy()
    out = pd.concat([out, dup], ignore_index=True)
    p = tmp_path / "g.csv"
    out.to_csv(p, index=False)
    with caplog.at_level(logging.WARNING, logger="ml.train_with_macro"):
        got = _load(p)
    msgs = " ".join(r.getMessage() for r in caplog.records)
    assert "dropped 1 duplicate timestamps" in msgs
    assert "dropped 1 bars with non-positive close" in msgs
    assert len(got) == len(src) - 1
    assert (got["close"] > 0).all()


def test_intraday_input_is_resampled_to_daily_bars(tmp_path):
    rng = np.random.default_rng(3)
    idx = pd.date_range("2022-01-03", periods=24 * 90, freq="h")
    close = 2000.0 + np.cumsum(rng.normal(0, 0.8, len(idx)))
    open_ = np.r_[close[0], close[:-1]]
    frame = pd.DataFrame(
        {
            "datetime": idx.strftime("%Y-%m-%dT%H:%M:%S+00:00"),
            "open": open_,
            "high": np.maximum(open_, close) + 0.3,
            "low": np.minimum(open_, close) - 0.3,
            "close": close,
            "volume": 10.0,
        }
    )
    p = tmp_path / "h.csv"
    frame.to_csv(p, index=False)
    got = _load(p)
    assert len(got) == 90
    first_day = frame.iloc[:24]
    assert got["open"].iloc[0] == pytest.approx(first_day["open"].iloc[0])
    assert got["close"].iloc[0] == pytest.approx(first_day["close"].iloc[-1])
    assert got["high"].iloc[0] == pytest.approx(first_day["high"].max())
    assert got["volume"].iloc[0] == pytest.approx(240.0)


def _report(**over):
    oos = {
        "oos_probabilities": [0.1, 0.9, 0.55],
        "oos_period": "a -> b",
        "accuracy": 0.51,
        "p_value_binomial": 0.4,
        "significant": False,
    }
    rep = {"oos_xgb": dict(oos), "oos_rf": dict(oos), "trained_at": "2026-01-01", "symbol": "XAUUSD"}
    rep.update(over)
    return rep


def test_drift_sidecars_are_written_per_model_into_the_model_dir(tmp_path, monkeypatch):
    import ml.train_with_macro as twm

    monkeypatch.setattr(twm, "MODEL_DIR", tmp_path)
    twm._write_drift_reference_sidecars(_report())
    for kind in ("xgb", "rf"):
        meta = json.loads((tmp_path / f"{kind}_macro_meta.json").read_text(encoding="utf-8"))
        assert meta["model"] == f"{kind}_macro"
        assert meta["reference_kind"] == "held_out_oos"
        assert meta["n_reference"] == 3
        assert meta["oos_probabilities"] == [0.1, 0.9, 0.55]
        assert meta["significant"] is False and meta["oos_significant"] is False
        assert meta["source"] == "ml/train_with_macro.py"


def test_drift_sidecar_is_skipped_when_there_are_no_probabilities(tmp_path, monkeypatch, caplog):
    import ml.train_with_macro as twm

    monkeypatch.setattr(twm, "MODEL_DIR", tmp_path)
    rep = _report()
    rep["oos_xgb"]["oos_probabilities"] = []
    del rep["oos_rf"]
    with caplog.at_level(logging.WARNING, logger="ml.train_with_macro"):
        twm._write_drift_reference_sidecars(rep)
    assert list(tmp_path.iterdir()) == []
    assert any("no OOS probabilities" in r.getMessage() for r in caplog.records)
