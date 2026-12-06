"""Validate each downloaded dataset against the committed XAUUSD series (PREREG §1).

Run from the worktree root:  python scripts/research/gold_model_2026_12_06/validate_data.py
Writes validation.json beside this file.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gold_data as gd

OUT = Path(__file__).resolve().parent / "validation.json"
MED_MAX, W05_MIN, COV_MIN, VIOL_MAX = 0.0015, 0.90, 0.90, 0.005


def compare(src_daily: pd.DataFrame, ref: pd.DataFrame, start: str, end: str) -> dict:
    a = src_daily["close"]
    b = ref["close"]
    lo, hi = pd.Timestamp(start, tz="UTC"), pd.Timestamp(end, tz="UTC")
    a = a[(a.index >= lo) & (a.index <= hi)]
    b = b[(b.index >= lo) & (b.index <= hi)]
    j = pd.concat([a.rename("s"), b.rename("r")], axis=1, join="inner").dropna()
    if j.empty:
        return {"overlap": 0, "med": None, "w05": None, "coverage": 0.0}
    d = (j["s"] / j["r"] - 1.0).abs()
    return {
        "overlap": int(len(j)),
        "med": float(d.median()),
        "p95": float(d.quantile(0.95)),
        "w05": float((d <= 0.005).mean()),
        "coverage": float(len(j) / len(b)) if len(b) else 0.0,
    }


def best_alignment(h1: pd.DataFrame, ref: pd.DataFrame, start: str, end: str) -> tuple[dict, dict]:
    table = {}
    for bnd in gd.BOUNDARIES:
        for sh in (0, 1):
            dly = gd.to_daily(h1, bnd, sh)
            table[f"{bnd}|shift{sh}"] = compare(dly, ref, start, end)
    best = min((k for k in table if table[k]["med"] is not None), key=lambda k: table[k]["med"])
    return table, {"alignment": best, **table[best]}


def verdict(best: dict, integ: dict) -> tuple[bool, str]:
    why = []
    if best["med"] is None or best["med"] > MED_MAX:
        why.append(f"median |diff| {best['med']} > {MED_MAX}")
    if best["w05"] is None or best["w05"] < W05_MIN:
        why.append(f"share within 0.5% {best['w05']} < {W05_MIN}")
    if best["coverage"] < COV_MIN:
        why.append(f"coverage {best['coverage']:.3f} < {COV_MIN}")
    if integ["ohlc_violation_share"] > VIOL_MAX:
        why.append(f"OHLC violations {integ['ohlc_violation_share']:.4f} > {VIOL_MAX}")
    return (not why), ("; ".join(why) or "all thresholds met")


def main() -> None:
    ref = gd.load_reference("2020-01-01")
    out: dict = {
        "reference": {"rows": len(ref), "first": str(ref.index.min()), "last": str(ref.index.max())},
        "thresholds": {"med_max": MED_MAX, "w05_min": W05_MIN, "coverage_min": COV_MIN, "violation_max": VIOL_MAX},
        "datasets": {},
    }
    h1_loaded = {}
    loaders = {
        "oanda": gd.load_oanda_h1,
        "vichetkao": gd.load_vichetkao_h1,
        "zombitx64": gd.load_zombit_h1,
        "zombitx64_as_EET": lambda: gd.load_zombit_h1("Europe/Athens"),
        "alshahri": gd.load_alshahri_h1,
    }
    for name, fn in loaders.items():
        try:
            b = fn()
        except Exception as e:  # report, do not hide
            out["datasets"][name] = {"status": "UNMEASURED", "error": f"{type(e).__name__}: {e}"}
            continue
        h1_loaded[name] = b
        integ = gd.integrity(b.frame)
        table, best = best_alignment(b.frame, ref, "2020-01-01", "2024-07-09")
        ok, why = verdict(best, integ)
        gaps = b.frame.index.to_series().diff().dt.total_seconds().div(3600)
        out["datasets"][name] = {
            "repo": gd.SOURCES.get(name.split("_as_")[0], ("", ""))[0],
            "revision": gd.SOURCES.get(name.split("_as_")[0], ("", ""))[1],
            "kind": b.kind,
            "rows_read": b.rows_read,
            "rows_dropped_at_frozen_cutoff": b.rows_after_cutoff_dropped,
            "duplicates_dropped": b.duplicates_dropped,
            "files_sha256": b.files_sha256,
            "integrity": integ,
            "gaps_over_72h": int((gaps > 72).sum()),
            "alignment_table": table,
            "best": best,
            "pass": ok,
            "reason": why,
        }
    for name in ("jonus_data", "jonus_full"):
        b = gd.load_jonus_daily(name)
        integ = gd.integrity(b.frame)
        best = {"alignment": "date", **compare(b.frame, ref, "2020-01-01", "2024-07-09")}
        ok, why = verdict(best, integ)
        # Authenticity probe: recorded prices have few decimals; generated ones carry float noise.
        dec = b.frame["close"].map(lambda x: len(repr(float(x)).split(".")[-1]))
        out["datasets"][name] = {
            "repo": gd.SOURCES[name][0],
            "revision": gd.SOURCES[name][1],
            "kind": "D1",
            "rows_read": b.rows_read,
            "rows_dropped_at_frozen_cutoff": b.rows_after_cutoff_dropped,
            "duplicates_dropped": b.duplicates_dropped,
            "files_sha256": b.files_sha256,
            "integrity": integ,
            "median_decimals_in_close": float(dec.median()),
            "best": best,
            "pass": ok,
            "reason": why,
        }

    # Pre-2020: cross-source agreement between independent H1 sources (2010-2019).
    cross = {}
    pairs = [("oanda", "vichetkao"), ("oanda", "zombitx64"), ("vichetkao", "zombitx64"), ("oanda", "zombitx64_as_EET")]
    for a, bname in pairs:
        if a not in h1_loaded or bname not in h1_loaded:
            continue
        da = gd.to_daily(h1_loaded[a].frame, "22:00UTC", 0)
        res = {}
        for bnd in gd.BOUNDARIES:
            for sh in (0, 1):
                db = gd.to_daily(h1_loaded[bname].frame, bnd, sh)
                res[f"{bnd}|shift{sh}"] = compare(db, da, "2010-01-01", "2019-12-31")
        k = min((k for k in res if res[k]["med"] is not None), key=lambda k: res[k]["med"])
        cross[f"{a}~{bname}"] = {"reference_alignment": "22:00UTC|shift0", "best": {"alignment": k, **res[k]}}
    out["pre2020_cross_source"] = cross
    OUT.write_text(json.dumps(out, indent=1, default=str))
    for n, v in out["datasets"].items():
        if "best" in v:
            bst = v["best"]
            print(
                f"{n:18s} pass={v['pass']} align={bst['alignment']:18s} med={bst['med']} w05={bst['w05']} cov={bst['coverage']:.3f} viol={v['integrity']['ohlc_violation_share']:.4f} span={v['integrity']['first'][:10]}..{v['integrity']['last'][:10]} | {v['reason']}"
            )
        else:
            print(n, v)
    for k, v in cross.items():
        print("cross", k, v["best"])


if __name__ == "__main__":
    np.seterr(all="ignore")
    main()
