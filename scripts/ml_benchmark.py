#!/usr/bin/env python3
"""Run the out-of-sample benchmark on the committed approved H1 history.

    python scripts/ml_benchmark.py --author "<your name>" [--spec default|prior] [--out PATH]

Development data only (dates before ml.benchmark.data.FROZEN_TEST_START): this
script has no option that reads the frozen test split. Writes the report JSON
and one run to the experiment ledger (data/lineage/experiments/, gitignored).
Registers, promotes and activates nothing.
"""

from __future__ import annotations

import argparse
import subprocess  # nosec B404 - fixed argv, reads the current commit only
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from ml.benchmark.harness import BenchmarkSpec, run_benchmark
from ml.experiment_tracker import DEFAULT_STORE_PATH, ExperimentStore

SPECS = {
    # vol at 1 and 5 days, regime and adverse at 5, direction declared (NOT_RUN outside scope)
    "default": BenchmarkSpec(targets={"vol": (1, 5), "regime": (5,), "adverse": (5,), "direction": (1, 5)}),
    # the 2026-11-24 pre-registered family (63 trials), for reproduction
    "prior": BenchmarkSpec(targets={"vol": (1,), "regime": (5,), "adverse": (5,)}),
}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--author", required=True, help="who ran it (recorded in the ledger)")
    ap.add_argument("--spec", choices=sorted(SPECS), default="default")
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--store", type=Path, default=REPO / DEFAULT_STORE_PATH)
    args = ap.parse_args(argv)
    commit = subprocess.run(  # nosec B603 B607
        ["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True, check=True
    ).stdout.strip()
    out = args.out or REPO / "docs/audit/evidence" / f"ml-benchmark-{args.spec}.json"
    report = run_benchmark(
        SPECS[args.spec], report_path=out, store=ExperimentStore(args.store), author=args.author, git_commit=commit
    )
    print(f"report: {out}")
    print(f"ledger run: {report['ledger_run_id']}  family size {report['family_size']}  counts {report['counts']}")
    for t in report["trials"]:
        lo = (t.get("diff") or {}).get("ci_low")
        ph = t["p_holm"]
        lo_s = "-" if lo is None else f"{lo:+.4f}"
        ph_s = "-" if ph is None else f"{ph:.2e}"
        print(
            f"{t['target']:9s} h={t['horizon']} {t['unit']:7s} {t['candidate']:8s} vs {t['baseline']:13s} "
            f"{t['status']:10s} ci_low={lo_s} p_holm={ph_s}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
