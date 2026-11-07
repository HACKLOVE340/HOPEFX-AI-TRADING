# The data path: what feeds a price, and what feeds a chart

Two questions that look like one and are not:

* **What is the price now?** Answered by a tick from a provider. If no provider
  answers, there is no price — the platform says so rather than drawing one.
* **What did the price do?** Answered by history. The deployment ships its own,
  for every symbol in the universe, back to 2015.

The reported failure — "even with an API key nothing moves, the candles have no
history, some symbols have none at all" — was four faults across both questions,
and they are listed here because each one alone was enough to produce that screen.

## The price path

```
MarketDataOrchestrator.start()
 ├─ GoldFeedManager        goldapi · metalpriceapi · metals_api · metals_dev · commodity_api
 ├─ MultiSourceTickFeed    twelve_data · alpha_advantage · yfinance   ← every symbol
 └─ (background) news · calendar · FRED · CFTC · IMF · Yahoo macro
        │
        ├─ data_layer.quotes.get_market_quote(symbol)   the one read surface
        │      ├─ /api/data-layer/tick
        │      ├─ /api/ai-core/presence        (market plane)
        │      └─ api/ws_live._get_live_price  (the socket the UI draws from)
        └─ data_layer.outage                   last-tick supervisor
```

**The price path starts synchronously; the feature feeds start in the background.**
Six feeds in that list cannot produce a price — they fill macro and sentiment
features, and every consumer already handles their absence. Started inline, each
cost its full fifteen-second timeout, ninety seconds in total, against an app
startup budget of sixty. The attempt was cancelled before `_started = True`, the
retry repeated it, and the data layer never came up: no gold ticks, no
multi-symbol ticks, on a deployment whose providers were configured correctly.
`start()` now completes in under a second with all six patched to hang.

**Credentials are read at poll time, not at construction.** A key set after
startup — settings page, mounted secret, exported variable — used to change
nothing, because the adapters had copied the environment once and the poll task
for an unconfigured symbol had already exited. Now `is_configured` reads the
environment, the gold manager watches for a key and starts the loop when one
appears, and the multi-source feed rebuilds its sources when keys change.

**An absent price is a diagnosis, not a shrug.** `/api/data-layer/tick` returns
`diagnosis.reason_code`:

| code | meaning | what to do |
|---|---|---|
| `feed_not_started` | the tick feed is not running | check `/api/data-layer/health` → `multi_source_feed.running` |
| `no_source_configured` | nothing can price this symbol | set `TWELVE_API_KEY` or `ALPHA_VANTAGE_KEY`, or give the symbol a ticker in `config/multi_source_feed.yaml` |
| `configured_but_silent` | a provider can price it and has not yet | wait for the first poll, or read that provider's error in `/api/data-layer/feeds` |
| `stale` | a tick arrived and aged out | the provider stopped answering; the age is in the response |

## The chart

`/api/trading/ohlcv/{symbol}` asks, in order:

1. the price engine (live bars, when a feed is running),
2. **the bundled approved exports** — `data/approved_sources/ohlcv`,
   `{SYMBOL}_{H1,H4,D1,W1,MN1,Q1}.csv.gz`, roughly 70,000 hourly bars per symbol
   from 2015,
3. yfinance, for symbols and timeframes the exports cannot serve,
4. for XAUUSD daily and weekly only, the bundled 40-year gold CSV,
5. otherwise a 503 that names the timeframes and symbols that *would* work.

Bars from (2) are labelled `source: "bundled_history"` and
`historical_only: true`, and carry `as_of`. They are history, not a price: the
exports end when they end. A chart that shows them must say so, and the tick
endpoint is the only thing allowed to call something "live".

**Nothing finer than hourly exists in this deployment**, and nothing pretends to:
`1m`/`5m`/`15m`/`30m` requests are refused with `available_timeframes` listing
what does work. Resampling daily bars up into "intraday candles" is fabrication,
not a fallback.

`GET /api/data-layer/history-coverage` returns the menu the data actually
supports (symbols × export timeframes, plus the chart spellings), so a picker can
offer the truth instead of a 503.

## What the client does with it

The server answering truthfully is not the same as the operator being told. Each
of these facts now has exactly one consumer in the client, and all four candle
surfaces share it (`frontend/src/lib/chartCoverage.ts`, ADR 0043):

| server fact | client consumer | what the operator sees |
|---|---|---|
| `/history-coverage` | `useChartCoverage()` in `Trading`, `AIChartDashboard`, `CoreChart`, `PatternDetector` | the symbols the deployment can chart (eight, not six) and the timeframes it can serve, per symbol |
| `historical_only` + `as_of` on each bar | `provenanceOf()` / `describeProvenance()` | `HISTORICAL · ends 2026-10-30 — not a live price` beside the candles |
| `diagnosis.reason_code` / `reason` / `hint` on `/tick` | `FeedDiagnosisBanner` in the terminal | `XAU/USD — no live tick (no_source_configured) …` instead of a grey `STALLED` |
| `available_timeframes` / `symbols_with_history` in a 503 | the chart's own switch buttons | "Show 1d history", and which symbols do have history |
| `multi_source_feed` in `/api/data-layer/feeds` | `OrchestratorHealthGrid` (feeds tab) | a row per symbol: `live`, `412s old`, `waiting on yfinance`, `no source configured` |

Sub-hourly timeframes are marked, not removed: the exports hold no minutes, but a
deployment with an intraday provider does, and the client can tell those apart
only by the mark it shows. The terminal also asks for each timeframe's own depth
(`ohlcvLimitFor`) rather than a flat 300 bars, which is why the hourly chart no
longer shows a fortnight.

## Reading the state

```bash
curl -s localhost:8000/api/data-layer/health     | jq '.multi_source_feed | {running, healthy, message, fresh_symbols}'
curl -s localhost:8000/api/data-layer/tick?symbol=EURUSD | jq '{available, diagnosis}'
curl -s localhost:8000/api/data-layer/history-coverage   | jq '.symbols'
curl -s "localhost:8000/api/trading/ohlcv/EURUSD?timeframe=1h&limit=3" | jq '.[0] | {source, historical_only}'
```

## What this document does not claim

No price is invented anywhere on this path. A deployment with no key, no network
and no Redis serves: history from the exports, `available: false` with a reason
code from the tick endpoint, and no live price on the socket. That is the
intended behaviour, and `tests/unit/test_live_feed_starts_and_keys_take_effect.py`
plus `tests/unit/test_chart_history_comes_from_the_bundled_exports.py` pin it.
