#!/usr/bin/env python3
"""Refresh the Arena post-cutoff Coinbase D1 holdout without inventing targets.

The script writes a candidate snapshot on every run. It writes final holdout.csv
only when all requested forward horizons are backed by complete source candles and
--model-frozen-confirmed is supplied explicitly. Missing future bars are reported
as NOT READY; they are never forward-filled or synthesized.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/dukascopy_cache/arena_paper_study"
CANDIDATE = OUT / "supplemental/holdout-post-oct30-candidate.csv"
FINAL_DIR = OUT / "results-final"
FORMULA = "forward_return = (close[t+h] - open[t+1]) / open[t+1]"
PRODUCTS = {"BTC/USD": "BTC-USD", "ETH/USD": "ETH-USD"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fetch(product: str, start: date, end: date) -> tuple[list[dict[str, object]], bytes]:
    query = urlencode(
        {
            "start": f"{start.isoformat()}T00:00:00Z",
            "end": f"{(end + timedelta(days=1)).isoformat()}T00:00:00Z",
            "granularity": "86400",
        }
    )
    url = f"https://api.exchange.coinbase.com/products/{product}/candles?{query}"
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "HOPEFX-Arena-holdout-refresh/1.0"})
    with urlopen(request, timeout=60) as response:
        payload = response.read()
    rows = json.loads(payload.decode("utf-8"))
    if not isinstance(rows, list) or any(not isinstance(row, list) or len(row) < 6 for row in rows):
        raise ValueError(f"unexpected Coinbase candle response for {product}")
    normalized = []
    for timestamp, low, high, opening, close, volume in rows:
        stamp = datetime.fromtimestamp(int(timestamp), UTC).date()
        normalized.append(
            {
                "timestamp_utc": f"{stamp.isoformat()}T00:00:00Z",
                "date": stamp,
                "symbol": next(symbol for symbol, name in PRODUCTS.items() if name == product),
                "source": "Coinbase Exchange",
                "source_symbol": product,
                "timeframe": "D1",
                "open": float(opening),
                "high": float(high),
                "low": float(low),
                "close": float(close),
                "volume": float(volume),
            }
        )
    # Coinbase treats the end boundary as inclusive. Keep the requested
    # complete-day bound explicit so a current/incomplete candle cannot enter
    # the frozen study candidate by accident.
    normalized = [row for row in normalized if start <= row["date"] <= end]
    return sorted(normalized, key=lambda row: row["date"]), payload


def compute_rows(series: list[dict[str, object]], cutoff: date) -> list[dict[str, object]]:
    by_date = {row["date"]: row for row in series}
    output = []
    for row in series:
        stamp = row["date"]
        if stamp <= cutoff:
            continue
        next_day = stamp + timedelta(days=1)
        h5_day = stamp + timedelta(days=5)
        required_dates = [stamp + timedelta(days=offset) for offset in range(1, 6)]
        complete_horizon = all(required in by_date for required in required_dates)
        target_status = "accrued" if complete_horizon else "targets-not-yet-accrued"
        target_1 = target_5 = ""
        if next_day in by_date:
            target_1 = (float(by_date[next_day]["close"]) - float(by_date[next_day]["open"])) / float(
                by_date[next_day]["open"]
            )
        if h5_day in by_date:
            target_5 = (float(by_date[h5_day]["close"]) - float(by_date[next_day]["open"])) / float(
                by_date[next_day]["open"]
            )
        output.append(
            {
                key: row[key]
                for key in (
                    "timestamp_utc",
                    "symbol",
                    "source",
                    "source_symbol",
                    "timeframe",
                    "open",
                    "high",
                    "low",
                    "close",
                    "volume",
                )
            }
            | {"target_1_bar": target_1, "target_5_bar": target_5, "target_status": target_status}
        )
    return output


def write_candidate(rows: list[dict[str, object]]) -> None:
    CANDIDATE.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "timestamp_utc",
        "symbol",
        "source",
        "source_symbol",
        "timeframe",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "target_1_bar",
        "target_5_bar",
        "target_status",
    ]
    with CANDIDATE.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def write_final(
    rows: list[dict[str, object]],
    raw_hashes: list[str],
    observation: datetime,
    model_frozen: bool,
    cutoff: date,
) -> None:
    if not model_frozen:
        raise ValueError("refusing finalization without --model-frozen-confirmed")
    final_csv = FINAL_DIR / "holdout.csv"
    FINAL_DIR.mkdir(parents=True, exist_ok=True)
    fields = [
        "timestamp_utc",
        "symbol",
        "source",
        "source_symbol",
        "timeframe",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "target_1_bar",
        "target_5_bar",
    ]
    with final_csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row[key] for key in fields})
    stamps = [datetime.fromisoformat(str(row["timestamp_utc"]).replace("Z", "+00:00")) for row in rows]
    metadata = {
        "schema_version": 1,
        "selection_status": "approved",
        "base_timeframe": "D1",
        "target_horizons_bars": [1, 5],
        "training_cutoff_utc": f"{cutoff.isoformat()}T00:00:00Z",
        "previous_oos_end_utc": f"{cutoff.isoformat()}T00:00:00Z",
        "holdout_start_utc": min(stamps).isoformat().replace("+00:00", "Z"),
        "holdout_end_utc": max(stamps).isoformat().replace("+00:00", "Z"),
        "observation_available_utc": observation.isoformat().replace("+00:00", "Z"),
        "source": "Coinbase Exchange public D1 candles fetched by refresh_arena_holdout.py",
        "raw_sha256": sorted(set(raw_hashes)),
        "target_formula": FORMULA,
        "model_frozen": True,
        "h1_target_rows": len(rows),
        "h5_target_rows": len(rows),
        "rows": len(rows),
        "leakage_check": True,
        "leakage_check_method": "Targets use only later complete candles from the same source series; rows are strictly after the frozen cutoff and previous OOS end.",
    }
    (FINAL_DIR / "holdout-metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--as-of",
        type=date.fromisoformat,
        default=datetime.now(UTC).date() - timedelta(days=1),
        help="last source date to request (default: yesterday UTC)",
    )
    parser.add_argument(
        "--model-frozen-confirmed",
        action="store_true",
        help="explicitly confirm the model was frozen before the post-cutoff holdout",
    )
    args = parser.parse_args()
    cutoff = date(2026, 10, 30)
    if args.as_of <= cutoff:
        print(f"NOT READY: --as-of {args.as_of} does not extend beyond the 2026-10-30 cutoff")
        return 2
    all_rows: list[dict[str, object]] = []
    raw_hashes: list[str] = []
    for _symbol, product in PRODUCTS.items():
        series, payload = fetch(product, cutoff, args.as_of)
        all_rows.extend(compute_rows(series, cutoff))
        raw_hashes.append(hashlib.sha256(payload).hexdigest())
    all_rows.sort(key=lambda row: (str(row["timestamp_utc"]), str(row["symbol"])))
    write_candidate(all_rows)
    accrued = [row for row in all_rows if row["target_status"] == "accrued"]
    print(f"candidate={CANDIDATE} rows={len(all_rows)} accrued_rows={len(accrued)} as_of={args.as_of}")
    if not accrued:
        print("NOT READY: no row has both 1-bar and 5-bar targets accrued")
        return 2
    if not args.model_frozen_confirmed:
        print("NOT READY: accrued targets exist, but finalization requires --model-frozen-confirmed")
        return 2
    write_final(accrued, raw_hashes, datetime.now(UTC), True, cutoff)
    print(f"READY CANDIDATE: wrote {FINAL_DIR / 'holdout.csv'} rows={len(accrued)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
