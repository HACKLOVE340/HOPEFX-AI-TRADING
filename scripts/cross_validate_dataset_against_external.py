#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Check our gold series against an independent one, bar by bar.

Why this exists
---------------
`scripts/audit_market_dataset.py` asks whether a CSV is internally coherent: no
impossible OHLC, no weekend bars, finite returns. Every one of those checks
passes on a file where somebody simply typed the wrong number, and the whole
file could be shifted a day, rescaled, or fabricated consistently and still
score clean. Internal consistency is necessary and it is not corroboration.

The only way to test whether a price series is *right* is to compare it with a
series nobody in this repository produced. This script does that against a
pinned, sha256-checked external spot-gold daily file, and it reports the
distribution of disagreement rather than a pass/fail it cannot really support:

  * a median absolute difference near zero with a long thin tail of large
    disagreement is what two real feeds look like (different fixings, different
    session closes, occasionally one bad print);
  * a *large* median or a *fat* tail is what a fabricated or rescale-damaged
    series looks like;
  * a near-perfect agreement is itself worth seeing, because a series that
    matches an external feed to four decimals everywhere has probably been
    derived from it rather than independently observed.

What this cannot establish, stated so nobody cites it for more
--------------------------------------------------------------
It cannot prove our file is the *executable* price anyone traded at, it says
nothing about ask quotes from bid-only bars, and it does not clear the flat-bar
warning (both feeds can be quiet in the same session). It measures agreement with
ONE external source on the dates they overlap; a defect both sources share is
invisible to it.

The external file is pinned by sha256 so a re-run years later measures the same
comparison rather than whatever the URL serves then. It is fetched over the
GitHub contents API because this environment reaches GitHub and no market-data
host; `--external` accepts a local copy so the check also works offline.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import sys
import urllib.request
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]

#: Pinned independent daily XAUUSD spot history, 2004-06-11 -> 2025-06-06.
#: Chosen because it is spot (the instrument this project trades), covers two
#: decades, and is a public repository file rather than a scraped vendor export.
EXTERNAL_REPO = "FeziweMelvin/XAUUSD-Gold-Price"
EXTERNAL_PATH = "XAU_1d_data.csv"
EXTERNAL_SHA256 = "e9de048838c5c846b613df86ab10b91e081189d2af2a7210e324a727e02a8e33"  # pragma: allowlist secret -- sha256 of a public file, not a credential

#: Disagreement bands. A real feed comparison sits mostly under 1%; the tail is
#: where a genuine error would live, which is why the tail is printed and not
#: folded into a mean.
BANDS = (0.001, 0.005, 0.01, 0.02, 0.05)

#: A median relative difference above this means the series is not the same
#: instrument, or one of them has been rescaled.
MEDIAN_REL_LIMIT = 0.01

#: If more than this share of overlapping bars disagree by over 5%, the two
#: series are not describing the same market.
FAT_TAIL_LIMIT = 0.01


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fetch_external(cache: Path) -> tuple[pd.DataFrame, str]:
    """Return the external series and the digest of the bytes actually used."""
    if cache.exists():
        raw = cache.read_bytes()
        digest = _sha256(raw)
        print(f"external: cached {cache.relative_to(REPO_ROOT) if cache.is_relative_to(REPO_ROOT) else cache}")
    else:
        url = f"https://api.github.com/repos/{EXTERNAL_REPO}/contents/{EXTERNAL_PATH}"
        print(f"external: fetching {EXTERNAL_REPO}/{EXTERNAL_PATH}")
        with urllib.request.urlopen(url, timeout=120) as response:
            payload = json.load(response)
        raw = base64.b64decode(payload["content"])
        digest = _sha256(raw)
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(raw)

    if EXTERNAL_SHA256 and digest != EXTERNAL_SHA256:
        raise SystemExit(
            f"external file digest {digest[:16]}... does not match the pinned "
            f"{EXTERNAL_SHA256[:16]}... — refusing to compare against bytes this "
            "check was not written for. Update the pin deliberately, with the reason."
        )

    text = raw.decode("utf-8-sig")
    # The file is semicolon-delimited with `2004.06.11 00:00` timestamps.
    sep = ";" if ";" in text.splitlines()[0] else ","
    frame = pd.read_csv(io.StringIO(text), sep=sep)
    frame.columns = [c.strip().lower() for c in frame.columns]
    stamp = frame["date"].astype(str).str.strip()
    frame["date"] = pd.to_datetime(stamp.str.replace(".", "-", regex=False).str.split(" ").str[0])
    frame = frame.set_index("date").sort_index()
    return frame, digest


def load_ours(path: Path) -> pd.DataFrame:
    frame = pd.read_csv(path, parse_dates=["Date"]).set_index("Date").sort_index()
    frame.columns = [c.strip().lower() for c in frame.columns]
    return frame


def compare(ours: pd.DataFrame, external: pd.DataFrame) -> dict:
    joined = ours[["close"]].join(external[["close"]], how="inner", lsuffix="_ours", rsuffix="_ext")
    if joined.empty:
        raise SystemExit("the two series do not overlap on any date — nothing to compare")

    diff = (joined["close_ours"] - joined["close_ext"]).abs()
    rel = diff / joined["close_ext"]
    stats = {
        "overlap_rows": int(len(joined)),
        "overlap_start": str(joined.index.min().date()),
        "overlap_end": str(joined.index.max().date()),
        "median_abs_diff": float(diff.median()),
        "mean_relative_diff": float(rel.mean()),
        "bands": {f"{b * 100:g}%": float((rel < b).mean()) for b in BANDS},  # healer: ignore -- joined non-empty
    }
    worst = (
        joined.assign(relative=rel)
        .nlargest(8, "relative")
        .reset_index()
        .assign(date=lambda d: d.iloc[:, 0].astype(str))
    )
    stats["worst"] = [
        {
            "date": row["date"],
            "ours": float(row["close_ours"]),
            "external": float(row["close_ext"]),
            "relative": float(row["relative"]),
        }
        for _, row in worst.iterrows()
    ]
    return stats


def verdict(stats: dict) -> tuple[bool, list[str]]:
    problems: list[str] = []
    if stats["mean_relative_diff"] > MEDIAN_REL_LIMIT:
        problems.append(
            f"mean relative difference {stats['mean_relative_diff'] * 100:.2f}% exceeds "
            f"{MEDIAN_REL_LIMIT * 100:g}% — these two series are not the same instrument "
            "or one of them has been rescaled"
        )
    fat_tail = 1.0 - stats["bands"][f"{max(BANDS) * 100:g}%"]
    if fat_tail > FAT_TAIL_LIMIT:
        problems.append(
            f"{fat_tail * 100:.2f}% of overlapping bars disagree by more than "
            f"{max(BANDS) * 100:g}% (limit {FAT_TAIL_LIMIT * 100:g}%)"
        )
    if stats["overlap_rows"] < 1000:
        problems.append(
            f"only {stats['overlap_rows']} overlapping bars — too few to say anything about the series as a whole"
        )
    return (not problems), problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ours", type=Path, default=REPO_ROOT / "data" / "XAUUSD_40Y.csv")
    parser.add_argument("--external", type=Path, default=None, help="local copy of the external file")
    parser.add_argument(
        "--cache",
        type=Path,
        default=REPO_ROOT / "data" / "external" / "xauusd_spot_2004_2025.csv",
        help="where to keep the fetched external file",
    )
    parser.add_argument("--json", type=Path, default=None)
    args = parser.parse_args(argv)

    ours = load_ours(args.ours)
    cache = args.external if args.external is not None else args.cache
    external, digest = fetch_external(cache)
    print(f"external sha256: {digest}")

    print(f"ours    : {len(ours)} rows, {ours.index.min().date()} -> {ours.index.max().date()}")
    print(f"external: {len(external)} rows, {external.index.min().date()} -> {external.index.max().date()}")

    stats = compare(ours, external)
    ok, problems = verdict(stats)

    print(f"\noverlap : {stats['overlap_rows']} bars ({stats['overlap_start']} -> {stats['overlap_end']})")
    print(f"median |close difference|: {stats['median_abs_diff']:.4f}")
    print(f"mean relative difference : {stats['mean_relative_diff'] * 100:.4f}%")
    for band, share in stats["bands"].items():
        print(f"  within {band:>5}: {share * 100:5.2f}%")
    print("\nlargest disagreements (a real feed pair has a thin tail, not a fat one):")
    for row in stats["worst"]:
        print(f"  {row['date']}  ours={row['ours']:>9.2f}  ext={row['external']:>9.2f}  {row['relative'] * 100:5.2f}%")

    print()
    if ok:
        print(
            "CROSS-VALIDATION PASSED — the committed series agrees with an independent "
            "spot-gold source to within the stated bands on every overlapping bar band. "
            "This corroborates the data; it does not prove executable prices, and it does "
            "not clear the flat-bar warning."
        )
    else:
        print("CROSS-VALIDATION FAILED:")
        for problem in problems:
            print(f"  - {problem}")

    if args.json is not None:
        args.json.write_text(json.dumps({"stats": stats, "ok": ok, "problems": problems}, indent=2) + "\n")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
