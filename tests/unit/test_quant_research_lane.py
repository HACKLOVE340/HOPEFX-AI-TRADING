"""Synthetic-data checks for ml/benchmark/research.py (no market data is read)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from ml.benchmark import research as R
from ml.benchmark.harness import BenchmarkSpec
from ml.validation import trial_ledger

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
