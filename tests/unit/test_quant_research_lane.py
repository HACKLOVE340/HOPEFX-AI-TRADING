"""Synthetic-data checks for ml/benchmark/research.py (no market data is read)."""

from __future__ import annotations

import numpy as np
import pytest
import pandas as pd

from ml.benchmark import research as R
from ml.benchmark.data import daily_from_h1
from ml.benchmark.harness import BenchmarkSpec
from ml.validation import trial_ledger

#: Why a parquet-reading test skips: pyarrow is optional research tooling, not a platform dependency.
_NO_PARQUET = "pyarrow is not installed (optional research dependency for the parquet data mirror)"

SPEC = BenchmarkSpec(n_boot=200, min_train=300)


def _h1(n_days=40, seed=0):
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2020-01-06", periods=n_days * 24, freq="h", tz="UTC")
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.002, len(idx))))
    h = pd.DataFrame({"open": c, "high": c * 1.0005, "low": c * 0.9995, "close": c}, index=idx)
    return h


def _daily(h):
    g = h.groupby(h.index.floor("D"))
    r = np.log(h["close"]).diff()
    return pd.DataFrame({"close": g["close"].last(), "rv": (r**2).groupby(h.index.floor("D")).sum()})


def test_triple_barrier_upper_touch_first_and_no_lookahead_in_barrier():
    h = _h1()
    d = _daily(h)
    lab = R.triple_barrier(h, d)
    # force a big up-move on day 11: the label at day 10 must become 1
    h2 = h.copy()
    day = d.index[11]
    h2.loc[h2.index.floor("D") == day, "high"] *= 1.5
    assert R.triple_barrier(h2, d).iloc[10] == 1.0
    # labels for the last horizon days are unknown, never filled
    assert lab.iloc[-R.H :].isna().all()
    # the barrier width uses only rv up to t: perturbing rv after t leaves sigma at t unchanged
    sig = np.sqrt(d["rv"].rolling(R.H).mean() * R.H)
    d2 = d.copy()
    d2.iloc[20:, d2.columns.get_loc("rv")] *= 9
    assert np.allclose(sig.iloc[:20], np.sqrt(d2["rv"].rolling(R.H).mean() * R.H).iloc[:20], equal_nan=True)


def test_sma_side_and_dxy_proxy_are_causal():
    c = pd.Series(np.linspace(1, 2, 120))
    s = R.sma_side(c)
    c2 = c.copy()
    c2.iloc[80:] = 0.5
    assert s.iloc[:80].equals(R.sma_side(c2).iloc[:80])
    fx = {k: pd.Series(np.exp(np.random.default_rng(i).normal(0, 0.01, 60).cumsum())) for i, k in enumerate(R.FX)}
    a = R.dxy_proxy(fx)
    fx2 = {k: v.copy() for k, v in fx.items()}
    fx2["EURUSD"].iloc[40:] *= 2
    assert np.allclose(a.iloc[:40], R.dxy_proxy(fx2).iloc[:40], equal_nan=True)


def _panel(n=1400, edge=True, seed=1):
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2015-01-01", periods=n, freq="D", tz="UTC").to_numpy()
    x = rng.normal(size=(n, 3))
    y = ((x[:, 0] + (0.0 if not edge else 1.0) * 0 + rng.normal(0, 0.7 if edge else 50, n)) > 0).astype(int)
    if not edge:
        y = rng.integers(0, 2, n)
    return x, y, dates, np.array(["S"] * n)


def test_planted_edge_passes_skill_and_noise_fails():
    for edge, expect in ((True, True), (False, False)):
        x, y, dates, syms = _panel(edge=edge)
        p = R.oof_proba("logistic", x, y, dates, syms, pooled=False, spec=SPEC)
        ret = np.where(p >= 0.5, 1, -1) * (y - 0.5) * 0.01
        res = R.score_classifier("t", y, p, dates, ret, SPEC)
        assert res["skill"] is expect, res["skill_reason"]


def test_stack_forward_selection_drops_a_noise_component():
    x, y, dates, syms = _panel()
    good = R.oof_proba("logistic", x[:, :1], y, dates, syms, pooled=False, spec=SPEC)
    noise = np.random.default_rng(9).uniform(size=len(y))
    noise[np.isnan(good)] = np.nan
    _, chosen, gains = R.stack({"good": good, "noise": noise}, y, dates, syms, pooled=False, spec=SPEC, select=True)
    assert chosen[0] == "good" and gains["good"] > 0
    assert "noise" not in chosen or gains["noise"] < 0.01


def test_finalize_appends_each_trial_once_and_fails_without_dsr(tmp_path):
    x, y, dates, syms = _panel(edge=False)
    p = R.oof_proba("logistic", x, y, dates, syms, pooled=False, spec=SPEC)
    ret = np.random.default_rng(2).normal(0, 0.01, len(y))
    res = [R.score_classifier("Qa", y, p, dates, ret, SPEC), R.score_classifier("Qb", y, p, dates, -ret, SPEC)]
    led = tmp_path / "l.jsonl"
    R.finalize(res, ledger=led, sources={"S": "x"})
    assert len(trial_ledger.distinct_trials(led)) == 2 and not trial_ledger.verify(led)
    assert all(r["verdict"] == "FAIL" for r in res)
    res2 = [R.score_classifier("Qa", y, p, dates, ret, SPEC)]
    R.finalize(res2, ledger=led, sources={"S": "x"})
    assert res2[0]["ledger_appended"] is False


def test_returns_diff_complementarity_har_and_gated_stack(tmp_path):
    x, y, dates, syms = _panel()
    rng = np.random.default_rng(3)
    a, b = rng.normal(0.001, 0.01, len(y)), rng.normal(0, 0.01, len(y))
    r = R.score_returns_diff("Qr", a, b, dates, SPEC)
    assert r["status"] == "MEASURED" and r["skill"] is None
    good = R.oof_proba("logistic", x[:, :1], y, dates, syms, pooled=False, spec=SPEC)
    reg = rng.integers(0, 3, len(y)).astype(float)
    c = R.complementarity({"g": good, "h": 1 - good}, y, reg)
    assert set(c) == {"error_corr", "accuracy_by_regime_tercile", "share_only_this_right"}
    gate = np.stack([(reg == k).astype(float) for k in range(3)], axis=1)
    p, chosen, _ = R.stack({"g": good}, y, dates, syms, pooled=False, spec=SPEC, gate=gate)
    assert chosen == ["g"] and np.isfinite(p).sum() > 100
    t = pd.DataFrame(
        {
            "lrv_d": rng.normal(size=len(y)),
            "lrv_w": rng.normal(size=len(y)),
            "lrv_m": rng.normal(size=len(y)),
            "date": dates,
        }
    )
    t["y_vol1"] = 0.5 * t["lrv_d"] + rng.normal(0, 0.1, len(y))
    har = R.oof_har(t, SPEC)
    ok = np.isfinite(har)
    assert np.corrcoef(har[ok], t["y_vol1"][ok])[0, 1] > 0.9
    pos = R._costed(np.array([1.0, 1.0, -1.0]), np.array([0.01, 0.01, 0.01]), np.array(["A", "A", "A"]))
    assert np.allclose(pos, [0.01 - 1.25e-4, 0.01, -0.01 - 2.5e-4])
    assert len(R.code_sha()) == 64


def test_load_unit_reads_only_before_the_frozen_split(tmp_path):
    idx = pd.date_range("2021-01-04", "2024-08-30", freq="h", tz="UTC")
    rng = np.random.default_rng(0)
    c = 1800 * np.exp(np.cumsum(rng.normal(0, 0.001, len(idx))))
    pd.DataFrame(
        {
            "timestamp": (idx - pd.Timestamp("1970-01-01", tz="UTC")) // pd.Timedelta("1s"),
            "open": c,
            "high": c * 1.001,
            "low": c * 0.999,
            "close": c,
        }
    ).to_csv(tmp_path / "XAUUSD_H1_raw.csv", index=False)
    t, daily, h1, sha = R.load_unit("XAUUSD", tmp_path)
    assert h1.index.max() < pd.Timestamp("2024-07-10", tz="UTC") and len(sha) == 64
    assert "sma_side" in t and len(daily) > 500


def test_mirror_loader_cuts_frozen_split_and_features_are_causal(tmp_path):
    # pyarrow is an OPTIONAL research dependency (the HF OANDA mirror is parquet); it is in no
    # requirements file, the CI lock or the image. Same convention as tests/unit/test_eval_pack.py.
    pytest.importorskip("pyarrow", reason=_NO_PARQUET)
    idx = pd.date_range("2024-05-01", "2024-08-01", freq="h", tz="UTC")
    c = 2300 + np.arange(len(idx)) * 0.01
    d = tmp_path / "XAUUSD" / "60"
    d.mkdir(parents=True)
    pd.DataFrame(
        {
            "time": (idx - pd.Timestamp("1970-01-01", tz="UTC")) // pd.Timedelta("1s"),
            "open": c,
            "high": c + 1,
            "low": c - 1,
            "close": c,
            "volume": 1,
        }
    ).to_parquet(d / "a.parquet")
    bars = R.load_mirror_h1("XAUUSD", tmp_path)
    assert bars.frame.index.max() < pd.Timestamp("2024-07-10", tz="UTC") and bars.rows_dropped_frozen > 0
    daily, _ = daily_from_h1(bars)
    f = R.intraday_features(bars.frame, daily)
    h2 = bars.frame.copy()
    h2.loc[h2.index >= daily.index[20] + pd.Timedelta("1D"), "close"] *= 2
    f2 = R.intraday_features(h2, daily)
    assert np.allclose(f.iloc[:20][["h1_ret1", "h1_ret4"]], f2.iloc[:20][["h1_ret1", "h1_ret4"]], equal_nan=True)


def test_treasury_features_are_lagged_one_day(tmp_path):
    import json

    dates = pd.date_range("2020-01-01", periods=10, freq="D")
    rows = [
        {"date": str(x.date()), "tenors": json.dumps({"2y": float(i), "10y": 2.0 * i})} for i, x in enumerate(dates)
    ]
    p = tmp_path / "t.csv"
    pd.DataFrame(rows).to_csv(p, index=False)
    f = R.treasury_features(p)
    # value at day i uses yields up to day i-1 only
    assert np.isnan(f["y2_d1"].iloc[1]) and f["y2_d1"].iloc[2] == 1.0 and f["slope_d1"].iloc[3] == 1.0


def test_round3_treasury_and_cot(tmp_path):
    tdir = tmp_path / "t"
    tdir.mkdir()
    dates = pd.date_range("2020-01-01", periods=8, freq="D")
    fmt = [d.strftime("%m/%d/%Y") for d in dates]
    pd.DataFrame({"Date": fmt, "10 YR": np.arange(8.0)}).to_csv(tdir / "real_2020.csv", index=False)
    pd.DataFrame({"Date": fmt, "10 Yr": 3 * np.arange(8.0)}).to_csv(tdir / "nominal_2020.csv", index=False)
    f = R.treasury_real_features(tdir)
    assert np.isnan(f["real10_d1"].iloc[1]) and f["real10_d1"].iloc[2] == 1.0 and f["be10_d1"].iloc[2] == 2.0

    cot = pd.DataFrame(
        {
            "CFTC Contract Market Code": ["097741"] * 3,
            "As of Date in Form YYYY-MM-DD": ["2020-01-07", "2020-01-14", "2024-07-16"],
            "Open Interest (All)": [100, 100, 100],
            "Noncommercial Positions-Long (All)": [60, 70, 90],
            "Noncommercial Positions-Short (All)": [40, 40, 10],
        }
    )
    days = pd.date_range("2020-01-06", "2020-01-20", freq="D", tz="UTC")
    c = R.cot_features(cot, "USDJPY", days)
    # report as of 01-07 is unknown until 01-11; sign flipped for USDJPY
    assert c.loc["2020-01-10", "cot_missing"] == 1.0 and c.loc["2020-01-11", "cot_net"] == -0.2
    assert c.loc["2020-01-18", "cot_d1"] == pytest.approx(-0.1)


def test_round3_m1_rv_from_the_parquet_mirror(tmp_path):
    # Split from the treasury/COT test above so a missing optional pyarrow skips only this half.
    pytest.importorskip("pyarrow", reason=_NO_PARQUET)
    idx = pd.date_range("2020-01-06", periods=3 * 1440, freq="min", tz="UTC")
    d = tmp_path / "m" / "XAUUSD" / "1"
    d.mkdir(parents=True)
    px = 100 * np.exp(np.cumsum(np.random.default_rng(0).normal(0, 1e-4, len(idx))))
    pd.DataFrame({"time": (idx - pd.Timestamp("1970-01-01", tz="UTC")) // pd.Timedelta("1s"), "close": px}).to_parquet(
        d / "a.parquet"
    )
    rv = R.m1_daily_rv(tmp_path / "m", "XAUUSD", pd.date_range("2020-01-06", periods=3, freq="D", tz="UTC"))
    assert rv.notna().all() and (rv > 0).all()
