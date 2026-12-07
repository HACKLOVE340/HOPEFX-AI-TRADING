"""One out-of-sample benchmark across symbols x horizons x targets.

A model counts only if it beats its target's baselines out of sample, on the
development data, after a family-wise correction over every trial the run
declared. Targets, features and data are added against this harness later; the
rule does not change for them.

Discipline
----------
* Data: :mod:`ml.benchmark.data` only, which never returns a frozen-test bar
  (Gate C not approved). This module has no way to ask for one.
* Validation: expanding purged walk-forward over trading DATES
  (``ml.trainers.direction.purged_walk_forward``: purge = horizon, embargo 5),
  every fold checked by ``ml.validation.purged_cv.assert_no_leakage``. Scalers,
  per-symbol offsets, HAR coefficients and bias terms are fitted on the
  training fold only.
* Uncertainty: moving-block bootstrap over dates (blocks of 20 dates) of the
  per-row loss differential baseline - candidate; one-sided p from the
  bootstrap standard error.
* Multiple testing: Holm over the whole declared family
  (``ml.validation.multiple_testing.holm_adjust``). A trial that could not be
  measured enters as p = 1; it is never dropped and never zero-filled.
  Direction trials also report a deflated Sharpe of the sign strategy with
  N = the number of direction trials run.
* Verdict: PASS needs the CI lower bound > 0 AND Holm p < alpha (direction
  also needs ``ml.oos_skill.skill_over_base_rate_check``). Otherwise FAIL.
  UNMEASURED carries the reason. NOT_RUN marks a declared trial whose model
  training is outside the owner-approved scope.
* Ledger: one ``ml.experiment_tracker`` run per benchmark run, the report
  file as its hashed artifact. Nothing is registered, promoted or activated.
"""

from __future__ import annotations

import datetime as dt
import json
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ml.benchmark import data as bdata
from ml.benchmark import models
from ml.experiment_tracker import DatasetRef, ExperimentStore
from ml.oos_skill import oos_skill_metrics, skill_over_base_rate_check
from ml.trainers.direction import purged_walk_forward
from ml.validation.block_bootstrap import date_block_bootstrap
from ml.validation.multiple_testing import holm_adjust
from ml.validation.purged_cv import assert_no_leakage
from ml.validation.selection_bias import SharpeTest, Unmeasured, deflated_sharpe

SCHEMA = "hopefx.ml_benchmark/1"
TARGETS = ("vol", "regime", "adverse", "direction")
#: Targets whose model TRAINING the owner approved: volatility, regime and risk
#: on 2026-11-24; direction per symbol on 2026-11-29 (development rows only,
#: Gate C still closed). A target outside this set is reported NOT_RUN.
APPROVED_TRAINING_SCOPE = frozenset({"vol", "regime", "adverse", "direction"})
POOLED = "POOLED"
DEFAULT_SYMBOLS = ("XAUUSD", "EURUSD", "GBPUSD", "USDJPY", "USDCHF", "AUDUSD", "BTCUSD", "ETHUSD")

# Declared trials per (unit, target, horizon): (candidate, baseline).
VOL_TRIALS = (("hgb", "har"), ("ridge", "har"), ("har", "persistence"))
BUCKET_CANDIDATES = ("hgb", "logistic")
DIRECTION_CANDIDATES = ("hgb", "logistic")

PASS, FAIL, UNMEASURED, NOT_RUN = "PASS", "FAIL", "UNMEASURED", "NOT_RUN"


@dataclass(frozen=True)
class BenchmarkSpec:
    symbols: tuple[str, ...] = DEFAULT_SYMBOLS
    #: target -> horizons in trading days
    targets: Mapping[str, tuple[int, ...]] = field(
        default_factory=lambda: {"vol": (1,), "regime": (5,), "adverse": (5,), "direction": (1, 5)}
    )
    pooled: bool = True
    n_folds: int = 5
    min_train: int = 500  # dates
    embargo: int = 5
    block_dates: int = 20
    n_boot: int = 2000
    alpha: float = 0.05
    seed: int = models.SEED

    def __post_init__(self) -> None:
        unknown = set(self.targets) - set(TARGETS)
        if unknown:
            raise ValueError(f"unknown targets {sorted(unknown)}; known: {TARGETS}")
        for t, hs in self.targets.items():
            if not hs or any(int(h) < 1 for h in hs):
                raise ValueError(f"target {t!r} needs horizons >= 1")
        if not 0 < self.alpha < 1:
            raise ValueError("alpha must be in (0, 1)")

    def as_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["targets"] = {k: list(v) for k, v in self.targets.items()}
        d["symbols"] = list(self.symbols)
        return d


# --------------------------------------------------------------------------- statistics


def folds_by_date(dates: np.ndarray, *, horizon: int, spec: BenchmarkSpec) -> Iterable[tuple[np.ndarray, np.ndarray]]:
    """Row folds whose purge, embargo and expanding window are defined on unique dates."""
    ud = np.unique(dates)
    pos = np.searchsorted(ud, dates)
    t1 = np.minimum(np.arange(len(ud)) + horizon, len(ud) - 1)
    for tr_d, va_d in purged_walk_forward(
        len(ud), horizon=horizon, n_folds=spec.n_folds, min_train=spec.min_train, embargo=spec.embargo
    ):
        assert_no_leakage(tr_d.tolist(), va_d.tolist(), t1.tolist())
        yield np.flatnonzero(np.isin(pos, tr_d)), np.flatnonzero(np.isin(pos, va_d))


def _standardise_by_symbol(x_tr, x_va, sym_tr, sym_va):
    x_tr, x_va = x_tr.copy(), x_va.copy()
    for s in np.unique(sym_tr):
        a, b = sym_tr == s, sym_va == s
        mu, sd = np.nanmean(x_tr[a], axis=0), np.nanstd(x_tr[a], axis=0)
        sd[~np.isfinite(sd) | (sd == 0)] = 1.0
        x_tr[a] = (x_tr[a] - mu) / sd
        x_va[b] = (x_va[b] - mu) / sd
    return x_tr, x_va


def _seen_only(tr: np.ndarray, va: np.ndarray, syms: np.ndarray) -> np.ndarray:
    """Validation rows whose symbol has training rows in this fold.

    A pooled symbol whose history starts later cannot be scored in a fold that
    has never seen it (its offsets and scalers would be undefined); its rows
    stay unscored in that fold rather than being filled.
    """
    return va[np.isin(syms[va], np.unique(syms[tr]))]


def _bucket(x, q1, q2):
    return np.where(x <= q1, 0, np.where(x <= q2, 1, 2))


# --------------------------------------------------------------------------- trials


def _trial(unit: str, target: str, horizon: int, candidate: str, baseline: str, **kw: Any) -> dict[str, Any]:
    return {
        "unit": unit,
        "target": target,
        "horizon": horizon,
        "candidate": candidate,
        "baseline": baseline,
        "status": None,
        "reason": None,
        "p": None,
        "p_holm": None,
        **kw,
    }


def _needed_dates(spec: BenchmarkSpec) -> int:
    return spec.min_train + spec.n_folds + 2 * spec.block_dates


def _measurable(t: pd.DataFrame, spec: BenchmarkSpec) -> str | None:
    n = t["date"].nunique()
    need = _needed_dates(spec)
    if n < need:
        return f"{n} usable development dates; the walk-forward needs at least {need}"
    return None


def run_vol(unit: str, t: pd.DataFrame, h: int, spec: BenchmarkSpec) -> list[dict[str, Any]]:
    ycol = f"y_vol{h}"
    dc = sorted(c for c in t.columns if c.startswith("ndow_"))
    t = t.dropna(subset=bdata.VOL_X + dc + [ycol]).reset_index(drop=True)
    why = _measurable(t, spec)
    if why:
        return [_trial(unit, "vol", h, c, b, status=UNMEASURED, reason=why) for c, b in VOL_TRIALS]
    y = t[ycol].to_numpy(float)
    dates, syms = t["date"].to_numpy(), t["symbol"].to_numpy()
    names = bdata.VOL_X + dc
    x_all, x_har = t[names].to_numpy(float), t[bdata.HAR_X + dc].to_numpy(float)
    log_idx = [i for i, c in enumerate(names) if c in ("lrv_d", "lrv_w", "lrv_m", "lpark")]
    nonlog = [i for i in range(len(bdata.VOL_X)) if i not in log_idx]
    lrv_d = t["lrv_d"].to_numpy(float)
    pred = {k: np.full(len(t), np.nan) for k in ("persistence", "har", "hgb", "ridge")}
    s2 = {k: np.full(len(t), np.nan) for k in pred}

    def demean(x, off, cols):
        x = x.copy()
        x[:, cols] -= off[:, None]
        return x

    for tr, va_all in folds_by_date(dates, horizon=h, spec=spec):
        va = _seen_only(tr, va_all, syms)
        # y is finite: rows came through dropna(subset=VOL_X + [ycol])
        mu = {s: y[tr][syms[tr] == s].mean() for s in np.unique(syms[tr])}  # healer: ignore
        o_tr = np.array([mu[s] for s in syms[tr]])
        o_va = np.array([mu.get(s, np.nan) for s in syms[va]])
        p, v = models.train_and_predict_regression(
            "har", demean(x_har[tr], o_tr, [0, 1, 2]), y[tr] - o_tr, demean(x_har[va], o_va, [0, 1, 2]), seed=spec.seed
        )
        pred["har"][va], s2["har"][va] = p + o_va, v
        pred["persistence"][va] = lrv_d[va]
        s2["persistence"][va] = float(np.var(y[tr] - lrv_d[tr]))
        a_tr, a_va = demean(x_all[tr], o_tr, log_idx), demean(x_all[va], o_va, log_idx)
        if unit == POOLED:
            a_tr[:, nonlog], a_va[:, nonlog] = _standardise_by_symbol(
                a_tr[:, nonlog], a_va[:, nonlog], syms[tr], syms[va]
            )
        for k in ("hgb", "ridge"):
            p, v = models.train_and_predict_regression(k, a_tr, y[tr] - o_tr, a_va, seed=spec.seed)
            pred[k][va], s2[k][va] = p + o_va, v
    ok = np.isfinite(pred["har"])
    yy, dd = y[ok], dates[ok]
    rv = np.exp(yy)
    loss: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    for k, p in pred.items():
        e2 = (yy - p[ok]) ** 2
        hh = np.exp(p[ok] + 0.5 * s2[k][ok])  # healer: ignore: rows restricted to ok = isfinite(pred['har'])
        # rv = exp(yy) > 0 and hh = exp(...) > 0, so rv / hh > 0
        loss[k] = (e2, rv / hh - np.log(rv / hh) - 1)  # healer: ignore
    var_y = float(np.var(yy))
    out = []
    for cand, base in VOL_TRIALS:
        bt = date_block_bootstrap(
            loss[base][0] - loss[cand][0], dd, block=spec.block_dates, n_boot=spec.n_boot, seed=spec.seed
        )
        qb = date_block_bootstrap(
            loss[base][1] - loss[cand][1], dd, block=spec.block_dates, n_boot=spec.n_boot, seed=spec.seed + 1
        )
        # loss arrays hold only rows where ok = isfinite(pred['har'])
        mse_c, mse_b = float(loss[cand][0].mean()), float(loss[base][0].mean())  # healer: ignore
        tr = _trial(
            unit,
            "vol",
            h,
            cand,
            base,
            metric="mse_log_rv",
            n=int(ok.sum()),
            oos_start=str(pd.Timestamp(dd.min()).date()),
            oos_end=str(pd.Timestamp(dd.max()).date()),
            mse_candidate=mse_c,
            mse_baseline=mse_b,
            r2_vs_baseline=1 - mse_c / mse_b,
            r2_vs_mean=1 - mse_c / var_y,
            # loss arrays hold only rows where ok = isfinite(pred['har'])
            qlike_candidate=float(loss[cand][1].mean()),  # healer: ignore
            # loss arrays hold only rows where ok = isfinite(pred['har'])
            qlike_baseline=float(loss[base][1].mean()),  # healer: ignore
            diff=bt,
            qlike_diff=qb,
        )
        if bt is None:
            tr.update(status=UNMEASURED, reason="fewer than two bootstrap blocks of out-of-sample dates")
        else:
            tr["p"] = bt["p"]
        out.append(tr)
    return out


def run_bucket(unit: str, t: pd.DataFrame, kind: str, h: int, spec: BenchmarkSpec) -> list[dict[str, Any]]:
    if kind == "regime":
        xs, ycol, prevcol = bdata.regime_features(h), f"y_reg{h}", f"reg{h}_prev"
        q1c, q2c, contcol, har_x = f"reg{h}_q1", f"reg{h}_q2", f"reg{h}_fwd", bdata.HAR_X
    else:
        xs, ycol, prevcol = bdata.adverse_features(h), f"y_adv{h}", f"adv{h}_prev"
        q1c, q2c, contcol, har_x = f"adv{h}_q1", f"adv{h}_q2", f"adv{h}_D", ["sq_d", "sq_w", "sq_m"]
    t = t.dropna(subset=xs + [ycol, prevcol, contcol]).reset_index(drop=True)
    why = _measurable(t, spec)
    if why:
        return [_trial(unit, kind, h, c, "best_of_three", status=UNMEASURED, reason=why) for c in BUCKET_CANDIDATES]
    y = t[ycol].to_numpy(int)
    dates, syms = t["date"].to_numpy(), t["symbol"].to_numpy()
    x, hx, cont = t[xs].to_numpy(float), t[har_x].to_numpy(float), t[contcol].to_numpy(float)
    proba = {k: np.full((len(t), 3), np.nan) for k in BUCKET_CANDIDATES}
    har_b, har_sc = np.full(len(t), np.nan), np.full(len(t), np.nan)
    for tr, va_all in folds_by_date(dates, horizon=h, spec=spec):
        va = _seen_only(tr, va_all, syms)
        x_tr, x_va = x[tr], x[va]
        if unit == POOLED:
            x_tr, x_va = _standardise_by_symbol(x_tr, x_va, syms[tr], syms[va])
        for k in proba:
            proba[k][va] = models.train_and_predict_proba(k, x_tr, y[tr], x_va, n_classes=3, seed=spec.seed)
        hp = np.full(len(va), np.nan)
        for s in np.unique(syms[va]):
            a, b = syms[tr] == s, syms[va] == s
            if a.sum() < 10:
                continue
            hp[b], _ = models.train_and_predict_regression("har", hx[tr][a], cont[tr][a], hx[va][b], seed=spec.seed)
        q1, q2 = t[q1c].to_numpy()[va], t[q2c].to_numpy()[va]
        har_b[va], har_sc[va] = np.where(np.isfinite(hp), _bucket(hp, q1, q2), np.nan), hp - q2
    ok = np.isfinite(har_b)
    yy, dd = y[ok], dates[ok]
    prev, hb = t[prevcol].to_numpy()[ok].astype(int), har_b[ok].astype(int)
    maj = int(np.bincount(yy, minlength=3).argmax())
    hits_b = {
        "previous": (prev == yy).astype(float),
        "har_bucket": (hb == yy).astype(float),
        "majority_oos": (yy == maj).astype(float),
    }
    acc_b = {k: float(v.mean()) for k, v in hits_b.items()}
    best = max(acc_b, key=lambda k: acc_b[k])
    order = np.argsort(dd, kind="stable")
    nsym = len(np.unique(syms))
    yb = (yy == 2).astype(int)
    out = []
    for k in BUCKET_CANDIDATES:
        p = proba[k][ok]
        hits = (p.argmax(1) == yy).astype(float)
        bt = date_block_bootstrap(hits - hits_b[best], dd, block=spec.block_dates, n_boot=spec.n_boot, seed=spec.seed)
        mm = oos_skill_metrics(yb[order], p[order, 2], block_len=10 * nsym)
        tr = _trial(
            unit,
            kind,
            h,
            k,
            best,
            metric="accuracy",
            n=int(ok.sum()),
            oos_start=str(pd.Timestamp(dd.min()).date()),
            oos_end=str(pd.Timestamp(dd.max()).date()),
            accuracy_candidate=float(hits.mean()),
            accuracy_baseline=acc_b[best],
            all_baselines=acc_b,
            diff=bt,
            binary_high_gate={
                "accuracy": mm["oos_accuracy"],
                "majority": mm["oos_majority_baseline_accuracy"],
                "auc_ci_low": mm["oos_auc_ci_low"],
                "passes": skill_over_base_rate_check(mm)[0],
            },
        )
        if bt is None:
            tr.update(status=UNMEASURED, reason="fewer than two bootstrap blocks of out-of-sample dates")
        else:
            tr["p"] = bt["p"]
        out.append(tr)
    return out


def run_direction(unit: str, t: pd.DataFrame, h: int, spec: BenchmarkSpec) -> list[dict[str, Any]]:
    xs = [c for c in t.columns if c.startswith("dir_")]
    ycol, rcol = f"y_dir{h}", f"fwdret{h}"
    t = t.dropna(subset=xs + [ycol, rcol]).reset_index(drop=True)
    t = t[np.isfinite(t[xs].to_numpy(float)).all(axis=1)].reset_index(drop=True)
    why = _measurable(t, spec)
    if why:
        return [
            _trial(unit, "direction", h, c, "majority_oos", status=UNMEASURED, reason=why) for c in DIRECTION_CANDIDATES
        ]
    y = t[ycol].to_numpy(int)
    dates, syms = t["date"].to_numpy(), t["symbol"].to_numpy()
    x = t[xs].to_numpy(float)
    fwd = t[rcol].to_numpy(float)
    proba = {k: np.full(len(t), np.nan) for k in DIRECTION_CANDIDATES}
    for tr, va_all in folds_by_date(dates, horizon=h, spec=spec):
        va = _seen_only(tr, va_all, syms)
        x_tr, x_va = x[tr], x[va]
        if unit == POOLED:
            x_tr, x_va = _standardise_by_symbol(x_tr, x_va, syms[tr], syms[va])
        for k in proba:
            proba[k][va] = models.train_and_predict_proba(k, x_tr, y[tr], x_va, n_classes=2, seed=spec.seed)[:, 1]
    ok = np.isfinite(proba[DIRECTION_CANDIDATES[0]])
    yy, dd = y[ok], dates[ok]
    order = np.argsort(dd, kind="stable")
    maj = int(yy.mean() >= 0.5)
    base_hits = (yy == maj).astype(float)
    out = []
    for k in DIRECTION_CANDIDATES:
        p = proba[k][ok]
        hits = ((p >= 0.5).astype(int) == yy).astype(float)
        bt = date_block_bootstrap(hits - base_hits, dd, block=spec.block_dates, n_boot=spec.n_boot, seed=spec.seed)
        mm = oos_skill_metrics(yy[order], p[order], block_len=max(5, spec.block_dates // 4))
        skill_ok, skill_why = skill_over_base_rate_check(mm)
        strat = np.where(p >= 0.5, 1.0, -1.0) * fwd[ok]
        tr = _trial(
            unit,
            "direction",
            h,
            k,
            "majority_oos",
            metric="accuracy",
            n=int(ok.sum()),
            oos_start=str(pd.Timestamp(dd.min()).date()),
            oos_end=str(pd.Timestamp(dd.max()).date()),
            accuracy_candidate=float(hits.mean()),
            accuracy_baseline=float(base_hits.mean()),
            auc_ci_low=mm["oos_auc_ci_low"],
            skill_over_base_rate=skill_ok,
            skill_reason=skill_why,
            diff=bt,
            _strategy_returns=strat[order].tolist(),
        )
        if bt is None:
            tr.update(status=UNMEASURED, reason="fewer than two bootstrap blocks of out-of-sample dates")
        else:
            tr["p"] = bt["p"]
        out.append(tr)
    return out


def _attach_deflated_sharpe(trials: list[dict[str, Any]]) -> None:
    """DSR of each direction trial's sign strategy, N = direction trials that produced returns."""
    rows = [t for t in trials if t["target"] == "direction" and t.get("_strategy_returns")]
    sharpes = []
    for t in rows:
        r = np.asarray(t["_strategy_returns"], float)
        sd = r.std()
        sharpes.append(float(r.mean() / sd) if sd > 0 else 0.0)
    var = float(np.var(sharpes, ddof=1)) if len(sharpes) > 1 else float("nan")
    for t in rows:
        res = deflated_sharpe(
            t["_strategy_returns"],
            n_trials=len(rows),
            trial_sharpe_variance=var,
            autocorrelation_adjusted=t["horizon"] > 1,
        )
        if isinstance(res, SharpeTest):
            t["deflated_sharpe"] = {
                "probability": res.value,
                "sharpe": res.sharpe,
                "benchmark": res.benchmark,
                "n_trials": len(rows),
            }
        else:
            t["deflated_sharpe"] = {"unmeasured": res.reason if isinstance(res, Unmeasured) else str(res)}
    for t in trials:
        t.pop("_strategy_returns", None)


# --------------------------------------------------------------------------- run


def _clean(obj: Any) -> Any:
    """JSON-safe: a non-finite float becomes null (unmeasured), never 0."""
    if isinstance(obj, dict):
        return {k: _clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean(v) for v in obj]
    if isinstance(obj, (np.floating, float)):
        f = float(obj)
        return f if math.isfinite(f) else None
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, np.bool_):
        return bool(obj)
    return obj


def _declared(spec: BenchmarkSpec, units: Sequence[str]) -> list[tuple[str, str, int]]:
    return [(u, tgt, h) for u in units for tgt, hs in spec.targets.items() for h in hs]


def _placeholders(unit: str, target: str, h: int, status: str, reason: str) -> list[dict[str, Any]]:
    if target == "vol":
        pairs = list(VOL_TRIALS)
    elif target == "direction":
        pairs = [(c, "majority_oos") for c in DIRECTION_CANDIDATES]
    else:
        pairs = [(c, "best_of_three") for c in BUCKET_CANDIDATES]
    return [_trial(unit, target, h, c, b, status=status, reason=reason) for c, b in pairs]


def run_benchmark(
    spec: BenchmarkSpec,
    *,
    raw_dir: Path | str = bdata.RAW_DIR,
    trained_scope: frozenset[str] = APPROVED_TRAINING_SCOPE,
    report_path: Path | str | None = None,
    store: ExperimentStore | None = None,
    author: str | None = None,
    git_commit: str | None = None,
    clock: Any = None,
) -> dict[str, Any]:
    """Run every declared trial and return the machine-readable report.

    With ``store`` (and ``report_path``, ``author``, ``git_commit``) the run is
    recorded in the experiment ledger, the written report as its artifact.
    """
    if store is not None and (report_path is None or not author or not git_commit):
        raise ValueError("a ledger entry needs report_path, author and git_commit")
    now = (clock or (lambda: dt.datetime.now(dt.timezone.utc)))()
    horizons = tuple(sorted({h for hs in spec.targets.values() for h in hs}))
    tables: dict[str, pd.DataFrame] = {}
    manifest: dict[str, Any] = {}
    for sym in spec.symbols:
        try:
            bars = bdata.load_h1(sym, raw_dir=raw_dir)
        except bdata.HistoryUnavailable as exc:
            manifest[sym] = {"status": UNMEASURED, "reason": str(exc)}
            continue
        daily, cleaning = bdata.daily_from_h1(bars)
        entry = {
            "status": "LOADED",
            "path": Path(bars.path).name,
            "h1_rows_in_file": bars.rows_read,
            "h1_rows_dropped_frozen_test": bars.rows_dropped_frozen,
            "h1_duplicates_dropped": bars.duplicates_dropped,
            # "sha256:" prefix: a bare 64-hex string reads as a secret to detect-secrets.
            "development_bars_digest": f"sha256:{bars.sha256}",
            "first_day": str(daily.index.min().date()) if len(daily) else None,
            "last_day": str(daily.index.max().date()) if len(daily) else None,
            **cleaning,
        }
        manifest[sym] = entry
        if len(daily):
            tables[sym] = bdata.symbol_table(daily, sym, horizons=horizons)
    units = list(spec.symbols)
    if spec.pooled:
        units.append(POOLED)
    trials: list[dict[str, Any]] = []
    for unit, target, h in _declared(spec, units):
        if target not in trained_scope:
            trials += _placeholders(
                unit,
                target,
                h,
                NOT_RUN,
                "model training for this target is outside the owner-approved scope "
                f"({', '.join(sorted(trained_scope))})",
            )
            continue
        if unit == POOLED:
            have = [s for s in spec.symbols if s in tables]
            if len(have) < 2:
                trials += _placeholders(unit, target, h, UNMEASURED, "fewer than two symbols have history to pool")
                continue
            t = pd.concat([tables[s] for s in have], ignore_index=True)
            for c in [c for c in t.columns if c.startswith("ndow_")]:
                t[c] = t[c].fillna(0.0)
            t = t.sort_values(["date", "symbol"], kind="stable").reset_index(drop=True)
        elif unit not in tables:
            trials += _placeholders(unit, target, h, UNMEASURED, manifest[unit].get("reason", "no usable days"))
            continue
        else:
            t = tables[unit]
        if target == "vol":
            trials += run_vol(unit, t, h, spec)
        elif target == "direction":
            trials += run_direction(unit, t, h, spec)
        else:
            trials += run_bucket(unit, t, target, h, spec)
    _attach_deflated_sharpe(trials)

    family = [t for t in trials if t["status"] != NOT_RUN]
    adjusted = holm_adjust([t["p"] for t in family])
    for t, a in zip(family, adjusted, strict=True):
        t["p_holm"] = a
        if t["status"] == UNMEASURED:
            continue
        ci_ok = bool(t["diff"] and t["diff"]["ci_low"] > 0)
        skill_ok = t.get("skill_over_base_rate", True)
        t["status"] = PASS if (ci_ok and a < spec.alpha and skill_ok) else FAIL
        if t["status"] == FAIL:
            why = []
            if not ci_ok:
                why.append("CI lower bound of the improvement over the baseline is not above 0")
            if a >= spec.alpha:
                why.append(f"Holm-adjusted p {a:.3g} >= {spec.alpha}")
            if not skill_ok:
                why.append(f"fails the base-rate skill rule: {t.get('skill_reason')}")
            t["reason"] = "; ".join(why)

    counts = {s: sum(1 for t in trials if t["status"] == s) for s in (PASS, FAIL, UNMEASURED, NOT_RUN)}
    report = {
        "schema": SCHEMA,
        "generated_at": now.isoformat(),
        "frozen_test_start": bdata.FROZEN_TEST_START.isoformat(),
        "frozen_test_read": False,
        "spec": spec.as_dict(),
        "trained_scope": sorted(trained_scope),
        "models": models.SETTINGS,
        "validation": {
            "scheme": "expanding purged walk-forward over dates",
            "purge": "horizon",
            "embargo_dates": spec.embargo,
            "bootstrap": f"moving block over dates, block {spec.block_dates}, {spec.n_boot} resamples",
            "correction": "holm over every declared trial that was not NOT_RUN (UNMEASURED enters as p=1)",
        },
        "data": manifest,
        "family_size": len(family),
        "counts": counts,
        "trials": trials,
    }
    report = _clean(report)
    if report_path is not None:
        path = Path(report_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        if store is not None:
            run_id = store.start_run(
                author=str(author),
                git_commit=str(git_commit),
                entrypoint="ml.benchmark.harness:run_benchmark",
                datasets=[
                    DatasetRef(
                        f"{s}_H1<{bdata.FROZEN_TEST_START.isoformat()}",
                        m["development_bars_digest"].removeprefix("sha256:"),
                    )
                    for s, m in manifest.items()
                    if m.get("status") == "LOADED"
                ],
                feature_set_id=bdata.FEATURE_SET_ID,
                hyperparameters={"spec": spec.as_dict(), "models": models.SETTINGS, "scope": sorted(trained_scope)},
                seed=spec.seed,
            )
            report["ledger_run_id"] = run_id
        path.write_text(json.dumps(report, indent=1, sort_keys=False) + "\n", encoding="utf-8")
        if store is not None:
            store.finish_run(
                report["ledger_run_id"],
                metrics={
                    "family_size": float(len(family)),
                    "n_pass": float(counts[PASS]),
                    "n_fail": float(counts[FAIL]),
                    "n_unmeasured": float(counts[UNMEASURED]),
                    "n_not_run": float(counts[NOT_RUN]),
                },
                artifact_paths=[path],
            )
    return report


__all__ = [
    "APPROVED_TRAINING_SCOPE",
    "BenchmarkSpec",
    "FAIL",
    "NOT_RUN",
    "PASS",
    "POOLED",
    "UNMEASURED",
    "date_block_bootstrap",
    "folds_by_date",
    "run_benchmark",
]
