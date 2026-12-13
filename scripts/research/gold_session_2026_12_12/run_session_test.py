"""Run the pre-registered gold overnight vs US-hours session test ONCE.

PREREG.md (sha256 a352a5a4...) plus AMENDMENT_1.md and AMENDMENT_2.md fix every rule here. This file implements them;
it chooses nothing. Order: integrity checks (stop before any return if one fails), sessions,
rules, tests, ledger append, results. Research only: no order, no registry, no model file.

    python scripts/research/gold_session_2026_12_12/run_session_test.py

It refuses to run a second time (results file present or T1-T3 already in the ledger).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

from ml.benchmark.data import FROZEN_TEST_START_TS, RAW_DIR, load_h1, raw_path
from ml.validation import trial_ledger
from ml.validation.block_bootstrap import date_block_bootstrap
from ml.validation.multiple_testing import holm_adjust
from ml.validation.selection_bias import SharpeTest, deflated_sharpe

HERE = Path(__file__).resolve().parent
PREREG = HERE / "PREREG.md"
AMENDMENT = HERE / "AMENDMENT_1.md"
AMENDMENT_2 = HERE / "AMENDMENT_2.md"
RESULTS_JSON = HERE / "RESULTS.json"
PREREG_SHA = "a352a5a4621ac3a4727bccaf8f97ecd6c549eb030641c712b4273d0311758693"
LANE = "gold-session-2026-12-12"
NY = "America/New_York"

# Section 4 costs, bp per round trip (half per unit of absolute position change).
COST_PRIMARY_RT = 4.1
COST_STRESS_RT = 6.0
# Section 5 test settings.
BLOCK, N_BOOT, SEED, ALPHA, DSR_BAR = 20, 2000, 42, 0.05, 0.95
# Amendment 1 section 3.
SAMPLE_START = dt.date(2016, 1, 4)
# Amendment 2 section 3.
BREAK_HOUR_NY = 17
MAX_SKIP_SHARE = 0.25


@dataclass(frozen=True)
class Expected:
    sha256_prefix: str = "15fee08a14f83f47"
    rows: int = 50_392


class IntegrityStop(RuntimeError):
    """A pre-run check failed: nothing was computed or written."""


def _sha_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def integrity(raw_dir: Path, expected: Expected) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Amendment 1 section 2 checks. Raises IntegrityStop before any return is computed."""
    if _sha_file(PREREG) != PREREG_SHA:
        raise IntegrityStop("PREREG.md has changed since it was committed")
    path = raw_path("XAUUSD", raw_dir)
    if not path.is_file():
        raise IntegrityStop(f"input file missing: {path}")
    file_sha = _sha_file(path)
    if not file_sha.startswith(expected.sha256_prefix):
        raise IntegrityStop(f"file sha256 {file_sha} does not begin with {expected.sha256_prefix}")
    bars = load_h1("XAUUSD", raw_dir=raw_dir)  # default end: cut at the seal before anything else
    if bars.rows_read != expected.rows:
        raise IntegrityStop(f"{bars.rows_read} rows read, expected {expected.rows}")
    idx = bars.frame.index
    if not (idx.minute == 0).all() or not (idx.second == 0).all():
        raise IntegrityStop("some timestamps are not on a whole UTC hour")
    if len(idx) and idx.max() >= FROZEN_TEST_START_TS:
        raise IntegrityStop("a bar at or after the seal survived load_h1")
    if (bars.frame["open"] <= 0).any():
        raise IntegrityStop("a non-positive open price")
    meta = {
        "file": str(path.relative_to(REPO)) if path.is_relative_to(REPO) else str(path),
        "file_sha256": file_sha,
        "rows_read": bars.rows_read,
        "rows_dropped_at_seal": bars.rows_dropped_frozen,
        "duplicates_dropped": bars.duplicates_dropped,
        "bars_sha256": bars.sha256,
        "first_bar_utc": str(idx.min()),
        "last_bar_utc": str(idx.max()),
        "prereg_sha256": PREREG_SHA,
        "amendment_sha256": _sha_file(AMENDMENT),
        "amendment2_sha256": _sha_file(AMENDMENT_2),
    }
    meta["missing_by_ny_hour"] = break_hour_check(bars.frame)
    return bars.frame, meta


def break_hour_check(frame: pd.DataFrame) -> dict[int, int]:
    """Amendment 2 check 1, timestamps only: the NY hour most often missing must be the 17:00 break."""
    ny = frame.index.tz_convert(NY)
    have = set(zip(ny.date, ny.hour, strict=True))
    days = [d for d in pd.bdate_range(max(SAMPLE_START, min(ny.date)), max(ny.date)).date if d.weekday() < 4]
    missing = {h: sum((d, h) not in have for d in days) for h in range(24)}
    worst = max(missing, key=lambda h: missing[h])
    if worst != BREAK_HOUR_NY:
        raise IntegrityStop(f"the NY hour most often missing is {worst}:00, not {BREAK_HOUR_NY}:00: {missing}")
    return missing


def _utc(day: dt.date, hour: int) -> pd.Timestamp:
    return pd.Timestamp(dt.datetime(day.year, day.month, day.day, hour)).tz_localize(NY).tz_convert("UTC")


def sessions(frame: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    """Section 2: one row per NY trading date with at least one complete session."""
    opens = frame["open"]
    px = opens.to_dict()
    closes = frame["close"].to_dict()
    first = max(SAMPLE_START, (opens.index.min().tz_convert(NY) + pd.Timedelta(days=1)).date())
    last = opens.index.max().tz_convert(NY).date()
    rows, skipped = [], {"night": 0, "day": 0, "asia": 0, "europe": 0, "dates_absent": 0, "dropped_seal": 0}
    for day in pd.bdate_range(first, last).date:
        prev = day - dt.timedelta(days=3 if day.weekday() == 0 else 1)  # previous trading day
        eve = day - dt.timedelta(days=1)  # NIGHT starts the evening before (Sunday for a Monday)
        t = {
            "n_in": _utc(eve, 18),
            "mid": _utc(day, 3),
            "n_out": _utc(day, 8),
            "d_out": _utc(day, 16),  # Amendment 2: DAY exit is the CLOSE of the 16:00 NY bar
            "eod_prev": _utc(prev, 16),
        }
        any_bar = ((opens.index >= t["n_in"]) & (opens.index <= t["d_out"])).any()
        if not any_bar:
            skipped["dates_absent"] += 1
            continue

        def ret(a: str, b: str) -> float | None:
            if t[b] + pd.Timedelta(hours=1) > FROZEN_TEST_START_TS:
                return None
            pa = closes.get(t[a]) if a == "eod_prev" else px.get(t[a])
            pb = closes.get(t[b]) if b in ("d_out", "eod_prev") else px.get(t[b])
            return None if pa is None or pb is None else math.log(pb / pa)

        if t["d_out"] + pd.Timedelta(hours=1) > FROZEN_TEST_START_TS:
            skipped["dropped_seal"] += 1
            continue
        night, dayr = ret("n_in", "n_out"), ret("n_out", "d_out")
        asia, europe = ret("n_in", "mid"), ret("mid", "n_out")
        bh = ret("eod_prev", "d_out")  # buy-and-hold, 16:00 NY bar close to the next, no cost (Amendment 2)
        skipped["night"] += night is None
        skipped["day"] += dayr is None
        skipped["asia"] += asia is None
        skipped["europe"] += europe is None
        if night is None and dayr is None:
            continue
        rows.append({"date": day, "night": night, "day": dayr, "asia": asia, "europe": europe, "bh": bh})
    s = pd.DataFrame(rows).set_index("date")
    return s.astype(dict.fromkeys(("night", "day", "asia", "europe", "bh"), float)), skipped


RULES = {"T1": ("R-A", 1, 0), "T2": ("R-B", 1, -1), "T3": ("R-C", 0, -1)}


def rule_pnl(s: pd.DataFrame, night_pos: int, day_pos: int, cost_rt_bp: float) -> pd.DataFrame:
    """Section 3: daily net P&L and units traded. A skipped leg has no return and no cost."""
    half = cost_rt_bp / 2.0 / 1e4
    n_ok = s["night"].notna() & (night_pos != 0)
    d_ok = s["day"].notna() & (day_pos != 0)
    gross = np.where(n_ok, night_pos * s["night"].fillna(0.0), 0.0) + np.where(
        d_ok, day_pos * s["day"].fillna(0.0), 0.0
    )
    # Units: each traded leg alone is 2 (in, out); both legs held back to back is |a| + |a-b| + |b|.
    both = n_ok & d_ok
    units = np.where(both, abs(night_pos) + abs(night_pos - day_pos) + abs(day_pos), 2 * (n_ok | d_ok))
    out = pd.DataFrame({"gross": gross, "units": units, "net": gross - units * half}, index=s.index)
    return out[(n_ok | d_ok).to_numpy()]


def _boot(x: pd.Series) -> dict[str, float] | None:
    return date_block_bootstrap(x.to_numpy(float), np.asarray(x.index), block=BLOCK, n_boot=N_BOOT, seed=SEED)


def _sharpe_ann(x: pd.Series) -> float:
    sd = float(x.std(ddof=1))
    return float(x.mean() / sd * math.sqrt(252)) if sd > 0 else float("nan")


def _maxdd(x: pd.Series) -> float:
    c = x.cumsum()
    return float((c - c.cummax()).min())


def _es975(x: pd.Series) -> float:
    q = x.quantile(0.025)
    return float(x[x <= q].mean())


def _ledger_metrics(x: pd.Series) -> dict[str, float]:
    return {
        "sharpe": float(x.mean() / x.std()),
        "n_obs": float(len(x)),
        "skew": float(x.skew()),
        "kurtosis": float(x.kurt() + 3.0),
    }


def _config(tid: str, meta: dict[str, Any]) -> dict[str, Any]:
    return {
        "lane": LANE,
        "trial": tid,
        "rule": RULES[tid][0],
        "cost_bps_rt": COST_PRIMARY_RT,
        "prereg_sha256": meta["prereg_sha256"],
        "amendment_sha256": meta["amendment_sha256"],
        "amendment2_sha256": meta["amendment2_sha256"],
        "data_file_sha256": meta["file_sha256"],
        "code_sha256": _sha_file(Path(__file__)),
    }


def _union_trials(ledger: Path) -> list[dict[str, Any]]:
    """Amendment 1 section 5: distinct configurations across this ledger and other branches' copies."""
    seen = {t["config_hash"]: t for t in trial_ledger.distinct_trials(ledger)}
    rel = "docs/audit/evidence/gate_m_trials.jsonl"
    try:
        refs = subprocess.run(
            ["git", "for-each-ref", "--format=%(refname)", "refs/remotes/origin/"],
            cwd=REPO,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split()
    except (OSError, subprocess.CalledProcessError):
        refs = []
    keep = [r for r in refs if r.endswith("/main") or "/claude/project-thread-" in r]
    for ref in keep:
        got = subprocess.run(["git", "show", f"{ref}:{rel}"], cwd=REPO, capture_output=True, text=True, check=False)
        if got.returncode:
            continue
        for line in got.stdout.splitlines():
            if line.strip():
                rec = json.loads(line)
                seen.setdefault(rec["config_hash"], rec)
    return list(seen.values())


def _dsr(x: pd.Series, trials: list[dict[str, Any]]) -> tuple[float | None, int, float]:
    srs = [float(t["metrics"]["sharpe"]) for t in trials]
    var = float(np.var(srs, ddof=1)) if len(srs) > 1 else float("nan")
    d = deflated_sharpe(
        list(map(float, x)), n_trials=len(srs), trial_sharpe_variance=var, autocorrelation_adjusted=True
    )
    return (d.value if isinstance(d, SharpeTest) else None), len(srs), var


def descriptives(s: pd.DataFrame) -> dict[str, Any]:
    """Section 7. No test, no pass/fail."""
    out: dict[str, Any] = {}
    for col in ("night", "day", "asia", "europe"):
        x = s[col].dropna()
        b = _boot(x)
        out[col] = {
            "n": len(x),
            "mean_bp": x.mean() * 1e4,
            "sd_bp": x.std() * 1e4,
            "ci_bp": [b["ci_low"] * 1e4, b["ci_high"] * 1e4] if b else None,
        }
    nd = (s["night"] - s["day"]).dropna()
    b = _boot(nd)
    out["night_minus_day"] = {
        "n": len(nd),
        "mean_bp": nd.mean() * 1e4,
        "ci_bp": [b["ci_low"] * 1e4, b["ci_high"] * 1e4] if b else None,
    }
    years = pd.Index([d.year for d in s.index])
    out["by_year_gross_bp"] = {
        int(y): {"night": s["night"][years == y].mean() * 1e4, "day": s["day"][years == y].mean() * 1e4}
        for y in sorted(set(years))
    }
    # Volatility terciles: trailing 22-date sd of buy-and-hold returns known at the 18:00 NY entry
    # (returns up to the previous date), cut-offs from past values only, first 252 dates burn-in.
    bh = s["bh"]
    vol = bh.shift(1).rolling(22, min_periods=22).std()
    terc = pd.Series(np.nan, index=s.index)
    vals = vol.to_numpy()
    for i in range(len(vals)):
        past = vals[:i][~np.isnan(vals[:i])]
        if i < 252 or np.isnan(vals[i]) or len(past) < 3:
            continue
        q1, q2 = np.quantile(past, [1 / 3, 2 / 3])
        terc.iloc[i] = 0 if vals[i] <= q1 else 1 if vals[i] <= q2 else 2
    out["by_vol_tercile_gross_bp"] = {
        int(k): {
            "n": int((terc == k).sum()),
            "night": s["night"][terc == k].mean() * 1e4,
            "day": s["day"][terc == k].mean() * 1e4,
        }
        for k in (0, 1, 2)
    }
    return out


def run(
    raw_dir: Path = RAW_DIR,
    ledger: Path = REPO / trial_ledger.DEFAULT_LEDGER,
    results_json: Path = RESULTS_JSON,
    expected: Expected = Expected(),
    union: bool = True,
) -> dict[str, Any]:
    if results_json.exists():
        raise IntegrityStop(f"{results_json.name} exists: this study has already been run once")
    frame, meta = integrity(raw_dir, expected)
    configs = {tid: _config(tid, meta) for tid in RULES}
    have = {t["config_hash"] for t in trial_ledger.distinct_trials(ledger)}
    if any(trial_ledger.config_hash(c) in have for c in configs.values()):
        raise IntegrityStop("T1-T3 with this configuration are already in the ledger: already run")
    if trial_ledger.verify(ledger):
        raise IntegrityStop("the trial ledger chain does not verify")

    # ---- integrity passed; returns are computed from here on ----
    s, skipped = sessions(frame)
    bh_all = s["bh"].dropna()
    n = len(s)
    skip_share = {
        "night": float(s["night"].isna().sum()) / n if n else 1.0,
        "day": float(s["day"].isna().sum()) / n if n else 1.0,
    }
    coverage_fail = max(skip_share.values()) > MAX_SKIP_SHARE
    res: dict[str, Any] = {
        "meta": meta,
        "skipped_sessions": skipped,
        "scored_dates": len(s),
        "first_date": str(s.index.min()),
        "last_date": str(s.index.max()),
    }
    trials: dict[str, Any] = {}
    nets: dict[str, pd.Series] = {}
    for tid, (name, npos, dpos) in RULES.items():
        p = rule_pnl(s, npos, dpos, COST_PRIMARY_RT)
        st = rule_pnl(s, npos, dpos, COST_STRESS_RT)
        net, gross = p["net"], p["gross"]
        nets[tid] = net
        b, bs = _boot(net), _boot(st["net"])
        med = sorted(s.index)[len(s) // 2]  # median date of the scored dates (section 5)
        h1, h2 = net[net.index < med], net[net.index >= med]
        common = net.index.intersection(bh_all.index)
        sh, sh_bh = _sharpe_ann(net.loc[common]), _sharpe_ann(bh_all.loc[common])
        mean_units = float(p["units"].mean())
        trials[tid] = {
            "rule": name,
            "dates": len(net),
            "mean_net_bp": net.mean() * 1e4,
            "mean_gross_bp": gross.mean() * 1e4,
            "p": b["p"] if b else None,
            "ci_net_bp": [b["ci_low"] * 1e4, b["ci_high"] * 1e4] if b else None,
            "stress_mean_net_bp": st["net"].mean() * 1e4,
            "stress_p": bs["p"] if bs else None,
            "half1_mean_net_bp": h1.mean() * 1e4,
            "half2_mean_net_bp": h2.mean() * 1e4,
            "split_date": str(med),
            "sharpe_ann_net": _sharpe_ann(net),
            "sharpe_ann_net_common": sh,
            "sharpe_ann_bh_common": sh_bh,
            "turnover_units_per_date": mean_units,
            "break_even_cost_bp_rt": gross.mean() * 1e4 / (mean_units / 2.0) if mean_units else None,
            "max_drawdown_log": _maxdd(net),
            "es975_daily_bp": _es975(net) * 1e4,
            "gross_sharpe_ann": _sharpe_ann(gross),
        }
    holm_in = [None if coverage_fail else trials[t]["p"] for t in RULES]  # UNMEASURED enters Holm as p = 1
    for tid, a in zip(RULES, holm_adjust(holm_in), strict=True):
        trials[tid]["p_holm"] = a

    # Ledger: append T1-T3 (config-hash dedup), then DSR on each trial's own returns.
    for tid in RULES:
        trials[tid]["ledger_appended"] = trial_ledger.append(ledger, configs[tid], _ledger_metrics(nets[tid]))
    branch_trials = trial_ledger.distinct_trials(ledger)
    union_trials = _union_trials(ledger) if union else branch_trials
    res["ledger"] = {
        "branch_n": len(branch_trials),
        "union_n": len(union_trials),
        "chain_problems": trial_ledger.verify(ledger),
    }
    for tid in RULES:
        t = trials[tid]
        d1, n1, v1 = _dsr(nets[tid], branch_trials)
        d2, n2, v2 = _dsr(nets[tid], union_trials)
        t.update({"dsr_branch": d1, "dsr_branch_n": n1, "dsr_union": d2, "dsr_union_n": n2})
        dsr_used = None if d1 is None or d2 is None else min(d1, d2)
        t["dsr_used"] = dsr_used
        cond = {
            "1_holm_p_below_0.05": t["p_holm"] < ALPHA,
            "2_dsr_above_0.95": dsr_used is not None and dsr_used > DSR_BAR,
            "3_stress_positive_and_p_below_0.05": t["stress_mean_net_bp"] > 0 and (t["stress_p"] or 1.0) < ALPHA,
            "4_both_halves_positive": t["half1_mean_net_bp"] > 0 and t["half2_mean_net_bp"] > 0,
            "5_sharpe_above_buy_and_hold": t["sharpe_ann_net_common"] > t["sharpe_ann_bh_common"],
        }
        t["conditions"] = cond
        t["verdict"] = "PROPOSE_TO_OWNER" if all(cond.values()) else "FAIL"
        if coverage_fail:
            t["verdict"] = "UNMEASURED"
    res["trials"] = trials
    res["skip_share"] = skip_share
    res["coverage_fail"] = coverage_fail
    res["buy_and_hold"] = {"dates": len(bh_all), "mean_bp": bh_all.mean() * 1e4, "sharpe_ann": _sharpe_ann(bh_all)}
    sd_session = float(pd.concat([s["night"], s["day"]]).dropna().std())
    se = sd_session / math.sqrt(len(s))
    res["power"] = {"session_sd_bp": sd_session * 1e4, "se_bp": se * 1e4, "mde_net_bp_80pct": (2.13 + 0.84) * se * 1e4}
    res["descriptive"] = descriptives(s)
    res["run_at"] = dt.datetime.now(dt.UTC).isoformat()
    results_json.write_text(json.dumps(res, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
    return res


def main() -> int:
    try:
        res = run()
    except IntegrityStop as exc:
        print(f"STOPPED BEFORE ANY RETURN WAS COMPUTED: {exc}")
        return 2
    for tid, t in res["trials"].items():
        print(
            tid,
            t["rule"],
            t["verdict"],
            {
                k: round(v, 4) if isinstance(v, float) else v
                for k, v in t.items()
                if k
                in (
                    "mean_net_bp",
                    "p",
                    "p_holm",
                    "dsr_used",
                    "stress_mean_net_bp",
                    "sharpe_ann_net",
                    "turnover_units_per_date",
                )
            },
        )
    print("ledger", res["ledger"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
