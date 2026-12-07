"""Quant research lane (2026-11-30): the pre-registered family Q01-Q13.

The family, labels, features and pass rule are declared in
``docs/ai/research/QUANT_RESEARCH_2026-11-30.md`` and were committed before any
real-data run. This module only implements them on top of the benchmark's own
machinery: ``ml.benchmark.data`` (the only read boundary, nothing on/after
2024-07-10), ``harness.folds_by_date`` (purged walk-forward on dates),
``models`` (the cleared estimators at fixed settings), ``date_block_bootstrap``,
``oos_skill_metrics`` / ``skill_over_base_rate_check``, ``holm_adjust``,
``deflated_sharpe`` and the Gate M trial ledger. It registers and promotes
nothing.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ml.benchmark import models
from ml.benchmark.data import (
    FROZEN_TEST_START_TS,
    HAR_X,
    H1Bars,
    HistoryUnavailable,
    daily_from_h1,
    load_h1,
    symbol_table,
)
from ml.benchmark.harness import BenchmarkSpec, _standardise_by_symbol, folds_by_date
from ml.oos_skill import oos_skill_metrics, skill_over_base_rate_check
from ml.validation import trial_ledger
from ml.validation.block_bootstrap import date_block_bootstrap
from ml.validation.multiple_testing import holm_adjust
from ml.validation.selection_bias import SharpeTest, deflated_sharpe

H = 5
COST_PER_UNIT_CHANGE = 1.25e-4  # 2.5 bps round trip = 1.25 bps per unit of |position change|
LANE = "quant-research-2026-11-30"
FX = ("EURUSD", "GBPUSD", "AUDUSD", "USDJPY", "USDCHF")
DXY_SIGN = {"EURUSD": -1, "GBPUSD": -1, "AUDUSD": -1, "USDJPY": 1, "USDCHF": 1}


def code_sha() -> str:
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


# --------------------------------------------------------------------------- labels and features


def triple_barrier(h1: pd.DataFrame, daily: pd.DataFrame, *, horizon: int = H, width: float = 1.0) -> pd.Series:
    """First-touch label on the H1 path over the next ``horizon`` kept days.

    Barriers are c_t * exp(+-width * sigma_t) with sigma_t = sqrt(horizon * mean RV over t-h+1..t),
    known at t. 1 = upper first, 0 = lower first, vertical = sign of the h-day return,
    NaN when both are touched in one H1 bar or the window is incomplete.
    """
    c = daily["close"]
    # rv > 0 (daily_from_h1 filter); warm-up NaN gives the documented NaN label
    sig = np.sqrt(daily["rv"].rolling(horizon).mean() * horizon)  # healer: ignore
    days = daily.index
    hday = h1.index.floor("D")
    out = pd.Series(np.nan, index=days)
    hi, lo = h1["high"].to_numpy(), h1["low"].to_numpy()
    for i in range(len(days) - horizon):
        s = sig.iloc[i]
        if not np.isfinite(s):
            continue
        up, dn = c.iloc[i] * math.exp(width * s), c.iloc[i] * math.exp(-width * s)
        a = np.searchsorted(hday.values, days[i + 1].to_datetime64())
        b = np.searchsorted(hday.values, days[i + horizon].to_datetime64(), side="right")
        lab = None
        for j in range(a, b):
            u, d = hi[j] >= up, lo[j] <= dn
            if u and d:
                lab = np.nan
                break
            if u or d:
                lab = 1.0 if u else 0.0
                break
        if lab is None:
            lab = float(c.iloc[i + horizon] > c.iloc[i])
        out.iloc[i] = lab
    return out


def sma_side(close: pd.Series) -> pd.Series:
    # warm-up NaN masked by .where(close.rolling(50).count() == 50) below
    s = np.sign(close.rolling(20).mean() - close.rolling(50).mean())  # healer: ignore
    return s.where(close.rolling(50).count() == 50)


def dxy_proxy(fx_closes: dict[str, pd.Series]) -> pd.DataFrame:
    """Mean signed FX log returns over 1/5/20 days (same-date join, no fill)."""
    frame = pd.DataFrame({k: np.log(v) for k, v in fx_closes.items()}).dropna()
    out = {}
    for k in (1, 5, 20):
        r = frame.diff(k)
        out[f"dxy_{k}"] = sum(DXY_SIGN[s] * r[s] for s in frame.columns) / len(frame.columns)
    return pd.DataFrame(out)


def load_unit(symbol: str, raw_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, str]:
    bars = load_h1(symbol, raw_dir=raw_dir)
    daily, _ = daily_from_h1(bars)
    t = symbol_table(daily, symbol, horizons=(1, H))
    t["sma_side"] = sma_side(daily["close"]).to_numpy()
    return t, daily, bars.frame, bars.sha256


# --------------------------------------------------------------------------- evaluation


def _costed(position: np.ndarray, ret1: np.ndarray, sym: np.ndarray) -> np.ndarray:
    pos = np.asarray(position, float)
    prev = np.r_[0.0, pos[:-1]]
    prev[1:][sym[1:] != sym[:-1]] = 0.0
    return pos * ret1 - COST_PER_UNIT_CHANGE * np.abs(pos - prev)


def oof_proba(kind: str, x: np.ndarray, y: np.ndarray, dates, syms, *, pooled: bool, spec: BenchmarkSpec) -> np.ndarray:
    p = np.full(len(y), np.nan)
    for tr, va in folds_by_date(dates, horizon=H, spec=spec):
        if len(np.unique(y[tr])) < 2 or len(va) == 0:
            continue
        x_tr, x_va = x[tr], x[va]
        if pooled:
            x_tr, x_va = _standardise_by_symbol(x_tr, x_va, syms[tr], syms[va])
        p[va] = models.train_and_predict_proba(kind, x_tr, y[tr], x_va, n_classes=2, seed=spec.seed)[:, 1]
    return p


def oof_har(t: pd.DataFrame, spec: BenchmarkSpec) -> np.ndarray:
    x, y = t[HAR_X].to_numpy(float), t["y_vol1"].to_numpy(float)
    p = np.full(len(t), np.nan)
    for tr, va in folds_by_date(t["date"].to_numpy(), horizon=1, spec=spec):
        p[va] = models.train_and_predict_regression("har", x[tr], y[tr], x[va], seed=spec.seed)[0]
    return p


def score_classifier(
    trial: str, y: np.ndarray, p: np.ndarray, dates: np.ndarray, returns: np.ndarray, spec: BenchmarkSpec
) -> dict[str, Any]:
    ok = np.isfinite(p)
    yy, pp, dd, rr = y[ok], p[ok], dates[ok], returns[ok]
    if ok.sum() < 200:
        return {"trial": trial, "status": "UNMEASURED", "reason": f"{int(ok.sum())} OOS rows", "p": None}
    order = np.argsort(dd, kind="stable")
    maj = int(yy.mean() >= 0.5)
    hits = ((pp >= 0.5).astype(int) == yy).astype(float)
    base = (yy == maj).astype(float)
    bt = date_block_bootstrap(hits - base, dd, block=spec.block_dates, n_boot=spec.n_boot, seed=spec.seed)
    mm = oos_skill_metrics(yy[order], pp[order], block_len=max(5, spec.block_dates // 4))
    skill, why = skill_over_base_rate_check(mm)
    return {
        "trial": trial,
        "status": "MEASURED" if bt else "UNMEASURED",
        "n": int(ok.sum()),
        "oos_start": str(pd.Timestamp(dd.min()).date()),
        "oos_end": str(pd.Timestamp(dd.max()).date()),
        "accuracy": float(hits.mean()),
        "baseline": float(base.mean()),
        "auc": mm.get("oos_auc"),
        "auc_ci_low": mm.get("oos_auc_ci_low"),
        "skill": skill,
        "skill_reason": why,
        "diff": bt,
        "p": bt["p"] if bt else None,
        "_returns": rr[order],
    }


def score_returns_diff(trial: str, r_cand: np.ndarray, r_base: np.ndarray, dates, spec) -> dict[str, Any]:
    """Primary metric = Sharpe(candidate) - Sharpe(baseline), as the mean of standardised daily returns."""
    z = r_cand / r_cand.std() - r_base / r_base.std()
    bt = date_block_bootstrap(z, dates, block=spec.block_dates, n_boot=spec.n_boot, seed=spec.seed)
    return {
        "trial": trial,
        "status": "MEASURED" if bt else "UNMEASURED",
        "n": len(z),
        "sharpe_candidate_daily": float(r_cand.mean() / r_cand.std()),
        "sharpe_baseline_daily": float(r_base.mean() / r_base.std()),
        "skill": None,
        "skill_reason": "not a classifier: skill rule not applicable; Holm and DSR decide",
        "diff": bt,
        "p": bt["p"] if bt else None,
        "_returns": r_cand,
    }


def stack(
    level1: dict[str, np.ndarray],
    y: np.ndarray,
    dates,
    syms,
    *,
    pooled: bool,
    spec: BenchmarkSpec,
    gate: np.ndarray | None = None,
    select: bool = False,
) -> tuple[np.ndarray, list[str], dict[str, float]]:
    """Meta-logistic on level-1 OOS columns, refit in a second purged walk-forward.

    ``gate`` (regime one-hot) adds component x regime interactions. ``select`` runs forward
    selection by inner-OOS AUC over the rows that already have level-2 predictions; a
    component enters only if it raises that AUC. Returns predictions, chosen names, AUC gains.
    """
    from sklearn.metrics import roc_auc_score

    names = list(level1)

    def build(cols):
        mats = [level1[c].reshape(-1, 1) for c in cols]
        x = np.hstack(mats)
        if gate is not None:
            x = np.hstack([x, gate] + [x * gate[:, [k]] for k in range(gate.shape[1])])
        return x

    rows = np.all([np.isfinite(v) for v in level1.values()], axis=0)
    if gate is not None:
        rows &= np.all(np.isfinite(gate), axis=1)

    def run(cols):
        out = np.full(len(y), np.nan)
        x = build(cols)[rows]
        out[rows] = oof_proba("logistic", x, y[rows], dates[rows], syms[rows], pooled=pooled, spec=spec)
        return out

    if not select:
        return run(names), names, {}
    chosen: list[str] = []
    gains: dict[str, float] = {}
    best_auc = 0.5
    best_p = np.full(len(y), np.nan)
    improved = True
    while improved and len(chosen) < len(names):
        improved = False
        trials = {}
        for c in names:
            if c in chosen:
                continue
            p = run(chosen + [c])
            ok = np.isfinite(p)
            if ok.sum() > 50 and len(np.unique(y[ok])) == 2:
                trials[c] = (roc_auc_score(y[ok], p[ok]), p)
        if trials:
            c, (auc, p) = max(trials.items(), key=lambda kv: kv[1][0])
            if auc > best_auc:
                gains[c] = auc - best_auc
                chosen.append(c)
                best_auc, best_p, improved = auc, p, True
    return best_p, chosen, gains


def complementarity(level1_p: dict[str, np.ndarray], y: np.ndarray, regime: np.ndarray) -> dict[str, Any]:
    ok = np.all([np.isfinite(v) for v in level1_p.values()], axis=0) & np.isfinite(regime)
    err = {k: np.abs(y[ok] - v[ok]) for k, v in level1_p.items()}
    names = list(err)
    corr = {f"{a}~{b}": float(np.corrcoef(err[a], err[b])[0, 1]) for i, a in enumerate(names) for b in names[i + 1 :]}
    by_reg = {
        k: {int(r): float((((v[ok] >= 0.5).astype(int)) == y[ok])[regime[ok] == r].mean()) for r in (0, 1, 2)}
        for k, v in level1_p.items()
    }
    only_right = {}
    hits = {k: ((v[ok] >= 0.5).astype(int) == y[ok]) for k, v in level1_p.items()}
    for k in names:
        others = np.any([hits[o] for o in names if o != k], axis=0) if len(names) > 1 else np.zeros(ok.sum(), bool)
        only_right[k] = float((hits[k] & ~others).mean())
    return {"error_corr": corr, "accuracy_by_regime_tercile": by_reg, "share_only_this_right": only_right}


def finalize(results: list[dict[str, Any]], *, ledger: Path, sources: dict[str, str], alpha: float = 0.05) -> None:
    """Holm over the family, append every trial to the ledger, then DSR with the ledger-wide N."""
    fam = [r for r in results if r["status"] != "NOT_RUN"]
    for r, a in zip(fam, holm_adjust([r.get("p") for r in fam]), strict=True):
        r["p_holm"] = a
    for r in fam:
        rets = r.get("_returns")
        if rets is None or len(rets) < 30 or not np.std(rets) > 0:
            continue
        m = pd.Series(rets)
        r["ledger_appended"] = trial_ledger.append(
            ledger,
            {"lane": LANE, "trial": r["trial"], "code_sha256": code_sha(), "sources": sources, "cost_bps_rt": 2.5},
            {
                "sharpe": float(m.mean() / m.std()),
                "n_obs": float(len(m)),
                "skew": float(m.skew()),
                "kurtosis": float(m.kurt() + 3.0),
            },
        )
    trials = trial_ledger.distinct_trials(ledger)
    srs = [t["metrics"]["sharpe"] for t in trials]
    var = float(np.var(srs, ddof=1)) if len(srs) > 1 else float("nan")
    for r in fam:
        rets = r.pop("_returns", None)
        if rets is None or len(rets) < 30:
            r["dsr"] = None
        else:
            d = deflated_sharpe(
                list(map(float, rets)), n_trials=len(srs), trial_sharpe_variance=var, autocorrelation_adjusted=True
            )
            r["dsr"] = d.value if isinstance(d, SharpeTest) else None
            r["dsr_n_trials"] = len(srs)
        skill_ok = r["skill"] is not False
        r["verdict"] = (
            "PROPOSE_TO_OWNER" if skill_ok and r.get("p_holm", 1) < alpha and (r.get("dsr") or 0) > 0.95 else "FAIL"
        )
        if r["status"] == "UNMEASURED":
            r["verdict"] = "UNMEASURED"


ScoreFn = Callable[..., dict[str, Any]]

__all__ = [
    "complementarity",
    "dxy_proxy",
    "finalize",
    "load_unit",
    "oof_har",
    "oof_proba",
    "score_classifier",
    "score_returns_diff",
    "sma_side",
    "stack",
    "triple_barrier",
]


# --------------------------------------------------------------------------- round 2: HF mirror bars


def load_mirror_h1(symbol: str, root: Path) -> H1Bars:
    """bunqi OANDA H1 parquet under ``root/<symbol>/60``, cut at the frozen split on parse."""
    files = sorted((Path(root) / symbol / "60").glob("*.parquet"))
    if not files:
        raise HistoryUnavailable(f"no mirror H1 files for {symbol} under {root}")
    df = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    rows = len(df)
    df.index = pd.to_datetime(df.pop("time"), unit="s", utc=True)
    keep = df.index < FROZEN_TEST_START_TS
    dropped = int((~keep).sum())
    df = df[keep].sort_index()
    dup = df.index.duplicated(keep="last")
    df = df[~dup][["open", "high", "low", "close"]].astype(float)
    digest = hashlib.sha256(pd.util.hash_pandas_object(df, index=True).to_numpy().tobytes()).hexdigest()
    return H1Bars(symbol.upper(), df, str(Path(root) / symbol / "60"), rows, dropped, int(dup.sum()), digest)


def intraday_features(h1: pd.DataFrame, daily: pd.DataFrame) -> pd.DataFrame:
    """Per kept day: last-1/last-4 H1 log returns, day range and close location (bars <= t only)."""
    c = h1["close"]
    day = h1.index.floor("D")
    lr = np.log(c)  # healer: ignore: log of H1 closes; assumes close > 0
    last = lr.groupby(day).last()
    lag1 = lr.groupby(day).nth(-2)
    lag4 = lr.groupby(day).nth(-5)
    lag1.index, lag4.index = lag1.index.floor("D"), lag4.index.floor("D")
    out = pd.DataFrame(index=daily.index)
    out["h1_ret1"] = (last - lag1).reindex(daily.index)
    out["h1_ret4"] = (last - lag4).reindex(daily.index)
    out["range_d"] = np.log(daily["high"] / daily["low"])
    rng = (daily["high"] - daily["low"]).replace(0, np.nan)
    out["close_loc"] = (daily["close"] - daily["low"]) / rng
    return out


def treasury_features(path: Path) -> pd.DataFrame:
    """2y/10y/slope 1- and 5-day changes, lagged one trading day (published after the close)."""
    import json as _json

    raw = pd.read_csv(path)
    ten = raw["tenors"].map(_json.loads)
    y = pd.DataFrame({"y2": ten.map(lambda d: d.get("2y")), "y10": ten.map(lambda d: d.get("10y"))})
    y.index = pd.to_datetime(raw["date"], utc=True)
    y = y.astype(float).sort_index()
    y["slope"] = y["y10"] - y["y2"]
    y = y.shift(1)
    out = {}
    for col in ("y2", "y10", "slope"):
        for k in (1, 5):
            out[f"{col}_d{k}"] = y[col].diff(k)
    return pd.DataFrame(out)


# --------------------------------------------------------------------------- round 3: primary macro, M1 RV

COT_CODES = {
    "XAUUSD": ("088691", 1),
    "EURUSD": ("099741", 1),
    "GBPUSD": ("096742", 1),
    "USDJPY": ("097741", -1),
    "USDCHF": ("092741", -1),
    "AUDUSD": ("232741", 1),
    "BTCUSD": ("133741", 1),
    "ETHUSD": ("146021", 1),
}
COT_LAG_DAYS = 4  # as-of Tuesday, released Friday, usable from Saturday onwards


def treasury_real_features(folder: Path) -> pd.DataFrame:
    """10y real yield and 10y breakeven (nominal - real) 1d/5d changes, lagged one trading day."""

    def read(kind: str, col: str) -> pd.Series:
        parts = []
        for f in sorted(Path(folder).glob(f"{kind}_*.csv")):
            d = pd.read_csv(f)
            if d.empty or col not in d.columns:
                continue
            parts.append(
                pd.Series(d[col].astype(float).to_numpy(), index=pd.to_datetime(d["Date"], format="%m/%d/%Y", utc=True))
            )
        return pd.concat(parts).sort_index() if parts else pd.Series(dtype=float)

    real = read("real", "10 YR")
    nom = read("nominal", "10 Yr")
    y = pd.DataFrame({"real10": real, "nom10": nom}).dropna()
    y = y[~y.index.duplicated(keep="last")]
    y["be10"] = y["nom10"] - y["real10"]
    y = y.shift(1)
    out = {}
    for col in ("real10", "be10"):
        for k in (1, 5):
            out[f"{col}_d{k}"] = y[col].diff(k)
    return pd.DataFrame(out)


def cot_features(frames: pd.DataFrame, symbol: str, days: pd.DatetimeIndex) -> pd.DataFrame:
    """Own-contract non-commercial net / OI and its 1- and 4-report change, known from as-of + lag."""
    code, sign = COT_CODES[symbol]
    f = frames[frames["CFTC Contract Market Code"].astype(str).str.strip() == code].copy()
    out = pd.DataFrame(index=days, data={"cot_net": 0.0, "cot_d1": 0.0, "cot_d4": 0.0, "cot_missing": 1.0})
    if f.empty:
        return out
    f["asof"] = pd.to_datetime(f["As of Date in Form YYYY-MM-DD"], utc=True)
    f = f.sort_values("asof").drop_duplicates("asof", keep="last")
    net = (
        sign
        * (f["Noncommercial Positions-Long (All)"] - f["Noncommercial Positions-Short (All)"])
        / f["Open Interest (All)"].replace(0, np.nan)
    )
    s = pd.DataFrame(
        {"cot_net": net.to_numpy(), "cot_d1": net.diff(1).to_numpy(), "cot_d4": net.diff(4).to_numpy()},
        index=f["asof"] + pd.Timedelta(days=COT_LAG_DAYS),
    )
    s["cot_missing"] = 0.0
    m = pd.merge_asof(
        pd.DataFrame(index=days).reset_index(names="d"),
        s.reset_index(names="a"),
        left_on="d",
        right_on="a",
        direction="backward",
    ).set_index("d")
    m = m[["cot_net", "cot_d1", "cot_d4", "cot_missing"]]
    return m.fillna({"cot_net": 0.0, "cot_d1": 0.0, "cot_d4": 0.0, "cot_missing": 1.0})


def read_cot(folder: Path, before: pd.Timestamp = FROZEN_TEST_START_TS) -> pd.DataFrame:
    import zipfile

    cols = [
        "CFTC Contract Market Code",
        "As of Date in Form YYYY-MM-DD",
        "Open Interest (All)",
        "Noncommercial Positions-Long (All)",
        "Noncommercial Positions-Short (All)",
    ]
    parts = []
    for z in sorted(Path(folder).glob("deacot*.zip")):
        with zipfile.ZipFile(z) as zf, zf.open(zf.namelist()[0]) as fh:
            parts.append(pd.read_csv(fh, usecols=cols, dtype={"CFTC Contract Market Code": str}))
    df = pd.concat(parts, ignore_index=True)
    return df[pd.to_datetime(df["As of Date in Form YYYY-MM-DD"], utc=True) < before]


def m1_daily_rv(root: Path, symbol: str, days: pd.DatetimeIndex) -> pd.Series:
    """Daily RV from 5-minute log returns of M1 closes (gaps > 15 min excluded), cut at the frozen split."""
    files = sorted((Path(root) / symbol / "1").glob("*.parquet"))
    if not files:
        raise HistoryUnavailable(f"no mirror M1 files for {symbol} under {root}")
    rv_parts = []
    for f in files:
        m = pd.read_parquet(f, columns=["time", "close"])
        idx = pd.to_datetime(m["time"], unit="s", utc=True)
        c = pd.Series(m["close"].to_numpy(float), index=idx)
        c = c[c.index < FROZEN_TEST_START_TS]
        if c.empty:
            continue
        c5 = c.resample("5min").last().dropna()
        r = np.log(c5).diff()
        gap = c5.index.to_series().diff().dt.total_seconds() / 60
        r[gap > 15] = np.nan
        rv_parts.append((r**2).groupby(r.index.floor("D")).sum(min_count=1))
    rv = pd.concat(rv_parts)
    rv = rv.groupby(level=0).sum(min_count=1)
    return rv.reindex(days)
