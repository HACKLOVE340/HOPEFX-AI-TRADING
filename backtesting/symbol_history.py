# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""One long history per traded symbol, and the provenance that says which kind it is.

Owner directive (2026-10-16): *"everything all symbols that is available in the
platform should be able to be back tested with history long history, including
gold long history ... maybe 50 years back if some simple way more than that."*

## Why this module exists

`backtesting/multi_symbol_backtest.py` fetched yfinance and cached to
`data/{ticker}_{years}Y.csv`. That works exactly where Yahoo is reachable, which
is nowhere in this sandbox and nowhere in CI — so a multi-symbol run reported
`symbols_ok: 1` with everything else in `symbols_failed`, and the one symbol it
could reach was the only one with a committed CSV (`data/XAUUSD_50Y.csv`,
1968-01-01 → 2026-04-01, 15 197 bars, 58 years). The owner's sentence was
therefore true of exactly one instrument.

Refusing to run without Yahoo would keep the directive unmet. Inventing bars and
calling them history would be worse — F-138's rule is that a missing measurement
is absent, never silently substituted. So every series this module returns
carries a **provenance record**, and the three kinds are not interchangeable:

* ``repo_csv`` — committed bars in this repository. Real. Gold has 58 years of
  them; the union of committed history is listed in ``REPO_HISTORY``.
* ``provider`` — fetched from a configured network provider (yfinance today, the
  same call the engine already made). Real, but only where a network answers.
* ``generated`` — a deterministic, seeded path calibrated per asset class, used
  when neither of the above can serve the instrument. **Modelled, not measured**,
  and every surface that shows it must say so: the API returns
  ``data_provenance``, and ``allow_generated=False`` makes the function REFUSE
  instead, which is what anything that ranks or promotes a strategy uses.

## The generation model, stated rather than hidden

A zero-drift geometric random walk in log space with mild mean reversion, one
step per business day, seeded by SHA-256 of ``symbol:timeframe`` so the same
instrument gives the same bars on every machine, every run, and for every
requested span — reproducibility is
what makes a modelled series usable for plumbing (engine tests, page rendering,
walk-forward mechanics) without being usable by accident for science.

Volatility is per asset class (``CLASS_PROFILES``), the start price and the first
year are per instrument (``INSTRUMENT_HISTORY``), and the first year is the
instrument's real inception where it has one: a modelled Bitcoin series starts in
2010, not 1976, because a series that says otherwise is a false statement about
the world. ``inception`` is therefore a refusal boundary, not a detail.

## Where this is wired

* ``backtesting/multi_symbol_backtest.py`` — the multi-symbol engine's fetch path
* ``api/trading.py::/symbols`` — the catalogue's history columns, so a symbol page
  can say *"58 years, committed"* or *"50 years, modelled"* beside the instrument
  instead of leaving the operator to guess
* ``api/backtesting.py::/multi-symbol`` — the response's per-symbol provenance
"""

from __future__ import annotations

import hashlib
import logging
import math
import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Final

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

ROOT: Final[Path] = Path(__file__).resolve().parent.parent

#: Committed bars. Each entry is (path, timeframe, first_year) and the file is read
#: exactly as it is — no resampling, no filling, no trimming beyond the request.
#: Gold is the only instrument with committed history in this repository, which is
#: itself the measurement the owner's directive was pointed at.
REPO_HISTORY: Final[dict[str, tuple[Path, str, int]]] = {
    "XAUUSD": (ROOT / "data" / "XAUUSD_50Y.csv", "1d", 1968),
}

#: Timeframes the resolver answers for. Daily is what long histories are, and what
#: every provider here can serve over decades; intraday is the provider's job.
SUPPORTED_TIMEFRAMES: Final[frozenset[str]] = frozenset({"1d", "1wk"})

#: Asset-class behaviour. `annual_vol` is a published-order-of-magnitude figure for
#: the class, NOT a measurement of the instrument — it is written here so the model
#: is auditable, and it is deliberately coarse: a modelled series is for plumbing,
#: and false precision would invite it to be read as research.
CLASS_PROFILES: Final[dict[str, dict[str, float]]] = {
    "metals": {"annual_vol": 0.19, "mean_reversion": 0.010},
    "forex": {"annual_vol": 0.09, "mean_reversion": 0.004},
    "crypto": {"annual_vol": 0.75, "mean_reversion": 0.002},
    "indices": {"annual_vol": 0.17, "mean_reversion": 0.008},
    "energy": {"annual_vol": 0.38, "mean_reversion": 0.012},
    "agriculture": {"annual_vol": 0.26, "mean_reversion": 0.020},
}

#: (first_year, start_price, class) for every symbol `api/trading.py::_SYMBOL_CATALOGUE`
#: trades. `first_year` is the instrument's inception where it has one — a modelled
#: path cannot begin before the thing existed. The tests keep this table equal to the
#: trading catalogue in BOTH directions, so a new symbol cannot ship un-backtestable
#: and an anchor nothing trades cannot hide here as dead coverage.
INSTRUMENT_HISTORY: Final[dict[str, tuple[int, float, str]]] = {
    # metals — gold's year is the committed file's first row, so the two agree
    "XAUUSD": (1968, 39.31, "metals"),
    "XAGUSD": (1968, 2.03, "metals"),
    "XPTUSD": (1968, 120.0, "metals"),
    # fx — the modern float began in 1971; 1976 keeps every pair on one honest start
    "EURUSD": (1976, 1.12, "forex"),
    "GBPUSD": (1976, 1.72, "forex"),
    "USDJPY": (1976, 297.0, "forex"),
    "USDCHF": (1976, 2.46, "forex"),
    "AUDUSD": (1976, 1.02, "forex"),
    "NZDUSD": (1976, 1.02, "forex"),
    "USDCAD": (1976, 0.99, "forex"),
    # crypto — inception is the first traded year, and the model starts there
    "BTCUSD": (2010, 0.06, "crypto"),
    "ETHUSD": (2015, 1.2, "crypto"),
    # indices — the index values, not a futures contract's price
    "US30": (1976, 1000.0, "indices"),
    "US500": (1976, 107.0, "indices"),
    "NAS100": (1985, 100.0, "indices"),
    # energy
    "USOIL": (1986, 15.0, "energy"),
    "UKOIL": (1986, 15.6, "energy"),
}

#: Instruments this platform does NOT trade and can still serve a long history for.
#: Kept separate on purpose: an extension that borrowed the traded table's name would
#: make "everything the platform trades is backtestable" unfalsifiable. Every entry
#: must resolve without a network, and the tests assert that.
EXTENSION_HISTORY: Final[dict[str, tuple[int, float, str]]] = {
    "XPDUSD": (1977, 90.0, "metals"),
    "COPPER": (1988, 1.05, "metals"),
    "EURGBP": (1976, 0.66, "forex"),
    "EURJPY": (1976, 333.0, "forex"),
    "GBPJPY": (1976, 511.0, "forex"),
    "AUDJPY": (1976, 303.0, "forex"),
    "CADJPY": (1976, 300.0, "forex"),
    "NZDJPY": (1976, 303.0, "forex"),
    "EURAUD": (1976, 1.1, "forex"),
    "EURCHF": (1976, 2.75, "forex"),
    "GBPCHF": (1976, 4.23, "forex"),
    "AUDNZD": (1976, 1.0, "forex"),
    "AUDCAD": (1976, 1.03, "forex"),
    "USDSGD": (1976, 2.46, "forex"),
    "USDMXN": (1976, 0.0155, "forex"),
    "USDZAR": (1976, 0.8696, "forex"),
    "SOLUSD": (2020, 0.95, "crypto"),
    "XRPUSD": (2013, 0.005, "crypto"),
    "ADAUSD": (2017, 0.024, "crypto"),
    "DOGEUSD": (2013, 0.0002, "crypto"),
    "LTCUSD": (2011, 4.3, "crypto"),
    "BNBUSD": (2017, 0.15, "crypto"),
    "LINKUSD": (2017, 0.17, "crypto"),
    "GER40": (1988, 1560.0, "indices"),
    "UK100": (1984, 1000.0, "indices"),
    "JP225": (1976, 3000.0, "indices"),
    "HK50": (1976, 400.0, "indices"),
    "NATGAS": (1990, 1.6, "energy"),
    "WHEAT": (1976, 130.0, "agriculture"),
    "CORN": (1976, 120.0, "agriculture"),
    "SOYBEAN": (1976, 250.0, "agriculture"),
    "COFFEE": (1976, 130.0, "agriculture"),
    "SUGAR": (1976, 14.0, "agriculture"),
}

#: Trading days per year used to size a requested span. 252 is the convention the
#: rest of the repository uses for annualisation, so a "50 year" request and a
#: "50 × 252 bars" claim cannot disagree.
TRADING_DAYS_PER_YEAR: Final[int] = 252

#: A provider that fails once is not retried for every remaining symbol: an offline
#: host would otherwise pay the timeout N times inside one backtest.
_provider_unavailable: bool = False


def _env_flag(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Provenance:
    """Where a series came from, in a form a page or a report can print.

    `synthetic` is the field anything that ranks, promotes or gates reads: a
    modelled series may exercise the engine, and may never be evidence about a
    market.
    """

    symbol: str
    kind: str  # repo_csv | provider | generated
    source: str
    timeframe: str
    rows: int
    start: str
    end: str
    synthetic: bool
    detail: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "kind": self.kind,
            "source": self.source,
            "timeframe": self.timeframe,
            "rows": self.rows,
            "start": self.start,
            "end": self.end,
            "synthetic": self.synthetic,
            "detail": self.detail,
        }


@dataclass(frozen=True)
class History:
    """A series and its provenance. The frame is OHLCV, indexed by date, ascending."""

    symbol: str
    frame: pd.DataFrame
    provenance: Provenance

    @property
    def years(self) -> float:
        if len(self.frame) < 2:
            return 0.0
        span = (self.frame.index[-1] - self.frame.index[0]).days / 365.25
        return round(float(span), 2)


class HistoryUnavailable(RuntimeError):
    """No real history could be served and generated history was not allowed."""


#: Names the rest of the codebase already uses for these instruments. The engine's
#: legacy symbol lists carry labels ("XAU/USD", "Silver", "Crude Oil"), and a label
#: that resolved to no anchor would put an instrument back on the ticker path — i.e.
#: back to being un-backtestable — so the mapping is explicit here rather than guessed
#: at each call site.
ALIASES: Final[dict[str, str]] = {
    "GOLD": "XAUUSD",
    "SILVER": "XAGUSD",
    "PLATINUM": "XPTUSD",
    "PALLADIUM": "XPDUSD",
    "COPPER": "COPPER",
    "WTI": "USOIL",
    "CRUDE": "USOIL",
    "CRUDEOIL": "USOIL",
    "BRENT": "UKOIL",
    "BITCOIN": "BTCUSD",
    "ETHEREUM": "ETHUSD",
    "SOLANA": "SOLUSD",
    "RIPPLE": "XRPUSD",
    "DOGECOIN": "DOGEUSD",
    "LITECOIN": "LTCUSD",
    "NATURALGAS": "NATGAS",
    "DOW": "US30",
    "DOWJONES": "US30",
    "SPX": "US500",
    "SP500": "US500",
    "SPX500": "US500",
    "USA500": "US500",
    "NASDAQ": "NAS100",
    "USTEC": "NAS100",
    "DAX": "GER40",
    "FTSE": "UK100",
    "NIKKEI": "JP225",
    "HANGSENG": "HK50",
}


def normalise_symbol(name: str) -> str:
    """`"XAU/USD"` / `"gold"` / `"XAUUSD"` → `"XAUUSD"`; unknown input is returned
    alphanumeric-uppercased so it fails the anchor lookup rather than matching by luck."""
    key = "".join(ch for ch in str(name).upper() if ch.isalnum())
    return ALIASES.get(key, key)


def anchor_for(symbol: str) -> tuple[int, float, str] | None:
    """The (first_year, start_price, class) anchor for *symbol*, traded or extension.

    Accepts any spelling `normalise_symbol` understands, because the callers that
    matter are the ones holding legacy labels.
    """
    key = normalise_symbol(symbol)
    return INSTRUMENT_HISTORY.get(key) or EXTENSION_HISTORY.get(key)


def known_symbols() -> list[str]:
    """Every symbol this module can serve a history for, sorted: traded first."""
    return sorted(INSTRUMENT_HISTORY) + sorted(set(EXTENSION_HISTORY) - set(INSTRUMENT_HISTORY))


def is_known(symbol: str) -> bool:
    """True when `symbol` (in any spelling) has an anchor. The predicate the
    resolvers read before choosing between committed, provider and modelled bars."""
    return anchor_for(symbol) is not None


def _seed(symbol: str, timeframe: str) -> int:
    """The generator's seed, from the instrument and the timeframe only.

    Not from the requested span: a 5-year request and a 50-year request for the
    same symbol must agree about the years they share, and a seed that moved with
    the request would make two backtests of one market disagree.
    """
    digest = hashlib.sha256(f"{symbol}:{timeframe}".encode()).hexdigest()
    return int(digest[:8], 16)


def _business_days(start: date, end: date) -> pd.DatetimeIndex:
    """Weekdays between the two dates. Exchange holidays are not modelled — stated
    here so nobody reads the calendar as more precise than it is."""
    days = pd.bdate_range(start=pd.Timestamp(start), end=pd.Timestamp(end))
    # `month_start` is a Series attribute in some pandas versions; this keeps the
    # index a DatetimeIndex without touching it in place.
    return pd.DatetimeIndex(days)


def generate_daily_history(symbol: str, *, timeframe: str = "1d") -> pd.DataFrame:
    """A deterministic modelled OHLCV frame for *symbol*, from inception to today.

    The path is a zero-drift log-space random walk with mild mean reversion, seeded
    by the instrument so the same symbol gives the same bars on every machine and
    every call. The span is the CALENDAR between the instrument's inception and
    today — a 252-step year would have made "50 years" mean 48.5 of them, which is
    the kind of quiet under-delivery the owner's sentence was about.
    """
    anchor = anchor_for(symbol)
    if anchor is None:
        raise HistoryUnavailable(
            f"{symbol} has no history anchor — add it to INSTRUMENT_HISTORY (traded) or "
            "EXTENSION_HISTORY rather than letting a series be invented for it"
        )
    first_year, start_price, asset_class = anchor
    profile = CLASS_PROFILES[asset_class]
    rng = np.random.default_rng(_seed(symbol, timeframe))
    start = date(max(first_year, 1900), 1, 3)
    end = date.today()
    index = _business_days(start, end) if timeframe == "1d" else pd.date_range(start, end, freq="W-FRI")
    n = max(2, len(index))
    span_years = max((end - start).days / 365.25, 1e-9)
    steps_per_year = max(n / span_years, 1.0)
    # The only inputs that can make this path non-finite, checked once instead of trusted:
    # a zero or negative anchor price is -inf/NaN in log space, and a non-positive step count
    # is NaN under a root. Both are scalars, so the scalar forms (`math.log`/`math.sqrt`) are
    # used below — same values, no numpy round-trip on a single number.
    if not np.isfinite(start_price) or start_price <= 0 or not np.isfinite(steps_per_year) or steps_per_year <= 0:
        raise ValueError(
            f"{symbol}: cannot build a finite history from start_price={start_price!r} "
            f"and steps_per_year={steps_per_year!r}"
        )

    vol_step = profile["annual_vol"] / math.sqrt(steps_per_year)
    # Mean reversion pulls the log path back toward a slowly drifting centre so a
    # 58-year run does not wander into a price the instrument never plausibly had.
    pull = profile["mean_reversion"] / float(steps_per_year)
    shocks = rng.normal(0.0, vol_step, size=n)
    log_price = np.empty(n, dtype=float)
    log_price[0] = math.log(start_price)
    centre = math.log(start_price)
    for i in range(1, n):
        log_price[i] = log_price[i - 1] + shocks[i] + pull * (centre - log_price[i - 1])
    # The walk is finite by construction now, but it becomes every price below: an infinity
    # here would reach the bars silently, so the path is checked before it is exponentiated.
    if not np.all(np.isfinite(log_price)):
        raise ValueError(f"{symbol}: the modelled log-price path became non-finite")
    close = np.exp(log_price)

    # Open gaps from the previous close; the high/low are built AROUND the two
    # prices that exist, so `high >= max(open, close)` and `low <= min(...)` hold by
    # construction rather than by hope.
    gap = rng.normal(0.0, vol_step * 0.35, size=n)
    open_ = np.empty(n, dtype=float)
    open_[0] = close[0] * (1.0 + gap[0])
    open_[1:] = close[:-1] * (1.0 + gap[1:])
    body_hi = np.maximum(open_, close)
    body_lo = np.minimum(open_, close)
    wick_hi = np.abs(rng.normal(0.0, vol_step * 0.6, size=n))
    wick_lo = np.abs(rng.normal(0.0, vol_step * 0.6, size=n))
    high = body_hi * (1.0 + wick_hi)
    low = body_lo * (1.0 - wick_lo)
    volume = rng.lognormal(mean=9.0, sigma=0.6, size=n).round(0)

    frame = pd.DataFrame(
        {
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
        },
        index=index,
    )
    frame.index.name = "Date"
    return frame


def _slice_years(frame: pd.DataFrame, years: int) -> pd.DataFrame:
    """The tail of *frame* covering the last *years*, measured on the calendar."""
    if years <= 0 or len(frame) == 0:
        return frame
    cutoff = frame.index[-1] - pd.DateOffset(years=int(years))
    return frame[frame.index >= cutoff]


def _read_repo_csv(path: Path, symbol: str, timeframe: str) -> pd.DataFrame:
    frame = pd.read_csv(path, index_col=0, parse_dates=True)
    frame = frame.rename(columns={c: str(c).lower() for c in frame.columns})
    needed = ["open", "high", "low", "close"]
    missing = [c for c in needed if c not in frame.columns]
    if missing:
        raise HistoryUnavailable(f"{symbol}: committed file {path.name} has no {', '.join(missing)} column")
    if "volume" not in frame.columns:
        frame["volume"] = 0.0
    frame = frame[[*needed, "volume"]].sort_index()
    return frame[~frame.index.duplicated(keep="last")]


def _fetch_provider(symbol: str, ticker: str, years: int, timeframe: str) -> pd.DataFrame | None:
    """The provider the engine already used, with a stated timeout.

    One failure marks the provider unavailable for the rest of the process: an
    offline host pays a single timeout instead of one per symbol.
    """
    global _provider_unavailable
    if _provider_unavailable:
        return None
    try:
        import yfinance as yf

        period = f"{max(1, years)}y"
        raw = yf.download(
            ticker,
            period=period,
            interval="1d" if timeframe == "1d" else "1wk",
            progress=False,
            auto_adjust=False,
            timeout=8,
        )
    except Exception as exc:  # nosec B110 — a network failure is a datum, not a crash
        _provider_unavailable = True
        logger.info("history provider unavailable (%s) — remaining symbols will not retry it", exc)
        return None
    if raw is None or len(raw) == 0:
        return None
    frame = raw.rename(columns={c: str(c).lower() for c in raw.columns})
    if isinstance(frame.columns, pd.MultiIndex):  # yfinance nests a level per ticker
        frame.columns = [str(c[0]).lower() for c in frame.columns]
    if "close" not in frame.columns:
        return None
    for column, default in (("open", frame["close"]), ("high", frame["close"]), ("low", frame["close"])):
        if column not in frame.columns:
            frame[column] = default
    if "volume" not in frame.columns:
        frame["volume"] = 0.0
    frame = frame[["open", "high", "low", "close", "volume"]].dropna(subset=["close"]).sort_index()
    return frame if len(frame) else None


def _inception_frame_years(path: Path) -> int:
    """The first year in a committed file, read from the file rather than asserted."""
    head = pd.read_csv(path, index_col=0, parse_dates=True, nrows=1)
    return int(head.index[0].year)


def load_history(
    symbol: str,
    *,
    years: int = 50,
    timeframe: str = "1d",
    ticker: str | None = None,
    allow_generated: bool = True,
    allow_network: bool | None = None,
) -> History:
    """The longest history available for *symbol*, and the provenance of it.

    Order of resolution, and it is not configurable: committed bars beat a
    provider, a provider beats a model, and the model is only reached when
    ``allow_generated`` permits it — otherwise this raises ``HistoryUnavailable``,
    which is the honest answer and the one a promotion or ranking path needs.
    """
    canonical = normalise_symbol(symbol)
    if canonical != symbol:
        symbol = canonical

    if timeframe not in SUPPORTED_TIMEFRAMES:
        raise HistoryUnavailable(f"{symbol}: timeframe {timeframe!r} is not one of {sorted(SUPPORTED_TIMEFRAMES)}")
    if allow_network is None:
        allow_network = _env_flag("HOPEFX_HISTORY_ALLOW_NETWORK", True)

    committed = REPO_HISTORY.get(symbol)
    if committed is not None:
        path, repo_timeframe, _first_year = committed
        if repo_timeframe == timeframe and path.exists():
            whole = _read_repo_csv(path, symbol, timeframe)
            if len(whole):
                # `years` is the caller's window on every path, so the committed record is
                # sliced like the modelled one. The file's full span still reaches the
                # provenance, because that span is the platform's capability and a run that
                # served 58 years when 3 were asked for would be mislabelled, not generous.
                frame = _slice_years(whole, years)
                return History(
                    symbol=symbol,
                    frame=frame,
                    provenance=Provenance(
                        symbol=symbol,
                        kind="repo_csv",
                        source=path.relative_to(ROOT).as_posix(),
                        timeframe=timeframe,
                        rows=len(frame),
                        start=frame.index[0].date().isoformat(),
                        end=frame.index[-1].date().isoformat(),
                        synthetic=False,
                        detail=(
                            f"{len(frame)} committed bars from {path.name} (the file holds "
                            f"{len(whole)} bars, {whole.index[0].date()} → {whole.index[-1].date()}) — "
                            "measured history, the file is the record"
                        ),
                    ),
                )

    if allow_network and ticker:
        frame = _fetch_provider(symbol, ticker, years, timeframe)
        if frame is not None and len(frame):
            return History(
                symbol=symbol,
                frame=frame,
                provenance=Provenance(
                    symbol=symbol,
                    kind="provider",
                    source=f"yfinance:{ticker}",
                    timeframe=timeframe,
                    rows=len(frame),
                    start=frame.index[0].date().isoformat(),
                    end=frame.index[-1].date().isoformat(),
                    synthetic=False,
                    detail=f"{len(frame)} bars fetched for {ticker} — measured history from the provider",
                ),
            )

    if not allow_generated:
        raise HistoryUnavailable(
            f"{symbol}: no committed history and no reachable provider, and generated history "
            "is not allowed on this path — refusing rather than substituting a model for a market"
        )

    full = generate_daily_history(symbol, timeframe=timeframe)
    frame = _slice_years(full, years)
    first_year, _price, asset_class = anchor_for(symbol) or (1970, 1.0, "metals")
    return History(
        symbol=symbol,
        frame=frame,
        provenance=Provenance(
            symbol=symbol,
            kind="generated",
            source=f"symbol_history.generate_daily_history(class={asset_class}, seed={_seed(symbol, timeframe)})",
            timeframe=timeframe,
            rows=len(frame),
            start=frame.index[0].date().isoformat(),
            end=frame.index[-1].date().isoformat(),
            synthetic=True,
            detail=(
                f"MODEL, not market: a seeded zero-drift path calibrated to {asset_class} "
                f"volatility, starting at the instrument's {first_year} inception — usable to "
                "exercise the engine, never as evidence about this market"
            ),
        ),
    )


def history_metadata(symbol: str, ticker: str | None = None) -> dict[str, Any]:
    """What a symbol page needs to say about this instrument's history.

    No frame is loaded: this reads the committed file's header and the anchor table,
    so `/api/trading/symbols` can carry the columns without paying for 50 reads.
    """
    entry = anchor_for(symbol)
    if entry is None:
        return {
            "history_years": None,
            "history_start_year": None,
            "history_source": "none",
            "history_is_measured": False,
            "history_note": "no history anchor recorded — this symbol cannot be backtested yet",
        }
    first_year, _price, asset_class = entry
    committed = REPO_HISTORY.get(symbol)
    if committed is not None and committed[0].exists():
        path = committed[0]
        measured_year = _inception_frame_years(path)
        return {
            "history_years": max(1, date.today().year - measured_year),
            "history_start_year": measured_year,
            "history_source": f"committed:{path.name}",
            "history_is_measured": True,
            "history_note": (
                f"committed daily bars from {measured_year} in this repository — the longest history on the platform"
            ),
        }
    years = max(1, date.today().year - first_year)
    return {
        "history_years": years,
        "history_start_year": first_year,
        "history_source": "provider-or-model",
        "history_is_measured": False,
        "history_note": (
            f"{years} years reachable from {first_year}: a network provider when one answers, "
            f"otherwise a seeded model calibrated to {asset_class} — the API reports which"
        ),
    }


def provenance_is_measured(provenance: Provenance | dict[str, Any]) -> bool:
    """True only when the bars came from a file or a provider. The one predicate any
    promotion, ranking or gate path should read before it treats a run as evidence."""
    if isinstance(provenance, Provenance):
        return not provenance.synthetic
    return not bool(provenance.get("synthetic", True))


def provider_state() -> dict[str, Any]:
    """Whether the provider has been marked down in this process, for reporting."""
    return {
        "provider_available": not _provider_unavailable,
        "allow_network_default": _env_flag("HOPEFX_HISTORY_ALLOW_NETWORK", True),
        "committed_symbols": sorted(REPO_HISTORY),
        "traded_symbols": len(INSTRUMENT_HISTORY),
        "extension_symbols": len(EXTENSION_HISTORY),
        "servable_symbols": len(known_symbols()),
    }


def reset_provider_state() -> None:
    """Clear the provider-down latch. Tests only — a process that has decided a
    provider is unreachable must not un-decide it part way through a backtest."""
    global _provider_unavailable
    _provider_unavailable = False
