#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Audit a market dataset before any model is trained on it.

Why this is a script and not a paragraph
---------------------------------------
The registry's `metrics_caveat` says a window's bars are "synthetic flat bars
priced at the month's mean close". An earlier version of this file called that
claim false, having measured 0 of 812 flat bars in `data/XAUUSD_40Y.csv` matching
their month mean *exactly*. That was wrong twice, and the correction is worth
keeping in view because it is the same class of error the audit exists to catch:

* the caveat is about `data/XAUUSD_50Y.csv` — the file the trainer prefers — and
  40Y was measured instead;
* `detect_synthetic_bars` compares at `SYNTHETIC_MEAN_TOLERANCE` (0.2%), so
  exact equality tested a strictly harder claim than the one being made.

Measured correctly, the caveat is supported and the file is worse than it says:
50Y is 51.5% flat bars overall, and 22.9% of all its bars in the 2016+ window sit
within 0.2% of their month mean. The tolerance is therefore IMPORTED below, not
re-typed, so this audit and the training gate cannot drift apart.

The real defects found here are different ones: impossible OHLC geometry in both
files, and weekend bars in the 40Y file. A wrong diagnosis is worse than none, so
the checks live in code that runs, with numbers attached, rather than in prose
that gets copied forward.

What this reports, and why each item matters
--------------------------------------------
* **provenance** — rows, range, duplicates, monotonicity. A duplicated timestamp
  silently weights one bar twice in every rolling feature.
* **OHLC integrity** — high >= max(open, close), low <= min(open, close). A bar
  that violates this makes the entire candle geometry meaningless for anyone
  reading a range break, and it is the signature of a bad aggregate.
* **calendar** — weekend bars, gap distribution. Gold does not trade at weekends;
  a weekend bar is either a different instrument, a bad timestamp, or a fill.
* **flat bars** — a bar where open == high == low == close. Not necessarily
  synthetic: it can be a genuine no-trade day, a holiday, or a feed artefact. What
  matters is whether it is *distinguishable from a real price bar*, because a
  constant bar contributes nothing to a direction target and drags the base rate
  toward whichever way the next real bar went.
* **returns** — distribution sanity, autocorrelation. Strong positive
  autocorrelation of OHLC *levels* is normal; strong autocorrelation of *returns*
  at the prediction horizon is a leakage signature.

Usage
-----
    python3 scripts/audit_market_dataset.py --csv data/XAUUSD_40Y.csv
    python3 scripts/audit_market_dataset.py --csv ... --json out.json

Exit status is 0 when the dataset passes the checks, 1 when it does not. It never
exits 0 with unresolved findings, because a dataset audit that passes silently is
the thing it exists to prevent.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

if str(Path(__file__).resolve().parents[1]) not in sys.path:  # run as a script
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# The measurements live in `market_data.dataset_audit`, not here. `ml` may not
# import `scripts` (package_register.toml), and `ml/ab_baseline.py` has to refuse
# an invalid dataset before it reads a bar — so the logic had to be importable
# from a package both sides are allowed to reach. This module keeps the CLI and
# every documented invocation working; it decides nothing.
from data_layer.orchestrator import (  # noqa: F401  (public surface, re-exported for callers)
    SYNTHETIC_MEAN_TOLERANCE,
    DatasetAudit,
    DatasetCheck as Check,
    audit_dataset as audit,
)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--csv", required=True)
    ap.add_argument("--json", help="write the full audit here")
    ap.add_argument("--max-flat-share", type=float, default=0.05)
    args = ap.parse_args(argv)

    path = Path(args.csv)
    if not path.exists():
        print(f"REFUSED: {path} does not exist", file=sys.stderr)
        return 1

    result = audit(path, max_flat_share=args.max_flat_share)

    print(f"dataset : {result.path}")
    print(f"sha256  : {result.sha256}")
    print(f"rows    : {result.rows} ({result.first} -> {result.last})")
    print()
    for check in result.checks:
        mark = "OK  " if check.ok else ("FAIL" if check.blocking else "WARN")
        print(f"[{mark}] {check.name}: {check.detail}")

    print()
    if result.blocking_failures:
        print(f"DATASET FAILED — {len(result.blocking_failures)} blocking finding(s):")
        for c in result.blocking_failures:
            print(f"  • {c.name}: {c.detail}")
    else:
        print("dataset: every blocking check passed")
    if result.warnings:
        print(f"{len(result.warnings)} warning(s) recorded, not blocking")

    if args.json:
        Path(args.json).write_text(json.dumps(result.to_dict(), indent=2))
        print(f"audit written to {args.json}")

    return 1 if result.blocking_failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
