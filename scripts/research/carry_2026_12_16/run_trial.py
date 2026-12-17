"""Run edge plan idea 2 (currency carry) once, exactly as PREREG.md (same directory) says.

Usage:
    python scripts/research/carry_2026_12_16/fetch_rates.py   # needs fred.stlouisfed.org
    python scripts/research/carry_2026_12_16/run_trial.py

Writes results.json beside this file and appends one record to the Gate M
trial ledger. Refuses to run, and writes nothing, if any rate file is missing.
Reads no observation dated on or after 2024-07-10.
"""

from __future__ import annotations

import hashlib
import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]

SEALED = pd.Timestamp("2024-07-10")
LAST_HOLD_END_MONTH = pd.Period("2024-06", freq="M")
COST = 0.0006  # 6 bps per unit of notional traded
ADMIN_FEE = 0.0100  # OANDA US "other currency pairs" average annualised admin fee
STRESS_ADMIN_FEE = 0.0200  # information only
TRADE_EPS = 0.01
MAX_FFILL_MONTHS = 3
N_LONG = N_SHORT = 3
MIN_RANKED = 6

CCYS = ("AUD", "CAD", "CHF", "EUR", "GBP", "JPY", "NZD", "USD")
# pair file, FRED series, True when the file quotes USD per unit of the currency
SPOT = {
    "EUR": ("EUR_USD.csv", "DEXUSEU", True),
    "GBP": ("GBP_USD.csv", "DEXUSUK", True),
    "AUD": ("AUD_USD.csv", "DEXUSAL", True),
    "NZD": ("NZD_USD.csv", "DEXUSNZ", True),
    "JPY": ("USD_JPY.csv", "DEXJPUS", False),
    "CHF": ("USD_CHF.csv", "DEXSZUS", False),
    "CAD": ("USD_CAD.csv", "DEXCAUS", False),
}
RATES = {
    "USD": "IR3TIB01USM156N",
    "EUR": "IR3TIB01EZM156N",
    "GBP": "IR3TIB01GBM156N",
    "JPY": "IR3TIB01JPM156N",
    "CHF": "IR3TIB01CHM156N",
    "AUD": "IR3TIB01AUM156N",
    "NZD": "IR3TIB01NZM156N",
    "CAD": "IR3TIB01CAM156N",
}


class MissingInput(RuntimeError):
    """A file the pre-registration names is not present; nothing is run or recorded."""


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _read_fred(p: Path, sid: str) -> pd.Series:
    df = pd.read_csv(p, dtype=str)
    if df.shape[1] != 2 or df.columns[1].strip() != sid:
        raise ValueError(f"{p.name}: expected columns (date, {sid}), got {list(df.columns)}")
    s = pd.to_numeric(df.iloc[:, 1].str.strip().replace({".": None, "": None}), errors="coerce")
    s.index = pd.to_datetime(df.iloc[:, 0])
    return s.dropna().sort_index()


def load(rate_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, str]]:
    """(USD value of one unit of each non-USD currency on common dates, monthly rates, sources)."""
    missing = [sid for sid in RATES.values() if not (rate_dir / f"{sid}.csv").is_file()]
    if missing:
        raise MissingInput(f"rate files missing in {rate_dir}: {missing}; run fetch_rates.py first")
    sources: dict[str, str] = {}
    spot = {}
    for ccy, (name, sid, usd_per_unit) in SPOT.items():
        p = REPO / "data/real/multi" / name
        s = _read_fred(p, sid)
        spot[ccy] = s if usd_per_unit else 1.0 / s
        sources[f"spot:{ccy}"] = f"fred:{sid}:{sha(p)}"
    S = pd.DataFrame(spot).dropna(how="any")  # common dates only
    S = S[S.index < SEALED]
    rates = {}
    for ccy, sid in RATES.items():
        p = rate_dir / f"{sid}.csv"
        r = _read_fred(p, sid)
        r = r[r.index < SEALED]
        r.index = r.index.to_period("M")
        rates[ccy] = r[~r.index.duplicated(keep="last")]
        sources[f"rate:{ccy}"] = f"fred:{sid}:{sha(p)}"
    R = pd.DataFrame(rates).sort_index()
    assert S.index.max() < SEALED and (S > 0).all().all()
    return S, R, sources


def target_weights(signal: pd.Series) -> dict[str, float]:
    """Long the 3 highest, short the 3 lowest; ties by currency code. Empty when < 6 are ranked."""
    ranked = signal.dropna()
    if len(ranked) < MIN_RANKED:
        return {}
    order = sorted(ranked.index, key=lambda c: (-float(ranked[c]), c))
    w = dict.fromkeys(order[:N_LONG], 1.0 / N_LONG)
    w.update(dict.fromkeys(order[-N_SHORT:], -1.0 / N_SHORT))
    return w


def holding_rates(R: pd.DataFrame, month: pd.Period) -> pd.Series:
    """Rates accrued in a calendar month: that month, else the latest up to 3 months earlier."""
    window = R.loc[(R.index >= month - MAX_FFILL_MONTHS) & (R.index <= month)]
    out = window.ffill().iloc[-1] if len(window) else pd.Series(np.nan, index=R.columns)
    if out.isna().any():
        raise MissingInput(f"no rate within {MAX_FFILL_MONTHS} months for {list(out[out.isna()].index)} in {month}")
    return out


def run_book(S: pd.DataFrame, R: pd.DataFrame, admin_fee: float = ADMIN_FEE, weights_fn=None) -> dict:
    """Daily net returns of the book PREREG.md defines; `weights_fn(signal)` defaults to carry."""
    weights_fn = weights_fn or target_weights
    dates = S.index
    month = dates.to_period("M")
    rebal = pd.Series(dates, index=dates).groupby(month).max()
    rebal = rebal[rebal.index < LAST_HOLD_END_MONTH]  # a book decided at end of June 2024 is not held
    non_usd = [c for c in CCYS if c != "USD"]
    w_prev = dict.fromkeys(CCYS, 0.0)
    rets, gross_by_day, trades, months = [], [], 0, []
    for m, t0 in rebal.items():
        signal = R.loc[m - 1] if (m - 1) in R.index else pd.Series(np.nan, index=R.columns)
        w_new = dict.fromkeys(CCYS, 0.0) | weights_fn(signal.reindex(list(CCYS)))
        nxt = rebal.index[rebal.index > m]
        if not len(nxt):
            break
        t1 = rebal[nxt[0]]
        seg = dates[(dates > t0) & (dates <= t1)]
        if not len(seg):
            continue
        turn = sum(abs(w_new[c] - w_prev[c]) for c in non_usd)
        trades += sum(abs(w_new[c] - w_prev[c]) > TRADE_EPS for c in non_usd)
        gross = sum(abs(w_new[c]) for c in non_usd)
        prev = t0
        for i, t in enumerate(seg):
            d = (t - prev).days
            ir = holding_rates(R, t.to_period("M"))
            r = 0.0
            for c in non_usd:
                if w_new[c]:
                    spot_r = S.at[t, c] / S.at[prev, c] - 1.0
                    r += w_new[c] * (spot_r + (ir[c] - ir["USD"]) * d / 36500.0)
            r -= admin_fee * d / 365.0 * gross
            if i == 0:
                r -= COST * turn
            rets.append((t, r))
            gross_by_day.append(gross)
            prev = t
        months.append({"month": str(m), "weights": {c: round(v, 6) for c, v in w_new.items() if v}})
        w_prev = w_new
    ser = pd.Series([r for _, r in rets], index=pd.DatetimeIndex([t for t, _ in rets]))
    return {"returns": ser, "trades": int(trades), "mean_gross": float(np.mean(gross_by_day)) if gross_by_day else 0.0,
            "months": months}  # fmt: skip


def benchmark_weights(k: float):
    return lambda signal: {c: k for c in CCYS if c != "USD"}


def sharpe_ann(r: pd.Series) -> float:
    return float(r.mean() / r.std() * math.sqrt(252)) if len(r) > 1 and r.std() > 0 else float("nan")


def max_dd(r: pd.Series) -> float:
    if r.isna().any():
        raise ValueError("max_dd needs a NaN-free return series")
    eq = (1 + r).cumprod()  # healer: ignore — r is checked NaN-free on the line above
    return float((eq / eq.cummax() - 1).min())


def all_branch_trials(ledger_rel: str) -> dict[str, float]:
    refs = subprocess.run(["git", "for-each-ref", "--format=%(refname)", "refs/remotes/origin"],
                          cwd=REPO, capture_output=True, text=True, check=True).stdout.split()  # fmt: skip
    seen: dict[str, float] = {}
    for ref in refs + ["HEAD"]:
        r = subprocess.run(["git", "show", f"{ref}:{ledger_rel}"], cwd=REPO, capture_output=True, text=True,
                           check=False)  # fmt: skip
        if r.returncode:
            continue
        for line in r.stdout.splitlines():
            if line.strip():
                rec = json.loads(line)
                seen.setdefault(rec["config_hash"], float(rec["metrics"]["sharpe"]))
    return seen


def main() -> int:
    sys.path.insert(0, str(REPO))
    from ml.validation import trial_ledger
    from ml.validation.selection_bias import SharpeTest, deflated_sharpe

    try:
        S, R, sources = load(HERE / "rates")
    except MissingInput as exc:
        print(f"NOT RUN: {exc}", file=sys.stderr)
        return 2
    cand = run_book(S, R)
    C = cand["returns"]
    assert C.index.max() < SEALED
    k = cand["mean_gross"] / 7.0
    bench = run_book(S, R, weights_fn=benchmark_weights(k))
    B = bench["returns"]
    stress = run_book(S, R, admin_fee=STRESS_ADMIN_FEE)["returns"]

    half = len(C) // 2
    halves = {n: {"from": str(c.index[0].date()), "to": str(c.index[-1].date()), "n": int(len(c)),
                  "sharpe": sharpe_ann(c)} for n, c in (("first", C.iloc[:half]), ("second", C.iloc[half:]))}  # fmt: skip

    ledger = REPO / trial_ledger.DEFAULT_LEDGER
    code_sha, prereg_sha = sha(Path(__file__)), sha(HERE / "PREREG.md")
    config = {"lane": "edge-plan-2026-12-14", "trial": "EP2_FXCarry_Top3Bottom3_Monthly",
              "code_sha256": code_sha, "prereg_sha256": prereg_sha, "sources": sources,
              "cost_bps_per_unit_traded": 6.0, "financing": "3m interbank differential, 1.00%/yr admin fee"}  # fmt: skip
    m = pd.Series(C.to_numpy())
    metrics = {"sharpe": float(m.mean() / m.std()), "n_obs": float(len(m)),
               "skew": float(m.skew()), "kurtosis": float(m.kurt() + 3.0)}  # fmt: skip
    appended = trial_ledger.append(ledger, config, metrics)

    union = all_branch_trials(str(trial_ledger.DEFAULT_LEDGER))
    union.setdefault(trial_ledger.config_hash(config), metrics["sharpe"])
    srs = list(union.values())
    var_u = float(np.var(srs, ddof=1))
    dsr_u = deflated_sharpe(C.tolist(), n_trials=len(srs), trial_sharpe_variance=var_u, autocorrelation_adjusted=True)
    local = [t["metrics"]["sharpe"] for t in trial_ledger.distinct_trials(ledger)]
    dsr_l = deflated_sharpe(C.tolist(), n_trials=len(local), trial_sharpe_variance=float(np.var(local, ddof=1)),
                            autocorrelation_adjusted=True)  # fmt: skip
    dsr_val = dsr_u.value if isinstance(dsr_u, SharpeTest) else None

    s_c, dd_c, dd_b = sharpe_ann(C), max_dd(C), max_dd(B)
    bars = {
        "1_dsr_ge_0.95": dsr_val is not None and dsr_val >= 0.95,
        "2_net_sharpe_gt_0.5": s_c > 0.5,
        "3_trades_ge_100": cand["trades"] >= 100,
        "4_both_halves_positive": all(h["sharpe"] > 0 for h in halves.values()),
        "5_maxdd_le_1.5x_benchmark": abs(dd_c) <= 1.5 * abs(dd_b),
    }
    res = {
        "trial": config["trial"], "verdict": "PASS" if all(bars.values()) else "FAIL", "bars": bars,
        "candidate": {"sharpe_ann": s_c, "max_drawdown": dd_c, "n_days": int(len(C)),
                      "from": str(C.index[0].date()), "to": str(C.index[-1].date()),
                      "ann_return": float(C.mean() * 252), "ann_vol": float(C.std() * math.sqrt(252)),
                      "trades": cand["trades"], "mean_gross": cand["mean_gross"]},
        "benchmark": {"k_per_currency": k, "sharpe_ann": sharpe_ann(B), "max_drawdown": dd_b},
        "stress_admin_fee_2pct": {"sharpe_ann": sharpe_ann(stress), "max_drawdown": max_dd(stress)},
        "halves": halves,
        "dsr_all_branches": {"value": dsr_val, "n_trials": len(srs), "trial_sharpe_variance": var_u,
                             "unmeasured": None if isinstance(dsr_u, SharpeTest) else str(dsr_u)},
        "dsr_this_branch_ledger": {"value": dsr_l.value if isinstance(dsr_l, SharpeTest) else None,
                                   "n_trials": len(local)},
        "ledger_appended": appended, "ledger_metrics": metrics, "config_hash": trial_ledger.config_hash(config),
        "months": cand["months"], "sources": sources, "code_sha256": code_sha, "prereg_sha256": prereg_sha,
    }  # fmt: skip
    (HERE / "results.json").write_text(json.dumps(res, indent=1, default=str) + "\n")
    print(json.dumps({k: res[k] for k in ("verdict", "bars", "candidate", "benchmark", "stress_admin_fee_2pct",
                                          "halves", "dsr_all_branches", "dsr_this_branch_ledger")}, indent=1))  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
