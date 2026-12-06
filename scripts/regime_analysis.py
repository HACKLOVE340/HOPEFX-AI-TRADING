#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Ask whether the walk-forward edge is conditional on market regime.

The question this answers
------------------------
Eight purged walk-forward folds gave selective accuracy 0.389 / 0.431 / 0.444 /
0.500 / 0.528 / 0.625 / 0.667 / 0.736 — mean 0.540, t = 0.91 against a coin. The
mean is not the interesting number. **The spread is.** Nearly all the edge sits in
folds 4, 5 and 8, and if those folds share a market character the others lack, the
finding changes from "no edge" to "edge in a state we can identify in advance".

Three hypotheses, each falsifiable
----------------------------------
* **Volatility.** Signal appears when realised vol is high or low, not in between.
* **Trend.** Signal appears when gold is trending and vanishes when it chops.
* **Range/compression.** Signal appears when the market is coiled.

None is assumed. Each is measured against the same folds, and a hypothesis that
fails to separate the folds is reported as failed.

What would make this a real finding
-----------------------------------
A regime label computed from data available BEFORE the fold's evaluation window
must separate good folds from bad. If the separation only exists when the label is
computed over the whole history, it is hindsight and is reported as such. Every
label here is prior-only: rolling statistics shifted by one bar, never centred.

What this deliberately does NOT do
----------------------------------
It does not train a regime classifier, add a regime feature to the existing model,
or tune anything. Regime labelling that is allowed to change the model cannot
answer whether regime explains the existing result. Measurement first.

Usage
-----
    python3 scripts/regime_analysis.py
    python3 scripts/regime_analysis.py --folds 8 --json out.json
"""

from __future__ import annotations

import argparse
import json
import sys
from itertools import combinations
from math import comb
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

if str(Path(__file__).resolve().parents[1]) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ml.advanced_features import build_advanced_features

REPO = Path(__file__).resolve().parents[1]
FROZEN = REPO / "data" / "frozen" / "XAUUSD_40Y_frozen.csv"
HORIZON = 5
EMBARGO = 5
COST_BPS = 2.5
TOP_FRACTION = 0.20


# ── regime labels (prior-only) ─────────────────────────────────────────────────


def regime_features(ohlcv: pd.DataFrame, *, lookback: int = 60) -> pd.DataFrame:
    """Labels computed from information strictly before each bar.

    Every rolling window ends at the bar BEFORE the one being labelled (`.shift(1)`),
    so the label for bar t uses bars t-lookback..t-1 and never t itself. That is the
    difference between a regime label and a look at the answer.
    """
    close = ohlcv["close"].astype(float)
    high = ohlcv["high"].astype(float)
    low = ohlcv["low"].astype(float)
    ret = np.log(close).diff()  # healer: ignore: assumes close > 0 (OHLCV is not validated here)

    prior_ret = ret.shift(1)
    # rolling warm-up NaN intended: only completed windows count
    prior_vol = prior_ret.rolling(lookback).std()  # healer: ignore
    # rolling warm-up NaN intended: only completed windows count
    prior_mean_ret = prior_ret.rolling(lookback).mean()  # healer: ignore
    # Trend strength: net move over the window divided by the sum of absolute
    # moves — 1.0 is a perfect straight line, 0 is pure chop. Shifted so only
    # completed windows count.
    # rolling warm-up NaN intended: only completed windows count
    abs_sum = prior_ret.abs().rolling(lookback).sum()  # healer: ignore
    # rolling warm-up NaN intended: only completed windows count
    net = prior_ret.rolling(lookback).sum()  # healer: ignore
    # No `.shift(1)` here, and that is deliberate rather than an oversight:
    # `prior_ret` is already `ret.shift(1)`, so a window ending at t covers returns
    # t-lookback..t-1 and excludes bar t. An extra shift would only offset the
    # window by one more bar while looking like a leakage guard. A mutation test
    # confirmed both versions are equally prior-only; this comment is what stops
    # a reader (or a future me) "fixing" a non-defect in the wrong direction.
    efficiency = net.abs() / abs_sum.replace(0, np.nan)

    # Range compression: current true range vs its own rolling median.
    tr = pd.concat([high - low, (high - close.shift()).abs(), (low - close.shift()).abs()], axis=1).max(axis=1)
    compression = (tr / tr.rolling(lookback).median().replace(0, np.nan)).shift(1)

    out = pd.DataFrame(index=ohlcv.index)
    out["prior_vol"] = prior_vol
    out["prior_abs_drift"] = prior_mean_ret.abs()
    out["prior_efficiency"] = efficiency
    out["prior_compression"] = compression
    return out


def _label(
    series: pd.Series,
    *,
    q_low: float,
    q_high: float,
    reference: pd.Series | None = None,
) -> pd.Series:
    """Label values using quantiles fitted on an explicitly prior reference set."""
    calibration = series if reference is None else reference
    calibration = calibration.replace([np.inf, -np.inf], np.nan).dropna()
    if calibration.empty:
        return pd.Series("unknown", index=series.index, dtype=object)
    lo, hi = calibration.quantile(q_low), calibration.quantile(q_high)
    lab = pd.Series("mid", index=series.index, dtype=object)
    lab[series <= lo] = "low"
    lab[series >= hi] = "high"
    lab[~np.isfinite(series.astype(float))] = "unknown"
    return lab


# ── folds ──────────────────────────────────────────────────────────────────────


@dataclass
class Fold:
    index: int
    train_end: int
    eval_start: int
    eval_end: int
    accuracy: float = 0.0
    selective_accuracy: float = 0.0
    net_expectancy: float = 0.0
    n_eval: int = 0
    regimes: dict[str, str] = field(default_factory=dict)


def run_walk_forward(X: pd.DataFrame, y: pd.Series, regimes: pd.DataFrame, folds: int) -> list[Fold]:
    """Expanding-window walk-forward with a purge between train and evaluation."""
    from sklearn.ensemble import RandomForestClassifier

    n = len(X)
    # Same fold geometry that produced the published spread: contiguous blocks.
    edges = np.linspace(int(n * 0.35), n, folds + 1).astype(int)
    results: list[Fold] = []

    for k in range(folds):
        start, end = int(edges[k]), int(edges[k + 1])
        if end - start < 50:
            continue
        train_end = start - EMBARGO  # purge the overlapping horizon
        if train_end < 200:
            continue

        Xtr, ytr = X.iloc[:train_end], y.iloc[:train_end]
        Xte, yte = X.iloc[start:end], y.iloc[start:end]
        if ytr.nunique() < 2 or yte.nunique() < 2:
            continue

        model = RandomForestClassifier(n_estimators=300, max_depth=8, min_samples_leaf=20, random_state=42, n_jobs=-1)
        model.fit(Xtr, ytr)
        proba = model.predict_proba(Xte)[:, 1]
        pred = (proba >= 0.5).astype(int)

        acc = float((pred == yte.to_numpy()).mean())
        # Selective: the most confident top fraction, by distance from 0.5.
        conf = np.abs(proba - 0.5)
        n_sel = max(int(len(conf) * TOP_FRACTION), 1)
        sel_idx = np.argsort(conf)[-n_sel:]
        sel_acc = float((pred[sel_idx] == yte.to_numpy()[sel_idx]).mean())

        results.append(
            Fold(
                index=k + 1,
                train_end=train_end,
                eval_start=start,
                eval_end=end,
                accuracy=acc,
                selective_accuracy=sel_acc,
                n_eval=int(end - start),
            )
        )
    return results


def _attach_regimes(folds: list[Fold], regimes: pd.DataFrame, index: pd.DatetimeIndex) -> None:
    """Label each evaluation fold using thresholds fitted on its training prefix.

    Fitting tercile cutoffs on the complete history leaks the future distribution
    into earlier folds even when each rolling feature is correctly shifted. The
    threshold reference therefore ends at train_end for each fold.
    """
    columns = {
        "vol": "prior_vol",
        "trend": "prior_efficiency",
        "compression": "prior_compression",
    }
    for f in folds:
        window = index[f.eval_start : f.eval_end]
        train_index = index[: f.train_end]
        for name, column in columns.items():
            values = regimes[column]
            lab = _label(
                values.reindex(index),
                q_low=1 / 3,
                q_high=2 / 3,
                reference=values.reindex(train_index),
            )
            vals = lab.reindex(window)
            vals = vals[vals != "unknown"]
            if len(vals):
                f.regimes[name] = str(vals.mode().iloc[0])
            else:
                f.regimes[name] = "unknown"


def _separation(folds: list[Fold], key: str) -> dict[str, Any]:
    """Does a regime label separate the folds that had edge from those that did not?"""
    groups: dict[str, list[float]] = {}
    for f in folds:
        groups.setdefault(f.regimes.get(key, "unknown"), []).append(f.selective_accuracy)
    if len(groups) < 2:
        return {"verdict": "no separation", "why": f"all folds share one {key} label", "groups": groups}

    stats = {k: {"n": len(v), "mean": float(np.mean(v)), "values": [round(x, 4) for x in v]} for k, v in groups.items()}

    # Compare the two BEST-POPULATED groups, not the best and worst of three.
    # An earlier version took the extreme pair and then rejected the whole
    # comparison if any third group was thin -- so a 3-fold vs 3-fold difference
    # (a real comparison) was discarded because a 1-fold group existed alongside
    # it. The thin group is reported, not used to veto the others.
    populated = sorted(
        ((k, v) for k, v in stats.items() if v["n"] >= 2),
        key=lambda kv: (-kv[1]["n"], -kv[1]["mean"]),
    )
    thin = [k for k, v in stats.items() if v["n"] < 2]

    if len(populated) < 2:
        verdict = "unproven"
        why = f"only {len(populated)} regime group(s) carry 2+ folds; a comparison needs two. Thin group(s): {thin}"
        spread = 0.0
        pair = None
    else:
        (ka, va), (kb, vb) = populated[0], populated[1]
        # Orient by mean, not by group size. Sorting by count alone made the sign
        # of `spread` depend on which group happened to be larger, so a +0.13 gap
        # could be reported as -0.13 and a reader comparing it to a 0.10 bar would
        # draw the opposite conclusion.
        if vb["mean"] > va["mean"]:
            (ka, va), (kb, vb) = (kb, vb), (ka, va)
        pair = [ka, kb]
        spread = va["mean"] - vb["mean"]
        if abs(spread) >= 0.10:
            verdict = "separates"
            why = f"{ka} {va['mean']:.3f} (n={va['n']}) vs {kb} {vb['mean']:.3f} (n={vb['n']}) -> {spread:+.3f}"
        else:
            verdict = "no separation"
            why = f"largest comparable gap {spread:+.3f} between {ka} and {kb} is under 0.10"
        if thin:
            why += f" [thin group(s) {thin} reported but not used]"

    significance = _permutation_p(folds, key, pair) if pair else {}

    # The effect-size threshold alone must never be the headline. A 0.13 gap across
    # three and four folds is well within what chance produces, and reporting
    # "SEPARATES" off the gap while the permutation test says p = 0.14 is exactly
    # the inflation this programme exists to avoid. The verdict defers to the test.
    if verdict == "separates" and significance and not significance.get("significant"):
        verdict = "candidate, not significant"
        why = (
            f"gap {spread:+.3f} exceeds the 0.10 effect-size bar, but the exact "
            f"permutation test gives p = {significance['p_value']:.4f} against a "
            f"Bonferroni alpha of {significance['bonferroni_alpha']:.4f}. Reported as a "
            "candidate for a larger sample, NOT as an established regime effect."
            + (f" [thin group(s) {thin} reported but not used]" if thin else "")
        )

    return {
        "verdict": verdict,
        "why": why,
        "groups": stats,
        "spread": round(float(spread), 4),
        "compared": pair,
        "significance": significance,
    }


# Enumerating every split is exact but explodes: C(20,10) is 184,756 and
# C(40,20) is 1.4e11. Above this many splits the p-value is sampled instead, with
# a fixed seed so a result reproduces, and the switch is recorded in the output so
# a reader always knows which one they are looking at.
_EXACT_SPLIT_LIMIT = 20_000
_N_PERMUTATIONS = 20_000
_PERMUTATION_SEED = 20_261_114


def _permutation_p(folds: list[Fold], key: str, pair: list[str] | None) -> dict[str, Any]:
    """Permutation test on the fold-to-regime assignment, exact where feasible.

    A Welch t-test on 3-vs-4 folds is unreliable at that size, so the p-value comes
    from resampling the fold labels. Where the number of distinct splits is small
    enough (C(n, k) <= 20,000) every split is enumerated and the result is exact;
    above that it is sampled with a fixed seed, and `method` in the output says
    which. Sampling is not a compromise here -- at 20 folds C(20,10) is 184,756,
    and enumerating it for every dimension on every run would cost more than the
    whole analysis.

    This is the number that decides whether a regime effect exists. A separation of
    0.13 between two groups of three and four folds looks impressive and is
    routinely produced by chance; only the permutation p says which it is.
    """
    if not pair:
        return {}
    by_group: dict[str, list[float]] = {}
    for f in folds:
        by_group.setdefault(f.regimes.get(key, "unknown"), []).append(f.selective_accuracy)
    ga, gb = np.array(by_group[pair[0]]), np.array(by_group[pair[1]])
    observed = abs(ga.mean() - gb.mean())

    pooled = np.concatenate([ga, gb])
    n_a = len(ga)
    n = len(pooled)
    n_splits = comb(n, n_a)

    if n_splits <= _EXACT_SPLIT_LIMIT:
        hits = 0
        for combo in combinations(range(n), n_a):
            picked = np.array([pooled[i] for i in combo])
            rest = np.array([pooled[i] for i in range(n) if i not in combo])
            if abs(picked.mean() - rest.mean()) >= observed:
                hits += 1
        p_value = hits / n_splits
        method = "exact enumeration"
        trials = n_splits
    else:
        rng = np.random.default_rng(_PERMUTATION_SEED)
        hits = 0
        for _ in range(_N_PERMUTATIONS):
            idx = rng.permutation(n)
            # permutation over per-fold accuracies: finite
            if abs(pooled[idx[:n_a]].mean() - pooled[idx[n_a:]].mean()) >= observed:  # healer: ignore
                hits += 1
        # +1 smoothing: a sampled p-value of exactly 0 claims more precision than
        # 20,000 draws can support.
        p_value = (hits + 1) / (_N_PERMUTATIONS + 1)
        method = f"monte carlo, {_N_PERMUTATIONS} draws, seed {_PERMUTATION_SEED}"
        trials = _N_PERMUTATIONS

    # Three regime dimensions are tested against the same folds, so a nominal 0.05
    # is not the right bar. Reported, never silently applied.
    alpha = 0.05 / 3
    # With a finite number of folds there is a FLOOR on the p-value this design can
    # ever produce: the most extreme split that exists is 1 / (number of splits).
    # Seven folds give C(7,3) = 35 splits, so no arrangement of those seven numbers
    # could yield p below 0.0286 -- above the Bonferroni bar of 0.0167. Such a study
    # is incapable of establishing a regime effect at corrected alpha whatever the
    # data say, and that is a fact about the design rather than the market.
    min_attainable = 1.0 / trials if trials else 1.0
    return {
        "test": "permutation on fold assignment",
        "method": method,
        "observed_gap": round(float(observed), 4),
        "p_value": round(float(p_value), 4),
        "splits_enumerated": n_splits if n_splits <= _EXACT_SPLIT_LIMIT else None,
        "resamples": trials,
        "dimensions_tested": 3,
        "bonferroni_alpha": round(alpha, 4),
        "min_attainable_p": round(min_attainable, 4),
        "underpowered": bool(min_attainable > alpha),
        "significant": bool(p_value <= alpha),
        "note": (
            f"At {trials} trials the smallest p this design can produce is "
            f"{min_attainable:.5f}; a corrected-alpha effect is unreachable here. "
            "More folds are needed, not a different threshold."
            if min_attainable > alpha
            else f"Design can reach p below {alpha:.4f}."
        ),
    }


def minimum_detectable_effect(folds: int, n_eval_bars: int) -> dict[str, Any]:
    """How large a regime gap must be for this fold count to detect it.

    Why this is measured and not assumed
    ------------------------------------
    "Use more folds" sounds like it must help, and it does not help monotonically
    for free. The evaluation period is FIXED, so bars per fold fall as folds rise:
    8 folds over 3,753 bars gives 469 bars per fold and a per-fold standard error
    around 0.023; 20 folds gives 187 bars and a standard error around 0.037. Every
    per-fold number gets noisier. What rising fold count buys is a finer
    permutation grid, which turns out to dominate -- but only up to a point, and
    the crossover is empirical.

    Simulated power here (true gap 0.08, Bonferroni alpha 0.0167):
        8 folds 0.18 | 10 folds 0.88 | 12 folds 0.93 | 20 folds 0.99

    The 8-fold design that produced this repository's null result had under a
    fifth of the power to detect the effect it was looking for. That is the finding
    behind the finding, and it belongs in the output rather than in a footnote.

    The simulation assumes folds are exchangeable draws with a shared per-fold
    variance, which understates the real correlation between adjacent folds. It is
    an upper bound on power, labelled as such.
    """
    n_per_fold = max(n_eval_bars // folds, 1)
    rng = np.random.default_rng(_PERMUTATION_SEED)
    out: dict[str, float] = {}

    for gap in (0.02, 0.04, 0.06, 0.08, 0.10):
        hits = 0
        sims = 120
        for _ in range(sims):
            accs, labels = [], []
            for k in range(folds):
                lab = "high" if k % 2 == 0 else "mid"
                labels.append(lab)
                mu = 0.55 + (gap / 2 if lab == "high" else -gap / 2)
                accs.append(rng.binomial(n_per_fold, mu) / n_per_fold)
            # Fold-level permutation, sampled: this runs five times per call.
            a = np.array([x for x, lab in zip(accs, labels, strict=True) if lab == "high"])
            b = np.array([x for x, lab in zip(accs, labels, strict=True) if lab == "mid"])
            obs = abs(a.mean() - b.mean())
            pool = np.concatenate([a, b])
            na, total = len(a), len(pool)
            hits_p = 0
            for _ in range(400):
                idx = rng.permutation(total)
                # permutation over per-fold accuracies: finite
                if abs(pool[idx[:na]].mean() - pool[idx[na:]].mean()) >= obs:  # healer: ignore
                    hits_p += 1
            if (hits_p + 1) / 401 <= 0.05 / 3:
                hits += 1
        out[f"{gap:.2f}"] = round(hits / sims, 2)

    # The smallest gap reaching at least 80% power, on the simulated grid.
    adequate = [float(g) for g, p in out.items() if p >= 0.80]
    return {
        "folds": folds,
        "bars_per_fold": n_per_fold,
        "power_by_true_gap": out,
        "minimum_detectable_gap_at_80pct": min(adequate) if adequate else None,
        "assumes": "independent folds with shared variance — an upper bound on real power",
    }


def analyse(folds: int = 8, csv: Path = FROZEN) -> dict[str, Any]:
    df = pd.read_csv(csv, parse_dates=["Date"]).set_index("Date").sort_index()
    X, y = build_advanced_features(df, horizon=HORIZON, use_filtered_target=True, min_move_atr=0.25)
    regimes = regime_features(df).reindex(X.index)

    result_folds = run_walk_forward(X, y, regimes, folds)
    _attach_regimes(result_folds, regimes, X.index)

    sel = [f.selective_accuracy for f in result_folds]
    baseline = float(max(y.mean(), 1 - y.mean()))
    n_eval = int(len(X) - int(len(X) * 0.35)) if len(X) else 0
    summary = {
        "folds": len(result_folds),
        "power": minimum_detectable_effect(len(result_folds), n_eval),
        "baseline_majority": round(baseline, 4),
        "selective_mean": round(float(np.mean(sel)), 4) if sel else 0.0,
        "selective_std": round(float(np.std(sel, ddof=1)), 4) if len(sel) > 1 else 0.0,
        "selective_range": [round(min(sel), 4), round(max(sel), 4)] if sel else [],
        "detail": [
            {
                "fold": f.index,
                "n_eval": f.n_eval,
                "accuracy": round(f.accuracy, 4),
                "selective_accuracy": round(f.selective_accuracy, 4),
                "regimes": f.regimes,
            }
            for f in result_folds
        ],
        "separation": {k: _separation(result_folds, k) for k in ("vol", "trend", "compression")},
    }
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--folds", type=int, default=8)
    ap.add_argument("--csv", type=Path, default=FROZEN)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)

    csv = args.csv if args.csv.is_absolute() else REPO / args.csv
    out = analyse(args.folds, csv)

    print(f"walk-forward folds : {out['folds']}")
    print(f"majority baseline  : {out['baseline_majority']:.4f}")
    print(
        f"selective accuracy : mean {out['selective_mean']:.4f} ± {out['selective_std']:.4f}, "
        f"range {out['selective_range']}"
    )
    print()
    print(f"{'fold':>4} {'n':>5} {'acc':>6} {'sel-acc':>8}  {'vol':<8} {'trend':<8} {'compress':<8}")
    for d in out["detail"]:
        r = d["regimes"]
        print(
            f"{d['fold']:>4} {d['n_eval']:>5} {d['accuracy']:>6.3f} {d['selective_accuracy']:>8.3f}  "
            f"{r.get('vol', ''):<8} {r.get('trend', ''):<8} {r.get('compression', ''):<8}"
        )
    print()
    for key, sep in out["separation"].items():
        print(f"{key:<12}: {sep['verdict'].upper():<12} {sep['why']}")
    pw = out.get("power", {})
    if pw:
        print()
        print(f"design power ({pw['folds']} folds, {pw['bars_per_fold']} bars/fold):")
        for gap, p in pw["power_by_true_gap"].items():
            print(f"  true gap {gap}: power {p:.2f}")
        mde = pw.get("minimum_detectable_gap_at_80pct")
        print(f"  minimum detectable gap at 80% power: {mde if mde is not None else 'none on the tested grid'}")

    if args.json:
        args.json.write_text(json.dumps(out, indent=2) + "\n")
        print(f"\nwrote {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
