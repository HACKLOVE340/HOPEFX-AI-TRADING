"""Run the pre-registered FOMC/CPI day sizing test (PREREG.md in this directory) once.

Research only: no order, no registry, no model file, no risk setting. It refuses to run twice
(RESULTS.json present, or T1-T4 with these configurations already in the Gate M ledger).

    python scripts/research/event_sizing_2026_12_13/run_event_sizing.py
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

from ml.cached_series import clean_since, load_cached_daily
from ml.validation import trial_ledger
from ml.validation.block_bootstrap import date_block_bootstrap
from ml.validation.multiple_testing import holm_adjust
from ml.validation.selection_bias import SharpeTest, deflated_sharpe

HERE = Path(__file__).resolve().parent
PREREG = HERE / "PREREG.md"
EVENTS = HERE / "events.json"
RESULTS = HERE / "RESULTS.json"
LEDGER = REPO / trial_ledger.DEFAULT_LEDGER

PREREG_SHA256 = "b3d0f278d9d49a2dbdb461498e49d40708bc6651e5e026dca00e7fb500db0b12"
EVENTS_SHA256 = "84d07f7b80b8b936fd22028f9dc221d34357dff8604c0f3f01770a320254b40f"
SEAL = pd.Timestamp("2024-07-10", tz="UTC")
LANE = "event-sizing-2026-12-13"
COST_PRIMARY = 4.1
COST_STRESS = 6.0
BLOCK, N_BOOT, SEED = 20, 2000, 42
TRIALS = {"T1": ("gold", "FLAT"), "T2": ("gold", "DOUBLE"), "T3": ("crypto", "FLAT"), "T4": ("crypto", "DOUBLE")}
EXPOSURE = {"FLAT": 0.0, "DOUBLE": 2.0}
DESCRIPTIVE_FX = ["EURUSD", "GBPUSD", "USDJPY", "USDCHF", "AUDUSD"]


class IntegrityStop(RuntimeError):
    """A pre-run check failed; nothing was computed or recorded."""


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _load(symbol: str) -> tuple[pd.Series, dict[str, Any]]:
    c = load_cached_daily(symbol, since=clean_since(symbol))
    f = c.frame[c.frame.index < SEAL]
    if (f.index >= SEAL).any():
        raise IntegrityStop(f"{symbol}: a bar on or after the seal survived the cut")
    close = f["close"].astype(float)
    if (close <= 0).any() or not np.isfinite(close).all():
        raise IntegrityStop(f"{symbol}: non-positive or non-finite close")
    r = np.log(close).diff().dropna()
    r.index = r.index.normalize()
    meta = {
        "file": str(Path(c.source).relative_to(REPO)),
        "file_sha256": _sha(Path(c.source)),
        "rows_used": int(len(f)),
        "first_bar": str(f.index[0].date()),
        "last_bar": str(f.index[-1].date()),
    }
    return r, meta


def _event_sets() -> dict[str, set[pd.Timestamp]]:
    e = json.loads(EVENTS.read_text())
    conv = lambda xs: {pd.Timestamp(x, tz="UTC") for x in xs if pd.Timestamp(x, tz="UTC") < SEAL}  # noqa: E731
    fomc, cpi = conv(e["fomc_statement_days"]["dates"]), conv(e["cpi_release_days"]["dates"])
    return {"ALL": fomc | cpi, "FOMC": fomc, "CPI": cpi}


def _runs_last(flag: np.ndarray) -> np.ndarray:
    """True on the last bar of each run of consecutive flagged bars."""
    nxt = np.append(flag[1:], False)
    return flag & ~nxt


def sized(base: pd.Series, events: set[pd.Timestamp], rule: str, cost_rt_bp: float) -> pd.Series:
    flag = base.index.isin(list(events))
    expo = np.where(flag, EXPOSURE[rule], 1.0)
    cost = np.where(_runs_last(flag), cost_rt_bp * 1e-4, 0.0)
    return pd.Series(expo * base.to_numpy() - cost, index=base.index)


def _sr(x: np.ndarray, axis: int = -1) -> np.ndarray:
    sd = x.std(axis=axis, ddof=1)
    return np.where(sd > 0, x.mean(axis=axis) / np.where(sd > 0, sd, 1.0) * math.sqrt(252), np.nan)


def delta_sr_test(a: pd.Series, b: pd.Series) -> dict[str, float]:
    """Paired moving-block bootstrap of SR(a) - SR(b); one-sided p for H0: delta <= 0."""
    av, bv = a.to_numpy(float), b.to_numpy(float)
    n = len(av)
    rng = np.random.default_rng(SEED)
    nb = math.ceil(n / BLOCK)
    starts = rng.integers(0, n - BLOCK + 1, size=(N_BOOT, nb))
    idx = (starts[:, :, None] + np.arange(BLOCK)[None, None, :]).reshape(N_BOOT, -1)[:, :n]
    d = _sr(av[idx]) - _sr(bv[idx])
    obs = float(_sr(av) - _sr(bv))
    return {
        "delta_sr": obs,
        "ci_low": float(np.nanquantile(d, 0.025)),
        "ci_high": float(np.nanquantile(d, 0.975)),
        "p": float((1 + np.sum(~(d > 0))) / (1 + N_BOOT)),
        "sr_sized": float(_sr(av)),
        "sr_base": float(_sr(bv)),
    }


def _maxdd(x: pd.Series) -> float:
    c = x.cumsum()
    return float((c - c.cummax()).min())


def _ledger_metrics(x: pd.Series) -> dict[str, float]:
    return {
        "sharpe": float(x.mean() / x.std()),
        "n_obs": float(len(x)),
        "skew": float(x.skew()),
        "kurtosis": float(x.kurt() + 3.0),
    }


def _union_trials() -> list[dict[str, Any]]:
    seen = {t["config_hash"]: t for t in trial_ledger.distinct_trials(LEDGER)}
    rel = "docs/audit/evidence/gate_m_trials.jsonl"
    refs = subprocess.run(
        ["git", "for-each-ref", "--format=%(refname)", "refs/remotes/origin/"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    for ref in refs:
        got = subprocess.run(["git", "show", f"{ref}:{rel}"], cwd=REPO, capture_output=True, text=True, check=False)
        if got.returncode:
            continue
        for line in got.stdout.splitlines():
            if line.strip():
                rec = json.loads(line)
                seen.setdefault(rec["config_hash"], rec)
    return list(seen.values())


def _dsr(x: pd.Series, trials: list[dict[str, Any]]) -> tuple[float | None, int]:
    srs = [float(t["metrics"]["sharpe"]) for t in trials]
    var = float(np.var(srs, ddof=1))
    d = deflated_sharpe(
        list(map(float, x)), n_trials=len(srs), trial_sharpe_variance=var, autocorrelation_adjusted=True
    )
    return (d.value if isinstance(d, SharpeTest) else None), len(srs)


def _break_even(base: pd.Series, events: set[pd.Timestamp], rule: str) -> float | None:
    f = lambda c: float(_sr(sized(base, events, rule, c).to_numpy()) - _sr(base.to_numpy()))  # noqa: E731
    if f(0.0) <= 0:
        return None
    lo, hi = 0.0, 1000.0
    if f(hi) > 0:
        return hi
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if f(mid) > 0 else (lo, mid)
    return round(lo, 3)


def _boot_mean(x: pd.Series) -> dict[str, float] | None:
    return date_block_bootstrap(x.to_numpy(float), np.asarray(x.index), block=BLOCK, n_boot=N_BOOT, seed=SEED)


def descriptive_symbol(r: pd.Series, ev: dict[str, set[pd.Timestamp]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    other = r[~r.index.isin(list(ev["ALL"]))]
    for k in ("ALL", "FOMC", "CPI"):
        e = r[r.index.isin(list(ev[k]))]
        out[k] = {
            "n": int(len(e)),
            "sd_bp": float(e.std() * 1e4),
            "sd_ratio_vs_other": float(e.std() / other.std()),
            "mean_bp": float(e.mean() * 1e4),
            "mean_abs_bp": float(e.abs().dropna().mean() * 1e4),
        }
    m = _boot_mean(r[r.index.isin(list(ev["ALL"]))])
    out["ALL"]["mean_ci_bp"] = None if m is None else [m["ci_low"] * 1e4, m["ci_high"] * 1e4]
    out["OTHER"] = {"n": int(len(other)), "sd_bp": float(other.std() * 1e4), "mean_bp": float(other.mean() * 1e4)}
    return out


def run() -> dict[str, Any]:
    if RESULTS.exists():
        raise IntegrityStop("RESULTS.json exists: already run")
    if _sha(PREREG) != PREREG_SHA256:
        raise IntegrityStop("PREREG.md differs from its committed pre-registration")
    if _sha(EVENTS) != EVENTS_SHA256:
        raise IntegrityStop("events.json differs from its pre-registered sha256")
    if trial_ledger.verify(LEDGER):
        raise IntegrityStop("the trial ledger chain does not verify")

    ev = _event_sets()
    gold, gmeta = _load("XAUUSD")
    btc, bmeta = _load("BTCUSD")
    eth, emeta = _load("ETHUSD")
    crypto = pd.concat([btc.rename("BTC"), eth.rename("ETH")], axis=1).dropna(subset=["BTC"]).mean(axis=1, skipna=True)
    books = {"gold": gold, "crypto": crypto}
    data_meta = {"XAUUSD": gmeta, "BTCUSD": bmeta, "ETHUSD": emeta}
    code_sha = _sha(Path(__file__))

    configs = {
        tid: {
            "lane": LANE,
            "trial": tid,
            "book": book,
            "rule": rule,
            "cost_bps_rt": COST_PRIMARY,
            "prereg_sha256": PREREG_SHA256,
            "events_sha256": EVENTS_SHA256,
            "data_sha256": {k: v["file_sha256"] for k, v in data_meta.items()},
            "code_sha256": code_sha,
        }
        for tid, (book, rule) in TRIALS.items()
    }
    have = {t["config_hash"] for t in trial_ledger.distinct_trials(LEDGER)}
    if any(trial_ledger.config_hash(c) in have for c in configs.values()):
        raise IntegrityStop("T1-T4 with this configuration are already in the ledger: already run")

    res: dict[str, Any] = {
        "run_at_utc": dt.datetime.now(dt.UTC).isoformat(),
        "prereg_sha256": PREREG_SHA256,
        "events_sha256": EVENTS_SHA256,
        "code_sha256": code_sha,
        "data": data_meta,
        "event_counts_before_seal": {k: len(v) for k, v in ev.items()},
        "trials": {},
    }
    nets: dict[str, pd.Series] = {}
    for tid, (book, rule) in TRIALS.items():
        base = books[book]
        net = sized(base, ev["ALL"], rule, COST_PRIMARY)
        stress = sized(base, ev["ALL"], rule, COST_STRESS)
        gross = sized(base, ev["ALL"], rule, 0.0)
        nets[tid] = net
        flag = base.index.isin(list(ev["ALL"]))
        half = len(base) // 2
        t: dict[str, Any] = {
            "book": book,
            "rule": rule,
            "first_date": str(base.index[0].date()),
            "last_date": str(base.index[-1].date()),
            "n_dates": int(len(base)),
            "n_event_bars": int(flag.sum()),
            "n_event_runs": int(np.count_nonzero(_runs_last(flag))),
            "primary": delta_sr_test(net, base),
            "stress": delta_sr_test(stress, base),
            "gross": delta_sr_test(gross, base),
            "half1_delta_sr": float(_sr(net.to_numpy()[:half]) - _sr(base.to_numpy()[:half])),
            "half2_delta_sr": float(_sr(net.to_numpy()[half:]) - _sr(base.to_numpy()[half:])),
            "split_date": str(base.index[half].date()),
            "maxdd_sized": _maxdd(net),
            "maxdd_base": _maxdd(base),
            "mean_net_bp": float(net.mean() * 1e4),
            "mean_base_bp": float(base.mean() * 1e4),
            "break_even_cost_bp_rt": _break_even(base, ev["ALL"], rule),
            "fomc_only_delta_sr": float(
                _sr(sized(base, ev["FOMC"], rule, COST_PRIMARY).to_numpy()) - _sr(base.to_numpy())
            ),
            "cpi_only_delta_sr": float(
                _sr(sized(base, ev["CPI"], rule, COST_PRIMARY).to_numpy()) - _sr(base.to_numpy())
            ),
            "by_year_net_bp": {str(y): float(g.sum() * 1e4) for y, g in net.groupby(net.index.year)},
            "by_year_base_bp": {str(y): float(g.sum() * 1e4) for y, g in base.groupby(base.index.year)},
        }
        res["trials"][tid] = t

    holm = holm_adjust([res["trials"][t]["primary"]["p"] for t in TRIALS])
    for tid, h in zip(TRIALS, holm, strict=True):
        res["trials"][tid]["holm_p"] = float(h)
        res["trials"][tid]["ledger_appended"] = trial_ledger.append(LEDGER, configs[tid], _ledger_metrics(nets[tid]))

    branch = trial_ledger.distinct_trials(LEDGER)
    union = _union_trials()
    res["ledger"] = {"branch_n": len(branch), "union_n": len(union), "chain_problems": trial_ledger.verify(LEDGER)}
    for tid in TRIALS:
        t = res["trials"][tid]
        d1, n1 = _dsr(nets[tid], branch)
        d2, n2 = _dsr(nets[tid], union)
        t.update({"dsr_branch": d1, "dsr_branch_n": n1, "dsr_union": d2, "dsr_union_n": n2})
        cond = {
            "1_holm_p_lt_0.05": t["holm_p"] < 0.05,
            "2_dsr_union_gt_0.95": d2 is not None and d2 > 0.95,
            "3_stress_delta_pos_and_p_lt_0.05": t["stress"]["delta_sr"] > 0 and t["stress"]["p"] < 0.05,
            "4_both_halves_pos": t["half1_delta_sr"] > 0 and t["half2_delta_sr"] > 0,
            "5_maxdd_not_deeper": t["maxdd_sized"] >= t["maxdd_base"],
        }
        t["conditions"] = cond
        t["verdict"] = "PASS (propose to owner)" if all(cond.values()) else "FAIL"

    desc: dict[str, Any] = {
        "XAUUSD": descriptive_symbol(gold, ev),
        "BTCUSD": descriptive_symbol(btc, ev),
        "ETHUSD": descriptive_symbol(eth, ev),
    }
    for s in DESCRIPTIVE_FX:
        try:
            r, _ = _load(s)
            desc[s] = descriptive_symbol(r, ev)
        except FileNotFoundError as exc:
            desc[s] = {"unmeasured": str(exc).split(";")[0]}
    res["descriptive"] = desc
    RESULTS.write_text(json.dumps(res, indent=1, default=str))
    return res


def main() -> int:
    try:
        res = run()
    except IntegrityStop as exc:
        print("STOP:", exc)
        return 2
    for tid, t in res["trials"].items():
        p = t["primary"]
        print(
            tid,
            t["book"],
            t["rule"],
            f"dSR {p['delta_sr']:+.3f} [{p['ci_low']:+.3f},{p['ci_high']:+.3f}]",
            f"holm {t['holm_p']:.3f} dsr {t['dsr_union']} N {t['dsr_union_n']}",
            t["verdict"],
        )
    print("ledger", res["ledger"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
