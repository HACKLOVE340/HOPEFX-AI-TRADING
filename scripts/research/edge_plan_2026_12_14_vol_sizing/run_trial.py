"""Run edge plan idea 1 once, exactly as PREREG.md (same directory) says.

Usage: python scripts/research/edge_plan_2026_12_14_vol_sizing/run_trial.py

Writes results.json beside this file and appends one record to the Gate M
trial ledger. Reads no bar dated on or after 2024-07-10.
"""

from __future__ import annotations

import gzip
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
sys.path.insert(0, str(REPO))

from risk.vol_targeting import t10_series
from ml.validation import trial_ledger
from ml.validation.selection_bias import SharpeTest, deflated_sharpe

SEALED = pd.Timestamp("2024-07-10")
COST = 0.0006  # 6 bps per unit of notional traded
TRADE_EPS = 0.01
LEDGER = REPO / trial_ledger.DEFAULT_LEDGER
LEDGER_REL = str(trial_ledger.DEFAULT_LEDGER)

FRED = {
    "EURUSD": "EUR_USD.csv",
    "GBPUSD": "GBP_USD.csv",
    "AUDUSD": "AUD_USD.csv",
    "NZDUSD": "NZD_USD.csv",
    "USDJPY": "USD_JPY.csv",
    "USDCHF": "USD_CHF.csv",
    "USDCAD": "USD_CAD.csv",
}
NOT_MEASURED = {"XAGUSD": "LBMA silver fix: provenance not recorded, licence NEEDS REVIEW"}


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load() -> tuple[dict[str, pd.Series], dict[str, str]]:
    closes: dict[str, pd.Series] = {}
    sources: dict[str, str] = {}
    for sym, name in FRED.items():
        p = REPO / "data/real/multi" / name
        df = pd.read_csv(p)
        s = pd.to_numeric(df.iloc[:, 1], errors="coerce")
        s.index = pd.to_datetime(df.iloc[:, 0])
        closes[sym], sources[sym] = s.dropna(), f"fred:{sha(p)}"
    p = REPO / "data/frozen/XAUUSD_40Y_frozen.csv"
    df = pd.read_csv(p, parse_dates=["Date"])
    s = df.set_index("Date")["close"].astype(float)
    closes["XAUUSD"], sources["XAUUSD"] = s[s.index >= pd.Timestamp("2020-01-01")], f"frozen:{sha(p)}"
    for sym in ("BTCUSD", "ETHUSD"):
        p = REPO / f"data/approved_sources/ohlcv/{sym}_D1.csv.gz"
        with gzip.open(p) as fh:
            df = pd.read_csv(fh)
        idx = pd.to_datetime(df["timestamp_utc"]).dt.tz_localize(None).dt.normalize()
        s = pd.Series(df["close"].astype(float).to_numpy(), index=idx)
        closes[sym], sources[sym] = s[s.index.dayofweek < 5], f"coinbase:{sha(p)}"
    for sym in closes:
        s = closes[sym].sort_index()
        s = s[~s.index.duplicated(keep="last")]
        closes[sym] = s[s.index < SEALED]
        assert closes[sym].index.max() < SEALED and (closes[sym] > 0).all()
    return closes, sources


def sleeves(c: pd.Series) -> tuple[pd.Series, pd.Series, pd.Series, int, int]:
    """(candidate net, benchmark net, factor) dated by the return day, trades, floor hits."""
    prev = c.to_numpy()[:-1]
    c1 = c.iloc[1:]  # the first bar has no previous close, so it starts the variance series
    ts = ((c1.index - pd.Timestamp("1970-01-01")) / pd.Timedelta(seconds=1)).to_numpy(dtype=float)
    x = c1.to_numpy()
    frame = pd.DataFrame({"ts": ts, "open": x, "high": x, "low": x, "close": x, "prev_close": prev})
    out = t10_series(frame)
    active = np.isfinite(out["target"]) & np.isfinite(out["sigma"]) & (out["sigma"] > 0)
    f = pd.Series(np.where(active, out["factor"], np.nan), index=c1.index).reindex(c.index)
    # The scored outcome (return t -> t+1, decided at t), not a feature.
    r_next = c.pct_change().shift(-1)  # healer: ignore
    keep = f.notna() & r_next.notna()
    f, r = f[keep], r_next[keep]
    dprev = f.shift(1).fillna(0.0)
    turn = (f - dprev).abs()
    cand = f * r - COST * turn
    k = float(f.mean())
    bench = k * r
    bench.iloc[0] -= COST * k
    # date each return by the day it is earned (t+1)
    nxt = pd.Series(c.index[1:], index=c.index[:-1])
    new_idx = pd.DatetimeIndex(nxt.reindex(f.index).to_numpy())
    cand.index = bench.index = f.index = new_idx
    trades = int((turn > TRADE_EPS).sum())
    return cand, bench, f, trades, int(out["floor_hits"])


def sharpe_ann(r: pd.Series) -> float:
    return float(r.mean() / r.std() * math.sqrt(252)) if len(r) > 1 and r.std() > 0 else float("nan")


def max_dd(r: pd.Series) -> float:
    eq = (1 + r.dropna()).cumprod()  # a missing return must not poison every later equity value
    return float((eq / eq.cummax() - 1).min())


def all_branch_trials() -> dict[str, float]:
    refs = subprocess.run(["git", "for-each-ref", "--format=%(refname)", "refs/remotes/origin"],
                          cwd=REPO, capture_output=True, text=True, check=True).stdout.split()  # fmt: skip
    seen: dict[str, float] = {}
    for ref in refs + ["HEAD"]:
        r = subprocess.run(
            ["git", "show", f"{ref}:{LEDGER_REL}"], cwd=REPO, capture_output=True, text=True, check=False
        )
        if r.returncode:
            continue
        for line in r.stdout.splitlines():
            if line.strip():
                rec = json.loads(line)
                seen.setdefault(rec["config_hash"], float(rec["metrics"]["sharpe"]))
    return seen


def main() -> int:
    closes, sources = load()
    cands, benches, per = {}, {}, {}
    total_trades = 0
    for sym, c in closes.items():
        cand, bench, f, trades, floors = sleeves(c)
        cands[sym], benches[sym] = cand, bench
        total_trades += trades
        per[sym] = {
            "first_active": str(f.index.min().date()), "last": str(f.index.max().date()), "days": int(len(f)),
            "mean_factor": float(f.mean()), "trades": trades, "floor_hits": floors,
            "sharpe_candidate": sharpe_ann(cand), "sharpe_benchmark": sharpe_ann(bench),
            "maxdd_candidate": max_dd(cand), "maxdd_benchmark": max_dd(bench),
        }  # fmt: skip
    C = pd.DataFrame(cands).sort_index().mean(axis=1, skipna=True).dropna()
    B = pd.DataFrame(benches).sort_index().mean(axis=1, skipna=True).reindex(C.index)
    assert C.index.max() < SEALED

    half = len(C) // 2
    halves = {}
    for name, sl in (("first", slice(0, half)), ("second", slice(half, None))):
        c, b = C.iloc[sl], B.iloc[sl]
        halves[name] = {"from": str(c.index[0].date()), "to": str(c.index[-1].date()), "n": int(len(c)),
                        "sharpe_candidate": sharpe_ann(c), "sharpe_benchmark": sharpe_ann(b)}  # fmt: skip

    code_sha = sha(Path(__file__))
    prereg_sha = sha(HERE / "PREREG.md")
    config = {"lane": "edge-plan-2026-12-14", "trial": "EP1_VolManagedSizing_T10_vs_FixedSize",
              "code_sha256": code_sha, "prereg_sha256": prereg_sha, "sources": sources,
              "cost_bps_per_unit_traded": 6.0, "financing": "not charged (no data)"}  # fmt: skip
    m = pd.Series(C.to_numpy())
    metrics = {"sharpe": float(m.mean() / m.std()), "n_obs": float(len(m)),
               "skew": float(m.skew()), "kurtosis": float(m.kurt() + 3.0)}  # fmt: skip
    appended = trial_ledger.append(LEDGER, config, metrics)

    union = all_branch_trials()  # HEAD's ledger now carries this trial
    union.setdefault(trial_ledger.config_hash(config), metrics["sharpe"])
    srs = list(union.values())
    var_u = float(np.var(srs, ddof=1))
    dsr_u = deflated_sharpe(C.tolist(), n_trials=len(srs), trial_sharpe_variance=var_u, autocorrelation_adjusted=True)
    local = [t["metrics"]["sharpe"] for t in trial_ledger.distinct_trials(LEDGER)]
    dsr_l = deflated_sharpe(C.tolist(), n_trials=len(local), trial_sharpe_variance=float(np.var(local, ddof=1)),
                            autocorrelation_adjusted=True)  # fmt: skip

    s_c, s_b = sharpe_ann(C), sharpe_ann(B)
    dd_c, dd_b = max_dd(C), max_dd(B)
    dsr_val = dsr_u.value if isinstance(dsr_u, SharpeTest) else None
    bars = {
        "1_dsr_ge_0.95": dsr_val is not None and dsr_val >= 0.95,
        "2_net_sharpe_gt_0.5": s_c > 0.5,
        "3_trades_ge_100": total_trades >= 100,
        "4_both_halves": all(
            h["sharpe_candidate"] > 0 and h["sharpe_candidate"] > h["sharpe_benchmark"] for h in halves.values()
        ),
        "5_maxdd_le_1.5x_benchmark": abs(dd_c) <= 1.5 * abs(dd_b),
        "6_sharpe_gt_benchmark": s_c > s_b,
    }
    verdict = "PASS pending financing" if all(bars.values()) else "FAIL"
    res = {
        "trial": config["trial"], "verdict": verdict, "bars": bars,
        "candidate": {"sharpe_ann": s_c, "max_drawdown": dd_c, "n_days": int(len(C)),
                      "from": str(C.index[0].date()), "to": str(C.index[-1].date()),
                      "ann_return": float(C.mean() * 252), "ann_vol": float(C.std() * math.sqrt(252))},
        "benchmark": {"sharpe_ann": s_b, "max_drawdown": dd_b,
                      "ann_return": float(B.mean() * 252), "ann_vol": float(B.std() * math.sqrt(252))},
        "trades": total_trades, "halves": halves,
        "dsr_all_branches": {"value": dsr_val, "n_trials": len(srs), "trial_sharpe_variance": var_u,
                             "sr0_per_obs": dsr_u.benchmark if isinstance(dsr_u, SharpeTest) else None,
                             "unmeasured": None if isinstance(dsr_u, SharpeTest) else str(dsr_u)},
        "dsr_this_branch_ledger": {"value": dsr_l.value if isinstance(dsr_l, SharpeTest) else None,
                                   "n_trials": len(local)},
        "ledger_appended": appended, "ledger_metrics": metrics, "config_hash": trial_ledger.config_hash(config),
        "per_symbol": per, "not_measured": NOT_MEASURED, "sources": sources,
        "code_sha256": code_sha, "prereg_sha256": prereg_sha,
    }  # fmt: skip
    (HERE / "results.json").write_text(json.dumps(res, indent=1, default=str) + "\n")
    print(json.dumps({k: res[k] for k in ("verdict", "bars", "candidate", "benchmark", "trades", "halves",
                                          "dsr_all_branches", "dsr_this_branch_ledger")}, indent=1))  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
