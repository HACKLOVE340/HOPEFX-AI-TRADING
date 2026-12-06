"""Reproduce every pre-registered trial (PREREG.md). Research only: registers nothing.

From the worktree root, with the repository venv:

    PYTHONPATH=. python scripts/research/gold_model_2026_12_06/run_trials.py prepare
    PYTHONPATH=. python scripts/research/gold_model_2026_12_06/run_trials.py trained
    .cache/chronos-venv/bin/python scripts/research/gold_model_2026_12_06/chronos_forecast.py
    PYTHONPATH=. python scripts/research/gold_model_2026_12_06/run_trials.py chronos
    PYTHONPATH=. python scripts/research/gold_model_2026_12_06/run_trials.py summarise

A rerun must start from an EMPTY results.jsonl and an EMPTY ledger file, otherwise
trial_deflated_sharpe counts every earlier run too (N = 46 instead of 23).
Data and the Chronos venv come from fetch_data.sh (pinned revisions).

Every trial appends one start/finish pair to the gitignored experiment ledger at
<worktree>/data/lineage/experiments/runs.jsonl (entrypoint ENTRYPOINT).
"""

from __future__ import annotations

import json
import math
import platform
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gold_data as gd

from ml.experiment_tracker import DatasetRef, ExperimentStore
from ml.oos_skill import _rank_auc, oos_skill_metrics, skill_over_base_rate_check
from ml.trainers.direction import DirectionDataset, _make_model
from ml.validation.multiple_testing import holm_adjust
from ml.validation.purged_cv import assert_no_leakage
from ml.validation.trials import trial_deflated_sharpe

ROOT = gd.ROOT
WORK = ROOT / ".cache" / "gold-research"
RESULTS = HERE / "results.jsonl"
STORE = ROOT / "data" / "lineage" / "experiments" / "runs.jsonl"
ENTRYPOINT = "research/2026-12-06-gold-model/run_trials.py"  # recorded path of the 23 ledger runs; kept so a rerun counts as the same trial family
GIT_COMMIT = "db7fc2812478d7ec061a2a2313504acbaa48e96f"
N_TRIALS = 23
SEED = 42
COST = 0.0002
D1_OOS = ("2022-01-03", "2024-07-09")
H1_OOS = ("2019-01-01", "2024-07-09")
VALIDATED_FROM = "2010-01-01"
D1_ALIGN = ("21:00UTC", 1)


# ---------------------------------------------------------------- data
def oanda_h1_clean() -> tuple[pd.DataFrame, dict]:
    b = gd.load_oanda_h1()
    f = b.frame
    f = f[f.index >= pd.Timestamp(VALIDATED_FROM, tz="UTC")]
    dow, hr = f.index.dayofweek, f.index.hour
    stub = (dow == 5) | ((dow == 6) & (hr < 21))
    info = {"rows": int(len(f)), "offsession_dropped": int(stub.sum()), "duplicates_dropped": b.duplicates_dropped}
    return f[~stub], info


def oanda_d1(h1: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    d = gd.to_daily(h1, *D1_ALIGN)
    short = d["n_bars"] < 6
    return d.loc[~short, gd.COLS], int(short.sum())


H1_FEATURES = (
    "ret_1", "ret_2", "ret_4", "ret_8", "ret_24", "ret_120", "vol_24", "vol_120", "vol_ratio",
    "close_sma24", "close_sma120", "range_hl", "body", "rsi_14", "hour_sin", "hour_cos", "dow",
    "s_asia", "s_london", "s_overlap", "s_nylate",
)  # fmt: skip


def h1_features(f: pd.DataFrame) -> pd.DataFrame:
    # Warm-up rows are NaN by construction; the caller keeps only rows where every
    # feature is finite (the `ok` mask in the trial loop), so no NaN reaches a model.
    c, h, lo, o = (f[k].astype(float) for k in ("close", "high", "low", "open"))
    r = np.log(c).diff()  # healer: ignore: warm-up NaN rows are dropped by the caller's finite mask
    out = pd.DataFrame(index=f.index)
    for k in (1, 2, 4, 8, 24, 120):
        out[f"ret_{k}"] = np.log(
            c / c.shift(k)
        )  # healer: ignore: warm-up NaN rows are dropped by the caller's finite mask
    out["vol_24"] = r.rolling(24).std()  # healer: ignore: warm-up NaN rows are dropped by the caller's finite mask
    out["vol_120"] = r.rolling(120).std()  # healer: ignore: warm-up NaN rows are dropped by the caller's finite mask
    out["vol_ratio"] = out["vol_24"] / out["vol_120"]
    out["close_sma24"] = (
        c / c.rolling(24).mean() - 1
    )  # healer: ignore: warm-up NaN rows are dropped by the caller's finite mask
    out["close_sma120"] = c / c.rolling(120).mean() - 1
    out["range_hl"] = (h - lo) / c
    out["body"] = (c - o) / c
    d = c.diff()
    g, ls = d.clip(lower=0).rolling(14).mean(), (-d.clip(upper=0)).rolling(14).mean()
    out["rsi_14"] = 1 - 1 / (1 + g / ls.replace(0.0, np.nan))
    hr = f.index.hour
    out["hour_sin"], out["hour_cos"] = np.sin(2 * np.pi * hr / 24), np.cos(2 * np.pi * hr / 24)
    out["dow"] = f.index.dayofweek / 4.0
    out["s_asia"] = ((hr >= 0) & (hr <= 6)).astype(float)
    out["s_london"] = ((hr >= 7) & (hr <= 11)).astype(float)
    out["s_overlap"] = ((hr >= 12) & (hr <= 15)).astype(float)
    out["s_nylate"] = ((hr >= 16) & (hr <= 20)).astype(float)
    return out[list(H1_FEATURES)]


def make_dataset(frame: pd.DataFrame, horizon: int, kind: str) -> DirectionDataset:
    if kind == "D1":
        return DirectionDataset.from_frame(frame, horizon=horizon)
    feats = h1_features(frame)
    c = frame["close"].astype(float)
    fwd = c.shift(-horizon)
    lab = (fwd > c).astype(float)
    lab[fwd.isna()] = np.nan
    ok = feats.notna().all(axis=1) & np.isfinite(feats).all(axis=1) & lab.notna()
    import hashlib
    import io

    X, y = feats[ok].to_numpy(float), lab[ok].to_numpy(int)
    buf = io.BytesIO()
    np.save(buf, X)
    np.save(buf, y)
    return DirectionDataset(X, y, pd.DatetimeIndex(feats.index[ok]), horizon, str(frame.index.max().date()),
                            hashlib.sha256(buf.getvalue()).hexdigest())  # fmt: skip


def folds_for(index: pd.DatetimeIndex, horizon: int, embargo: int, oos: tuple[str, str]):
    lo, hi = pd.Timestamp(oos[0], tz="UTC"), pd.Timestamp(oos[1], tz="UTC") + pd.Timedelta(hours=23, minutes=59)
    pos = np.where((index >= lo) & (index <= hi))[0]
    if len(pos) == 0:
        raise ValueError("empty OOS window")
    assert np.all(np.diff(pos) == 1), "OOS rows must be contiguous"
    n = len(index)
    t1 = np.minimum(np.arange(n) + horizon, n - 1)
    out = []
    for chunk in np.array_split(pos, 5):
        a = int(chunk[0])
        train = np.arange(0, a - horizon - embargo)  # i + h + embargo < a
        assert_no_leakage(train.tolist(), chunk.tolist(), t1.tolist(), embargo_fraction=0.0)
        out.append((train, chunk))
    return out


# ---------------------------------------------------------------- scoring
def bootstrap_se(y: np.ndarray, s: np.ndarray, block: int, n_boot: int = 1000, seed: int = SEED) -> float:
    rng = np.random.default_rng(seed)
    n = len(y)
    nb = math.ceil(n / block)
    aucs = []
    for start in range(0, n_boot, 50):
        k = min(50, n_boot - start)
        st = rng.integers(0, n - block + 1, size=(k, nb))
        idx = (st[:, :, None] + np.arange(block)[None, None, :]).reshape(k, -1)[:, :n]
        aucs.append(_rank_auc(y[idx].astype(float), s[idx]))
    a = np.concatenate(aucs)
    a = a[np.isfinite(a)]
    return float(np.std(a, ddof=1))


def daily_strategy_returns(index: pd.DatetimeIndex, close: pd.Series, proba: np.ndarray, horizon: int) -> pd.Series:
    """PREREG §4: overlapping 1/h holdings, 2bp per unit turnover, summed per UTC day."""
    sig = np.where(proba >= 0.5, 1.0, -1.0)
    c = close.reindex(index).to_numpy(float)
    nxt_pos = close.index.get_indexer(index) + 1
    ok = nxt_pos < len(close)
    c_next = np.full(len(index), np.nan)
    c_next[ok] = close.to_numpy(float)[nxt_pos[ok]]
    t_next = pd.DatetimeIndex([close.index[p] if p < len(close) else pd.NaT for p in nxt_pos])
    pos = pd.Series(sig).rolling(horizon, min_periods=1).sum().to_numpy() / horizon
    dpos = np.abs(np.diff(np.concatenate([[0.0], pos])))
    pnl = pos * np.log(c_next / c) - COST * dpos
    s = pd.Series(pnl, index=t_next)[ok & np.isfinite(pnl)]
    return s.groupby(s.index.tz_convert("UTC").normalize()).sum()


def score(trial: dict, y: np.ndarray, p: np.ndarray, idx: pd.DatetimeIndex, close: pd.Series, block: int) -> dict:
    from scipy.stats import kurtosis, norm, skew

    m = oos_skill_metrics(y, p, block_len=block, n_boot=1000, seed=SEED)
    ok, why = skill_over_base_rate_check(m)
    se = bootstrap_se(y, p, block)
    z = norm.ppf(1 - 0.025 / N_TRIALS)
    corr_low = None if m["oos_auc"] is None else round(m["oos_auc"] - z * se, 4)
    ok_c, why_c = skill_over_base_rate_check({**m, "oos_auc_ci_low": corr_low})
    r = daily_strategy_returns(idx, close, p, trial["h"])
    sharpe = float(r.mean() / r.std(ddof=1)) if len(r) > 2 and r.std(ddof=1) > 0 else float("nan")
    return {
        **trial,
        **m,
        "oos_start": str(idx[0]),
        "oos_end": str(idx[-1]),
        "raw_pass": ok,
        "raw_reason": why,
        "auc_boot_se": se,
        "bonferroni_auc_low": corr_low,
        "bonferroni_pass": ok_c,
        "bonferroni_reason": why_c,
        "sharpe": sharpe,
        "sharpe_ann": sharpe * math.sqrt(252) if math.isfinite(sharpe) else float("nan"),
        "n_obs": int(len(r)),
        "skew": float(skew(r)),
        "kurtosis": float(kurtosis(r, fisher=False)),
        "strategy_total_logret": float(r.sum()),
    }


def record(res: dict, dataset_id: str, sha: str) -> None:
    store = ExperimentStore(STORE)
    rid = store.start_run(
        author="research:gold-model-2026-12-06",
        git_commit=GIT_COMMIT,
        entrypoint=ENTRYPOINT,
        datasets=[DatasetRef(dataset_id, sha)],
        feature_set_id=res["features"],
        hyperparameters={"model": res["model"], "h": res["h"], "arm": res["arm"], "family": res["family"]},
        seed=SEED,
        hardware=f"cpu x4 {platform.machine()}",
    )
    metrics = {k: float(v) for k, v in res.items() if isinstance(v, (int, float)) and not isinstance(v, bool)
               and math.isfinite(float(v))}  # fmt: skip
    metrics["raw_pass"] = float(res["raw_pass"])
    metrics["bonferroni_pass"] = float(res["bonferroni_pass"])
    store.finish_run(rid, metrics=metrics)
    res["run_id"] = rid


def emit(res: dict) -> None:
    with open(RESULTS, "a") as fh:
        fh.write(json.dumps(res, default=str) + "\n")
    print(
        f"{res['trial_id']:28s} n={res.get('oos_n')} acc={res.get('oos_accuracy')} base={res.get('oos_majority_baseline_accuracy')} "
        f"auc={res.get('oos_auc')} low={res.get('oos_auc_ci_low')} bonf_low={res.get('bonferroni_auc_low')} "
        f"raw={res.get('raw_pass')} SR_ann={res.get('sharpe_ann', float('nan')):.2f}",
        flush=True,
    )


# ---------------------------------------------------------------- stages
def series_for(arm: str):
    h1, _ = oanda_h1_clean()
    if arm == "A-ref":
        f = gd.load_reference("2020-01-01")
        return f, "committed:XAUUSD_40Y_frozen[2020,2024-07-10)", gd.frame_sha256(f)
    d1, _ = oanda_d1(h1)
    if arm == "A-prim20":
        f = d1[d1.index >= pd.Timestamp("2020-01-01", tz="UTC")]
    elif arm == "A-primlong":
        f = d1
    elif arm == "B":
        f = h1
    else:
        raise KeyError(arm)
    return f, f"hf:{gd.SOURCES['oanda'][0]}@{gd.SOURCES['oanda'][1][:12]}:{arm}", gd.frame_sha256(f)


def stage_trained() -> None:
    plan = [
        ("A", arm, "D1", h, m)
        for arm in ("A-ref", "A-prim20", "A-primlong")
        for h in (1, 5)
        for m in ("hgb", "logistic")
    ]
    plan += [("B", "B", "H1", h, m) for h in (1, 4, 24) for m in ("hgb", "logistic")]
    cache = {}
    for fam, arm, kind, h, model in plan:
        tid = f"{arm}/{kind}/h{h}/{model}"
        t0 = time.time()
        trial = {"trial_id": tid, "family": fam, "arm": arm, "kind": kind, "h": h, "model": model,
                 "features": "direction.FEATURE_NAMES" if kind == "D1" else "h1_v1"}  # fmt: skip
        try:
            if arm not in cache:
                cache[arm] = series_for(arm)
            frame, did, sha = cache[arm]
            ds = make_dataset(frame, h, kind)
            emb = 5 if kind == "D1" else 24
            folds = folds_for(ds.index, h, emb, D1_OOS if kind == "D1" else H1_OOS)
            ys, ps, ix = [], [], []
            for tr, te in folds:
                mdl = _make_model(model, SEED)
                mdl.fit(ds.X[tr], ds.y[tr])
                ps.append(mdl.predict_proba(ds.X[te])[:, 1])
                ys.append(ds.y[te])
                ix.append(ds.index[te])
            y, p, idx = np.concatenate(ys), np.concatenate(ps), ix[0].append(ix[1:])
            block = max(5, h) if kind == "D1" else max(24, h)
            res = score(trial, y, p, idx, frame["close"].astype(float), block)
            res.update(dataset_id=did, dataset_sha256=sha, label_sha256=ds.content_sha256,
                       train_rows_first_fold=int(len(folds[0][0])), seconds=round(time.time() - t0, 1))  # fmt: skip
            record(res, did, sha)
        except Exception as e:
            res = {**trial, "status": "UNMEASURED", "error": f"{type(e).__name__}: {e}"}
        emit(res)


def stage_prepare() -> None:
    """Write the series and OOS origins the Chronos script forecasts from."""
    WORK.mkdir(parents=True, exist_ok=True)
    for arm, kind, oos, hmax in (("A-primlong", "D1", D1_OOS, 5), ("B", "H1", H1_OOS, 24)):
        frame, did, sha = series_for(arm)
        lo = pd.Timestamp(oos[0], tz="UTC")
        hi = pd.Timestamp(oos[1], tz="UTC") + pd.Timedelta(hours=23, minutes=59)
        idx = frame.index
        origins = np.where((idx >= lo) & (idx <= hi))[0]
        np.savez(WORK / f"chronos_input_{kind}.npz", close=frame["close"].to_numpy(float),
                 time=idx.asi8, origins=origins, hmax=hmax)  # fmt: skip
        print(kind, len(frame), "origins", len(origins), did, sha[:12])


def pup_from_quantiles(q: np.ndarray, x: np.ndarray) -> np.ndarray:
    levels = np.arange(1, 10) / 10.0
    q = np.sort(q, axis=1)
    out = np.empty(len(x))
    for i in range(len(x)):
        if x[i] <= q[i, 0]:
            f = 0.05
        elif x[i] >= q[i, -1]:
            f = 0.95
        else:
            f = float(np.interp(x[i], q[i], levels))
        out[i] = 1 - f
    return out


def stage_chronos() -> None:
    for kind, arm, hs in (("D1", "A-primlong", (1, 5)), ("H1", "B", (1, 4, 24))):
        frame, did, sha = series_for(arm)
        path = WORK / f"chronos_output_{kind}.npz"
        for h in hs:
            tid = f"C/{kind}/h{h}/chronos-bolt"
            trial = {"trial_id": tid, "family": "C", "arm": f"C-{arm}", "kind": kind, "h": h, "model": "chronos-bolt",
                     "features": "close-context-512"}  # fmt: skip
            try:
                z = np.load(path, allow_pickle=False)
                origins, qs = z["origins"], z["quantiles"]  # (n, H, 9)
                meta = json.loads(str(z["meta"]))
                c = frame["close"].to_numpy(float)
                keep = origins + h < len(c)
                o = origins[keep]
                y = (c[o + h] > c[o]).astype(int)
                p = pup_from_quantiles(qs[keep, h - 1, :], c[o])
                idx = frame.index[o]
                block = max(5, h) if kind == "D1" else max(24, h)
                res = score(trial, y, p, idx, frame["close"].astype(float), block)
                res.update(dataset_id=did, dataset_sha256=sha, chronos=meta)
                record(res, did, sha)
            except Exception as e:
                res = {**trial, "status": "UNMEASURED", "error": f"{type(e).__name__}: {e}"}
            emit(res)


def stage_summarise() -> None:
    rows = [json.loads(line) for line in RESULTS.read_text().splitlines() if line.strip()]
    latest = {}
    for r in rows:
        latest[r["trial_id"]] = r
    trials = list(latest.values())
    pv = [r.get("oos_p_value_vs_majority") for r in trials]
    adj = holm_adjust(pv + [None] * max(0, N_TRIALS - len(pv)))
    for r, a in zip(trials, adj, strict=False):
        r["holm_p"] = a
        r["passes_stat_corrections_1_to_3"] = bool(r.get("raw_pass") and r.get("bonferroni_pass") and a < 0.05)
    dsr = trial_deflated_sharpe(ExperimentStore(STORE), entrypoint=ENTRYPOINT)
    dsr_ok = (not hasattr(dsr, "value")) and hasattr(dsr, "dsr") and dsr.dsr > 0.95
    for r in trials:  # PREREG section 4: all four criteria; criterion 4 is the DSR of the best trial
        r["dsr_criterion_4_pass"] = bool(dsr_ok)
        r["passes_after_correction"] = bool(r["passes_stat_corrections_1_to_3"] and dsr_ok)
    summary = {
        "n_trials_declared": N_TRIALS,
        "n_trials_reported": len(trials),
        "dsr": dsr.__dict__ if hasattr(dsr, "__dict__") else str(dsr),
        "trials": trials,
    }
    (HERE / "summary.json").write_text(json.dumps(summary, indent=1, default=str))
    for r in trials:
        print(r["trial_id"], r.get("raw_pass"), r.get("bonferroni_pass"), round(r.get("holm_p", 1), 4),
              r.get("passes_stat_corrections_1_to_3"), r.get("passes_after_correction"))  # fmt: skip
    print("DSR:", summary["dsr"])


if __name__ == "__main__":
    np.seterr(all="ignore")
    {"prepare": stage_prepare, "trained": stage_trained, "chronos": stage_chronos, "summarise": stage_summarise}[
        sys.argv[1]
    ]()
