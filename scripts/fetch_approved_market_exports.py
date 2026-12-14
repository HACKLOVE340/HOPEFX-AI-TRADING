#!/usr/bin/env python3
"""Fetch and validate approved paper-comparison market data."""

from __future__ import annotations
import argparse
import csv
import gzip
import hashlib
import json
import shutil
import subprocess
import time
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from urllib.error import URLError
from urllib.request import Request, urlopen
import pandas as pd

UTC = timezone.utc
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "data" / "approved_sources"
DUKA_SYMBOLS = {
    "XAUUSD": "xauusd",
    "EURUSD": "eurusd",
    "GBPUSD": "gbpusd",
    "USDJPY": "usdjpy",
    "AUDUSD": "audusd",
    "USDCHF": "usdchf",
}
COINBASE_SYMBOLS = {"BTC/USD": "BTC-USD", "ETH/USD": "ETH-USD"}
ALL_SYMBOLS = tuple(DUKA_SYMBOLS) + tuple(COINBASE_SYMBOLS)


@dataclass(frozen=True)
class ExportSpec:
    canonical_symbol: str
    source: str
    source_symbol: str
    timeframe: str
    requested_start: str
    requested_end: str
    source_kind: str
    notes: str


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def latest_complete_day() -> date:
    return datetime.now(UTC).date() - timedelta(days=1)


def write_gzip_csv(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    out = df.copy()
    out["timestamp_utc"] = pd.to_datetime(out["timestamp_utc"], utc=True).dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    with gzip.open(tmp, "wt", newline="", encoding="utf-8") as f:
        out.to_csv(f, index=False, float_format="%.12g")
    tmp.replace(path)


def normalize_frame(df: pd.DataFrame, symbol: str, timeframe: str, source: str, source_symbol: str) -> pd.DataFrame:
    cols = {c.lower().strip(): c for c in df.columns}
    required = ["timestamp", "open", "high", "low", "close"]
    missing = [c for c in required if c not in cols]
    if missing:
        raise ValueError(f"{symbol} {timeframe}: missing columns {missing}; got {list(df.columns)}")
    raw_ts = df[cols["timestamp"]]
    if pd.api.types.is_numeric_dtype(raw_ts):
        unit = "s" if float(pd.to_numeric(raw_ts, errors="coerce").dropna().median()) < 100_000_000_000 else "ms"
        ts = pd.to_datetime(raw_ts, unit=unit, utc=True, errors="coerce")
    else:
        ts = pd.to_datetime(raw_ts, utc=True, errors="coerce")
    out = pd.DataFrame(
        {
            "timestamp_utc": ts,
            "open": pd.to_numeric(df[cols["open"]], errors="coerce"),
            "high": pd.to_numeric(df[cols["high"]], errors="coerce"),
            "low": pd.to_numeric(df[cols["low"]], errors="coerce"),
            "close": pd.to_numeric(df[cols["close"]], errors="coerce"),
        }
    )
    out["volume"] = pd.to_numeric(df[cols["volume"]], errors="coerce") if "volume" in cols else 0.0
    out["symbol"], out["source"], out["source_symbol"] = symbol, source, source_symbol
    out = (
        out.dropna(subset=["timestamp_utc", "open", "high", "low", "close"])
        .sort_values("timestamp_utc")
        .drop_duplicates("timestamp_utc", keep="last")
    )
    return out[["timestamp_utc", "symbol", "source", "source_symbol", "open", "high", "low", "close", "volume"]]


def validate_frame(df: pd.DataFrame, timeframe: str) -> dict[str, Any]:
    errors: list[str] = []
    if df.empty:
        errors.append("empty export")
    for col in ("open", "high", "low", "close", "volume"):
        if df[col].isna().any():
            errors.append(f"null {col}")
    if (df["high"] < df[["open", "close"]].max(axis=1)).any():
        errors.append("high below open/close")
    if (df["low"] > df[["open", "close"]].min(axis=1)).any():
        errors.append("low above open/close")
    if (df["high"] < df["low"]).any():
        errors.append("high below low")
    if (df["volume"] < 0).any():
        errors.append("negative volume")
    ts = pd.to_datetime(df["timestamp_utc"], utc=True)
    # Counts a boolean mask — duplicated() yields True/False, so no numeric
    # value exists for a NaN to propagate through. Marked because
    # security/code_analyzer.py's nan_leak rule matches the shape of the line.
    duplicates = int(ts.duplicated().sum())  # intentional: boolean mask, not a numeric aggregation
    if not ts.is_monotonic_increasing:
        errors.append("timestamps not monotonic")
    expected_seconds = {
        "D1": 86400.0,
        "H1": 3600.0,
        "H4": 14400.0,
        "W1": 604800.0,
        "MN1": 28 * 86400.0,
        "Q1": 84 * 86400.0,
    }[timeframe]
    diffs = ts.diff().dropna().dt.total_seconds()
    gaps = int((diffs > expected_seconds * 1.5).sum()) if len(diffs) else 0
    return {
        "rows": int(len(df)),
        "first_timestamp_utc": ts.min().isoformat() if len(ts) else None,
        "last_timestamp_utc": ts.max().isoformat() if len(ts) else None,
        "duplicate_timestamps": duplicates,
        "gap_count_conservative": gaps,
        "errors": errors,
        "valid": not errors and duplicates == 0,
    }


def ohlc_invalid_mask(df: pd.DataFrame) -> pd.Series:
    return (
        (df["high"] < df[["open", "close"]].max(axis=1))
        | (df["low"] > df[["open", "close"]].min(axis=1))
        | (df["high"] < df["low"])
    )


def run_dukascopy(spec: ExportSpec, raw_dir: Path) -> Path:
    raw_dir.mkdir(parents=True, exist_ok=True)
    name = f"{spec.canonical_symbol}_{spec.timeframe}_raw.csv"
    path = raw_dir / name
    if path.exists() and path.stat().st_size:
        return path
    tf = {"D1": "d1", "H1": "h1"}[spec.timeframe]
    cmd = [
        "npx",
        "--yes",
        "dukascopy-node",
        "--silent",
        "--instrument",
        spec.source_symbol,
        "--date-from",
        spec.requested_start,
        "--date-to",
        spec.requested_end,
        "--timeframe",
        tf,
        "--price-type",
        "bid",
        "--utc-offset",
        "0",
        "--volumes",
        "--format",
        "csv",
        "--directory",
        str(raw_dir),
        "--retries",
        "3",
        "--rate-limit-retries",
        "5",
        "--retry-on-empty",
        "--file-name",
        name,
    ]
    subprocess.run(cmd, check=True)
    doubled = raw_dir / f"{name}.csv"
    if doubled.exists() and not path.exists():
        doubled.replace(path)
    if not path.exists():
        candidates = sorted(raw_dir.glob(f"{spec.source_symbol}-{tf}-*.csv"))
        if not candidates:
            raise FileNotFoundError(f"Dukascopy did not produce {spec.canonical_symbol} {spec.timeframe}")
        shutil.move(str(candidates[-1]), path)
    return path


def fetch_coinbase(product: str, start: date, end: date, out_csv: Path, granularity: str) -> None:
    rows: list[list[Any]] = []
    cursor = datetime.combine(start, datetime.min.time(), tzinfo=UTC)
    end_dt = datetime.combine(end + timedelta(days=1), datetime.min.time(), tzinfo=UTC)
    step = timedelta(seconds=int(granularity) * 299)
    while cursor < end_dt:
        chunk_end = min(cursor + step, end_dt)
        query = urlencode(
            {
                "start": cursor.isoformat().replace("+00:00", "Z"),
                "end": chunk_end.isoformat().replace("+00:00", "Z"),
                "granularity": granularity,
            }
        )
        url = f"https://api.exchange.coinbase.com/products/{product}/candles?{query}"
        req = Request(url, headers={"User-Agent": "HOPEFX-approved-export/1.0", "Accept": "application/json"})
        for attempt in range(6):
            try:
                with urlopen(req, timeout=90) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                break
            except (URLError, TimeoutError) as exc:
                if attempt == 5:
                    raise
                print(f"[retry] Coinbase {product} {cursor.date()} attempt={attempt + 1}: {exc}", flush=True)
                time.sleep(2**attempt)
        if isinstance(payload, dict) and payload.get("message"):
            raise RuntimeError(f"Coinbase {product}: {payload}")
        rows.extend(payload)
        cursor = chunk_end
        time.sleep(0.25)
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["timestamp", "low", "high", "open", "close", "volume"])
        w.writerows(rows)


def resample(df: pd.DataFrame, rule: str, symbol: str, source: str, source_symbol: str) -> pd.DataFrame:
    x = df.copy()
    x["timestamp_utc"] = pd.to_datetime(x["timestamp_utc"], utc=True)
    x = x.set_index("timestamp_utc")
    agg = (
        x[["open", "high", "low", "close", "volume"]]
        .resample(rule, label="left", closed="left")
        .agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
        .dropna(subset=["open", "high", "low", "close"])
        .reset_index()
    )
    agg["symbol"], agg["source"], agg["source_symbol"] = symbol, source, source_symbol
    return agg[["timestamp_utc", "symbol", "source", "source_symbol", "open", "high", "low", "close", "volume"]]


def parse_symbols(raw: str) -> tuple[str, ...]:
    """Return the requested approved symbols, refusing unknown or repeated ones."""
    symbols = tuple(part.strip() for part in raw.split(",") if part.strip())
    if not symbols:
        raise ValueError("--symbols must name at least one symbol")
    if len(set(symbols)) != len(symbols):
        raise ValueError(f"--symbols repeats a symbol: {raw}")
    unknown = [symbol for symbol in symbols if symbol not in ALL_SYMBOLS]
    if unknown:
        raise ValueError(f"--symbols names symbols with no approved source: {unknown}; approved: {list(ALL_SYMBOLS)}")
    return symbols


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--end", default=latest_complete_day().isoformat())
    ap.add_argument("--start-daily", default="1974-01-01")
    ap.add_argument("--start-intraday", default="2015-01-01")
    ap.add_argument("--skip-download", action="store_true")
    ap.add_argument(
        "--symbols",
        default=",".join(ALL_SYMBOLS),
        help="Comma-separated canonical symbols to export (default: every approved symbol).",
    )
    ap.add_argument(
        "--refresh",
        action="store_true",
        help=(
            "Download every selected raw file again instead of reusing one already on disk. "
            "Scheduled retrains need this: a reused raw file keeps its old last bar, and the "
            "retrain's freshness gate then refuses the source."
        ),
    )
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    if args.refresh and args.skip_download:
        ap.error("--refresh and --skip-download contradict each other")
    try:
        selected = parse_symbols(args.symbols)
    except ValueError as exc:
        ap.error(str(exc))
    end = date.fromisoformat(args.end)
    out = args.out
    raw = out / "raw"
    normalized = out / "ohlcv"
    out.mkdir(parents=True, exist_ok=True)
    specs: list[ExportSpec] = []
    for symbol, source_symbol in DUKA_SYMBOLS.items():
        if symbol not in selected:
            continue
        specs += [
            ExportSpec(
                symbol,
                "Dukascopy",
                source_symbol,
                "D1",
                args.start_daily,
                args.end,
                "source",
                "Daily model input; model metadata requires up to 50 years where available.",
            ),
            ExportSpec(
                symbol,
                "Dukascopy",
                source_symbol,
                "H1",
                args.start_intraday,
                args.end,
                "source",
                "Intraday replay/export baseline from scripts/backfill_h1.py.",
            ),
        ]
    for symbol, product in COINBASE_SYMBOLS.items():
        if symbol not in selected:
            continue
        start = "2015-01-01" if symbol == "BTC/USD" else "2016-01-01"
        specs += [
            ExportSpec(
                symbol,
                "Coinbase Exchange",
                product,
                "D1",
                start,
                args.end,
                "source",
                "Daily public Exchange candles; paginated at the documented 300-candle limit.",
            ),
            ExportSpec(
                symbol,
                "Coinbase Exchange",
                product,
                "H1",
                start,
                args.end,
                "source",
                "Hourly public Exchange candles; paginated at the documented 300-candle limit.",
            ),
        ]
    manifest: dict[str, Any] = {
        "schema_version": 1,
        "created_at_utc": datetime.now(UTC).isoformat(),
        "requested_model_contract": {
            "base_timeframe": "D1",
            "target_horizons_bars": [1, 5],
            "daily_model_history_start": args.start_daily,
            "intraday_history_start": args.start_intraday,
        },
        "approved_sources": {
            source: names
            for source, names in (
                ("Dukascopy", sorted(s for s in DUKA_SYMBOLS if s in selected)),
                ("Coinbase Exchange", sorted(s for s in COINBASE_SYMBOLS if s in selected)),
            )
            if names
        },
        "source_references": {
            "dukascopy": "https://www.dukascopy.com/swiss/english/marketwatch/historical/",
            "coinbase_candles": "https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-candles",
        },
        "exports": [],
    }
    for spec in specs:
        print(f"[fetch] {spec.source} {spec.canonical_symbol} {spec.timeframe}", flush=True)
        raw_path = raw / f"{spec.canonical_symbol.replace('/', '')}_{spec.timeframe}_raw.csv"
        if args.refresh:
            # run_dukascopy() also reuses a file it finds, under its own name.
            for stale in {raw_path, raw / f"{spec.canonical_symbol}_{spec.timeframe}_raw.csv"}:
                stale.unlink(missing_ok=True)
        if not args.skip_download and not (raw_path.exists() and raw_path.stat().st_size > 0):
            if spec.source == "Dukascopy":
                raw_path = run_dukascopy(spec, raw)
            else:
                fetch_coinbase(
                    spec.source_symbol,
                    date.fromisoformat(spec.requested_start),
                    end,
                    raw_path,
                    "86400" if spec.timeframe == "D1" else "3600",
                )
        raw_df = normalize_frame(
            pd.read_csv(raw_path), spec.canonical_symbol, spec.timeframe, spec.source, spec.source_symbol
        )
        start_bound = pd.Timestamp(spec.requested_start, tz="UTC")
        end_bound = pd.Timestamp(spec.requested_end, tz="UTC") + pd.Timedelta(days=1)
        raw_df = raw_df[(raw_df["timestamp_utc"] >= start_bound) & (raw_df["timestamp_utc"] < end_bound)].copy()
        # Also a boolean mask, and the frame it counts over has already been through
        # normalize_frame(), which drops NaN timestamps and NaN OHLC before this.
        invalid_count = int(ohlc_invalid_mask(raw_df).sum())  # intentional: boolean mask over a NaN-free frame
        df = raw_df.loc[~ohlc_invalid_mask(raw_df)].copy()
        path = normalized / f"{spec.canonical_symbol.replace('/', '')}_{spec.timeframe}.csv.gz"
        write_gzip_csv(df, path)
        report = validate_frame(df, spec.timeframe)
        report["source_invalid_ohlc_rows_dropped"] = invalid_count
        manifest["exports"].append(
            {
                **asdict(spec),
                "raw_path": str(raw_path.relative_to(ROOT)),
                "raw_sha256": sha256(raw_path),
                "path": str(path.relative_to(ROOT)),
                "sha256": sha256(path),
                "validation": report,
            }
        )
        print(f"[ok] {path} rows={len(df)} dropped_invalid_ohlc={invalid_count} valid={report['valid']}", flush=True)
        if not report["valid"]:
            raise RuntimeError(f"validation failed: {spec.canonical_symbol} {spec.timeframe}: {report}")
    for symbol in selected:
        source = "Dukascopy" if symbol in DUKA_SYMBOLS else "Coinbase Exchange"
        source_symbol = DUKA_SYMBOLS.get(symbol, COINBASE_SYMBOLS.get(symbol, symbol))
        h1 = pd.read_csv(normalized / f"{symbol.replace('/', '')}_H1.csv.gz", parse_dates=["timestamp_utc"])
        d1 = pd.read_csv(normalized / f"{symbol.replace('/', '')}_D1.csv.gz", parse_dates=["timestamp_utc"])
        for tf, rule, base_tf, base in [
            ("H4", "4h", "H1", h1),
            ("W1", "W-FRI", "D1", d1),
            ("MN1", "ME", "D1", d1),
            ("Q1", "QE", "D1", d1),
        ]:
            derived = resample(base, rule, symbol, source, source_symbol)
            path = normalized / f"{symbol.replace('/', '')}_{tf}.csv.gz"
            write_gzip_csv(derived, path)
            report = validate_frame(derived, tf)
            manifest["exports"].append(
                {
                    "canonical_symbol": symbol,
                    "source": source,
                    "source_symbol": source_symbol,
                    "timeframe": tf,
                    "requested_start": None,
                    "requested_end": args.end,
                    "source_kind": "derived",
                    "notes": f"Derived deterministically from validated {base_tf}; not an independent source feed.",
                    "path": str(path.relative_to(ROOT)),
                    "sha256": sha256(path),
                    "validation": report,
                }
            )
            if not report["valid"]:
                raise RuntimeError(f"derived validation failed: {symbol} {tf}: {report}")
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    summary = {
        "schema_version": 1,
        "created_at_utc": manifest["created_at_utc"],
        "exports": len(manifest["exports"]),
        "invalid": sum(not x["validation"]["valid"] for x in manifest["exports"]),
        "rows": {f"{x['canonical_symbol']}:{x['timeframe']}": x["validation"]["rows"] for x in manifest["exports"]},
    }
    (out / "validation-summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
