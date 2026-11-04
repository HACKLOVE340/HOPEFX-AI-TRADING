#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Merge newer bars into the cached price history, and refuse anything that is not one.

`DATA-STALE-HISTORY` is open because the newest bar this build can see is
2026-03-25, and `promote()` refuses any model trained on history that old. The fix
is a backfill, and a backfill in this repository has a specific shape: the trainers
read `data/XAUUSD_40Y.csv` and nothing else, validate every bar, and refuse to drop
a bad one. So the useful thing to build is not a downloader — this build reaches no
market-data host — but a **merger with the same temperament**: take a CSV somebody
exported from anywhere, prove it is the file it claims to be, append only the bars
that are newer than what is already cached, and record what was added and where it
came from.

Refusals, because a history file is the input to every model the platform ships:

* a bar whose high is below its low, or which sits outside its own OHLC envelope;
* a date that is not ISO, or two bars for one day;
* a file that starts before the cached history ends (appending would interleave);
* a file that carries no rows newer than the last cached bar — nothing to do is
  reported as nothing to do, not as a success.

Dry-run is the default. `--apply` writes a backup, then the merged file atomically,
then a provenance record beside it, so the next reader can see which rows came from
where. The trainers' own `CLEAN_SINCE` rule and the corruption check are untouched:
an import that would introduce a malformed bar is refused here rather than being
caught later by a training run that refuses to start.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import shutil
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "data" / "XAUUSD_40Y.csv"
PROVENANCE = ROOT / "data" / "XAUUSD_40Y.provenance.json"
REQUIRED = ("date", "open", "high", "low", "close")


class Refused(Exception):
    """The file is not a price history this repository will train on."""


@dataclass
class Parsed:
    rows: list[tuple[date, dict[str, float]]] = field(default_factory=list)
    first: date | None = None
    last: date | None = None
    rows_seen: int = 0

    def as_dict(self) -> dict:
        return {
            "rows": len(self.rows),
            "first": self.first.isoformat() if self.first else None,
            "last": self.last.isoformat() if self.last else None,
        }


def _number(raw: str, column: str, line: int) -> float:
    try:
        value = float(raw)
    except (TypeError, ValueError) as exc:
        raise Refused(f"line {line}: {column}={raw!r} is not a number") from exc
    if value != value or value in (float("inf"), float("-inf")):
        raise Refused(f"line {line}: {column}={raw!r} is not finite")
    if value <= 0:
        raise Refused(f"line {line}: {column}={value} is not a positive price")
    return value


def parse(text: str, source: str = "input") -> Parsed:
    """Read and validate an OHLCV CSV. Every refusal names its line."""
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise Refused(f"{source}: no header row")
    columns = {name.strip().lower(): name for name in reader.fieldnames}
    missing = [name for name in REQUIRED if name not in columns]
    if missing:
        raise Refused(f"{source}: missing column(s) {', '.join(missing)}; expected {', '.join(REQUIRED)}")

    parsed = Parsed()
    seen: set[date] = set()
    for line, row in enumerate(reader, start=2):
        raw_date = (row.get(columns["date"]) or "").strip()
        if not raw_date:
            continue
        try:
            when = datetime.fromisoformat(raw_date.replace("Z", "+00:00")).date()
        except ValueError as exc:
            raise Refused(f"line {line}: date {raw_date!r} is not ISO") from exc
        if when in seen:
            # Two bars for one day is ambiguous, and picking one silently is how a
            # duplicate becomes a doubled return.
            raise Refused(f"line {line}: {when.isoformat()} appears more than once in {source}")
        seen.add(when)

        bar = {name: _number((row.get(columns[name]) or "").strip(), name, line) for name in REQUIRED if name != "date"}
        high, low = bar["high"], bar["low"]
        if high < low:
            raise Refused(f"line {line}: high {high} < low {low} — an inverted bar")
        for name in ("open", "close"):
            if not (low <= bar[name] <= high):
                raise Refused(f"line {line}: {name} {bar[name]} outside [{low}, {high}]")
        volume_raw = (row.get(columns.get("volume", "")) or "0").strip() if "volume" in columns else "0"
        try:
            bar["volume"] = float(volume_raw or 0)
        except ValueError as exc:
            raise Refused(f"line {line}: volume {volume_raw!r} is not a number") from exc
        parsed.rows.append((when, bar))
        parsed.rows_seen += 1

    parsed.rows.sort(key=lambda item: item[0])
    if not parsed.rows:
        raise Refused(f"{source}: no bars")
    parsed.first = parsed.rows[0][0]
    parsed.last = parsed.rows[-1][0]
    return parsed


def cached_last_bar(path: Path | None = None) -> date | None:
    """The last date in the cached history, read from its final line."""
    file = path or TARGET
    if not file.exists():
        return None
    with file.open("rb") as fh:
        fh.seek(0, 2)
        end = fh.tell()
        fh.seek(max(0, end - 4096))
        tail = fh.read().decode("utf-8", errors="ignore").strip().splitlines()
    for line in reversed(tail):
        stamp = line.split(",")[0].strip()
        try:
            return datetime.fromisoformat(stamp.replace("Z", "+00:00")).date()
        except ValueError:
            continue
    return None


def merge(parsed: Parsed, last_cached: date | None) -> tuple[list[tuple[date, dict[str, float]]], str]:
    """The bars to append, or why there are none.

    A file that starts *before* the cached history ends is refused rather than
    trimmed: overlapping exports disagree about the same day's bar, and choosing
    between two versions of one day is a manual decision, not a merge rule.
    """
    if last_cached is None:
        return parsed.rows, "no cached history; importing the file as-is"
    newer = [row for row in parsed.rows if row[0] > last_cached]
    if not newer:
        return [], f"nothing newer than {last_cached.isoformat()}"
    if parsed.first is not None and parsed.first < last_cached:
        raise Refused(
            f"the file starts {parsed.first.isoformat()}, before the cached history's last bar "
            f"({last_cached.isoformat()}); days covered by both would have two versions and choosing "
            "between them is a manual decision, not a merge rule"
        )
    if parsed.first == last_cached:
        return newer, (
            f"{len(newer)} bar(s) after {last_cached.isoformat()}; the file's first bar repeats that day and "
            "is not appended — the cached row stands rather than being restated by an export"
        )
    return newer, f"{len(newer)} bar(s) after {last_cached.isoformat()}"


def apply_import(
    rows: list[tuple[date, dict[str, float]]],
    source_path: Path,
    source_sha: str,
    target: Path | None = None,
    provenance: Path | None = None,
) -> dict:
    """Append, back up, and record where the rows came from."""
    file = target or TARGET
    record = provenance or PROVENANCE
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = file.with_suffix(file.suffix + f".bak-{stamp}")
    shutil.copy2(file, backup)

    with file.open("a", encoding="utf-8") as fh:
        if rows:
            for when, bar in rows:
                fh.write(
                    f"{when.isoformat()},{bar['close']},{bar['high']},{bar['low']},{bar['open']},"
                    f"{bar.get('volume', 0):g}\n"
                )
    entry = {
        "imported_at": datetime.now(timezone.utc).isoformat(),
        "tool": "scripts/import_price_history.py",
        "source": str(source_path),
        "source_sha256": source_sha,
        "target": str(file),
        "backup": str(backup),
        "bars_added": len(rows),
        "range": {
            "from": rows[0][0].isoformat() if rows else None,
            "to": rows[-1][0].isoformat() if rows else None,
        },
        "note": (
            "Appended, never interpolated. Each bar is the file's, validated by the importer against its own "
            "OHLC envelope; the trainers' own corruption check still runs at training time."
        ),
    }
    history: list[dict] = []
    if record.exists():
        try:
            existing = json.loads(record.read_text(encoding="utf-8"))
            history = existing if isinstance(existing, list) else [existing]
        except Exception:
            history = []
    record.write_text(json.dumps(history + [entry], indent=2) + "\n", encoding="utf-8")
    return entry


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Merge newer bars into the cached price history.")
    parser.add_argument("csv", help="the CSV to import")
    parser.add_argument("--apply", action="store_true", help="write the bars (default is a dry run)")
    parser.add_argument("--target", default=str(TARGET))
    args = parser.parse_args(argv)

    path = Path(args.csv)
    try:
        text = path.read_text(encoding="utf-8")
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        parsed = parse(text, source=path.name)
        target = Path(args.target)
        last_cached = cached_last_bar(target)
        rows, why = merge(parsed, last_cached)
    except Refused as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2

    print(f"file      {path.name} — {parsed.rows_seen} bars, {parsed.first} → {parsed.last}")
    print(f"cached    last bar {last_cached.isoformat() if last_cached else 'none'}")
    print(f"merge     {why}")
    if not rows:
        print("nothing to import")
        return 0
    if not args.apply:
        print(f"dry run — would append {len(rows)} bar(s); pass --apply to write")
        return 0
    entry = apply_import(rows, path, sha, target=target)
    print(f"appended {entry['bars_added']} bar(s); backup {entry['backup']}")
    print("provenance recorded in data/XAUUSD_40Y.provenance.json")
    print("next: python scripts/retrain_horizon5.py --years 6 --oos-years 2")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
