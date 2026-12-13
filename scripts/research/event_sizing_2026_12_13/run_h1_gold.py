"""Run PREREG_H1_GOLD.md (trials H1, H2) once. Research only: no order, registry or risk setting.

Needs the hourly gold bid file at data/approved_sources/raw/XAUUSD_H1_raw.csv (not in git).

    python scripts/research/event_sizing_2026_12_13/run_h1_gold.py
"""

from __future__ import annotations

import datetime as dt
import hashlib
import importlib.util
import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

from ml.benchmark.data import FROZEN_TEST_START_TS, load_h1, raw_path
from ml.validation import trial_ledger
from ml.validation.multiple_testing import holm_adjust

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("event_daily", HERE / "run_event_sizing.py")
daily = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(daily)  # type: ignore[union-attr]

PREREG = HERE / "PREREG_H1_GOLD.md"
RESULTS = HERE / "RESULTS_H1_GOLD.json"
PREREG_SHA256 = "efcaee2ef38047e04b8693a35ea37f1746436640b6c2d725748606c333641a19"
FILE_SHA_PREFIX = "15fee08a14f83f47"
ROWS = 50_392
NY = "America/New_York"
SAMPLE_START = dt.date(2016, 1, 4)
LANE = "event-sizing-h1-gold-2026-12-13"
GATE_RATIO = 2.0
WINDOWS = {"CPI": (8, 9), "FOMC": (14, 15)}  # first and last NY bar hour, inclusive
TRIALS = {"H1": ("FLAT", -1.0), "H2": ("DOUBLE", 1.0)}  # sign applied to the window return
LEDGER = daily.LEDGER


class IntegrityStop(RuntimeError):
    """A pre-run check failed: nothing was computed or recorded."""


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _utc(day: dt.date, hour: int) -> pd.Timestamp:
    return pd.Timestamp(dt.datetime(day.year, day.month, day.day, hour)).tz_localize(NY).tz_convert("UTC")


def integrity(raw_dir: Path | None = None) -> tuple[pd.DataFrame, dict[str, Any]]:
    if _sha(PREREG) != PREREG_SHA256:
        raise IntegrityStop("PREREG_H1_GOLD.md differs from its committed pre-registration")
    if _sha(daily.EVENTS) != daily.EVENTS_SHA256:
        raise IntegrityStop("events.json differs from its pre-registered sha256")
    if trial_ledger.verify(LEDGER):
        raise IntegrityStop("the trial ledger chain does not verify")
    kw = {} if raw_dir is None else {"raw_dir": raw_dir}
    path = raw_path("XAUUSD", **kw)
    if not path.is_file():
        raise IntegrityStop(f"input file missing: {path} (it is not in git; run where the hourly file exists)")
    file_sha = _sha(path)
    if not file_sha.startswith(FILE_SHA_PREFIX):
        raise IntegrityStop(f"file sha256 {file_sha} does not begin with {FILE_SHA_PREFIX}")
    bars = load_h1("XAUUSD", **kw)
    if bars.rows_read != ROWS:
        raise IntegrityStop(f"{bars.rows_read} rows read, expected {ROWS}")
    idx = bars.frame.index
    if not ((idx.minute == 0) & (idx.second == 0)).all():
        raise IntegrityStop("some timestamps are not on a whole UTC hour")
    if len(idx) and idx.max() >= FROZEN_TEST_START_TS:
        raise IntegrityStop("a bar at or after the seal survived load_h1")
    if (bars.frame[["open", "close"]] <= 0).any().any():
        raise IntegrityStop("a non-positive price")
    meta = {
        "file_sha256": file_sha,
        "rows_read": bars.rows_read,
        "bars_sha256": bars.sha256,
        "first_bar_utc": str(idx.min()),
        "last_bar_utc": str(idx.max()),
    }
    return bars.frame, meta


def _event_dates() -> dict[str, list[dt.date]]:
    e = json.loads(daily.EVENTS.read_text())
    conv = lambda xs: [dt.date.fromisoformat(x) for x in xs if dt.date.fromisoformat(x) >= SAMPLE_START]  # noqa: E731
    return {"CPI": conv(e["cpi_release_days"]["dates"]), "FOMC": conv(e["fomc_statement_days"]["dates"])}


def alignment_gate(frame: pd.DataFrame, events: dict[str, list[dt.date]]) -> dict[str, Any]:
    """Section 2: volatility only. Raises IntegrityStop (no ledger write) if the hours do not line up."""
    o, c = frame["open"].to_dict(), frame["close"].to_dict()

    def absr(day: dt.date, h: int) -> float | None:
        t = _utc(day, h)
        return abs(math.log(c[t] / o[t])) if t in o and t in c else None

    out: dict[str, Any] = {}
    for kind, hour in (("CPI", 8), ("FOMC", 14)):
        at = [x for d in events[kind] if (x := absr(d, hour)) is not None]
        before = [x for d in events[kind] if (x := absr(d, hour - 1)) is not None]
        ratio = float(np.median(at) / np.median(before)) if at and before and np.median(before) > 0 else float("nan")
        out[kind] = {
            "bar_ny_hour": hour,
            "n": len(at),
            "median_abs_bp": float(np.median(at) * 1e4) if at else None,
            "prev_bar_median_abs_bp": float(np.median(before) * 1e4) if before else None,
            "ratio": ratio,
        }
    out["passed"] = all(out[k]["ratio"] >= GATE_RATIO for k in ("CPI", "FOMC"))
    return out


def daily_books(frame: pd.DataFrame, events: dict[str, list[dt.date]]) -> pd.DataFrame:
    """Base return and summed event-window returns per NY date (section 3)."""
    o, c = frame["open"].to_dict(), frame["close"].to_dict()
    last = frame.index.max().tz_convert(NY).date()
    kinds = {k: set(v) for k, v in events.items()}
    rows, prev = [], None
    for day in pd.bdate_range(SAMPLE_START - dt.timedelta(days=7), last).date:
        t16 = _utc(day, 16)
        if t16 + pd.Timedelta(hours=1) > FROZEN_TEST_START_TS or t16 not in c:
            continue
        if prev is None or day < SAMPLE_START:
            prev = day
            continue
        base = math.log(c[t16] / c[_utc(prev, 16)])
        w, n = 0.0, 0
        for kind, (h0, h1) in WINDOWS.items():
            if day not in kinds[kind]:
                continue
            ts = [_utc(day, h) for h in range(h0, h1 + 1)]
            if all(t in o for t in ts):
                w += math.log(c[ts[-1]] / o[ts[0]])
                n += 1
        rows.append({"date": pd.Timestamp(day, tz="UTC"), "base": base, "w": w, "n_windows": n})
        prev = day
    return pd.DataFrame(rows).set_index("date")


def sized(df: pd.DataFrame, sign: float, cost_bp: float) -> pd.Series:
    return df["base"] + sign * df["w"] - df["n_windows"] * cost_bp * 1e-4


def run(raw_dir: Path | None = None) -> dict[str, Any]:
    if RESULTS.exists():
        raise IntegrityStop("RESULTS_H1_GOLD.json exists: already run")
    frame, meta = integrity(raw_dir)
    events = _event_dates()
    gate = alignment_gate(frame, events)
    res: dict[str, Any] = {"run_at_utc": dt.datetime.now(dt.UTC).isoformat(), "data": meta, "alignment_gate": gate}
    if not gate["passed"]:
        res["verdict"] = "UNMEASURED: the file's hours do not line up with the release times; nothing appended"
        RESULTS.write_text(json.dumps(res, indent=1, default=str))
        return res

    df = daily_books(frame, events)
    code_sha = _sha(Path(__file__))
    configs = {
        tid: {
            "lane": LANE,
            "trial": tid,
            "book": "gold-h1",
            "rule": rule,
            "cost_bps_rt": daily.COST_PRIMARY,
            "prereg_sha256": PREREG_SHA256,
            "events_sha256": daily.EVENTS_SHA256,
            "data_file_sha256": meta["file_sha256"],
            "code_sha256": code_sha,
        }
        for tid, (rule, _) in TRIALS.items()
    }
    have = {t["config_hash"] for t in trial_ledger.distinct_trials(LEDGER)}
    if any(trial_ledger.config_hash(c) in have for c in configs.values()):
        raise IntegrityStop("H1-H2 with this configuration are already in the ledger: already run")

    base = df["base"]
    half = len(df) // 2
    nets, trials = {}, {}
    for tid, (rule, sign) in TRIALS.items():
        net = sized(df, sign, daily.COST_PRIMARY)
        nets[tid] = net
        t = {
            "rule": rule,
            "n_dates": int(len(df)),
            "n_windows": int(df["n_windows"].dropna().sum()),
            "first_date": str(df.index[0].date()),
            "last_date": str(df.index[-1].date()),
            "primary": daily.delta_sr_test(net, base),
            "stress": daily.delta_sr_test(sized(df, sign, daily.COST_STRESS), base),
            "gross": daily.delta_sr_test(sized(df, sign, 0.0), base),
            "half1_delta_sr": float(daily._sr(net.to_numpy()[:half]) - daily._sr(base.to_numpy()[:half])),
            "half2_delta_sr": float(daily._sr(net.to_numpy()[half:]) - daily._sr(base.to_numpy()[half:])),
            "split_date": str(df.index[half].date()),
            "maxdd_sized": daily._maxdd(net),
            "maxdd_base": daily._maxdd(base),
            "mean_window_bp": float(df.loc[df["n_windows"] > 0, "w"].dropna().mean() * 1e4),
        }
        trials[tid] = t
    for tid, h in zip(TRIALS, holm_adjust([trials[t]["primary"]["p"] for t in TRIALS]), strict=True):
        trials[tid]["holm_p"] = float(h)
        trials[tid]["ledger_appended"] = trial_ledger.append(LEDGER, configs[tid], daily._ledger_metrics(nets[tid]))
    branch, union = trial_ledger.distinct_trials(LEDGER), daily._union_trials()
    res["ledger"] = {"branch_n": len(branch), "union_n": len(union), "chain_problems": trial_ledger.verify(LEDGER)}
    for tid, t in trials.items():
        t["dsr_branch"], t["dsr_branch_n"] = daily._dsr(nets[tid], branch)
        t["dsr_union"], t["dsr_union_n"] = daily._dsr(nets[tid], union)
        cond = {
            "1_holm_p_lt_0.05": t["holm_p"] < 0.05,
            "2_dsr_union_gt_0.95": t["dsr_union"] is not None and t["dsr_union"] > 0.95,
            "3_stress_delta_pos_and_p_lt_0.05": t["stress"]["delta_sr"] > 0 and t["stress"]["p"] < 0.05,
            "4_both_halves_pos": t["half1_delta_sr"] > 0 and t["half2_delta_sr"] > 0,
            "5_maxdd_not_deeper": t["maxdd_sized"] >= t["maxdd_base"],
        }
        t["conditions"], t["verdict"] = cond, ("PASS (propose to owner)" if all(cond.values()) else "FAIL")
    res["trials"] = trials
    RESULTS.write_text(json.dumps(res, indent=1, default=str))
    return res


def main() -> int:
    try:
        res = run()
    except IntegrityStop as exc:
        print("STOP:", exc)
        return 2
    print("alignment gate", res["alignment_gate"])
    for tid, t in res.get("trials", {}).items():
        p = t["primary"]
        print(
            tid,
            t["rule"],
            f"dSR {p['delta_sr']:+.3f} [{p['ci_low']:+.3f},{p['ci_high']:+.3f}]",
            f"holm {t['holm_p']:.3f} dsr {t['dsr_union']} N {t['dsr_union_n']}",
            t["verdict"],
        )
    print(res.get("verdict", ""), res.get("ledger", ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
