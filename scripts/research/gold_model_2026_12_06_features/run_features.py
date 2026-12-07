"""Feature-library / cross-asset / macro trials for the gold direction model (PREREG.md).

Research only: registers, promotes and approves nothing. From the worktree root:

    PYTHONPATH=. python scripts/research/gold_model_2026_12_06_features/run_features.py selfcheck
    PYTHONPATH=. python scripts/research/gold_model_2026_12_06_features/run_features.py trained
    PYTHONPATH=. python scripts/research/gold_model_2026_12_06_features/run_features.py summarise

`selfcheck` runs the leakage checks PREREG §2/§3 require BEFORE scoring (prefix test of the
library on the OANDA frame, perturbation test of every exogenous feature) and writes
`selfcheck.json`; `trained` refuses to run unless it passed. A rerun must start from an empty
results.jsonl and empty ledgers (see `reset`), otherwise the trial counts double.
Needs the OANDA files from ../gold_model_2026_12_06/fetch_data.sh (bunqi only).
"""

from __future__ import annotations

import json
import logging
import math
import platform
import shutil
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
PREV = HERE.parent / "gold_model_2026_12_06"
sys.path.insert(0, str(PREV))
sys.path.insert(0, str(HERE.parents[1]))  # scripts/ for measure_component_skill
import gold_data as gd
import run_trials as rt

from ml.benchmark.data import FROZEN_TEST_START_TS
from ml.experiment_tracker import DatasetRef, ExperimentStore
from ml.oos_skill import _rank_auc, oos_skill_metrics, skill_over_base_rate_check
from ml.trainers.direction import _make_model, build_features, build_labels
from ml.validation.multiple_testing import holm_adjust
from ml.validation.trials import trial_deflated_sharpe

ROOT = gd.ROOT
WORK = ROOT / ".cache" / "gold-features"
RESULTS = HERE / "results.jsonl"
LEDGER_DIR = ROOT / "data" / "lineage" / "experiments"
STORE_NEW = LEDGER_DIR / "runs_features.jsonl"
STORE_CUM = LEDGER_DIR / "runs_cumulative.jsonl"
ENTRY_NEW = "research/gold_model_2026_12_06_features/run_features.py"
ENTRY_OLD = rt.ENTRYPOINT  # the previous study's family, for the cumulative N
GIT_COMMIT = "691eeb5f2735b4846daa737067b2766bd68aa980"
N_THIS, N_PREV = 22, 23
N_CUM = N_THIS + N_PREV
SEED = 42
EMBARGO = 5
OOS = {"L": ("2015-01-02", "2024-07-09"), "C": ("2022-01-03", "2024-07-09")}
TOL_DAYS = 3
K_SEL = 30
MULTI = ROOT / "data" / "real" / "multi"
MACRO = HERE / "macro_raw"
CUT = FROZEN_TEST_START_TS.tz_convert(None)

warnings.filterwarnings("ignore")
logging.disable(logging.WARNING)


# ------------------------------------------------------------------ gold
def gold(arm: str) -> tuple[pd.DataFrame, str, str]:
    if arm == "L":
        h1, _ = rt.oanda_h1_clean()
        f, _ = rt.oanda_d1(h1)
        did = f"hf:{gd.SOURCES['oanda'][0]}@{gd.SOURCES['oanda'][1][:12]}:D1-2010"
    else:
        f = gd.load_reference("2020-01-01")
        did = "committed:XAUUSD_40Y_frozen[2020,2024-07-10)"
    assert f.index.max() < FROZEN_TEST_START_TS
    return f, did, gd.frame_sha256(f)


def gold_dates(f: pd.DataFrame) -> np.ndarray:
    return f.index.tz_convert(None).normalize().to_numpy("datetime64[D]")


# ------------------------------------------------------------------ exogenous raw (data only)
def _read(path: Path, col: str, date_col: str) -> pd.Series:
    df = pd.read_csv(path, dtype=str)
    d = pd.to_datetime(df[date_col], errors="coerce")
    v = pd.to_numeric(df[col].replace(".", np.nan), errors="coerce")
    s = pd.Series(v.to_numpy(float), index=d).dropna()
    s = s[s.index.notna()]
    s = s[~s.index.duplicated(keep="last")].sort_index()
    return s[s.index < CUT]  # sealed window: cut immediately after parsing


def raw_exo() -> dict[str, pd.Series]:
    r = {
        "EURUSD": _read(MULTI / "EUR_USD.csv", "DEXUSEU", "observation_date"),
        "USDJPY": _read(MULTI / "USD_JPY.csv", "DEXJPUS", "observation_date"),
        "USDCHF": _read(MULTI / "USD_CHF.csv", "DEXSZUS", "observation_date"),
        "XAG": _read(MULTI / "XAG_USD.csv", "silver_usd", "date"),
        "BTC": _read(MULTI / "BTC_USD.csv", "close", "date"),
    }
    for sid in ("DFII10", "DGS10", "DGS2", "T10YIE", "DTWEXBGS", "CPIAUCNS"):
        r[sid] = _read(MACRO / f"{sid}.csv", sid, "observation_date")
    r = {k: v[v > 0] if k in ("EURUSD", "USDJPY", "USDCHF", "XAG", "BTC", "DTWEXBGS", "CPIAUCNS") else v
         for k, v in r.items()}  # fmt: skip
    return r


def cpi_availability(month_starts: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Month M is available on last day of M + 20 days (PREREG §2); Sep-2013 on 2013-10-30."""
    avail = month_starts + pd.offsets.MonthEnd(0) + pd.Timedelta(days=20)
    over = {pd.Timestamp("2013-09-01"): pd.Timestamp("2013-10-30")}
    return pd.DatetimeIndex([max(a, over.get(m, a)) for m, a in zip(month_starts, avail, strict=True)])


# ------------------------------------------------------------------ alignment
def align(s: pd.Series, gdates: np.ndarray, tol: int = TOL_DAYS) -> np.ndarray:
    """Value of the last observation dated strictly before the gold date, within `tol` days."""
    s = s.dropna()
    ed = s.index.to_numpy("datetime64[D]")
    pos = np.searchsorted(ed, gdates, side="left") - 1
    out = np.full(len(gdates), np.nan)
    ok = pos >= 0
    ok[ok] &= ed[pos[ok]] >= gdates[ok] - np.timedelta64(tol, "D")
    out[ok] = s.to_numpy(float)[pos[ok]]
    return out


def align_step(values: pd.Series, avail: pd.DatetimeIndex, gdates: np.ndarray) -> np.ndarray:
    """Step feature: latest value whose availability date is strictly < gold date (PREREG §2 amendment A1)."""
    ad = avail.to_numpy("datetime64[D]")
    order = np.argsort(ad, kind="stable")
    ad, v = ad[order], values.to_numpy(float)[order]
    pos = np.searchsorted(ad, gdates, side="left") - 1
    out = np.full(len(gdates), np.nan)
    out[pos >= 0] = v[pos[pos >= 0]]
    return out


def exo_features(f: pd.DataFrame, r: dict[str, pd.Series]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(XA, MAC) feature frames on the gold index. Everything is causal by construction (§2)."""
    g = gold_dates(f)
    idx = f.index
    xa, mac = pd.DataFrame(index=idx), pd.DataFrame(index=idx)
    # dollar proxy
    lr = pd.concat({k: np.log(r[k]).diff() for k in ("EURUSD", "USDJPY", "USDCHF")}, axis=1)
    proxy = ((-lr["EURUSD"] + lr["USDJPY"] + lr["USDCHF"]) / 3.0).dropna()
    for k in (1, 5, 20):
        xa[f"usd_proxy_ret_{k}"] = align(proxy.rolling(k).sum(), g)
    ls = np.log(r["XAG"])
    for k in (1, 5, 20):
        xa[f"xag_ret_{k}"] = align(ls.diff(k), g)
    gclose_prev = f["close"].astype(float).shift(1).to_numpy()  # previous gold row, known at t
    ratio = pd.Series(
        np.log(gclose_prev / align(r["XAG"], g)), index=idx
    )  # healer: ignore: one-off research script, not imported by production
    xa["gold_silver_ratio_z60"] = (
        ratio - ratio.rolling(60, min_periods=45).mean()
    ) / ratio.rolling(  # healer: ignore: one-off research script, not imported by production
        60, min_periods=45
    ).std()  # healer: ignore: one-off research script, not imported by production
    lb = np.log(r["BTC"])  # healer: ignore: one-off research script, not imported by production
    for k in (1, 5):
        xa[f"btc_ret_{k}"] = align(lb.diff(k), g)
    grp = pd.Series(
        np.log(f["close"].astype(float)).diff().shift(1).to_numpy(), index=idx
    )  # gold return of row t-1  # healer: ignore: one-off research script, not imported by production
    for name, one in (("usd", xa["usd_proxy_ret_1"]), ("xag", xa["xag_ret_1"]), ("btc", xa["btc_ret_1"])):
        for w in (20, 60):
            xa[f"corr_{name}_{w}"] = grp.rolling(w, min_periods=int(w * 0.75)).corr(one)
        xa[f"corr_{name}_20_chg20"] = xa[f"corr_{name}_20"] - xa[f"corr_{name}_20"].shift(20)
    # macro
    for sid, ks in (("DFII10", (1, 5, 20)), ("DGS10", (1, 5, 20)), ("T10YIE", (1, 5))):
        for k in ks:
            mac[f"{sid.lower()}_chg_{k}"] = align(r[sid].diff(k), g)
    slope = (r["DGS10"] - r["DGS2"]).dropna()
    mac["slope_2s10s"] = align(slope, g)
    mac["slope_2s10s_chg_5"] = align(slope.diff(5), g)
    ld = np.log(r["DTWEXBGS"])
    for k in (1, 5, 20):
        mac[f"broad_usd_ret_{k}"] = align(ld.diff(k), g)
    cpi = r["CPIAUCNS"]
    cpi = cpi[cpi.index.day == 1]
    full = cpi.reindex(pd.date_range(cpi.index.min(), cpi.index.max(), freq="MS"))
    yoy = full / full.shift(12) - 1.0
    chg = yoy.diff()
    av = cpi_availability(full.index)
    mac["cpi_yoy"] = align_step(yoy, av, g)
    mac["cpi_yoy_chg"] = align_step(chg, av, g)
    return xa, mac


# ------------------------------------------------------------------ library and peers
def library(f: pd.DataFrame, exclude: set[str]) -> pd.DataFrame:
    from ml.features_extended import build_extended_features
    from ml.mtf_features import build_mtf_features

    X, _ = build_extended_features(f, horizon=1, use_filtered_target=False, drop_unlabelled=False, min_move_atr=0.0)
    d = f.reset_index()
    d = d.rename(columns={d.columns[0]: "Date"})
    d["Date"] = d["Date"].dt.tz_convert(None)
    m = build_mtf_features(d)
    m.index = pd.DatetimeIndex(m["Date"]).tz_localize("UTC")
    m = m.drop(columns=["Date", "open", "high", "low", "close", "volume"], errors="ignore")
    m = m.select_dtypes("number")
    out = pd.concat([X.reindex(f.index), m.reindex(f.index)], axis=1)
    out = out.loc[:, ~out.columns.duplicated()]
    return out.drop(columns=[c for c in out.columns if c in exclude]).astype(float)


def prefix_failures(f: pd.DataFrame, cuts: int = 12) -> dict[str, int]:
    full = library(f, set())
    bad: dict[str, int] = {}
    for c in np.linspace(400, len(f) - 30, cuts).astype(int):
        p = library(f.iloc[: c + 1], set())
        t = f.index[c]
        a, b = p.loc[t], full.loc[t, p.columns]
        diff = ((a - b).abs() > 1e-9 * (1 + b.abs())) | (a.isna() != b.isna())
        for col in diff[diff].index:
            bad[col] = bad.get(col, 0) + 1
    return bad


def peers(f: pd.DataFrame, arm: str) -> pd.DataFrame:
    path = WORK / f"peers_{arm}.parquet"
    if path.exists():
        p = pd.read_parquet(path)
        if len(p) == len(f) and (p.index == f.index).all():
            return p
    import measure_component_skill as mcs

    df = f[["open", "high", "low", "close", "volume"]].astype(float)
    idx = list(range(60, len(df)))
    out = pd.DataFrame(index=f.index)
    for name, (cls, mode) in mcs._strategies().items():
        vals, errors = mcs._series_for(cls, mode, df, idx)
        col = np.full(len(df), np.nan)
        col[idx] = vals
        out[f"peer_{name}"] = col
        print(f"  peer {name}: errors={errors} view={np.nanmean(np.array(vals) != 0.5):.2f}", flush=True)
    WORK.mkdir(parents=True, exist_ok=True)
    out.to_parquet(path)
    return out


# ------------------------------------------------------------------ selfcheck
def stage_selfcheck() -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    report: dict = {}
    fL, _, _ = gold("L")
    t0 = time.time()
    report["prefix_failures_oanda"] = prefix_failures(fL)
    report["prefix_seconds"] = round(time.time() - t0, 1)
    print("prefix failures (OANDA D1):", report["prefix_failures_oanda"], flush=True)
    r = raw_exo()
    report["raw_ranges"] = {k: [str(v.index.min().date()), str(v.index.max().date()), len(v)] for k, v in r.items()}
    rng = np.random.default_rng(SEED)
    fails = []
    for arm in ("L", "C"):
        f, _, _ = gold(arm)
        xa0, mac0 = exo_features(f, r)
        base = pd.concat([xa0, mac0], axis=1)
        rows = rng.choice(np.arange(100, len(f)), size=15, replace=False)
        for i in rows:
            t = gold_dates(f)[i]
            pert = {}
            for k, s_orig in r.items():
                s = s_orig.copy()
                if k == "CPIAUCNS":
                    av = cpi_availability(s.index).to_numpy("datetime64[D]")
                    hit = av >= t
                else:
                    hit = s.index.to_numpy("datetime64[D]") >= t
                s[hit] = s[hit] * rng.uniform(0.5, 1.5, size=int(hit.sum())) + rng.normal(0, 1, int(hit.sum()))
                pert[k] = s.abs() if k in ("EURUSD", "USDJPY", "USDCHF", "XAG", "BTC", "DTWEXBGS", "CPIAUCNS") else s
            xa1, mac1 = exo_features(f, pert)
            a = base.iloc[i].to_numpy(float)
            b = pd.concat([xa1, mac1], axis=1).iloc[i].to_numpy(float)
            same = np.array_equal(np.isnan(a), np.isnan(b)) and np.allclose(
                a[~np.isnan(a)], b[~np.isnan(b)], rtol=0, atol=0
            )
            if not same:
                fails.append([arm, str(t)])
        # sanity: perturbing data dated BEFORE t must change something (the test can fail)
        i = int(rows[0])
        t = gold_dates(f)[i]
        pert = {
            k: (s.where(s.index.to_numpy("datetime64[D]") >= t - np.timedelta64(5, "D"), s * 1.3)) for k, s in r.items()
        }
        xa1, mac1 = exo_features(f, pert)
        report[f"positive_control_changes_{arm}"] = bool(not np.allclose(
            base.iloc[i].fillna(0).to_numpy(float), pd.concat([xa1, mac1], axis=1).iloc[i].fillna(0).to_numpy(float)))  # fmt: skip
        nn = base.notna().mean().round(3).to_dict()
        report[f"exo_nonnull_share_{arm}"] = nn
    report["perturbation_failures"] = fails
    report["passed"] = (not fails) and report["positive_control_changes_L"] and report["positive_control_changes_C"]
    (HERE / "selfcheck.json").write_text(json.dumps(report, indent=1, default=str))
    print("perturbation failures:", fails, "passed:", report["passed"])


# ------------------------------------------------------------------ datasets
def build_arm(arm: str) -> dict:
    sc = json.loads((HERE / "selfcheck.json").read_text())
    if not sc.get("passed"):
        raise SystemExit("selfcheck did not pass; refusing to score")
    f, did, sha = gold(arm)
    g0 = build_features(f)
    xa, mac = exo_features(f, raw_exo())
    out = {"frame": f, "did": did, "sha": sha, "G0": g0, "XA": xa, "MAC": mac}
    if arm == "L":
        # every MTF-5 column derives from the full-sample rank at ml/mtf_features.py:318 (PREREG A2)
        mtf5 = {f"mtf_{p}_{c}" for p in ("w", "m") for c in ("atr_pct", "high_vol", "low_vol", "vol_z20")}
        excl = set(sc["prefix_failures_oanda"]) | mtf5
        lib = library(f, excl)
        lib = lib.drop(columns=[c for c in lib.columns if c in g0.columns])
        out["LIB"] = lib
        out["PEER"] = peers(f, arm)
        out["lib_excluded"] = sorted(excl)
    return out


GROUPS = {
    "G0": ("G0",),
    "LIB": ("G0", "LIB"),
    "G0+XA": ("G0", "XA"),
    "G0+MAC": ("G0", "MAC"),
    "G0+XA+MAC": ("G0", "XA", "MAC"),
    "G0+PEER": ("G0", "PEER"),
    "ALL": ("G0", "LIB", "XA", "MAC", "PEER"),
}

PLAN = (
    [("L", "G0", "hgb", False, h) for h in (1, 5)]
    + [("L", "LIB", "hgb", False, h) for h in (1, 5)]
    + [("L", "LIB", "logistic", False, h) for h in (1, 5)]
    + [("L", "LIB", "hgb", True, h) for h in (1, 5)]
    + [("L", "G0+XA", "hgb", False, h) for h in (1, 5)]
    + [("L", "G0+MAC", "hgb", False, h) for h in (1, 5)]
    + [("L", "G0+XA+MAC", "hgb", False, h) for h in (1, 5)]
    + [("L", "G0+PEER", "hgb", False, h) for h in (1, 5)]
    + [("L", "ALL", "hgb", True, h) for h in (1, 5)]
    + [("C", "G0", "hgb", False, h) for h in (1, 5)]
    + [("C", "G0+XA+MAC", "hgb", False, h) for h in (1, 5)]
)
assert len(PLAN) == N_THIS


def fit_predict(X: np.ndarray, y: np.ndarray, tr: np.ndarray, te: np.ndarray, model: str, sel: bool) -> np.ndarray:
    Xtr, Xte = X[tr], X[te]
    keep = np.array([np.nanstd(Xtr[:, j]) > 0 if np.isfinite(Xtr[:, j]).any() else False for j in range(X.shape[1])])
    Xtr, Xte = Xtr[:, keep], Xte[:, keep]
    if sel:
        from sklearn.feature_selection import mutual_info_classif

        med = np.nanmedian(Xtr, axis=0)
        Ximp = np.where(np.isnan(Xtr), med, Xtr)
        mi = mutual_info_classif(Ximp, y[tr], random_state=SEED)
        top = np.argsort(-mi, kind="stable")[:K_SEL]
        Xtr, Xte = Xtr[:, top], Xte[:, top]
    if model == "logistic":
        med = np.nanmedian(Xtr, axis=0)
        Xtr = np.where(np.isnan(Xtr), med, Xtr)
        Xte = np.where(np.isnan(Xte), med, Xte)
    m = _make_model(model, SEED)
    m.fit(Xtr, y[tr])
    return m.predict_proba(Xte)[:, 1]


def bonf_low(m: dict, se: float, n: int) -> tuple[float | None, bool, str]:
    from scipy.stats import norm

    z = norm.ppf(1 - 0.025 / n)
    low = None if m["oos_auc"] is None else round(m["oos_auc"] - z * se, 4)
    ok, why = skill_over_base_rate_check({**m, "oos_auc_ci_low": low})
    return low, ok, why


def paired_auc_diff(y, p, p0, block, n_boot=1000, seed=SEED):
    """Paired moving-block bootstrap of AUC(p) - AUC(p0): same resampled rows for both (PREREG §6)."""
    rng = np.random.default_rng(seed)
    n = len(y)
    nb = math.ceil(n / block)
    st = rng.integers(0, n - block + 1, size=(n_boot, nb))
    idx = (st[:, :, None] + np.arange(block)[None, None, :]).reshape(n_boot, -1)[:, :n]
    yb = y[idx].astype(float)
    d = _rank_auc(yb, p[idx]) - _rank_auc(yb, p0[idx])
    d = d[np.isfinite(d)]
    point = float(
        _rank_auc(y[None, :].astype(float), p[None, :])[0] - _rank_auc(y[None, :].astype(float), p0[None, :])[0]
    )
    return point, float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))


def record(res: dict) -> None:
    for path, entry in ((STORE_NEW, ENTRY_NEW), (STORE_CUM, ENTRY_OLD)):
        store = ExperimentStore(path)
        rid = store.start_run(
            author="research:gold-features-2026-12-06",
            git_commit=GIT_COMMIT,
            entrypoint=entry,
            datasets=[DatasetRef(res["dataset_id"], res["dataset_sha256"])],
            feature_set_id=f"gold-features:{res['group']}{'+SEL' if res['sel'] else ''}",
            hyperparameters={
                "model": res["model"],
                "h": res["h"],
                "arm": res["arm"],
                "group": res["group"],
                "sel": res["sel"],
                "study": "features-2026-12-06",
            },
            seed=SEED,
            hardware=f"cpu x4 {platform.machine()}",
        )
        metrics = {k: float(v) for k, v in res.items() if isinstance(v, (int, float)) and not isinstance(v, bool)
                   and math.isfinite(float(v))}  # fmt: skip
        store.finish_run(rid, metrics=metrics)
        res[f"run_id_{'new' if path == STORE_NEW else 'cum'}"] = rid


def stage_trained() -> None:
    LEDGER_DIR.mkdir(parents=True, exist_ok=True)
    if not STORE_CUM.exists():
        shutil.copyfile(PREV / "experiment_ledger_runs.jsonl", STORE_CUM)
    cache: dict = {}
    base_preds: dict = {}
    for arm, group, model, sel, h in PLAN:
        tid = f"{arm}/{group}{'+SEL' if sel else ''}/{model}/h{h}"
        trial = {"trial_id": tid, "arm": arm, "group": group, "model": model, "sel": sel, "h": h}
        t0 = time.time()
        try:
            if arm not in cache:
                cache[arm] = build_arm(arm)
            A = cache[arm]
            f = A["frame"]
            lab = build_labels(f, h)
            rows_ok = A["G0"].notna().all(axis=1) & np.isfinite(A["G0"]).all(axis=1) & lab.notna()
            Xdf = pd.concat([A[k] for k in GROUPS[group]], axis=1)[rows_ok]
            X = Xdf.to_numpy(float)
            X[~np.isfinite(X)] = np.nan
            y = lab[rows_ok].to_numpy(int)
            index = Xdf.index
            folds = rt.folds_for(index, h, EMBARGO, OOS[arm])
            ys, ps, ix = [], [], []
            for tr, te in folds:
                ps.append(fit_predict(X, y, tr, te, model, sel))
                ys.append(y[te])
                ix.append(index[te])
            yy, pp, idx = np.concatenate(ys), np.concatenate(ps), ix[0].append(ix[1:])
            block = max(5, h)
            m = oos_skill_metrics(yy, pp, block_len=block, n_boot=1000, seed=SEED)
            ok, why = skill_over_base_rate_check(m)
            se = rt.bootstrap_se(yy, pp, block)
            lo_this, ok_this, _ = bonf_low(m, se, N_THIS)
            lo_cum, ok_cum, why_cum = bonf_low(m, se, N_CUM)
            r = rt.daily_strategy_returns(idx, f["close"].astype(float), pp, h)
            from scipy.stats import kurtosis, skew

            sharpe = float(r.mean() / r.std(ddof=1))
            res = {**trial, **m, "oos_start": str(idx[0].date()), "oos_end": str(idx[-1].date()),
                   "n_features": int(X.shape[1]), "train_rows_first_fold": int(len(folds[0][0])),
                   "raw_pass": ok, "raw_reason": why, "auc_boot_se": se,
                   "bonf_auc_low_N22": lo_this, "bonf_pass_N22": ok_this,
                   "bonf_auc_low_N45": lo_cum, "bonf_pass_N45": ok_cum, "bonf_reason_N45": why_cum,
                   "sharpe": sharpe, "sharpe_ann": sharpe * math.sqrt(252), "n_obs": int(len(r)),
                   "skew": float(skew(r)), "kurtosis": float(kurtosis(r, fisher=False)),
                   "strategy_total_logret": float(r.sum()), "dataset_id": A["did"], "dataset_sha256": A["sha"],
                   "exo_nan_share_oos": float(np.isnan(X[np.concatenate([te for _, te in folds])]).mean())}  # fmt: skip
            key = (arm, h)
            if group == "G0":
                base_preds[key] = (idx, pp)
            elif key in base_preds:
                bidx, bp = base_preds[key]
                assert bidx.equals(idx), "paired contrast needs identical OOS rows"
                d, lo, hi = paired_auc_diff(yy, pp, bp, block)
                res.update(auc_minus_G0=round(d, 4), auc_minus_G0_lo=round(lo, 4), auc_minus_G0_hi=round(hi, 4))
            np.savez(WORK / f"pred_{tid.replace('/', '_')}.npz", y=yy, p=pp, t=idx.asi8)
            res["seconds"] = round(time.time() - t0, 1)
            record(res)
        except Exception as e:  # reported, never dropped
            import traceback

            traceback.print_exc()
            res = {**trial, "status": "UNMEASURED", "error": f"{type(e).__name__}: {e}"}
        with open(RESULTS, "a") as fh:
            fh.write(json.dumps(res, default=str) + "\n")
        print(f"{tid:32s} n={res.get('oos_n')} acc={res.get('oos_accuracy')} base={res.get('oos_majority_baseline_accuracy')} "
              f"auc={res.get('oos_auc')} low={res.get('oos_auc_ci_low')} raw={res.get('raw_pass')} "
              f"dG0={res.get('auc_minus_G0')} [{res.get('auc_minus_G0_lo')},{res.get('auc_minus_G0_hi')}] "
              f"SR={res.get('sharpe_ann', float('nan')):.2f} {res.get('seconds')}s", flush=True)  # fmt: skip


def stage_summarise() -> None:
    rows = [json.loads(x) for x in RESULTS.read_text().splitlines() if x.strip()]
    latest = {r["trial_id"]: r for r in rows}
    trials = list(latest.values())
    prev = [json.loads(x) for x in (PREV / "results.jsonl").read_text().splitlines() if x.strip()]
    pv_new = [r.get("oos_p_value_vs_majority") for r in trials]
    pv_old = [r.get("oos_p_value_vs_majority") for r in prev]
    holm22 = holm_adjust(pv_new + [None] * max(0, N_THIS - len(pv_new)))
    holm45 = holm_adjust(pv_old + pv_new + [None] * max(0, N_CUM - len(pv_old) - len(pv_new)))[len(pv_old) :]
    dsr_new = trial_deflated_sharpe(ExperimentStore(STORE_NEW), entrypoint=ENTRY_NEW)
    dsr_cum = trial_deflated_sharpe(ExperimentStore(STORE_CUM), entrypoint=ENTRY_OLD)
    ok_new = hasattr(dsr_new, "dsr") and dsr_new.dsr > 0.95
    ok_cum = hasattr(dsr_cum, "dsr") and dsr_cum.dsr > 0.95
    for r, a22, a45 in zip(trials, holm22, holm45, strict=False):
        r["holm_p_N22"], r["holm_p_N45"] = a22, a45
        r["passes_1_to_3_N22"] = bool(r.get("raw_pass") and r.get("bonf_pass_N22") and a22 < 0.05)
        r["passes_1_to_3_N45"] = bool(r.get("raw_pass") and r.get("bonf_pass_N45") and a45 < 0.05)
        r["passes_after_correction_N22"] = bool(r["passes_1_to_3_N22"] and ok_new)
        r["passes_after_correction_N45"] = bool(r["passes_1_to_3_N45"] and ok_cum)
    summary = {
        "n_trials_this": N_THIS, "n_trials_cumulative": N_CUM, "n_reported": len(trials),
        "dsr_N22": getattr(dsr_new, "__dict__", str(dsr_new)), "dsr_N45": getattr(dsr_cum, "__dict__", str(dsr_cum)),
        "trials": trials,
    }  # fmt: skip
    (HERE / "summary.json").write_text(json.dumps(summary, indent=1, default=str))
    for r in trials:
        print(r["trial_id"], r.get("raw_pass"), r.get("bonf_pass_N45"), round(r["holm_p_N45"], 4),
              r["passes_after_correction_N45"])  # fmt: skip
    print("DSR N22:", summary["dsr_N22"])
    print("DSR N45:", summary["dsr_N45"])


def stage_reset() -> None:
    for p in (RESULTS, STORE_NEW, STORE_CUM):
        if p.exists():
            p.unlink()


if __name__ == "__main__":
    np.seterr(all="ignore")
    {"selfcheck": stage_selfcheck, "trained": stage_trained, "summarise": stage_summarise, "reset": stage_reset}[
        sys.argv[1]
    ]()
