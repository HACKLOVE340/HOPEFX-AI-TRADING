"""Measure every symbol's daily history on disk and derive its clean-since date.

Writes ``docs/audit/evidence/symbol-data-quality-<date>.json``. The figures in
``docs/ai/DATA_PLAN_MULTI_SYMBOL.md`` and the ``CLEAN_SINCE`` table in
``ml/cached_series.py`` come from this file; a test holds the table equal to it.

The rule (one rule, every symbol), applied to the series as
``ml.cached_series.load_cached_daily`` serves it (off-session bars dropped):

* every complete calendar year from Y onward has
  - open == close on at most 5% of bars (a close-only fill shows as open == close),
  - at least 240 bars (weekday market) or 360 (seven-day market),
  - no gap between consecutive bars longer than 4 days (weekday) or 2 (seven-day),
  - 0 OHLC contradictions and 0 non-finite prices;
* clean-since is 1 January of the earliest such Y;
* EURUSD is floored at 1999 (the euro did not exist before 1999-01-04).

XAUUSD keeps its recorded window (2020-01-01): its training file is the frozen
40Y artifact, whose pre-2020 bars were repaired, not the approved export. The
rule's value for the approved XAUUSD export is reported beside it.

Usage: python scripts/measure_symbol_data.py [--out PATH]
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

MAX_FLAT_SHARE = 0.05
MIN_BARS = {"weekday": 240, "seven_day": 360}
MAX_GAP_DAYS = {"weekday": 4, "seven_day": 2}
FLOOR = {"EURUSD": 1999}
RECORDED = {"XAUUSD": "2020-01-01 (owner record; frozen artifact repaired before 2020)"}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _manifest_check(path: Path) -> dict:
    """Whether the served file's sha256 equals the one its manifest records.

    The digest itself is not copied into the evidence: the manifest already
    holds it, and a second copy is one more place for it to drift.
    """
    rel = str(path.relative_to(ROOT))
    actual = _sha(path)
    for manifest in (ROOT / "data/approved_sources/manifest.json", path.with_name(f"{path.stem}.manifest.json")):
        if not manifest.exists():
            continue
        data = json.loads(manifest.read_text())
        for row in data.get("exports", []):
            if row.get("path") == rel:
                return {"manifest": str(manifest.relative_to(ROOT)), "sha256_matches": row.get("sha256") == actual}
        if data.get("frozen_dataset") == rel:
            return {"manifest": str(manifest.relative_to(ROOT)), "sha256_matches": data.get("sha256") == actual}
    return {"manifest": None, "sha256_matches": None}


def measure_symbol(symbol: str) -> dict:
    import numpy as np

    from ml.cached_series import SEVEN_DAY_MARKETS, _check_integrity, load_cached_daily

    # Measures the raw file, so the synthetic-bar default (2026-12-13) is off here.
    s = load_cached_daily(symbol, exclude_flat=False)
    f = s.frame
    session = "seven_day" if symbol in SEVEN_DAY_MARKETS else "weekday"
    idx = f.index
    years = sorted(set(idx.year))
    last_complete = dt.date.today().year - 1
    per_year = {}
    for y in years:
        g = f[idx.year == y]
        gaps = g.index.to_series().diff().dt.days.dropna()
        rep = _check_integrity(g)
        per_year[int(y)] = {
            "bars": len(g),
            "open_eq_close_share": round(float((g["open"] == g["close"]).mean()), 4),
            "max_gap_days": int(gaps.max()) if len(gaps) else None,
            "malformed": rep.malformed,
            "non_finite": rep.non_finite,
        }

    def ok(y: int) -> bool:
        r = per_year[y]
        return (
            r["open_eq_close_share"] <= MAX_FLAT_SHARE
            and r["bars"] >= MIN_BARS[session]
            and (r["max_gap_days"] or 0) <= MAX_GAP_DAYS[session]
            and r["malformed"] == 0
            and r["non_finite"] == 0
        )

    complete = [y for y in per_year if y <= last_complete]
    start = None
    for y in sorted(complete, reverse=True):
        if not ok(y):
            break
        start = y
    if start is not None and symbol in FLOOR:
        start = max(start, FLOOR[symbol])
    rule_date = None if start is None else dt.date(start, 1, 1).isoformat()
    row = {
        "source": str(s.source.relative_to(ROOT)),
        "source_manifest": _manifest_check(s.source),
        "session": session,
        "bars": len(f),
        "first_bar": idx[0].date().isoformat(),
        "last_bar": idx[-1].date().isoformat(),
        "off_session_dropped": s.off_session_dropped,
        "malformed": s.integrity.malformed,
        "non_finite": s.integrity.non_finite,
        "rule_clean_since": rule_date,
        "clean_since": rule_date,
        "years_failing_rule": [y for y in complete if not ok(y)],
        "per_year": per_year,
    }
    if symbol in RECORDED:
        row["clean_since"] = "2020-01-01"
        row["clean_since_note"] = RECORDED[symbol]
    _ = np  # numpy is imported by the loader; kept explicit for the reader
    return row


def measure() -> dict:
    from ml.cached_series import CLOSE_ONLY, DEFAULT_FILES

    symbols = {}
    for sym in sorted(DEFAULT_FILES):
        try:
            symbols[sym] = measure_symbol(sym)
        except FileNotFoundError as exc:
            # Not on disk here (Dukascopy data is local-only, owner 2026-11-30):
            # UNMEASURED with the reason, never a guessed date.
            symbols[sym] = {"clean_since": None, "status": "UNMEASURED", "reason": str(exc)}
    for sym, why in sorted(CLOSE_ONLY.items()):
        symbols[sym] = {"clean_since": None, "status": "UNMEASURED", "reason": why}
    for sym, why in {
        "NZDUSD": "data/real/multi/NZD_USD.csv is a close-only FRED-style series; no OHLC on disk",
        "USDCAD": "data/real/multi/USD_CAD.csv is a close-only FRED-style series; no OHLC on disk",
        "INDICES": "no index history on disk (US500/NAS100/DE40); needs a licensed feed",
    }.items():
        symbols[sym] = {"clean_since": None, "status": "UNMEASURED", "reason": why}
    return {
        "schema": 1,
        "generated_by": "scripts/measure_symbol_data.py",
        "measured_at": dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat(),
        "rule": {
            "max_open_eq_close_share": MAX_FLAT_SHARE,
            "min_bars_per_year": MIN_BARS,
            "max_gap_days": MAX_GAP_DAYS,
            "floors": FLOOR,
            "off_session": "Saturday/Sunday bars dropped for weekday markets",
        },
        "symbols": symbols,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default=str(ROOT / "docs/audit/evidence/symbol-data-quality-2026-11-29.json"))
    args = ap.parse_args(argv)
    report = measure()
    Path(args.out).write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    for sym, row in report["symbols"].items():
        print(
            f"{sym:<8} clean_since={row.get('clean_since')} rule={row.get('rule_clean_since')} "
            f"bars={row.get('bars')} {row.get('first_bar')}..{row.get('last_bar')} "
            f"dropped_off_session={row.get('off_session_dropped')} {row.get('reason', '')}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
