"""Run the 9 pre-registered trials (PREREG.md). Research only: registers, promotes and activates nothing.

From the worktree root, with the repository venv (PYTHONPATH=.):

    python scripts/research/gold_vol_2026_12_06/fetch_oanda_m1.py .cache/hf/bunqi__OANDA_XAUUSD_Gold
    python scripts/research/gold_vol_2026_12_06/fetch_dukascopy.py .cache/hf
    python scripts/research/gold_vol_2026_12_06/build_daily.py
    python scripts/research/gold_vol_2026_12_06/power_check.py
    .cache/ttm-venv/bin/python scripts/research/gold_vol_2026_12_06/ttm_forecast.py zeroshot
    .cache/ttm-venv/bin/python scripts/research/gold_vol_2026_12_06/ttm_forecast.py finetune
    python scripts/research/gold_vol_2026_12_06/run_trials.py forecasts
    python scripts/research/gold_vol_2026_12_06/run_trials.py trials      # writes the ledger: run ONCE
    python scripts/research/gold_vol_2026_12_06/run_trials.py summarise
    python scripts/research/gold_vol_2026_12_06/run_trials.py checks

`trials` refuses to run if results.jsonl or the ledger already holds runs of ENTRYPOINT (a rerun would
double N for the deflated Sharpe). VOL_LEDGER=<path> points dry runs at a scratch store.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import platform
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import vol_data as vd
import vol_models as vm

from ml.experiment_tracker import DatasetRef, ExperimentStore
from ml.validation.block_bootstrap import date_block_bootstrap
from ml.validation.multiple_testing import holm_adjust
from ml.validation.trials import trial_deflated_sharpe

ROOT = vd.ROOT
WORK = ROOT / ".cache" / "gold-vol"
RESULTS = HERE / "results.jsonl"
STORE = Path(os.environ.get("VOL_LEDGER", ROOT / "data" / "lineage" / "experiments" / "runs.jsonl"))
ENTRYPOINT = "research/gold_vol_2026_12_06/run_trials.py"
SEED = 42
HS = (1, 5, 22)
OOS_START = pd.Timestamp("2015-01-01", tz="UTC")
CAL_START = pd.Timestamp("2012-01-01", tz="UTC")  # pseudo-OOS forecasts 2012-2014: conformal calibration only
FAMILY9 = ["T01", "T02", "T03", "T04", "T05", "T06", "T07", "T08", "T09"]  # PREREG.md (used by stage_trials only)
FAMILY = FAMILY9 + ["T10"]  # PREREG_ADDENDUM_T10.md: family of 10
PREREG_SHA = hashlib.sha256((HERE / "PREREG.md").read_bytes()).hexdigest()
ADDENDUM = HERE / "PREREG_ADDENDUM_T10.md"
ADDENDUM_SHA = hashlib.sha256(ADDENDUM.read_bytes()).hexdigest() if ADDENDUM.exists() else None
OTHER_LEDGERS = Path(
    os.environ.get(
        "VOL_OTHER_LEDGERS", ROOT.parent / "feat-wt" / "data" / "lineage" / "experiments" / "runs_cumulative.jsonl"
    )
)


def git_head() -> str:
    head = (ROOT / ".git").read_text().strip() if (ROOT / ".git").is_file() else ""
    try:
        import subprocess

        return subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
    except Exception:
        return head or "unknown"


def load_daily() -> pd.DataFrame:
    return pd.read_parquet(WORK / "oanda_daily.parquet")


# ---------------------------------------------------------------- forecasts
def stage_forecasts() -> None:
    d = load_daily()
    n = len(d)
    rv = d["rv_total"].to_numpy(float)
    first = int(np.searchsorted(d.index, OOS_START))
    cal = int(np.searchsorted(d.index, CAL_START))
    zs = np.load(WORK / "ttm_zs.npz")
    assert np.array_equal(zs["index"], d.index.asi8)
    ft = np.load(WORK / "ttm_ft.npz")
    assert np.array_equal(ft["index"], d.index.asi8)
    ew = np.maximum(vm.ewma_riskmetrics(d), 1e-12)
    out = {"index": d.index.asi8, "first_oos": first, "cal_start": cal}
    for h in HS:
        y = vm.target(rv, h)
        last = n - 1 - h
        f0 = cal if h == 1 else first
        for k in ("har", "loghar", "loghar_rs", "loghar_cj"):
            r = vm.walk_har(d, k, h, f0, last)
            out[f"{k}_F_{h}"], out[f"{k}_M_{h}"] = r["F"], r["M"]
        out[f"ewma_F_{h}"], out[f"ewma_M_{h}"] = (
            ew,
            np.log(ew),
        )  # healer: ignore: one-off research script, not imported by production
        # TTM zero-shot: mu = log(mean_{j<=h} exp(p_j)); Duan on training rows (TTM's own earlier forecasts)
        mu = np.log(
            np.mean(np.exp(zs["paths"][:, :h]), axis=1)
        )  # healer: ignore: one-off research script, not imported by production
        out[f"ttm_zs_F_{h}"], out[f"ttm_zs_M_{h}"] = vm.smear_external(mu, y, h, f0, last), mu
        # TTM fine-tuned: one model per calendar year; Duan from that model's forecasts on its training rows
        Ff, Mf = np.full(n, np.nan), np.full(n, np.nan)
        for yr in sorted(k for k in ft.files if k.isdigit()):
            a = int(np.searchsorted(d.index, pd.Timestamp(f"{yr}-01-01", tz="UTC")))
            b = int(np.searchsorted(d.index, pd.Timestamp(f"{int(yr) + 1}-01-01", tz="UTC")))
            muy = np.log(np.mean(np.exp(ft[yr][:, :h]), axis=1))
            tr = np.arange(0, a - h - vm.EMBARGO)
            tr = tr[np.isfinite(muy[tr]) & np.isfinite(y[tr])]
            smear = float(np.mean(y[tr] / np.exp(muy[tr])))
            va = np.arange(a, min(b, last + 1))
            Ff[va] = np.maximum(np.exp(muy[va]) * smear, float(np.min(y[tr])))
            Mf[va] = muy[va]
        out[f"ttm_ft_F_{h}"], out[f"ttm_ft_M_{h}"] = Ff, Mf
        out[f"ew_F_{h}"] = 0.5 * (out[f"ttm_zs_F_{h}"] + out[f"loghar_F_{h}"])
        out[f"ew_M_{h}"] = 0.5 * (out[f"ttm_zs_M_{h}"] + out[f"loghar_M_{h}"])
        out[f"y_{h}"] = y
    np.savez_compressed(WORK / "forecasts.npz", **out)
    print("forecasts saved", len(out))


# ---------------------------------------------------------------- scoring helpers
def eff_n(d: np.ndarray, h: int) -> int:
    lag = vm.nw_lag(len(d), h)
    lrv = vm.nw_lrv(d, lag)
    return int(max(2, math.floor(len(d) * float(np.var(d)) / lrv))) if lrv > 0 else len(d)


def ledger_metrics(d: np.ndarray, h: int) -> dict:
    d = d[np.isfinite(d)]
    m = vm.moments(d)
    return {
        "sharpe": float(d.mean() / d.std(ddof=1)),
        "n_obs": eff_n(d, h),
        "skew": m["skew"],
        "kurtosis": m["kurtosis"],
    }


def forecast_trial(tid: str, cand: str, h: int, fc, dates: pd.DatetimeIndex) -> dict:
    first, y = int(fc["first_oos"]), fc[f"y_{h}"]
    n = len(y)
    ok = np.zeros(n, bool)
    ok[first:] = True
    for k in ("loghar", cand):
        ok &= np.isfinite(fc[f"{k}_F_{h}"])
    ok &= np.isfinite(y)
    yy = y[ok]
    qb, qc = vm.qlike(yy, fc[f"loghar_F_{h}"][ok]), vm.qlike(yy, fc[f"{cand}_F_{h}"][ok])
    mb = (np.log(yy) - fc[f"loghar_M_{h}"][ok]) ** 2
    mc = (np.log(yy) - fc[f"{cand}_M_{h}"][ok]) ** 2
    d = qb - qc
    dm = vm.dm_test(qb, qc, h)
    dm2 = vm.dm_test(mb, mc, h)
    bt = date_block_bootstrap(d, dates[ok].asi8, block=22, n_boot=2000, seed=SEED)
    mq = float(qb.mean())
    res = {
        "trial_id": tid, "experiment": 2 if cand.startswith(("ttm", "ew")) else 1, "candidate": cand, "baseline": "loghar",
        "h": h, "metric": "qlike", "oos_n": int(ok.sum()), "oos_start": str(dates[ok][0].date()), "oos_end": str(dates[ok][-1].date()),
        "qlike_baseline": mq, "qlike_candidate": float(qc.mean()), "mean_diff": dm["mean_diff"],
        "rel_gain": dm["mean_diff"] / mq, "rel_gain_ci95": [dm["ci95_low"] / mq, dm["ci95_high"] / mq],
        "dm_t": dm["dm_t"], "p_one_sided": dm["p_one_sided"], "nw_lag": dm["nw_lag"],
        "bootstrap": bt, "mse_log_baseline": float(mb.mean()), "mse_log_candidate": float(mc.mean()),
        "mse_log_rel_gain": dm2["mean_diff"] / float(mb.mean()), "mse_log_p_one_sided": dm2["p_one_sided"],
        "mse_log_rel_gain_ci95": [dm2["ci95_low"] / float(mb.mean()), dm2["ci95_high"] / float(mb.mean())],
    }  # fmt: skip
    res.update(ledger_metrics(d, h))
    if cand.startswith(("ttm", "ew")):
        res["contamination"] = "possibly contaminated (TTM pretraining cutoff undocumented); not deciding evidence"
    return res


def kupiec(hits: np.ndarray, a: float) -> float:
    n, x = len(hits), int(hits.sum())
    if x in (0, n):
        return float("nan")
    ll0 = (n - x) * math.log(1 - a) + x * math.log(a)
    p = x / n
    ll1 = (n - x) * math.log(1 - p) + x * math.log(p)
    return float(1 - stats.chi2.cdf(-2 * (ll0 - ll1), 1))


def christoffersen(hits: np.ndarray) -> float:
    h = hits.astype(int)
    a, b = h[:-1], h[1:]
    n00, n01 = int(((a == 0) & (b == 0)).sum()), int(((a == 0) & (b == 1)).sum())
    n10, n11 = int(((a == 1) & (b == 0)).sum()), int(((a == 1) & (b == 1)).sum())
    p01 = n01 / max(n00 + n01, 1)
    p11 = n11 / max(n10 + n11, 1)
    p = (n01 + n11) / max(n00 + n01 + n10 + n11, 1)

    def ll(q, k0, k1):
        return (k0 * math.log(1 - q) if k0 else 0.0) + (k1 * math.log(q) if k1 else 0.0) if 0 < q < 1 else 0.0

    lr = -2 * (ll(p, n00 + n10, n01 + n11) - ll(p01, n00, n01) - ll(p11, n10, n11))
    return float(1 - stats.chi2.cdf(lr, 1))


def chosen_forecaster(trials: list[dict]) -> str:
    h1 = [t for t in trials if t.get("h") == 1 and t["trial_id"] in ("T01", "T04", "T05", "T06", "T07")]
    if not h1:
        return "loghar"
    adj = holm_adjust([t.get("p_one_sided") for t in trials] + [1.0] * (len(FAMILY9) - len(trials)))
    passed = [t for t, a in zip(trials, adj, strict=False) if t in h1 and a < 0.05]
    return max(passed, key=lambda t: t["rel_gain"])["candidate"] if passed else "loghar"


def _mdd(x):
    c = np.cumsum(x)
    return float(np.max(np.maximum.accumulate(np.r_[0.0, c])[1:] - c))


def _es(x, q=0.025):
    s = np.sort(x)
    return float(
        -s[: max(1, int(math.floor(q * len(s))))].mean()
    )  # healer: ignore: one-off research script, not imported by production


def sizing_trial(fc, d: pd.DataFrame, model: str) -> dict:
    first = int(fc["first_oos"])
    r = d["r_cc"].to_numpy(float)
    F = fc[f"{model}_F_1"]
    sigma_star = float(np.std(r[:first]))
    t = np.arange(first, len(r) - 1)
    t = t[np.isfinite(F[t])]
    w = np.clip(sigma_star / np.sqrt(F[t]), 0.0, 2.0)
    ru, rs = r[t + 1], w * r[t + 1]
    nb = len(t) // 21
    lu = np.log(np.sqrt(np.mean(ru[: nb * 21].reshape(nb, 21) ** 2, axis=1)))
    ls = np.log(np.sqrt(np.mean(rs[: nb * 21].reshape(nb, 21) ** 2, axis=1)))
    db = np.abs(lu - lu.mean()) - np.abs(ls - ls.mean())
    dm = vm.dm_test(np.abs(lu - lu.mean()), np.abs(ls - ls.mean()), 1)
    k = np.std(ru) / np.std(rs)
    rs_m = rs * k  # ex-post exposure match (descriptive only)

    def mdd(x):
        c = np.cumsum(x)
        return float(np.max(np.maximum.accumulate(np.r_[0.0, c])[1:] - c))

    def es(x, q=0.025):
        s = np.sort(x)
        return float(
            -s[: max(1, int(math.floor(q * len(s))))].mean()
        )  # healer: ignore: one-off research script, not imported by production

    res = {
        "trial_id": "T08", "experiment": 3, "candidate": f"vol_target({model})", "baseline": "unscaled", "h": 1,
        "metric": "abs_dev_log_block_vol", "oos_n": int(nb), "oos_start": str(d.index[t[0] + 1].date()),
        "oos_end": str(d.index[t[nb * 21 - 1] + 1].date()), "mean_diff": dm["mean_diff"], "dm_t": dm["dm_t"],
        "p_one_sided": dm["p_one_sided"], "ci95": [dm["ci95_low"], dm["ci95_high"]], "nw_lag": dm["nw_lag"],
        "sigma_star_daily": sigma_star, "vol_of_vol_unscaled": float(np.std(lu, ddof=1)), "vol_of_vol_scaled": float(np.std(ls, ddof=1)),
        "vol_of_vol_ratio": float(np.std(ls, ddof=1) / np.std(lu, ddof=1)),
        "ann_vol_unscaled": float(np.std(ru) * math.sqrt(252)), "ann_vol_scaled": float(np.std(rs) * math.sqrt(252)),
        "kurtosis_unscaled": float(stats.kurtosis(ru, fisher=False)), "kurtosis_scaled": float(stats.kurtosis(rs, fisher=False)),
        "matched_vol_max_drawdown_unscaled": mdd(ru), "matched_vol_max_drawdown_scaled": mdd(rs_m),
        "matched_vol_es975_unscaled": es(ru), "matched_vol_es975_scaled": es(rs_m),
        "mean_weight": float(w.mean()), "share_at_cap": float((w >= 2.0).mean()), "turnover_mean_abs_dw": float(np.mean(np.abs(np.diff(w)))),
        "note": "risk measurement only; no return claim",
    }  # fmt: skip
    res.update(ledger_metrics(db, 1))
    return res


def aci_trial(fc, d: pd.DataFrame, model: str) -> dict:
    first, cal = int(fc["first_oos"]), int(fc["cal_start"])
    r = d["r_cc"].to_numpy(float)
    F = fc[f"{model}_F_1"]
    z = np.full(len(r), np.nan)
    z[1:] = r[1:] / np.sqrt(
        F[:-1]
    )  # z_s uses the forecast made at s-1  # healer: ignore: one-off research script, not imported by production
    out = {}
    for lvl in (0.05, 0.01):
        alpha_t = lvl
        hit_s, hit_a, pin_s, pin_a, ts = [], [], [], [], []
        for t in range(first, len(r) - 1):
            hist = z[max(cal, t - 499) : t + 1]
            hist = hist[np.isfinite(hist)]
            if len(hist) < 250 or not np.isfinite(F[t]):
                continue
            s = math.sqrt(F[t])
            q_s = np.quantile(hist, lvl) * s
            q_a = np.quantile(hist, float(np.clip(alpha_t, 0.001, 0.5))) * s
            x = r[t + 1]
            es_, ea = float(x < q_s), float(x < q_a)
            hit_s.append(es_)
            hit_a.append(ea)
            pin_s.append((lvl - es_) * (x - q_s))
            pin_a.append((lvl - ea) * (x - q_a))
            ts.append(t)
            alpha_t = alpha_t + 0.005 * (lvl - ea)
        hs, ha = np.array(hit_s), np.array(hit_a)
        ps, pa = np.array(pin_s), np.array(pin_a)
        cal_s = {"hit_rate": float(hs.mean()), "kupiec_p": kupiec(hs, lvl), "christoffersen_ind_p": christoffersen(hs)}
        cal_a = {"hit_rate": float(ha.mean()), "kupiec_p": kupiec(ha, lvl), "christoffersen_ind_p": christoffersen(ha)}
        for c in (cal_s, cal_a):
            lr_cc = stats.chi2.isf(c["kupiec_p"], 1) + stats.chi2.isf(c["christoffersen_ind_p"], 1)
            c["conditional_coverage_p"] = float(1 - stats.chi2.cdf(lr_cc, 2))
            c["calibrated"] = bool(c["kupiec_p"] > 0.05 and c["christoffersen_ind_p"] > 0.05)
        dm = vm.dm_test(ps, pa, 1)
        out[str(lvl)] = {"static": cal_s, "aci": cal_a, "pinball_static": float(ps.mean()), "pinball_aci": float(pa.mean()),
                         "mean_diff": dm["mean_diff"], "dm_t": dm["dm_t"], "p_one_sided": dm["p_one_sided"],
                         "ci95": [dm["ci95_low"], dm["ci95_high"]], "n": int(len(ps)), "d": ps - pa,
                         "start": str(d.index[ts[0] + 1].date()), "end": str(d.index[ts[-1] + 1].date())}  # fmt: skip
    main = out["0.05"]
    res = {"trial_id": "T09", "experiment": 4, "candidate": f"aci({model})", "baseline": f"static_conformal({model})", "h": 1,
           "metric": "pinball_tau_0.05", "oos_n": main["n"], "oos_start": main["start"], "oos_end": main["end"],
           "mean_diff": main["mean_diff"], "dm_t": main["dm_t"], "p_one_sided": main["p_one_sided"], "ci95": main["ci95"],
           "levels": {k: {kk: vv for kk, vv in v.items() if kk != "d"} for k, v in out.items()}}  # fmt: skip
    res.update(ledger_metrics(main["d"], 1))
    return res


def record(res: dict, sha: str) -> None:
    store = ExperimentStore(STORE)
    rid = store.start_run(
        author="research:gold-vol-2026-12-06",
        git_commit=git_head(),
        entrypoint=ENTRYPOINT,
        datasets=[DatasetRef(f"{vd.OANDA[0]}@{vd.OANDA[1]}:{res.get('dataset_view', 'M1->daily_rv_total')}", sha)],
        feature_set_id=res["candidate"],
        hyperparameters={
            "trial_id": res["trial_id"],
            "candidate": res["candidate"],
            "baseline": res["baseline"],
            "h": res["h"],
            "metric": res["metric"],
            "prereg_sha256": PREREG_SHA,
            **({"addendum_sha256": res["addendum_sha256"]} if res.get("addendum_sha256") else {}),
        },
        seed=SEED,
        hardware=f"cpu x4 {platform.machine()}",
    )
    metrics = {
        k: float(v)
        for k, v in res.items()
        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))
    }
    store.finish_run(rid, metrics=metrics)
    res["run_id"] = rid


def stage_trials() -> None:
    if RESULTS.exists() and RESULTS.read_text().strip():
        raise SystemExit("results.jsonl already holds trials; a rerun would double N. Refusing.")
    if any(r.entrypoint == ENTRYPOINT for r in ExperimentStore(STORE).runs()):
        raise SystemExit(f"{STORE} already holds runs of {ENTRYPOINT}; refusing.")
    d = load_daily()
    fc = dict(np.load(WORK / "forecasts.npz"))
    sha = json.loads((WORK / "build_meta.json").read_text())["oanda"]["daily_sha256"]
    plan = [("T01", "ttm_zs", 1), ("T02", "ttm_zs", 5), ("T03", "ttm_zs", 22), ("T04", "ew", 1),
            ("T05", "ttm_ft", 1), ("T06", "loghar_rs", 1), ("T07", "loghar_cj", 1)]  # fmt: skip
    trials = []
    for tid, cand, h in plan:
        res = forecast_trial(tid, cand, h, fc, d.index)
        trials.append(res)
    model = chosen_forecaster(trials)
    trials.append(sizing_trial(fc, d, model))
    trials.append(aci_trial(fc, d, model))
    for res in trials:
        res["prereg_sha256"] = PREREG_SHA
        record(res, sha)
        with open(RESULTS, "a") as fh:
            fh.write(json.dumps(res, default=str) + "\n")
        print(f"{res['trial_id']} {res['candidate']:24s} h={res['h']:2d} n={res['oos_n']} diff={res['mean_diff']:.5f} "
              f"rel={res.get('rel_gain', float('nan')):+.4f} p={res['p_one_sided']:.4f} sharpe={res['sharpe']:+.4f}", flush=True)  # fmt: skip


def baselines_table(fc, d) -> list[dict]:
    first = int(fc["first_oos"])
    rows = []
    for h in HS:
        y = fc[f"y_{h}"]
        ok = np.zeros(len(y), bool)
        ok[first:] = True
        ok &= np.isfinite(y)
        for k in ("har", "loghar", "loghar_rs", "loghar_cj", "ewma", "ttm_zs", "ttm_ft", "ew"):
            ok &= np.isfinite(fc[f"{k}_F_{h}"])
        for k in ("har", "loghar", "loghar_rs", "loghar_cj", "ewma", "ttm_zs", "ttm_ft", "ew"):
            q = vm.qlike(y[ok], fc[f"{k}_F_{h}"][ok])
            m = (np.log(y[ok]) - fc[f"{k}_M_{h}"][ok]) ** 2
            rows.append(
                {"h": h, "model": k, "n": int(ok.sum()), "mean_qlike": float(q.mean()), "mse_log": float(m.mean())}
            )
    return rows


def stage_summarise() -> None:
    trials = [json.loads(x) for x in RESULTS.read_text().splitlines() if x.strip()]
    by = {t["trial_id"]: t for t in trials}
    pv = [by[t]["p_one_sided"] if t in by else 1.0 for t in FAMILY]
    adj = holm_adjust(pv)
    for t, a in zip(FAMILY, adj, strict=True):
        if t in by:
            by[t]["holm_p"] = a
            by[t]["holm_pass"] = bool(a < 0.05)
    dsr = trial_deflated_sharpe(ExperimentStore(STORE), entrypoint=ENTRYPOINT)
    dsr_d = dsr.__dict__ if hasattr(dsr, "dsr") else {"unmeasured": str(dsr)}
    dsr_ok = hasattr(dsr, "dsr") and dsr.dsr > 0.95
    for t in by.values():
        t["passes_after_correction"] = bool(t["holm_pass"] and dsr_ok)
    fc = dict(np.load(WORK / "forecasts.npz"))
    d = load_daily()
    # descriptive (not a decision criterion): the DSR if only the seven forecasting trials T01-T07 are counted
    from ml.validation.selection_bias import deflated_sharpe_from_moments

    fx = [by[t] for t in FAMILY[:7] if t in by]
    srs = np.array([t["sharpe"] for t in fx])
    best = fx[int(np.argmax(srs))]
    dsr7 = deflated_sharpe_from_moments(sharpe=best["sharpe"], n_obs=int(best["n_obs"]), skew=best["skew"],
                                        kurtosis=best["kurtosis"], n_trials=len(fx), trial_sharpe_variance=float(np.var(srs, ddof=1)))  # fmt: skip
    summary = {
        "descriptive_dsr_forecast_trials_only": {
            "best": best["trial_id"],
            "best_sharpe": best["sharpe"],
            "n_trials": len(fx),
            "dsr": getattr(dsr7, "value", str(dsr7)),
        },
        "prereg_sha256": PREREG_SHA,
        "entrypoint": ENTRYPOINT,
        "ledger": str(STORE.relative_to(ROOT)) if STORE.is_relative_to(ROOT) else str(STORE),
        "family_size": len(FAMILY),
        "addendum_sha256": ADDENDUM_SHA,
        "dsr": dsr_d,
        "dsr_criterion_pass": bool(dsr_ok),
        "any_trial_passes_after_correction": any(t["passes_after_correction"] for t in by.values()),
        "power": json.loads((HERE / "power.json").read_text()).get("power_at_published_effect"),
        "baselines_oos_common_sample": baselines_table(fc, d),
        "trials": [by[t] for t in FAMILY if t in by],
    }
    summary["any_forecasting_trial_passes"] = any(by[t]["holm_pass"] for t in FAMILY[:7] if t in by)
    # ex-post power (added after the trials; descriptive): se of the relative gain from each trial's own DM CI
    post = {}
    for t in FAMILY[:7]:
        r = by[t]
        se = (r["rel_gain_ci95"][1] - r["rel_gain_ci95"][0]) / (2 * stats.t.ppf(0.975, r["oos_n"] - 1))
        row = {"se_rel_gain": se}
        for m in (1, 9):
            row[f"mde80_m{m}"] = float((stats.norm.ppf(1 - 0.05 / m) + stats.norm.ppf(0.8)) * se)
            for eff in (0.013, 0.015, 0.018):
                row[f"power_m{m}_eff{eff}"] = float(1 - stats.norm.cdf(stats.norm.ppf(1 - 0.05 / m) - eff / se))
        post[t] = row
    summary["ex_post_power"] = post
    # sensitivity (added after the trials): Holm over the 9 trials plus the 8 descriptive cells of the loss
    # table that compare a candidate with Log-HAR at h=5/22 outside the declared family
    extra = {}
    for cand in ("ew", "ttm_ft", "loghar_rs", "loghar_cj"):
        for h in (5, 22):
            r = forecast_trial("X", cand, h, fc, d.index)
            extra[f"{cand}_h{h}"] = {
                "rel_gain": r["rel_gain"],
                "rel_gain_ci95": r["rel_gain_ci95"],
                "p_one_sided": r["p_one_sided"],
            }
    pv9 = pv[: len(FAMILY9)]
    adj17 = holm_adjust(pv9 + [v["p_one_sided"] for v in extra.values()])
    summary["sensitivity_holm_m17"] = {"extra_cells": extra,
                                       "holm_p_declared_trials": dict(zip(FAMILY9, adj17[: len(FAMILY9)], strict=True)),
                                       "holm_p_extra_cells": dict(zip(extra, adj17[len(FAMILY9):], strict=True))}  # fmt: skip
    adj18 = holm_adjust(pv + [v["p_one_sided"] for v in extra.values()])
    summary["sensitivity_holm_m18_with_T10"] = {"holm_p_declared_trials": dict(zip(FAMILY, adj18[: len(FAMILY)], strict=True)),
                                                "holm_p_extra_cells": dict(zip(extra, adj18[len(FAMILY):], strict=True))}  # fmt: skip
    summary["holm_family9_original"] = dict(zip(FAMILY9, holm_adjust(pv9), strict=True))
    if "T10" in by:
        t10r = by["T10"]
        t10r["risk_test_holm_pass"] = t10r["holm_pass"]
        t10r["passes_t10_rule"] = bool(
            t10r["holm_pass"] and t10r["mdd_no_worse_2bp_matched"] and t10r["es_no_worse_2bp_matched"]
        )
        t10r["passes_after_correction"] = bool(t10r["passes_t10_rule"] and dsr_ok)
        vruns = [r for r in ExperimentStore(STORE).runs() if r.entrypoint == ENTRYPOINT and r.finished]
        vs = np.array([float(r.metrics["sharpe"]) for r in vruns])
        own10 = deflated_sharpe_from_moments(sharpe=t10r["sharpe"], n_obs=int(t10r["n_obs"]), skew=t10r["skew"], kurtosis=t10r["kurtosis"],
                                             n_trials=len(vs), trial_sharpe_variance=float(np.var(vs, ddof=1)))  # fmt: skip
        summary["t10_own_dsr_n10"] = getattr(own10, "value", str(own10))
        # cumulative across the three 2026-12-06 studies (PREREG_ADDENDUM_T10 section 8; reported, not deciding)
        if OTHER_LEDGERS.exists():
            other = [r for r in ExperimentStore(OTHER_LEDGERS).runs() if r.finished]
            o_s = [float(r.metrics["sharpe"]) for r in other]
            o_p = [float(r.metrics.get("oos_p_value_vs_majority", 1.0)) for r in other]
            v_p = [float(r.metrics.get("p_one_sided", 1.0)) for r in vruns]
            v_id = [r.hyperparameters.get("trial_id") for r in vruns]
            cum = {"other_ledger": str(OTHER_LEDGERS), "other_runs": len(other), "vol_runs": len(vruns)}
            for N, drop_t10 in ((len(other) + len(vruns), False), (len(other) + len(vruns) - 1, True)):
                keep = [i for i, tid in enumerate(v_id) if not (drop_t10 and tid == "T10")]
                ps = o_p + [v_p[i] for i in keep]
                ss = np.array(o_s + [float(vs[i]) for i in keep])
                hadj = holm_adjust(ps)
                vh = dict(zip([v_id[i] for i in keep], hadj[len(o_p) :], strict=True))
                var = float(np.var(ss, ddof=1))
                row = {"N": N, "trial_sharpe_variance": var, "best_sharpe": float(ss.max()),
                       "bonferroni_p_T08": min(1.0, by["T08"]["p_one_sided"] * N), "holm_p_T08": vh.get("T08")}  # fmt: skip
                bi = int(np.argmax(ss))
                if bi >= len(o_s):
                    br = by[[v_id[i] for i in keep][bi - len(o_s)]]
                    bd = deflated_sharpe_from_moments(sharpe=br["sharpe"], n_obs=int(br["n_obs"]), skew=br["skew"], kurtosis=br["kurtosis"],
                                                      n_trials=N, trial_sharpe_variance=var)  # fmt: skip
                    row["best_run"], row["best_dsr"] = br["trial_id"], getattr(bd, "value", str(bd))
                row["bonferroni_p_T10"] = min(1.0, t10r["p_one_sided"] * N)
                row["holm_p_T10"] = vh.get("T10")
                td = deflated_sharpe_from_moments(sharpe=t10r["sharpe"], n_obs=int(t10r["n_obs"]), skew=t10r["skew"], kurtosis=t10r["kurtosis"],
                                                  n_trials=N, trial_sharpe_variance=var)  # fmt: skip
                row["t10_dsr"] = getattr(td, "value", str(td))
                cum[f"N{N}"] = row
            summary["cumulative_three_studies"] = cum
        if T10_CHECKS.exists():
            summary["no_lookahead_checks_t10"] = json.loads(T10_CHECKS.read_text())
    chk = HERE / "checks.json"
    if chk.exists():
        summary["no_lookahead_checks"] = json.loads(chk.read_text())
    (HERE / "summary.json").write_text(json.dumps(summary, indent=1, default=str))
    for t in FAMILY:
        r = by.get(t)
        if r:
            print(t, r["candidate"], r["h"], round(r["p_one_sided"], 4), round(r["holm_p"], 4), r["holm_pass"])
    print("DSR", dsr_d)


# ---------------------------------------------------------------- no-look-ahead checks
def stage_checks() -> None:
    s, _ = vd.load_oanda_m1()
    full_raw = vd.daily_measures(s)
    full, _ = vd.clean(full_raw)
    cols = ["rv_total", "rv", "gap2", "rs_pos", "rs_neg", "bpv", "r_cc", "n5", "coverage"]
    out = {}
    rng = np.random.default_rng(SEED)
    for cut in ("2018-06-29", "2021-12-31"):
        cut_ts = pd.Timestamp(cut, tz="UTC")
        res = {}
        for mode in ("truncate", "perturb"):
            if mode == "truncate":
                s2 = s[s.index < cut_ts]
            else:
                s2 = s.copy()
                post = s2.index >= cut_ts
                s2[post] = s2[post] * np.exp(
                    rng.normal(0, 0.002, int(post.sum()))
                )  # healer: ignore: one-off research script, not imported by production
            dd, _ = vd.clean(vd.daily_measures(s2))
            a = full[full.index < cut_ts - pd.Timedelta(days=0)]
            a = a[a.index <= (cut_ts - pd.Timedelta(days=1))]
            b = dd.reindex(a.index)
            same_rows = bool(dd[dd.index <= a.index[-1]].index.equals(a.index))
            maxdiff = float(np.nanmax(np.abs(a[cols].to_numpy(float) - b[cols].to_numpy(float))))
            fc_diff = {}
            for h in HS:
                n_a = len(a)
                first = int(np.searchsorted(full.index, OOS_START))
                for k in ("har", "loghar", "loghar_rs", "loghar_cj"):
                    f_full = vm.walk_har(full, k, h, first, len(full) - 1 - h)["F"][: n_a - h]
                    f_cut = vm.walk_har(dd, k, h, first, min(len(dd), n_a) - 1 - h)["F"][: n_a - h]
                    both = np.isfinite(f_full) & np.isfinite(f_cut)
                    fc_diff[f"{k}_h{h}"] = {"compared": int(both.sum()), "max_abs_rel_diff": float(np.max(np.abs(f_full[both] / f_cut[both] - 1))) if both.any() else None,
                                            "nan_mismatch": int((np.isfinite(f_full) != np.isfinite(f_cut)).sum())}  # fmt: skip
            res[mode] = {
                "sessions_compared": int(len(a)),
                "same_session_set": same_rows,
                "max_abs_diff_measures": maxdiff,
                "forecasts": fc_diff,
            }
        out[cut] = res
        print(cut, json.dumps({m: {k: v for k, v in r.items() if k != "forecasts"} for m, r in res.items()}))
        for m, r in res.items():
            worst = max((v["max_abs_rel_diff"] or 0) for v in r["forecasts"].values())
            mism = sum(v["nan_mismatch"] for v in r["forecasts"].values())
            print("  ", m, "worst forecast rel diff", worst, "nan mismatches", mism)
    tt = WORK / "ttm_check.json"
    if tt.exists():
        out["ttm_zero_shot"] = json.loads(tt.read_text())
    (HERE / "checks.json").write_text(json.dumps(out, indent=1))


# ---------------------------------------------------------------- T10 (PREREG_ADDENDUM_T10.md)
T10_BARS = WORK / "oanda_daily_ohlc.parquet"
T10_FC = WORK / "t10_forecasts.npz"
T10_CHECKS = HERE / "checks_t10.json"


def t10_pipeline(m1o: pd.DataFrame) -> dict:
    """M1 OHLC -> cleaned session set -> daily OHLC -> v -> Log-HAR forecasts -> target -> factor (production rule)."""
    import t10_daily as t10

    dm, _ = vd.clean(vd.daily_measures(m1o["close"]))
    bars = vd.daily_ohlc(m1o).reindex(dm.index)
    if bars[["open", "high", "low", "close"]].isna().any().any():
        raise SystemExit("a cleaned session has no OHLC bar")
    v_raw = t10.gk_gap_variance(bars["open"], bars["high"], bars["low"], bars["close"], bars["prev_close"], floor=0.0)
    v = t10.gk_gap_variance(bars["open"], bars["high"], bars["low"], bars["close"], bars["prev_close"])
    daily = pd.DataFrame({"open": bars["open"], "high": bars["high"], "low": bars["low"], "close": bars["close"],
                          "prev_close": bars["prev_close"], "v_gk": v,
                          "r_bar": np.log(bars["close"].to_numpy(float)) - np.log(bars["prev_close"].to_numpy(float))}, index=dm.index)  # fmt: skip  # healer: ignore: one-off research script, not imported by production
    cal = int(np.searchsorted(dm.index, CAL_START))
    fc = t10.forecasts(daily, cal, len(dm) - 2)
    fac, tgt, sig = t10.factor(fc["F"])
    return {"daily": daily, "rv_total": dm["rv_total"].to_numpy(float), "r_cc": dm["r_cc"].to_numpy(float),
            "F": fc["F"], "M": fc["M"], "factor": fac, "target": tgt, "sigma": sig, "cal": cal,
            "floor_hits": int((v_raw < t10.VAR_FLOOR).sum())}  # fmt: skip


def stage_t10_build() -> None:
    """Build bars and forecasts. Prints build checks only (no out-of-sample statistic)."""
    m1o, info = vd.load_oanda_m1_ohlc()
    out = t10_pipeline(m1o)
    d = load_daily()
    assert out["daily"].index.equals(d.index), "session set differs from the study's cleaned set"
    out["daily"].to_parquet(T10_BARS)
    np.savez_compressed(T10_FC, index=d.index.asi8, F=out["F"], M=out["M"], factor=out["factor"], target=out["target"],
                        sigma=out["sigma"], cal=out["cal"])  # fmt: skip
    rd = np.abs(out["daily"]["r_bar"].to_numpy() - d["r_cc"].to_numpy())
    meta = {"load": info, "sessions": len(d), "floor_hits": out["floor_hits"],
            "r_bar_vs_r_cc_max_abs_diff": float(np.nanmax(rd)), "r_bar_nan": int(np.isnan(out["daily"]["r_bar"]).sum()),
            "daily_ohlc_sha256": vd.frame_sha256(out["daily"], ["open", "high", "low", "close", "prev_close", "v_gk", "r_bar"]),
            "addendum_sha256": ADDENDUM_SHA}  # fmt: skip
    (WORK / "t10_build_meta.json").write_text(json.dumps(meta, indent=1))
    print(json.dumps(meta))


def stage_t10_checks() -> None:
    """PREREG_ADDENDUM_T10 section 10: prefix truncation and perturbation of the whole daily-bar pipeline."""
    m1o, _ = vd.load_oanda_m1_ohlc()
    full = t10_pipeline(m1o)
    idx = full["daily"].index
    rng = np.random.default_rng(SEED)
    out = {}
    keys = ("F", "factor", "target", "sigma")
    for cut in ("2018-06-29", "2021-12-31"):
        cut_ts = pd.Timestamp(cut, tz="UTC")
        n_a = int((idx <= cut_ts - pd.Timedelta(days=1)).sum())
        res = {}
        for mode in ("truncate", "perturb"):
            if mode == "truncate":
                m2 = m1o[m1o.index < cut_ts]
            else:
                m2 = m1o.copy()
                post = m2.index >= cut_ts
                f = np.exp(
                    rng.normal(0, 0.002, int(post.sum()))
                )  # healer: ignore: one-off research script, not imported by production
                m2.loc[post, ["open", "high", "low", "close"]] = (
                    m2.loc[post, ["open", "high", "low", "close"]].to_numpy() * f[:, None]
                )
            cut_out = t10_pipeline(m2)
            ci = cut_out["daily"].index
            same = bool(ci[ci <= idx[n_a - 1]].equals(idx[:n_a]))
            a = full["daily"].iloc[:n_a]
            b = cut_out["daily"].reindex(a.index)
            cols = ["open", "high", "low", "close", "prev_close", "v_gk", "r_bar"]
            md = float(np.nanmax(np.abs(a[cols].to_numpy(float) - b[cols].to_numpy(float))))
            nanm = int((np.isfinite(a[cols].to_numpy(float)) != np.isfinite(b[cols].to_numpy(float))).sum())
            cmp = {}
            for k in keys:
                x, y = full[k][: n_a - 1], cut_out[k][: n_a - 1]
                both = np.isfinite(x) & np.isfinite(y)
                cmp[k] = {"compared": int(both.sum()), "max_abs_diff": float(np.max(np.abs(x[both] - y[both]))) if both.any() else None,
                          "nan_mismatch": int((np.isfinite(x) != np.isfinite(y)).sum())}  # fmt: skip
            oos = int(np.searchsorted(idx, OOS_START))
            cmp["origins_compared_from_2015"] = max(0, n_a - 1 - oos)
            res[mode] = {
                "sessions_compared": n_a,
                "same_session_set": same,
                "max_abs_diff_bars": md,
                "nan_mismatch_bars": nanm,
                "pipeline": cmp,
            }
        out[cut] = res
        print(cut, json.dumps(res))
    ok = all(r["same_session_set"] and r["max_abs_diff_bars"] == 0 and r["nan_mismatch_bars"] == 0
             and all(r["pipeline"][k]["max_abs_diff"] == 0 and r["pipeline"][k]["nan_mismatch"] == 0 for k in keys)
             for c in out.values() for r in c.values())  # fmt: skip
    out["all_identical"] = bool(ok)
    T10_CHECKS.write_text(json.dumps(out, indent=1))
    print("ALL IDENTICAL", ok)


def _series_stats(net: np.ndarray) -> dict:
    return {"ann_mean_log_return": float(net.mean() * 252), "ann_vol": float(net.std(ddof=1) * math.sqrt(252)),
            "sharpe_ann": float(net.mean() / net.std(ddof=1) * math.sqrt(252)), "max_drawdown": _mdd(net), "es975": _es(net),
            "kurtosis": float(stats.kurtosis(net, fisher=False))}  # fmt: skip


def _block_test(ru: np.ndarray, rs: np.ndarray) -> tuple[dict, np.ndarray, np.ndarray, np.ndarray]:
    nb = len(ru) // 21
    lu = np.log(
        np.sqrt(np.mean(ru[: nb * 21].reshape(nb, 21) ** 2, axis=1))
    )  # healer: ignore: one-off research script, not imported by production
    ls = np.log(
        np.sqrt(np.mean(rs[: nb * 21].reshape(nb, 21) ** 2, axis=1))
    )  # healer: ignore: one-off research script, not imported by production
    db = np.abs(lu - lu.mean()) - np.abs(ls - ls.mean())
    return vm.dm_test(np.abs(lu - lu.mean()), np.abs(ls - ls.mean()), 1), db, lu, ls


def stage_t10() -> None:
    if not ADDENDUM_SHA or not (HERE / "PREREG_ADDENDUM_T10.sha256").read_text().startswith(ADDENDUM_SHA):
        raise SystemExit("PREREG_ADDENDUM_T10.md does not match its recorded sha256; refusing.")
    if RESULTS.exists() and any(
        json.loads(x).get("trial_id") == "T10" for x in RESULTS.read_text().splitlines() if x.strip()
    ):
        raise SystemExit("results.jsonl already holds T10; refusing.")
    if any(
        r.entrypoint == ENTRYPOINT and r.hyperparameters.get("trial_id") == "T10" for r in ExperimentStore(STORE).runs()
    ):
        raise SystemExit("ledger already holds a T10 run; refusing.")
    chk = json.loads(T10_CHECKS.read_text())
    if not chk.get("all_identical"):
        raise SystemExit("T10 no-look-ahead checks did not pass; refusing to score.")
    d = load_daily()
    bars = pd.read_parquet(T10_BARS)
    t10fc = dict(np.load(T10_FC))
    assert np.array_equal(t10fc["index"], d.index.asi8)
    fc = dict(np.load(WORK / "forecasts.npz"))
    first = int(fc["first_oos"])
    r = bars["r_bar"].to_numpy(float)
    pos = t10fc["factor"]
    t = np.arange(first, len(r) - 1)
    ru = r[t + 1]
    dpos = np.abs(pos[t] - pos[t - 1])
    gross = pos[t] * ru
    k = 1.0 / float(pos[t].mean())  # healer: ignore: one-off research script, not imported by production
    res_c = {}
    for c_bp in (0.0, 2.0, 5.0):
        c = c_bp * 1e-4
        net = gross - c * dpos
        matched = k * gross - c * k * dpos
        kv = np.std(ru) / np.std(net)
        dm, db, lu, ls = _block_test(ru, net)
        res_c[f"{c_bp:g}bp"] = {"sized_raw": _series_stats(net), "sized_matched_exposure": _series_stats(matched),
                                "sized_matched_vol_mdd": _mdd(net * kv), "sized_matched_vol_es975": _es(net * kv),
                                "block_test": {k2: dm[k2] for k2 in ("mean_diff", "dm_t", "p_one_sided", "ci95_low", "ci95_high", "nw_lag", "n")},
                                "vol_of_vol_unscaled": float(np.std(lu, ddof=1)), "vol_of_vol_scaled": float(np.std(ls, ddof=1)),
                                "cost_drag_ann": float(c * dpos.mean() * 252)}  # fmt: skip
        if c_bp == 2.0:
            prim, d_prim = dm, db
    uns = _series_stats(ru)
    p2 = res_c["2bp"]
    mdd_ok = p2["sized_matched_exposure"]["max_drawdown"] <= uns["max_drawdown"]
    es_ok = p2["sized_matched_exposure"]["es975"] <= uns["es975"]
    nb = len(t) // 21
    # tracking diagnostic (descriptive): daily-bar forecast vs the 1-minute RV target
    y = fc["y_1"][t]
    F10, F08 = t10fc["F"][t], fc["loghar_F_1"][t]
    ok = np.isfinite(y) & np.isfinite(F10) & np.isfinite(F08)
    burn = d.index < OOS_START
    s_burn = float(d["rv_total"].to_numpy()[burn].sum() / bars["v_gk"].to_numpy()[burn].sum())
    q08 = vm.qlike(y[ok], F08[ok])
    q10raw, q10s = vm.qlike(y[ok], F10[ok]), vm.qlike(y[ok], s_burn * F10[ok])
    dmq = vm.dm_test(q08, q10s, 1)
    sigma_star = float(np.std(d["r_cc"].to_numpy(float)[:first]))
    w08 = np.clip(
        sigma_star / np.sqrt(fc["loghar_F_1"][t]), 0.0, 2.0
    )  # healer: ignore: one-off research script, not imported by production
    track = {"n": int(ok.sum()),
             "pearson_logF_logy_T10": float(np.corrcoef(np.log(F10[ok]), np.log(y[ok]))[0, 1]),  # healer: ignore: one-off research script, not imported by production
             "pearson_logF_logy_T08": float(np.corrcoef(np.log(F08[ok]), np.log(y[ok]))[0, 1]),  # healer: ignore: one-off research script, not imported by production
             "spearman_F_y_T10": float(stats.spearmanr(F10[ok], y[ok]).statistic),
             "spearman_F_y_T08": float(stats.spearmanr(F08[ok], y[ok]).statistic),
             "pearson_logF_T10_logF_T08": float(np.corrcoef(np.log(F10[ok]), np.log(F08[ok]))[0, 1]),  # healer: ignore: one-off research script, not imported by production
             "burn_in_scale_s": s_burn, "qlike_T08": float(q08.mean()), "qlike_T10_raw": float(q10raw.mean()),
             "qlike_T10_scaled": float(q10s.mean()), "qlike_rel_diff_T10_scaled_vs_T08": dmq["mean_diff"] / float(q08.mean()),
             "qlike_rel_diff_ci95": [dmq["ci95_low"] / float(q08.mean()), dmq["ci95_high"] / float(q08.mean())],
             "dm_t_T10_better": dmq["dm_t"],
             "pearson_log_factor_T10_log_weight_T08": float(np.corrcoef(np.log(pos[t]), np.log(np.maximum(w08, 1e-12)))[0, 1])}  # fmt: skip  # healer: ignore: one-off research script, not imported by production
    res = {
        "trial_id": "T10", "experiment": 3, "candidate": "vol_target_daily_gk_loghar(target=median252,cap=2.0,cost=2bp)",
        "baseline": "unscaled", "h": 1, "metric": "abs_dev_log_block_vol_net2bp", "oos_n": int(nb),
        "oos_start": str(d.index[t[0] + 1].date()), "oos_end": str(d.index[t[nb * 21 - 1] + 1].date()),
        "mean_diff": prim["mean_diff"], "dm_t": prim["dm_t"], "p_one_sided": prim["p_one_sided"],
        "ci95": [prim["ci95_low"], prim["ci95_high"]], "nw_lag": prim["nw_lag"],
        "mean_factor": float(pos[t].mean()), "exposure_match_k": k, "share_at_cap": float((pos[t] >= 2.0).mean()),  # healer: ignore: one-off research script, not imported by production
        "share_factor_lt_1": float((pos[t] < 1.0).mean()), "min_factor": float(pos[t].min()), "max_factor": float(pos[t].max()),
        "turnover_mean_abs_dpos": float(dpos.mean()), "turnover_ann": float(dpos.mean() * 252),
        "vol_of_vol_unscaled": p2["vol_of_vol_unscaled"], "vol_of_vol_scaled": p2["vol_of_vol_scaled"],
        "vol_of_vol_ratio": p2["vol_of_vol_scaled"] / p2["vol_of_vol_unscaled"],
        "unsized": uns, "by_cost": res_c, "mdd_no_worse_2bp_matched": bool(mdd_ok), "es_no_worse_2bp_matched": bool(es_ok),
        "tracking_diagnostic": track, "addendum_sha256": ADDENDUM_SHA, "dataset_view": "M1->daily_ohlc_21utc->gk_gap",
        "note": "risk measurement only; net-of-cost returns and Sharpes are descriptive, no return claim",
    }  # fmt: skip
    res.update(ledger_metrics(d_prim, 1))
    res["prereg_sha256"] = PREREG_SHA
    sha = json.loads((WORK / "t10_build_meta.json").read_text())["daily_ohlc_sha256"]
    record(res, sha)
    with open(RESULTS, "a") as fh:
        fh.write(json.dumps(res, default=str) + "\n")
    print(json.dumps({k2: v for k2, v in res.items() if k2 not in ("by_cost",)}, default=str, indent=1))
    print(json.dumps(res_c, indent=1))


if __name__ == "__main__":
    np.seterr(all="ignore")
    {
        "forecasts": stage_forecasts,
        "trials": stage_trials,
        "summarise": stage_summarise,
        "checks": stage_checks,
        "t10_build": stage_t10_build,
        "t10_checks": stage_t10_checks,
        "t10": stage_t10,
    }[sys.argv[1]]()
