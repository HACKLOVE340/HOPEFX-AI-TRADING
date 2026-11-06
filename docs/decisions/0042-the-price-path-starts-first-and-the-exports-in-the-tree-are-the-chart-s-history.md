# 0042. The price path starts first, and the exports in the tree are the chart's history

- Status: accepted
- Date: 2026-11-05

## Context

The deployment reported what sounded like one fault — "even with an API key
nothing moves, the candles have no history, some symbols have none at all" — and
it was four, in two different questions.

*What is the price now?* (1) The multi-symbol tick feed, the only thing that
prices the seven non-gold symbols, was never instantiated or started; its class,
its provider chain and its per-symbol loops all existed, and
`get_multisource_quote()` read a singleton nobody created. (2) Every provider key
was copied into the adapters at construction, and a symbol with no configured
source had its poll task exit at startup, so a key set later changed nothing.
(3) `start()` ran six external feeds inline at fifteen seconds each against the
app's sixty-second startup budget, so on an offline box it was cancelled before
`_started = True` and the data layer never came up at all.

*What did the price do?* (4) The chart asked the price engine, then yfinance,
then a bundled gold CSV for daily/weekly only. `data/approved_sources/ohlcv`
held ~70,000 hourly bars per symbol back to 2015, and `/api/trading/ohlcv`
answered 503 for every symbol while those files sat unread.

## Options considered

- **Fix only the tick path.** Costs: the chart still has no history offline, and
  an operator who cannot get a price also cannot see what the price did — the
  two failures are what made it look like the platform was dead rather than
  unconfigured.
- **Serve the exports as if they were live bars.** Costs: every chart shows a
  price that stopped a week ago with nothing saying so — the defect this
  codebase has closed five times (Yahoo GC=F relabelled as spot, a broker seed
  behind the header, a cached tick re-served as live).
- **Serve the exports labelled, keep every live path intact, and make absence
  self-explaining.** Costs: two vocabularies on one endpoint (`source` /
  `historical_only` / `as_of` vs a plain bar), and an operator must read one
  field to know a chart is not current.
- **Start the auxiliary feeds in the background.** Costs: a startup that returns
  before every subsystem is ready, so something can log "degraded" for the first
  minute of a healthy run.

## Decision

The third and fourth together, and nothing about the standards changed: no price
is fabricated, no model is promoted, and Gate M still reads accuracy.

- The price path (gold manager + multi-source feed) starts synchronously and
  bounded; the six feeds that cannot produce a price start in the background.
- Credentials are read at poll time. The gold manager watches for a key; the
  multi-source feed rebuilds its sources when keys change; a symbol with no
  source waits for one instead of exiting.
- `/api/trading/ohlcv` serves the bundled exports for every symbol, before
  yfinance, labelled `historical_only` with `as_of`; anything finer than hourly
  is refused with the timeframes that would work.
- `/api/data-layer/tick` carries a diagnosis (`reason_code`, sources, last-tick
  age, the variable to set) whenever it cannot serve a tick.
- `api/ws_live` reads the feed's quote surface, so a running feed reaches the
  socket the UI draws from.

## Consequences

Easier: a deployment with no network now serves charts for all eight symbols
with years of history, and says precisely why a tick is missing. Bringing a feed
up is setting a variable, not restarting and hoping.

Harder: two kinds of bar now flow through one endpoint, and the difference is a
field rather than a separate route. A UI that ignores `historical_only` will
present a week-old close as the current one, which is exactly the failure this
record is trying to prevent — so the flag is asserted end to end in
`tests/unit/test_chart_history_comes_from_the_bundled_exports.py`.

## Evidence

- `tests/unit/test_live_feed_starts_and_keys_take_effect.py` — 15 cases: the feed
  is started, its absence is reported, a key set after construction is visible,
  the watcher starts a loop, sources rebuild once and idempotently, a symbol
  waits rather than exiting, and `start()` completes in under 20 s with all six
  auxiliary feeds patched to hang.
- `tests/unit/test_chart_history_comes_from_the_bundled_exports.py` — 18 cases:
  every universe symbol at 1h, 5,000 bars spanning more than 200 days, 4h spacing
  with weekend gaps, weekly and monthly from their own exports, and the refusal
  for minutes.
- `tests/unit/test_a_missing_tick_says_which_kind_of_missing.py` — 10 cases: each
  diagnosis branch, plus a walk from a feed tick through the quote surface to the
  socket price.
- `docs/architecture/DATA_PATH.md` — the chain, the ordering rule, and the four
  commands an operator runs to see the state.
