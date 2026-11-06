#!/usr/bin/env python3
"""Fetch and validate the complete bar-timeframe candidate set.

The script writes datasets outside the repository by default. It never changes
SIGNAL_ENGINE_SYMBOLS and never treats missing provider data as synthetic data.
Twelve Data supports 1min through 1month intervals with a maximum outputsize
of 5000 points per request; the report records that limit for every file.
"""

from __future__ import annotations
import argparse
import json
import os
import time
from http.client import RemoteDisconnected
from datetime import datetime, timezone
from pathlib import Path
import sys
from urllib.parse import urlencode, quote
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
import pandas as pd
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ml.symbol_universe import TRAINING_UNIVERSE
from ml.timeframe_contract import validate_closed_ohlcv

UTC = timezone.utc
BARS = {
    "M1": "1min",
    "M5": "5min",
    "M15": "15min",
    "M30": "30min",
    "H1": "1h",
    "H4": "4h",
    "D1": "1day",
    "W1": "1week",
    "MN1": "1month",
}
SYMBOLS = {
    "XAU_USD": "XAU/USD",
    "XAG_USD": "XAG/USD",
    "EUR_USD": "EUR/USD",
    "GBP_USD": "GBP/USD",
    "USD_JPY": "USD/JPY",
    "AUD_USD": "AUD/USD",
    "NZD_USD": "NZD/USD",
    "USD_CAD": "USD/CAD",
    "USD_CHF": "USD/CHF",
    "BTC_USD": "BTC/USD",
    "ETH_USD": "ETH/USD",
    "CL_F": "WTI",
    "SI_F": "XAG/USD",
    "GC_F": "XAU/USD",
}
POLYGON_SYMBOLS = {"XAG_USD": "C:XAGUSD", "SI_F": "C:XAGUSD", "XAU_USD": "C:XAUUSD", "GC_F": "C:XAUUSD"}
POLYGON_SPANS = {
    "M1": ("1", "minute"),
    "M5": ("5", "minute"),
    "M15": ("15", "minute"),
    "M30": ("30", "minute"),
    "H1": ("1", "hour"),
    "H4": ("4", "hour"),
    "D1": ("1", "day"),
    "W1": ("1", "week"),
    "MN1": ("1", "month"),
}


def _normalize_rows(values: list[dict], *, polygon: bool = False) -> pd.DataFrame:
    if polygon:
        df = pd.DataFrame(values).rename(
            columns={"t": "timestamp", "o": "open", "h": "high", "l": "low", "c": "close", "v": "volume"}
        )
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True, errors="coerce")
    else:
        df = pd.DataFrame(values).rename(columns={"datetime": "timestamp"})
        df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True, errors="coerce")
    for col in ("open", "high", "low", "close", "volume"):
        if col not in df:
            df[col] = 0.0
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["timestamp", "open", "high", "low", "close"])
    # Some providers repeat a boundary row when a request spans a session.
    # Sorting and deterministic last-value deduplication makes the resulting
    # series strictly ordered while preserving a reportable drop count.
    df = df.set_index("timestamp").sort_index()
    before = len(df)
    df = df[~df.index.duplicated(keep="last")]
    df.attrs["deduplicated_rows"] = before - len(df)
    return df[["open", "high", "low", "close", "volume"]]


class ProviderHTTPError(RuntimeError):
    """A provider HTTP failure that carries only the status code.

    The request URL is never kept: Polygon and Twelve Data both put the API key
    in the query string, and urllib's HTTPError/URLError text includes the URL.
    """

    def __init__(self, code: int):
        super().__init__(f"provider returned HTTP {code}")
        self.code = code


def _provider_json(req, timeout: int):
    # Raise only after the except block has ended: while an exception is being
    # handled, a new one picks it up as __context__, and that original carries
    # the request URL (and so the key) into any chained traceback.
    try:
        with urlopen(req, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        failure: BaseException = ProviderHTTPError(exc.code)
    except URLError as exc:
        failure = RuntimeError(f"provider unreachable ({type(exc.reason).__name__})")
    raise failure from None


def fetch_polygon(symbol: str, timeframe: str, apikey: str, outputsize: int = 5000) -> pd.DataFrame:
    multiplier, span = POLYGON_SPANS[timeframe]
    # A broad bounded window lets Polygon return the latest available bars;
    # the limit remains explicit so the report never implies unlimited history.
    url = (
        f"https://api.polygon.io/v2/aggs/ticker/{quote(symbol, safe=':')}/range/"
        f"{multiplier}/{span}/2000-01-01/2100-01-01?adjusted=true&sort=desc&limit={min(outputsize, 50000)}&apiKey={quote(apikey)}"
    )
    req = Request(url, headers={"User-Agent": "hopefx-mtf-fetch/1.0"})
    body = _provider_json(req, 60)
    if not body.get("results"):
        raise RuntimeError(str({k: body.get(k) for k in ("status", "error", "message")}))
    df = _normalize_rows(body["results"], polygon=True).sort_index()
    return df.tail(outputsize)


def fetch(symbol: str, interval: str, apikey: str, outputsize: int = 5000) -> pd.DataFrame:
    query = urlencode(
        {
            "symbol": symbol,
            "interval": interval,
            "outputsize": outputsize,
            "order": "asc",
            "timezone": "UTC",
            "apikey": apikey,
        }
    )
    req = Request("https://api.twelvedata.com/time_series?" + query, headers={"User-Agent": "hopefx-mtf-fetch/1.0"})
    for attempt in range(5):
        try:
            body = _provider_json(req, 45)
            break
        except ProviderHTTPError as exc:
            if exc.code != 429 or attempt == 4:
                raise
            time.sleep(60 * (attempt + 1))
    if body.get("status") == "error" or "values" not in body:
        raise RuntimeError(str({k: body.get(k) for k in ("code", "message", "status")}))
    return _normalize_rows(body["values"])


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output",
        required=True,
        help="directory for the fetched CSVs (no default: nothing is written to a fixed host path)",
    )
    parser.add_argument("--sleep", type=float, default=1.1)
    parser.add_argument("--max-points", type=int, default=5000)
    args = parser.parse_args()
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    key = os.getenv("TWELVE_API_KEY", "").strip()
    polygon_key = os.getenv("POLYGON_API_KEY", "").strip()
    if not key and not polygon_key:
        raise SystemExit("TWELVE_API_KEY or POLYGON_API_KEY is not configured")
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        "provider": "Twelve Data",
        "max_points_per_request": args.max_points,
        "symbols": list(TRAINING_UNIVERSE),
        "bar_timeframes": list(BARS),
        "results": [],
    }
    cache: dict[tuple[str, str], pd.DataFrame] = {}
    for sym in TRAINING_UNIVERSE:
        provider_symbol = SYMBOLS.get(sym)
        for tf, interval in BARS.items():
            rec = {
                "symbol": sym,
                "provider_symbol": provider_symbol,
                "timeframe": tf,
                "interval": interval,
                "status": "unavailable",
                "rows": 0,
                "max_points": args.max_points,
            }
            if provider_symbol is None:
                rec["reason"] = "no provider mapping"
                report["results"].append(rec)
                continue
            try:
                cache_key = (provider_symbol, interval)
                source = "twelve_data"
                try:
                    if cache_key not in cache:
                        cache[cache_key] = fetch(provider_symbol, interval, key, args.max_points)
                    frame = cache[cache_key].copy()
                except (
                    HTTPError,
                    URLError,
                    TimeoutError,
                    ConnectionError,
                    RemoteDisconnected,
                    RuntimeError,
                ) as primary_exc:
                    polygon_symbol = POLYGON_SYMBOLS.get(sym)
                    if not polygon_symbol or not polygon_key:
                        raise primary_exc
                    poly_key = (polygon_symbol, tf)
                    source = "polygon"
                    if poly_key not in cache:
                        cache[poly_key] = fetch_polygon(polygon_symbol, tf, polygon_key, args.max_points)
                    frame = cache[poly_key].copy()
                try:
                    summary = validate_closed_ohlcv(frame.copy(), tf, now=pd.Timestamp.now(tz="UTC"))
                except ValueError as validation_exc:
                    polygon_symbol = POLYGON_SYMBOLS.get(sym)
                    if source != "twelve_data" or not polygon_symbol or not polygon_key:
                        raise validation_exc
                    poly_key = (polygon_symbol, tf)
                    source = "polygon"
                    if poly_key not in cache:
                        cache[poly_key] = fetch_polygon(polygon_symbol, tf, polygon_key, args.max_points)
                    frame = cache[poly_key].copy()
                    summary = validate_closed_ohlcv(frame.copy(), tf, now=pd.Timestamp.now(tz="UTC"))
                frame.to_csv(out / f"{sym}_{tf}.csv")
                rec.update(
                    {
                        "status": "ok",
                        "source": source,
                        "rows": summary["rows"],
                        "start": summary["start"],
                        "end": summary["end"],
                        "gaps_gt_1_5x": summary["gaps_gt_1_5x"],
                        "deduplicated_rows": int(frame.attrs.get("deduplicated_rows", 0)),
                    }
                )
            except Exception as exc:
                rec["reason"] = f"{type(exc).__name__}: {exc}"
            report["results"].append(rec)
            print(sym, tf, rec["status"], rec["rows"], rec.get("reason", ""), flush=True)
            time.sleep(max(0, args.sleep))
    report["summary"] = {"ok": sum(r["status"] == "ok" for r in report["results"]), "total": len(report["results"])}
    (out / "coverage_report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report["summary"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
