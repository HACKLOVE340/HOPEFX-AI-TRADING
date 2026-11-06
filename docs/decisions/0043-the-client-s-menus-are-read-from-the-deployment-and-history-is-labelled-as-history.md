# 0043. The client's menus are read from the deployment, and history is labelled as history

- Status: accepted
- Date: 2026-11-06

## Context

The data path was repaired on the server first (ADR 0042): the price path starts
before anything else, credentials are read at poll time, the tick endpoint answers
with a reason code, and every symbol in the universe has bundled history served
with `historical_only` and `as_of`.

The client had not been told any of that. Four hardcoded lists stood in for the
deployment's own capabilities, and each was wrong in a way that reproduced one of
the reported symptoms:

- `Trading.tsx` offered six symbols. The order allowlist in `api/auth.py` holds
  eight: `AUDUSD` and `USDCHF` could be traded but not charted, and nothing said
  so.
- Every candle surface offered `1m`, `5m`, `15m` (and `30m` in two places). The
  exports hold no minutes — `/api/data-layer/history-coverage` reports
  `minutes_available: false` — so those buttons answered 503 on every install
  without a live intraday provider. Three of six buttons were dead ends on a
  fresh deployment.
- The same lists omitted `1w` and `1M`, which the exports do serve, for years.
  The two timeframes that would have shown long history were the two not offered.
- `Trading.tsx` requested a flat 300 bars regardless of timeframe. At `1h` that
  is about a fortnight of a series holding thousands of bars. The chart-bot's
  `ohlcvLimitFor()` had already been widened for exactly this reason and the
  terminal never called it.
- Nothing read `historical_only`, `as_of` or `diagnosis`. `/api/trading/ohlcv`
  annotates bundled bars "so nothing downstream mistakes the last exported bar
  for the current one", and the terminal drew an export ending weeks ago directly
  under a live-styled bid. `/api/data-layer/tick` explains why a symbol has no
  tick in machine-readable form, and the top bar said `STALLED` for all four
  reasons alike.

The server's answer to "what can you serve" is `GET /api/data-layer/history-coverage`;
the server's answer to "why no tick" is the `diagnosis` block.

## Options considered

- **Keep the hardcoded lists and add the missing entries by hand.** Costs: the
  lists have now drifted three times in two directions, and the next export added
  or removed recreates the same disagreement with no signal. It also cannot
  express per-symbol differences — `USDCHF` holds fewer exports than `EURUSD`
  and the picker would still offer the same row to both.
- **Derive both menus from `/history-coverage`, degrade to a corrected fallback,
  and mark rather than hide timeframes a live feed could serve.** Costs: one more
  request per page load (module-level, once per session), and the picker is only
  as truthful as that endpoint — which is why the fallback is the corrected list
  rather than an empty one, and why a chosen-but-unservable timeframe still has
  the server's own honest 503 and switch buttons behind it.
- **Hide sub-hourly timeframes entirely.** Costs: takes the chart away from the
  operator who *does* have an intraday provider. The exports are not the only
  possible source, so absence from the exports is not absence from the deployment.
- **Serve the exports as if they were live.** Rejected in ADR 0042 and rejected
  again here: a week-old close reading as the current price is the one failure
  this platform has been most careful not to ship.

## Decision

The chart menus are read from the deployment, and history is labelled as history.

- `useChartCoverage()` reads `/api/data-layer/history-coverage` once per page load
  (module-level promise, shared by every panel) and falls back to a corrected
  static list when the endpoint is missing or fails. It never throws, and it does
  not require a `QueryClientProvider` — a metadata failure must not blank a chart
  picker.
- `lib/chartCoverage.ts` owns the mapping (`MN1 → 1M`, `Q1` has no chart spelling),
  the canonical ordering, per-symbol servability, and the provenance label. It is
  pure, so every rule is testable without a canvas or a server.
- Sub-hourly timeframes stay selectable and are marked `needsFeed` — dashed and,
  on hover, "needs a live intraday feed". They are not removed.
- The terminal asks each timeframe for its own depth (`ohlcvLimitFor`), not 300.
- `historical_only` is rendered: the terminal shows `HISTORICAL · ends <date>` as
  a chip with the full sentence in its title; `AIChart` prefers the annotated
  `as_of` to guessing from a bar's age.
- `diagnosis` is rendered: when the feed is not live, the terminal shows a banner
  naming the symbol, the `reason_code`, the server's sentence, and the variable to
  set.
- The pickers in `Trading`, `AIChartDashboard`, `CoreChart` and `PatternDetector`
  all use the same module, so four surfaces cannot hold four opinions.

## Consequences

Easy: adding or retiring an export changes the menus with no client deploy and no
list to remember. A symbol that cannot be charted is visible as absent rather than
as a panel that refuses. An operator reading a chart can tell whether the last
candle is a price or a record.

Hard: the picker's truth now depends on an endpoint, so the fallback list is load-
bearing and must be kept in step with `DEFAULT_ALLOWED_SYMBOLS` — the very drift
this decision removes is now visible in exactly one file instead of four. The
`needsFeed` marking is a judgement made from the exports alone: a deployment whose
provider serves minutes will show `1m` as dashed even though it works, so the mark
is worded as "needs a live feed", not "unavailable".

## Evidence

```bash
# the menu the server actually supports
curl -s localhost:8000/api/data-layer/history-coverage | jq '.symbol_count, .minutes_available'
# a bundled bar, annotated
curl -s "localhost:8000/api/trading/ohlcv/EURUSD?timeframe=1h&limit=1" | jq '.[0] | {source, historical_only, as_of}'
# why a symbol has no tick
curl -s localhost:8000/api/data-layer/tick?symbol=XAUUSD | jq '.diagnosis'
```

`frontend/src/test/chart_coverage_drives_the_pickers.test.tsx` pins the mapping,
the fallback, the per-symbol servability, the depth per timeframe, the provenance
label and the diagnosis banner. `frontend/src/test/pages.test.tsx` still asserts
that `1m`, `5m`, `15m`, `1h`, `4h` and `1d` render — the repair added timeframes
and marked three, it did not take any away.
