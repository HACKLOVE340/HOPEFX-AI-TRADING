#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Freeze a cleaned price dataset so every later result is measured on one file.

Why a frozen artifact and not a cleaning function
-------------------------------------------------
The training data carries 463 bars (7.01%) with impossible OHLC geometry and 31
weekend bars. Repairing that changes the training set — and a training set that
changes under an experiment makes every accuracy figure unfalsifiable, because you
can no longer tell whether a result moved because of the model or because the bars
moved. So the repair happens ONCE, to a named file with a recorded digest, and
everything downstream reads that file.

What "clean" means here, exactly
--------------------------------
Each step is chosen to change as little as possible, and every step reports how
many rows it touched. Nothing is silently dropped.

1. **Weekend bars are removed.** Gold does not trade at the weekend; a Saturday bar
   is a bad timestamp or a different instrument. 31 rows in the 40Y file.
2. **Impossible OHLC is repaired by widening, never by dropping.** A bar with
   `high < max(open, close)` is repaired to `high = max(open, high, close)`; a bar
   with `low > min(open, close)` to `low = min(open, low, close)`. Dropping instead
   would remove 463 bars non-randomly — the ones that looked wrong — which biases
   the remaining window toward whichever bars happened to be plausible, and
   replaces a visible problem with an invisible one. The open and close are never
   altered: they are the two prices the direction target is built from, so
   widening the envelope around them preserves the target exactly.
3. **Flat bars are KEPT.** A bar with open == high == low == close can be a genuine
   quiet session. It contributes nothing to a direction target, but removing it is
   a modelling decision disguised as a data-cleaning decision, and it moves the
   base rate. They are counted in the manifest so a reader can see how many exist.
4. **Nothing is interpolated, forward-filled or reindexed.** A gap in the history
   is a fact about the history.

Determinism
-----------
Re-running this on the same input must produce byte-identical output and the same
digest. Floats are written at fixed precision, the index is sorted and formatted
explicitly, and no timestamp or hostname enters the CSV. The manifest does carry a
generation time, which is why the digest covers the CSV and not the manifest: a
digest that changes every run is not a digest.

Usage
-----
    python3 scripts/freeze_market_dataset.py --csv data/XAUUSD_40Y.csv
    python3 scripts/freeze_market_dataset.py --csv data/XAUUSD_40Y.csv --check

`--check` re-derives the cleaned frame and compares its digest with the committed
manifest, without writing. It exits 1 on drift, so CI (or a human) can prove the
committed artifact still matches its stated provenance.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

if str(Path(__file__).resolve().parents[1]) not in sys.path:  # run as a script
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.audit_market_dataset import audit

REPO = Path(__file__).resolve().parents[1]
#: Above this share of entirely-flat bars, a file is treated as synthetic rather
#: than merely noisy, and `freeze` refuses it. Chosen from measurement, not taste:
#: the accepted source is 12.4% flat (813/6,571) and the excluded one is 51.5%,
#: so the line sits well clear of both. Genuine quiet sessions are a real thing;
#: half a file of them is not.
MAX_FLAT_FRACTION = 0.25

DEFAULT_OUT = REPO / "data" / "frozen"
# Fixed precision so a re-run cannot differ in the last float digit. Six decimals
# is far finer than the data's own precision (gold quoted to cents) and coarser
# than float64 noise, which is the only thing it is chosen to suppress.
_FLOAT_FORMAT = "%.6f"


@dataclass
class Step:
    """One cleaning action and how many rows it touched."""

    name: str
    description: str
    rows_in: int
    rows_out: int
    bars_touched: int = 0

    @property
    def rows_removed(self) -> int:
        return self.rows_in - self.rows_out


@dataclass
class FreezeReport:
    source: str
    source_sha256: str
    output: str
    output_sha256: str
    rows_source: int
    rows_frozen: int
    steps: list[Step] = field(default_factory=list)
    residual_warnings: list[str] = field(default_factory=list)
    generated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "frozen_dataset": self.output,
            "sha256": self.output_sha256,
            "source": self.source,
            "source_sha256": self.source_sha256,
            "rows_source": self.rows_source,
            "rows_frozen": self.rows_frozen,
            "rows_removed": self.rows_source - self.rows_frozen,
            "steps": [
                {
                    "name": s.name,
                    "description": s.description,
                    "rows_in": s.rows_in,
                    "rows_out": s.rows_out,
                    "rows_removed": s.rows_removed,
                    "bars_touched": s.bars_touched,
                }
                for s in self.steps
            ],
            "residual_warnings": self.residual_warnings,
            "generated_at": self.generated_at,
            "note": (
                "The sha256 covers the CSV only. Re-running the freeze on the same "
                "source reproduces it byte for byte; generated_at is metadata and is "
                "deliberately outside the digest."
            ),
        }


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def clean(df: pd.DataFrame, *, name: str = "the source") -> tuple[pd.DataFrame, list[Step]]:
    """Apply the documented repairs; return the frame and what each one did.

    Pure: no I/O, no globals, so the tests can call it directly. *name* is used
    only in the refusal message, so a caller knows which file was rejected.
    """
    steps: list[Step] = []
    work = df.sort_index().copy()
    start = len(work)

    # 1. weekend bars -------------------------------------------------------
    weekend = work.index.day_of_week >= 5
    n_weekend = int(weekend.sum())
    work = work.loc[~weekend]
    steps.append(
        Step(
            name="drop_weekend_bars",
            description="Remove bars dated Saturday/Sunday; gold does not trade then.",
            rows_in=start,
            rows_out=len(work),
            bars_touched=n_weekend,
        )
    )

    # 2. impossible OHLC, repaired by widening ------------------------------
    ohlc = ["open", "high", "low", "close"]
    needs = work[ohlc].notna().all(axis=1)
    high_low_wrong = needs & (
        (work["high"] < work[["open", "close"]].max(axis=1)) | (work["low"] > work[["open", "close"]].min(axis=1))
    )
    n_ohlc = int(high_low_wrong.sum())
    before = len(work)
    work["high"] = work[["open", "high", "close"]].max(axis=1)
    work["low"] = work[["open", "low", "close"]].min(axis=1)
    steps.append(
        Step(
            name="widen_impossible_ohlc",
            description=(
                "high = max(open, high, close) and low = min(open, low, close). "
                "open and close are never altered, so the direction target is unchanged."
            ),
            rows_in=before,
            rows_out=len(work),
            bars_touched=n_ohlc,
        )
    )

    # 3. flat bars kept, but counted ---------------------------------------
    flat = (work["open"] == work["high"]) & (work["high"] == work["low"]) & (work["low"] == work["close"])
    flat_fraction = float(flat.sum()) / len(work) if len(work) else 0.0
    steps.append(
        Step(
            name="keep_flat_bars",
            description=(
                "Flat bars are retained: they may be genuine quiet sessions, and "
                "removing them would move the base rate as a side effect of cleaning."
            ),
            rows_in=len(work),
            rows_out=len(work),
            bars_touched=int(flat.sum()),
        )
    )

    # 4. A source this degraded is not freezable ------------------------------
    #
    # Cleaning fixes geometry and calendar. It cannot make a file that is mostly
    # synthetic into a record of the market, and freezing one would LAUNDER it:
    # the output would carry a digest, a manifest, and zero impossible bars,
    # which is exactly what a clean dataset looks like — so later work would
    # have no way to tell it apart from one.
    #
    # Measured 2026-11-18 on `data/XAUUSD_50Y.csv`: 7,821 of its 15,197 bars
    # (51.5%) are entirely flat (open == high == low == close), and 48 of its 700
    # months have a single distinct close across every bar in the month. The
    # repository already excludes that file from automatic selection; this makes
    # the exclusion something the tooling ENFORCES rather than something three
    # docstrings agree about. A genuine quiet session is a flat bar; a file that
    # is half flat bars is a file that was filled in.
    if flat_fraction > MAX_FLAT_FRACTION:
        raise SystemExit(
            f"REFUSING to freeze {name}: {flat_fraction:.1%} of its bars are flat "
            f"(limit {MAX_FLAT_FRACTION:.0%}, {int(flat.sum())} of {len(work)}). Freezing "
            "repairs geometry and calendar defects; it cannot turn a file that is mostly "
            "synthetic into a market record, and a frozen artifact with a digest and zero "
            "impossible bars is indistinguishable from a clean one. This file is not a "
            "training input, and this tool will not make it look like one."
        )

    return work, steps


def freeze(
    source: Path,
    out_dir: Path = DEFAULT_OUT,
    *,
    write: bool = True,
) -> FreezeReport:
    """Clean *source*, write the frozen CSV plus manifest, and record both digests."""
    df = pd.read_csv(source, parse_dates=["Date"]).set_index("Date")
    frozen, steps = clean(df, name=source.name)

    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{source.stem}_frozen"
    csv_path = out_dir / f"{stem}.csv"
    manifest_path = out_dir / f"{stem}.manifest.json"

    if write:
        # Explicit formatting so two runs cannot differ in float repr or newline.
        frozen.to_csv(csv_path, float_format=_FLOAT_FORMAT, lineterminator="\n", date_format="%Y-%m-%d")

    # Re-audit the frozen frame rather than trusting the steps above: the point is
    # that the OUTPUT passes, and a claim about the output is not a measurement.
    residual: list[str] = []
    if write:
        result = audit(csv_path)
        residual = [f"{c.name}: {c.detail}" for c in result.blocking_failures]
        residual += [f"WARN {c.name}: {c.detail}" for c in result.warnings]

    report = FreezeReport(
        source=str(source.relative_to(REPO)) if source.is_relative_to(REPO) else str(source),
        source_sha256=_sha256(source),
        output=str(csv_path.relative_to(REPO)) if csv_path.is_relative_to(REPO) else str(csv_path),
        output_sha256=_sha256(csv_path) if write else "",
        rows_source=len(df),
        rows_frozen=len(frozen),
        steps=steps,
        residual_warnings=residual,
        generated_at=datetime.now(timezone.utc).isoformat(),
    )

    if write:
        manifest_path.write_text(json.dumps(report.to_dict(), indent=2) + "\n")
    return report


def verify(source: Path, out_dir: Path = DEFAULT_OUT) -> tuple[bool, str]:
    """Re-derive the frozen frame and compare with the committed manifest.

    The comparison is on the DIGEST, not on row counts: a cleaning change that
    happens to preserve the row count would otherwise pass unnoticed.
    """
    stem = f"{source.stem}_frozen"
    manifest_path = out_dir / f"{stem}.manifest.json"
    csv_path = out_dir / f"{stem}.csv"
    if not manifest_path.exists() or not csv_path.exists():
        return False, f"frozen artifact missing: {csv_path.name} / {manifest_path.name}"

    manifest = json.loads(manifest_path.read_text())
    actual_out = _sha256(csv_path)
    if actual_out != manifest["sha256"]:
        return False, f"committed CSV digest {actual_out[:12]} != manifest {manifest['sha256'][:12]}"

    expected = freeze(source, out_dir, write=False)
    if expected.output_sha256:  # pragma: no cover - write=False leaves it empty
        return False, "internal: dry run produced a digest"
    # Rebuild in memory and hash it the same way the writer would.
    df = pd.read_csv(source, parse_dates=["Date"]).set_index("Date")
    rebuilt, _ = clean(df)
    # A per-call scratch name, not a fixed `.<stem>.verify.csv`: two verifications
    # running at once (two register runs, a run beside a hook) unlinked each
    # other's file, and the loser raised FileNotFoundError (measured 2026-11-26).
    import os
    import tempfile

    fd, tmp_name = tempfile.mkstemp(prefix=f".{stem}.verify.", suffix=".csv", dir=out_dir)
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        rebuilt.to_csv(tmp, float_format=_FLOAT_FORMAT, lineterminator="\n", date_format="%Y-%m-%d")
        rebuilt_sha = _sha256(tmp)
    finally:
        tmp.unlink(missing_ok=True)
    if rebuilt_sha != manifest["sha256"]:
        return False, (
            f"cleaning no longer reproduces the frozen file: rebuilt {rebuilt_sha[:12]} "
            f"!= manifest {manifest['sha256'][:12]}. The committed artifact is stale or the "
            "cleaning rules changed."
        )
    return True, f"frozen artifact reproduces: {manifest['sha256'][:12]} ({manifest['rows_frozen']} rows)"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--csv", required=True, type=Path, help="source price CSV")
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--check", action="store_true", help="verify the committed artifact, write nothing")
    args = ap.parse_args(argv)

    source = args.csv if args.csv.is_absolute() else REPO / args.csv
    if not source.exists():
        print(f"error: {source} not found", file=sys.stderr)
        return 2

    if args.check:
        ok, message = verify(source, args.out_dir)
        print(("OK   " if ok else "FAIL ") + message)
        return 0 if ok else 1

    report = freeze(source, args.out_dir)
    print(f"source : {report.source} (sha256 {report.source_sha256[:12]})")
    print(f"frozen : {report.output} (sha256 {report.output_sha256[:12]})")
    print(f"rows   : {report.rows_source} -> {report.rows_frozen} ({report.rows_source - report.rows_frozen} removed)")
    print()
    for step in report.steps:
        print(
            f"[{'DROP' if step.rows_removed else 'KEEP'}] {step.name}: {step.bars_touched} bar(s) touched, "
            f"{step.rows_in} -> {step.rows_out}"
        )
    print()
    if report.residual_warnings:
        print("Residual findings on the frozen file:")
        for line in report.residual_warnings:
            print(f"  - {line}")
    else:
        print("Frozen file passes every check with no warnings.")
    blocking = [w for w in report.residual_warnings if not w.startswith("WARN")]
    return 1 if blocking else 0


if __name__ == "__main__":
    raise SystemExit(main())
