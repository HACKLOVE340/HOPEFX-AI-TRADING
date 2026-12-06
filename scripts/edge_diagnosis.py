#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Edge diagnosis, measured on DEVELOPMENT rows only (before 2024-07-10). Trains nothing.

Reads:
* the committed benchmark evidence (``docs/audit/evidence/ml-benchmark-direction-2026-11-29.json``,
  whose OOS windows end before the frozen split and which records ``frozen_test_read: false``);
* the committed BTCUSD/ETHUSD H1 history through ``ml.benchmark.data.load_h1`` with its default
  end (the frozen-split start), so no frozen row is read.

Writes one JSON (``--out``) with: per-unit direction power (minimum detectable accuracy gain
over the always-majority floor, plain and Holm over the 36-trial direction family, with the
h=5 overlap divided out), the information-content measurements (autocorrelation of daily
returns vs of absolute returns, Ljung-Box Q at 10 lags), and cost break-evens (the hit rate a
symmetric direction call needs to cover a given round-trip cost, for cost ASSUMPTIONS stated
in the output, not measured costs).
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ai.evals.eval_power import holm_alpha, mde_vs_floor
from ml.benchmark import data as bdata

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/audit/evidence/ml-benchmark-direction-2026-11-29.json"
COST_BPS_ASSUMED = (2.0, 5.0, 10.0)  # round-trip, assumptions for the table only
LAGS = 10


def _acf(x: np.ndarray, k: int) -> float:
    x = x - x.mean()
    return float(np.dot(x[:-k], x[k:]) / np.dot(x, x))


def ljung_box(x: np.ndarray, lags: int = LAGS) -> float:
    n = len(x)
    return float(n * (n + 2) * sum(_acf(x, k) ** 2 / (n - k) for k in range(1, lags + 1)))


def direction_power(evidence: dict) -> list[dict]:
    trials = [t for t in evidence["trials"] if t["target"] == "direction"]
    m = len(trials)
    out = []
    for t in trials:
        n, h = int(t["n"]), int(t["horizon"])
        base = float(t["accuracy_baseline"])
        n_eff = n / h  # overlapping h-day labels: roughly n/h independent outcomes
        out.append(
            {
                "unit": t["unit"],
                "horizon": h,
                "candidate": t["candidate"],
                "n_oos": n,
                "n_eff": round(n_eff, 1),
                "oos_end": t["oos_end"],
                "acc_candidate": round(float(t["accuracy_candidate"]), 4),
                "acc_majority": round(base, 4),
                "auc_ci_low": t.get("auc_ci_low"),
                "mde_acc_gain": round(mde_vs_floor(n_eff, base), 4),
                "mde_acc_gain_holm": round(mde_vs_floor(n_eff, base, alpha=holm_alpha(0.05, m)), 4),
                "status": t["status"],
            }
        )
    return out


def vol_summary(evidence: dict) -> list[dict]:
    rows = []
    for t in evidence["trials"]:
        if t["target"] == "vol" and t["candidate"] == "har" and t["baseline"] == "persistence":
            rows.append({k: t.get(k) for k in ("unit", "horizon", "status", "n", "r2_vs_baseline", "p_holm")})
    return rows


def information_content(symbol: str) -> dict:
    bars = bdata.load_h1(symbol)  # default end = frozen-split start: development rows only
    assert bars.frame.index.max() < bdata.FROZEN_TEST_START_TS
    d, _ = bdata.daily_from_h1(bars)
    r = np.diff(np.log(d["close"].to_numpy()))  # healer: ignore: closes of recorded daily bars; assumes close > 0
    a = np.abs(r)
    crit = 18.307  # chi-square 0.95 quantile, 10 degrees of freedom
    absr = float(np.mean(a))
    return {
        "symbol": symbol,
        "days": int(len(r)),
        "first": str(d.index.min().date()),
        "last": str(d.index.max().date()),
        "acf_returns_1_5": [round(_acf(r, k), 4) for k in range(1, 6)],
        "acf_abs_returns_1_5": [round(_acf(a, k), 4) for k in range(1, 6)],
        "ljung_box_q10_returns": round(ljung_box(r), 1),
        "ljung_box_q10_abs_returns": round(ljung_box(a), 1),
        "chi2_0.95_df10": crit,
        "acf_noise_band_95": round(1.96 / math.sqrt(len(r)), 4),
        "mean_abs_daily_return": round(absr, 5),
        # A +/-1 call on returns with mean |r| = m and hit rate p earns (2p-1)*m per day before cost c,
        # so break-even p = 0.5 + c / (2m), cost and |r| both in return units.
        "breakeven_hit_rate_by_cost_bps": {f"{c:g}": round(0.5 + (c / 1e4) / (2 * absr), 4) for c in COST_BPS_ASSUMED},
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    ev = json.loads(EVIDENCE.read_text())
    if ev.get("frozen_test_read") is not False:
        raise SystemExit("refusing: the evidence does not certify frozen_test_read=false")
    report = {
        "schema": "edge-diagnosis/1",
        "frozen_test_start": str(bdata.FROZEN_TEST_START),
        "evidence": str(EVIDENCE.relative_to(ROOT)),
        "cost_bps_assumed": list(COST_BPS_ASSUMED),
        "direction_power": direction_power(ev),
        "vol_har_vs_persistence": vol_summary(ev),
        "information_content": [information_content(s) for s in sorted(bdata.CRYPTO)],
    }
    Path(args.out).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
