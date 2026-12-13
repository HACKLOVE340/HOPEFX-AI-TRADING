# Broker price history in our own store

Status: built and unit-tested against fake brokers only. **Not run against any real broker account.** Off by
default (`BAR_BACKFILL_ENABLED`). Not wired into app startup, the trading path, the ML trainers or any gate.

Code: `data_layer/history/`. Script: `scripts/backfill_broker_history.py` (dry run unless `--apply`).
Tests: `pytest --noconftest tests/unit/test_broker_history_store_and_backfill.py`.

## What was missing (measured on main, 2026-12-13)

- Connecting a broker pulled none of its history. `data/scheduler.py --backfill` is a manual command for OANDA
  (yfinance without OANDA keys) that writes `data/<SYMBOL>_<TF>.csv`; it records no source per bar and stops at the
  first empty chunk, so a halt or holiday window ends it early.
- PR #450 (broker feed) records live quotes from the moment it is switched on; it fetches no past history.
- Our own fills are recorded by the order route. A broker's own past trades from before HOPEFX are not imported
  (not built here).

## What this adds

- **Store** (`HistoryStore`, SQLite at `BAR_HISTORY_DB_PATH`, default `data/bar_history/bars.sqlite3`). Key
  `(source, symbol, timeframe, open_time)`. Append only: a repeat is ignored, a changed bar is kept as first seen and
  the difference goes to `bar_conflicts`; a malformed bar goes to `refused_bars`. Prices are kept as the exact decimal
  text sent. No delete path. The store holds no broker connection, so bars stay when a broker is removed.
  In containers set `BAR_HISTORY_DB_PATH=/app/state/bar_history.sqlite3` (the root filesystem is read only).
- **Backfill** (`Backfiller`): forward to now (the still-forming bar is skipped), backward one request window at a
  time until the broker returns nothing for 3 windows in a row, then a pass over gaps. Its place is saved after every
  request, so a stopped run resumes. A read that raises stops the series and is never recorded as the start of
  history. Waits the source's `min_interval_s` between requests.
- **Timeframes** M1, M5, M15, M30, H1, H4, D1, W1, MN1, each fetched natively from the broker (brokers keep higher
  timeframes further back than M1).
- **Gaps** (`find_gaps`): `24x7` or `24x5`; for `24x5` Friday 20:00 UTC to Sunday 23:00 UTC counts as closed.
  Holidays are not modelled and show as gaps.
- **Consolidation** (`consolidate`), reads only, never writes: fills one broker's gaps from others. Order: the
  owner's `priority` list if given, else a score = coverage − gaps per 100 bars − share of bars more than
  `tolerance_bps` (25) from the cross-source median. Ties break on the name. Refused, with the reason: a source of
  another price basis than the lead (mid, bid, ask, last), and daily/weekly/monthly bars not opening on the 00:00 UTC
  boundary. Every two-source difference above the tolerance is listed in `disagreements`. Each consolidated bar keeps
  its source. Research pins one broker with `HistoryStore.bars(..., source=...)`.

## How far each adapter reaches (from the brokers' documentation, not measured)

| Source | Call | Basis | Depth |
|---|---|---|---|
| OANDA | `OandaBroker.get_ohlcv_candles` | mid | per instrument; no fixed start published; 5,000 bars a request |
| ccxt exchange | `exchange.fetch_ohlcv(since=…)` | last | from listing where the exchange serves it; many cap 1m depth |
| MT5 | `MetaTrader5.copy_rates_range` | bid | what the broker's server lets the terminal download |

Not built: IBKR (`reqHistoricalData` pacing and depth rules), Alpaca, prop-firm platforms, a broker's pre-HOPEFX trade
history.

## Limits and open items

- `OandaBroker.get_ohlcv_candles` returns `[]` on an HTTP or network error as well as on no data. Three empty windows
  in a row are needed before the start is recorded; `--recheck-earliest` clears it. Changing that method to raise is a
  separate fix.
- **Data terms.** Each broker's terms may limit storing or reusing its prices. Internal use only; nothing is
  redistributed. The owner should check each broker's terms before switching a source on. No paid vendor is used.
- **Sealed window.** Bars from 2024-07-10 on are stored like any other. The ML trainers do not read this store; any
  future research reader must apply `ml.benchmark.data.FROZEN_TEST_START`.
- Higher timeframes are not derived from M1 here; a derive-and-compare check is not built.
- SQLite only; no PostgreSQL backend. Consolidation walks expected bars one by one, so M1 over decades is slow.
