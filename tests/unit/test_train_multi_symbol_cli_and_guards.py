"""ml/train_multi_symbol.py: CLI driver, loader refusals and train_symbol guards.

Complements tests/unit/test_multi_symbol_training.py. The feature builder is
replaced by a tiny fake and every output path is redirected to tmp_path.
"""

from __future__ import annotations

import json
import sys

import numpy as np
import pandas as pd
import pytest

from ml import train_multi_symbol as tms

pytestmark = pytest.mark.unit


# ---- _display_path ---------------------------------------------------------


def test_display_path_is_repo_relative_inside_the_checkout() -> None:
    assert tms._display_path(tms._ROOT / "ml" / "x.json") == str(__import__("pathlib").Path("ml") / "x.json")


def test_display_path_falls_back_to_absolute_outside_the_checkout(tmp_path) -> None:
    out = tms._display_path(tmp_path / "elsewhere.json")
    assert out == str((tmp_path / "elsewhere.json").resolve())


# ---- load_symbol refusals --------------------------------------------------


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    d = tmp_path / "multi"
    d.mkdir()
    monkeypatch.setattr(tms, "DATA_DIR", d)
    return d


def test_load_symbol_requires_a_date_column(data_dir) -> None:
    (data_dir / "AAA.csv").write_text("price,close\n1,2\n")
    with pytest.raises(ValueError, match="no date column"):
        tms.load_symbol("AAA")


def test_load_symbol_ohlc_without_close_is_refused(data_dir) -> None:
    (data_dir / "BBB.csv").write_text("date,open,high,low\n2020-01-01,1,2,0.5\n")
    with pytest.raises(ValueError, match="no close column"):
        tms.load_symbol("BBB")


def test_load_symbol_close_only_without_any_value_column_is_refused(data_dir) -> None:
    (data_dir / "CCC.csv").write_text("date,volume\n2020-01-01,10\n")
    with pytest.raises(ValueError, match="no value column"):
        tms.load_symbol("CCC")


def test_load_symbol_date_and_close_only_is_widened_to_ohlc(data_dir) -> None:
    (data_dir / "DDD.csv").write_text("date,close\n2020-01-01,10\n2020-01-02,11\n")
    frame = tms.load_symbol("DDD")
    assert list(frame.columns) == ["open", "high", "low", "close", "volume"]
    assert (frame["open"] == frame["close"]).all() and (frame["volume"] == 0.0).all()


def test_load_symbol_prefers_the_usd_column_over_other_currencies(data_dir) -> None:
    (data_dir / "EEE.csv").write_text("date,silver_gbp,silver_usd\n2020-01-01,5,7\n")
    assert tms.load_symbol("EEE")["close"].iloc[0] == 7.0


# ---- train_symbol guards ---------------------------------------------------


def _fake_builder(n: int, *, classes: int = 2):
    idx = pd.date_range("2020-01-01", periods=n, freq="D")
    X = pd.DataFrame(np.random.default_rng(0).normal(size=(n, 3)), index=idx, columns=["a", "b", "c"])
    y = pd.Series(np.arange(n) % classes, index=idx, dtype=float)
    return lambda frame, **kw: (X, y)


@pytest.fixture
def patched(monkeypatch):
    import ml.advanced_features as af

    frame = pd.DataFrame({"close": [1.0, 2.0]}, index=pd.date_range("2020-01-01", periods=2))
    monkeypatch.setattr(tms, "load_symbol", lambda s: frame)

    def install(builder):
        monkeypatch.setattr(af, "build_advanced_features", builder)

    return install


def test_empty_feature_matrix_is_refused(patched) -> None:
    patched(lambda frame, **kw: (pd.DataFrame(), pd.Series(dtype=float)))
    with pytest.raises(ValueError, match="empty or the target has a single class"):
        tms.train_symbol("SYM")


def test_not_enough_history_before_the_cutoff_is_refused(patched) -> None:
    patched(_fake_builder(300))  # all 300 rows fall inside a 3-year window -> 0 training rows
    with pytest.raises(ValueError, match="not enough history to train and hold out"):
        tms.train_symbol("SYM", oos_years=3.0)


def test_unknown_model_type_is_refused_after_the_split(patched, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(tms, "MODEL_ROOT", tmp_path / "models")
    patched(_fake_builder(1500))
    with pytest.raises(ValueError, match="unknown model type 'svm'"):
        tms.train_symbol("SYM", oos_years=1.0, models=("svm",))
    assert not (tmp_path / "models" / "SYM").exists()  # refused before any artifact was written


# ---- main() ----------------------------------------------------------------


def _model_row(sig: bool, beats: bool) -> dict:
    return {
        "oos_accuracy": 0.55,
        "oos_p_value_binomial": 0.01 if sig else 0.5,
        "oos_significant": sig,
        "oos_auc": 0.55,
        "oos_majority_baseline": 0.52,
        "oos_edge_over_majority": 0.03 if beats else -0.01,
        "beats_majority_baseline": beats,
        "oos_size": 300,
    }


@pytest.fixture
def cli(tmp_path, monkeypatch, data_dir):
    report = tmp_path / "out" / "report.json"
    monkeypatch.setattr(tms, "REPORT_PATH", report)
    calls: list[tuple] = []

    def fake_train_symbol(symbol, oos_years=3.0, models=("xgb", "rf")):
        calls.append((symbol, oos_years, models))
        if symbol == "BAD":
            raise ValueError("not enough history")
        return {"symbol": symbol, "models": {m: _model_row(m == "xgb", m == "xgb") for m in models}}

    monkeypatch.setattr(tms, "train_symbol", fake_train_symbol)

    def run(*args):
        monkeypatch.setattr(sys, "argv", ["train_multi_symbol", *args])
        tms.main()

    return run, calls, report, data_dir


def test_main_trains_every_file_in_the_data_dir_and_records_failures(cli) -> None:
    run, calls, report, data_dir = cli
    for name in ("EURUSD", "BAD", "XAGUSD"):
        (data_dir / f"{name}.csv").write_text("date,close\n")
    run("--oos-years", "2")
    assert [c[0] for c in calls] == ["BAD", "EURUSD", "XAGUSD"]  # sorted
    assert all(c[1] == 2.0 and c[2] == ("xgb", "rf") for c in calls)

    data = json.loads(report.read_text())
    assert set(data["symbols"]) == {"EURUSD", "XAGUSD"}
    assert data["failures"] == {"BAD": "ValueError: not enough history"}
    assert data["summary"] == {
        "symbols_trained": 2,
        "symbols_failed": 1,
        "models_trained": 4,
        "models_significant": 2,
        "models_beating_majority": 2,
    }
    assert data["models"] == ["xgb", "rf"] and data["oos_years"] == 2.0


def test_main_honours_explicit_symbols_and_models(cli) -> None:
    run, calls, report, _ = cli
    run("--symbols", " EURUSD, ,XAUUSD ", "--models", "rf", "--verbose")
    assert calls == [("EURUSD", 3.0, ("rf",)), ("XAUUSD", 3.0, ("rf",))]
    assert json.loads(report.read_text())["summary"]["models_trained"] == 2


def test_main_with_no_symbol_files_exits_without_writing_a_report(cli) -> None:
    run, calls, report, _ = cli
    with pytest.raises(SystemExit, match="no symbol files found"):
        run()
    assert calls == [] and not report.exists()
