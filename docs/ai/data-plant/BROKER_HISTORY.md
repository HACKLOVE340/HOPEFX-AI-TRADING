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

## How far each source reaches, and what its terms say (official docs, read 2026-12-13)

None of these sources documents a fixed start date per timeframe, so the depth
has to be measured: the backfill walks back until the source has nothing more,
and `store.bounds()` then records what was reached. Nothing below has been
measured against a real account yet. Quotes are from the providers' own pages;
they are facts, not legal advice.

| Source | Adapter call | Basis | Per request | Pacing | Depth stated in the docs |
|---|---|---|---|---|---|
| OANDA v20 | `OandaBroker.get_ohlcv_candles` | mid | max 5,000 candles ([instrument-ep](https://developer.oanda.com/rest-live-v20/instrument-ep)) | recommended 2/s on new, 100/s on established connections ([best practices](https://developer.oanda.com/rest-live-v20/best-practices)); adapter uses 0.6 s | not stated |
| IBKR TWS API | `ib.reqHistoricalDataAsync` | mid (MIDPOINT) by default | per bar size: 1 min/1 day, 5 and 15 min/1 week, 30 min to 4 h/1 month ([valid durations](https://interactivebrokers.github.io/tws-api/historical_limitations.html)) | over 60 requests in 10 min is a violation ([limitations](https://www.interactivebrokers.com/docs/tws-api/doc/md/market-data-limitations.md)); adapter uses 10.5 s | bars of 30 s or less: six months; expired futures: two years after expiry; otherwise per contract via `reqHeadTimeStamp` ([earliest data point](https://www.interactivebrokers.com/docs/tws-api/doc/md/earliest-data-point.md)). Needs a Level 1 market-data subscription ([historical data](https://interactivebrokers.github.io/tws-api/historical_data.html)) |
| MetaTrader 5 | `MetaTrader5.copy_rates_range` | bid | terminal limit "Max. bars in chart" ([copy_rates_range](https://mql5.com/en/docs/python_metatrader5/mt5copyratesrange_py)) | none stated | only what the broker's server lets the terminal hold; not stated |
| Binance spot (ccxt) | `exchange.fetch_ohlcv` | last | max 1,000 klines, weight 2 ([market data endpoints](https://developers.binance.com/docs/binance-spot-api-docs/rest-api/market-data-endpoints)) | 6,000 weight a minute per IP (WebSocket API page; REST pooling not stated) | not stated |
| Bybit V5 (ccxt) | `exchange.fetch_ohlcv` | last | max 1,000 ([kline](https://bybit-exchange.github.io/docs/v5/market/kline)) | not verified | not stated |

IBKR daily, weekly and monthly bars follow the exchange session, so the IBKR
adapter serves M1 to H4 only. Bars of 30 seconds or less are not used.

**Data terms, quoted:**

- **OANDA** (OANDA Corporation API Licence Agreement; other OANDA entities have their own):
  "for Internal Use only" (§3.2(g)); not to "transmit, publish, disseminate ... the OANDA Trading
  System Rates to any third party" (§3.2(i)); "make no more copies of the Licensed Materials than
  are necessary" (§3.2(a)); on termination "destroy or return to OANDA all Licensed Materials"
  (§11.3(b)). [legal.oanda.com](https://legal.oanda.com/oc/api_license_agreement_oc/en)
- **IBKR:** "Yes, you can store or save market data locally for your own trading-related use"; not
  to put it "into any other system accessible by any third party"; the licence lasts "during the
  term of the Agreement" ([FAQ](https://www.interactivebrokers.com/support/faq/content/store-save-market-data-locally-1698661958));
  "You may not create or distribute derived works based on the data" ([market data FAQ](https://www.interactivebrokers.com/docs/market-data/faq)).
- **MT5:** prices come from each broker's server, so each MT5 broker's own client agreement
  applies. Not read.
- **Binance:** the API's Product Terms of Use did not load (not verified). The separate bulk
  dataset at data.binance.vision is CC BY-NC-SA 4.0 and says "Commercial licensing is strictly
  excluded" and not for "live proprietary trading execution" ([terms PDF](https://data.binance.vision/Binance_Vision-Terms_of_Use.pdf)); the adapter does not use it.
- **Bybit:** API terms page returned no text. Not verified.

What this means for the store, stated as facts rather than a legal conclusion: OANDA's and
IBKR's terms tie stored data to internal use and to the life of the account, and OANDA's
termination clause asks for its materials to be destroyed or returned. Keeping a broker's
bars after the account ends is therefore a question for each broker's terms, which the owner
should read before switching a source on. The store never deletes on its own; it records the
source of every bar, so one broker's bars can be removed later if its terms require it.

## Limits and open items

- `OandaBroker.get_ohlcv_candles` returns `[]` on an HTTP or network error as well as on no data. Three empty windows
  in a row are needed before the start is recorded; `--recheck-earliest` clears it. Changing that method to raise is a
  separate fix.
- No paid vendor is used. Not built: Alpaca, prop-firm platforms, a broker's pre-HOPEFX trade history.
- **Sealed window.** Bars from 2024-07-10 on are stored like any other. The ML trainers do not read this store; any
  future research reader must apply `ml.benchmark.data.FROZEN_TEST_START`.
- Higher timeframes are not derived from M1 here; a derive-and-compare check is not built.
- SQLite only; no PostgreSQL backend. Consolidation walks expected bars one by one, so M1 over decades is slow.
