# Broker feed pipeline for the data plant

Status: built and unit-tested with recorded and fake broker connections; **not run against any real broker
account**, **off by default**, **not wired into app startup or the trading path**. Owner decision 2026-12-13: no
paid data vendor; record live quotes from the platform's own broker connections instead.

Code: `data_layer/feeds/brokers/`. Tests: `pytest --noconftest tests/unit/test_broker_feed_pipeline.py`.

## What it does

One pipeline, one small adapter per broker source:

| Source | Adapter | Read it calls (existing connector method) | Source time |
|---|---|---|---|
| OANDA | `OandaAdapter` | `OandaBroker.get_tick(instrument)` | none in this reply; receipt time is used |
| MT5 | `MT5Adapter` | `MT5Broker.get_tick(symbol)` | `time` (s) or `time_msc` (ms) |
| IBKR | `IBKRAdapter` | `IBKRBroker.get_tick(symbol, sec_type, exchange, currency)` | none |
| Alpaca | `AlpacaAdapter` | `AlpacaBroker.get_quote(symbol)` (stock quotes only) | `timestamp` |
| ccxt | `CCXTAdapter` | `CCXTConnector.get_ticker(symbol)` | `timestamp` (ms) |
| Bybit | `BybitAdapter` | `BybitConnector.get_ticker(symbol)` (new, read-only, delegates to its ccxt ticker) | `timestamp` (ms) |
| Binance | `BinanceAdapter` | unsigned `GET /api/v3/ticker/bookTicker` on the connector's own session | none |
| Paper | `PaperAdapter` | `PaperTradingBroker.get_market_price(symbol)`; mid only, **never independent** | none |

Each round, `BrokerFeedPipeline.run_once()`:

1. reads every mapped symbol from every adapter (adapters concurrently, each read with a timeout);
2. marks a feed down when a read raises or times out (one `source_down` event per outage, `source_up` on
   recovery); the other feeds carry on;
3. normalises to one `BrokerQuote` schema: canonical symbol through a per-source `SymbolMap` (an unmapped name is
   refused, never guessed), UTC times (a time without a zone is flagged, not guessed), `price_scale` per symbol,
   source time and receipt time both kept, a per-feed sequence number that resumes after a restart;
4. grades each quote (`QualityEngine`): bad tick and ask-below-bid and source time in the future are REJECTED;
   source time far behind receipt or going backwards, wide spread, a jump with no confirmation, and a repeated
   quote are SUSPECT; gaps and held (stale) quotes raise events;
5. stores **every** quote with its grade and flags (`FeedStore`, SQLite at `BROKER_FEED_DB_PATH`, default
   `data/broker_feed/feed.sqlite3`, gitignored);
6. builds 1m, 5m, 15m, 1h, 4h and 1d candles from GOOD quotes, **one series per feed**, completed only when a later
   bucket arrives, late quotes left out;
7. cross-checks each symbol across independent feeds (`CrossChecker`) and records which feed gave which mid.
   **No composite price is built**: the check reports the widest gap in basis points and raises a `disagreement`
   event above the class limit.

Replay (`ReplayEngine`) yields stored quotes in a fixed order with their original times; two replays of the same
range are identical. `ReplayCursor.latest()` only answers from quotes already replayed, and refuses an `as_of`
after the replay position.

## Safety

- **Read-only.** Each adapter sees its broker only through `ReadOnlyBroker`, which exposes the declared read names
  and refuses everything else; order methods (`place_order`, `cancel_order`, `close_position`, ...) cannot be
  declared at all. A test walks the package and fails on any attribute access to an order method.
- **Off by default.** `BrokerFeedPipeline.from_env()` refuses unless `BROKER_FEED_ENABLED=true`; the constructor
  refuses unless told the feed is enabled.
- **Secrets.** Adapters take broker objects the existing broker code built, so keys and account ids stay on the
  existing secrets and config path. Errors are logged with the exception type only; payloads are never logged
  (a test checks that an account number in an exception message reaches neither the log nor the store).
- **No gate changed.** Nothing here feeds the trading path, the risk manager or the staleness gates.
- **Sealed window.** Everything recorded live is inside the sealed test window (from 2024-07-10,
  `ml.benchmark.data.FROZEN_TEST_START`). `ReplayEngine(purpose="research")` refuses any range that reaches it;
  `purpose="operations"` (quality review, charts, diagnostics) has no date limit.

## What this data is and is not

- **Broker terms.** Each broker's terms may limit storing, reusing or redistributing its prices. This pipeline is
  for internal use only and redistributes nothing; the owner should still check each broker's market-data terms
  before turning a feed on.
- **Clean data, not an edge.** Broker quotes are the same prices other customers of that broker see. Recording
  them gives HOPEFX clean, timestamped, replayable data; it does not give it an informational advantage.
- **Venue quotes, not a market.** Spot FX and spot gold are traded over the counter: each broker's quote is that
  broker's price, which is why feeds are kept apart and compared rather than averaged.

## Not done (open)

1. Not wired into `app.py` or `core/startup_factories.py`: no process runs it yet. Wiring needs the broker
   connections the deployment actually holds; building them is the existing broker code's job.
2. No PostgreSQL/TimescaleDB backend; SQLite only.
3. No market-session awareness: a closed market (weekends) shows up as stale and gap events.
4. Daily candles close at 00:00 UTC, not the 17:00 New York FX convention.
5. Volume is stored as the source sends it (ccxt `baseVolume` is a rolling 24 h figure), not summed into candles.
6. Stage 3 of directive 60 (validated data contracts to AI, risk and backtest consumers) is not started.
7. The project register job 15 proposes (a REGISTER.toml in this folder, checked by a script) is not built yet.
