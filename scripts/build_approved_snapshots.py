#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Build the approved-snapshot registry from the history files that exist on disk.

Why this is generated rather than hand-written
----------------------------------------------

The bops-parity blueprint (§11.5) requires that a job reference an *approved
local snapshot* — `approved_local_snapshot_2026_10_14_001` — and never an
arbitrary URL or a bare filename. The whole value of that rule is that the
digest in the registry is the digest of the bytes a job actually read. A
hand-typed digest does not do that: it is a claim about a file, written by
somebody who may have been looking at a different file, and nothing can tell the
difference between it and a correct one until a job has already run.

So this registry is measured. For every candidate history file it computes the
sha256 of the bytes on disk, counts the rows, reads the first and last
timestamp, and records the provenance file beside it when one exists. Re-running
it is the verification: if a file changed, its digest changes and the registry
diff shows it.

What it deliberately does NOT do
--------------------------------

It does not invent provenance it cannot see. Source/provider, licensing review
and transformation history are recorded as `unstated` when the repository does
not carry them, because a snapshot whose provenance is guessed is worse than one
whose provenance is missing — the first cannot be challenged, the second can.

It does not promote anything. Every snapshot is written with
`promotion: "approved_for_local_use"`, which is the only claim the control plane
can support: the file is in this repository and its digest is recorded here.
Whether a *production* dataset is approved is a data-governance decision, and
this script has no authority to make it.

Usage::

    python scripts/build_approved_snapshots.py            # write the registry
    python scripts/build_approved_snapshots.py --check     # fail if stale
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
DATA_DIR = REPO / "data"
OUT = REPO / "execution-kits" / "datasets" / "approved-snapshots.json"

#: Files that look like history but are not: backtest *outputs*, not inputs.
#: Registering an output as an approved input is how a result gets fed back in
#: as if it were observed data.
EXCLUDED_STEMS = frozenset(
    {
        "backtest_results",
        "backtest_results_15m",
        "backtest_results_daily",
    }
)

#: Column names that identify a timestamp, most specific first.
_TIME_COLUMNS = ("timestamp", "time", "date", "datetime", "ts")

#: Column names the price adapters expect (case-insensitive).
_OHLC = ("open", "high", "low", "close", "volume")

#: How the registry's default snapshot is chosen, stated once so the generated
#: file and the verifier cannot describe it differently.
DEFAULT_RULE = (
    "raw history before any derived reconstruction, then the greatest number of rows, "
    "then the latest last row, then the dataset_ref as a stable tiebreak"
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _time_range(path: Path) -> tuple[str | None, str | None, int, str]:
    """(first, last, rows, time_column) for a CSV, or (None, None, 0, "") .

    Reads the header to find the timestamp column rather than assuming column
    zero: the four history files in `data/` do not agree on their column order,
    and a range read from the wrong column is worse than no range — it looks
    like provenance.
    """
    try:
        with path.open("r", encoding="utf-8", errors="replace", newline="") as handle:
            reader = csv.reader(handle)
            try:
                header = next(reader)
            except StopIteration:
                return None, None, 0, ""
            lowered = [name.strip().lower() for name in header]
            column = next((name for name in _TIME_COLUMNS if name in lowered), "")
            index = lowered.index(column) if column else -1
            rows = 0
            first: str | None = None
            last: str | None = None
            for row in reader:
                if not row:
                    continue
                rows += 1
                if index >= 0 and index < len(row):
                    value = (row[index] or "").strip()
                    if value:
                        if first is None:
                            first = value
                        last = value
            return first, last, rows, column
    except OSError:
        return None, None, 0, ""


def _columns(path: Path) -> list[str]:
    try:
        with path.open("r", encoding="utf-8", errors="replace", newline="") as handle:
            reader = csv.reader(handle)
            try:
                return [(name or "").strip() for name in next(reader)]
            except StopIteration:
                return []
    except OSError:
        return []


def _provenance(path: Path) -> dict[str, Any] | None:
    """The repository's own provenance file for `path`, when one exists.

    The convention is `<stem>.provenance.json` beside the file, already used by
    `data/XAUUSD_40Y_clamped.provenance.json`. Reusing it means a snapshot's
    parent file and transformation rule are the same record the rest of the
    repository reads, not a parallel copy that can drift.
    """
    candidate = path.with_suffix(".provenance.json")
    if not candidate.is_file():
        # `<name>.csv` -> `<name>.provenance.json` for names with a dot.
        candidate = path.parent / f"{path.name}.provenance.json"
    if not candidate.is_file():
        candidate = path.parent / f"{path.stem}.provenance.json"
    if not candidate.is_file():
        return None
    try:
        parsed = json.loads(candidate.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"error": "provenance file present but unreadable"}
    source = parsed.get("source") or {}
    return {
        "file": candidate.name,
        "tool": parsed.get("tool"),
        "rule": parsed.get("rule"),
        "generated_at": parsed.get("generated_at"),
        "source_name": source.get("name"),
        "source_sha256": source.get("sha256"),
        "bars_total": parsed.get("bars_total"),
        "bars_edited": parsed.get("bars_edited"),
    }


def _snapshot_id(stem: str, digest: str) -> str:
    """A stable, self-describing id.

    The date is the day the bytes were measured, matching the blueprint's
    `approved_local_snapshot_2026_10_14_001` shape, and the last six characters
    of the digest make two snapshots of the same file distinguishable without
    printing a 64-character hash into every log line.
    """
    stamp = datetime.now(UTC).strftime("%Y_%m_%d")
    return f"approved_local_snapshot_{stamp}_{digest[:6]}_{stem.lower().replace('_', '-')}"


def build() -> dict[str, Any]:
    if not DATA_DIR.is_dir():
        raise SystemExit(f"build_approved_snapshots: {DATA_DIR} does not exist")

    snapshots: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []

    for path in sorted(DATA_DIR.glob("*.csv")):
        if path.stem in EXCLUDED_STEMS or path.stem.startswith("backtest_results"):
            skipped.append({"file": path.name, "reason": "an output, not a history input"})
            continue

        columns = _columns(path)
        lowered = {name.lower() for name in columns}
        missing = [name for name in _OHLC[:4] if name not in lowered]
        digest = _sha256(path)
        first, last, rows, time_column = _time_range(path)
        provenance = _provenance(path)

        if missing:
            skipped.append({"file": path.name, "reason": f"not OHLC history — missing {', '.join(missing)}"})
            continue
        if rows == 0:
            skipped.append({"file": path.name, "reason": "no data rows"})
            continue

        # A file that is itself the product of a recorded transformation is
        # registered as derived, with its parent and rule named, so a job that
        # consumes it can be told that it is reading a reconstruction.
        derived = bool(provenance and provenance.get("tool") and provenance.get("rule"))

        snapshots.append(
            {
                "dataset_ref": _snapshot_id(path.stem, digest),
                "file": path.relative_to(REPO).as_posix(),
                "sha256": digest,
                "bytes": path.stat().st_size,
                "rows": rows,
                "columns": columns,
                "time_column": time_column,
                "first_row": first,
                "last_row": last,
                "instrument": path.stem.split("_")[0],
                "default": False,  # set below, once every candidate is measured
                "timezone": "unstated — the file carries no timezone column",
                "source": {
                    "provider": "unstated — this file was committed to the repository; its upstream vendor is not recorded in it",
                    "retrieved_at": "unstated",
                    "provenance_file": provenance,
                },
                "missing_data_check": "not run — no expected-calendar is registered for this instrument",
                "freshness": "not measured — a committed file has no live freshness, only its last row",
                "licensing_review": "unstated",
                "retention": "as long as the repository holds the file",
                "transformation": {
                    "derived": derived,
                    "rule": (provenance or {}).get("rule") if derived else None,
                    "tool": (provenance or {}).get("tool") if derived else None,
                    # The parent's NAME AND DIGEST come from the provenance file,
                    # so lineage is a record rather than a recollection.
                    "derived_from": (
                        {
                            "name": (provenance or {}).get("source_name"),
                            "sha256": (provenance or {}).get("source_sha256"),
                        }
                        if derived
                        else None
                    ),
                    "note": (
                        "Derived file: prefer the parent recorded in the provenance file for anything "
                        "that reports measured prices."
                        if derived
                        else "No transformation recorded beside this file."
                    ),
                },
                "promotion": "approved_for_local_use",
                "promotion_note": (
                    "The control plane can support exactly one claim about a committed file: these are "
                    "the bytes on disk, and this is their digest. Production approval is a data-governance "
                    "decision this registry does not make."
                ),
            }
        )

    # ── which snapshot is the DEFAULT ────────────────────────────────────────
    # A caller that pins no dataset must still be given a concrete file with a
    # measured digest, so the registry declares one instead of leaving the choice
    # to be made silently at request time. The rule is a preference order over
    # MEASURED fields, and the reason string records the facts that selected the
    # winner — so a reviewer can see why this file and object to the rule rather
    # than discover the choice in a log line.
    ranked = sorted(
        snapshots,
        key=lambda s: (
            bool((s["transformation"] or {}).get("derived")),  # raw history before reconstructions
            -int(s["rows"] or 0),  # then the greatest number of rows
            str(s["last_row"] or ""),  # then the one ending latest
            str(s["dataset_ref"]),  # then a stable tiebreak, never dict order
        ),
        reverse=False,
    )
    default_ref = ranked[0]["dataset_ref"] if ranked else None
    default_reason = "no candidate history file was measurable, so no default is declared"
    if ranked:
        chosen = ranked[0]
        default_reason = (
            f"{chosen['file']} — chosen from {len(ranked)} approved snapshot(s) by: raw history before any "
            f"derived reconstruction, then the greatest number of rows, then the latest last row. It measured "
            f"{chosen['rows']} rows from {chosen['first_row']} to {chosen['last_row']} "
            f"(sha256 {chosen['sha256'][:16]}…). Change the rule in scripts/build_approved_snapshots.py to "
            f"choose differently; it is not overridable per request."
        )
        for entry in snapshots:
            entry["default"] = entry["dataset_ref"] == default_ref

    return {
        "_comment": (
            "GENERATED by scripts/build_approved_snapshots.py — do not hand-edit. "
            "Every digest is the sha256 of the bytes on disk at generation time; re-run the script "
            "to verify. A hand-typed digest cannot be told apart from a correct one."
        ),
        "generated_at": datetime.now(UTC).isoformat(),
        "generator": "scripts/build_approved_snapshots.py",
        "policy": {
            "arbitrary_urls": "refused — a job references a dataset_ref, never a location",
            "unknown_ref": "refused — an unregistered dataset_ref is not a dataset",
            "digest_mismatch": "refused — a file whose bytes no longer match the registry",
            "approved_for_local_use": "the only promotion state this repository can support",
        },
        "default_snapshot_ref": default_ref,
        "default_rule": DEFAULT_RULE,
        "default_reason": default_reason,
        "count": len(snapshots),
        "skipped": skipped,
        "snapshots": snapshots,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="exit non-zero if the registry is stale")
    args = parser.parse_args(argv)

    built = build()
    rendered = json.dumps(built, indent=2, sort_keys=False) + "\n"

    if args.check:
        if not OUT.is_file():
            print(
                f"build_approved_snapshots: {OUT.relative_to(REPO)} is missing — run without --check", file=sys.stderr
            )
            return 1
        current = json.loads(OUT.read_text(encoding="utf-8"))
        # Compare the measured parts only: `generated_at` changes every run and
        # is not a fact about any file.
        before = {k: v for k, v in current.items() if k != "generated_at"}
        after = {k: v for k, v in built.items() if k != "generated_at"}
        if before != after:
            print(
                "build_approved_snapshots: the registry no longer matches the files on disk "
                "(a digest changed, a file was added, or a file disappeared). Re-run without --check "
                "and review the diff.",
                file=sys.stderr,
            )
            return 1
        print(f"build_approved_snapshots: {built['count']} snapshot(s) verified against disk")
        return 0

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(rendered, encoding="utf-8")
    print(f"build_approved_snapshots: wrote {OUT.relative_to(REPO)} ({built['count']} snapshots)")
    for entry in built["skipped"]:
        print(f"  skipped {entry['file']}: {entry['reason']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
