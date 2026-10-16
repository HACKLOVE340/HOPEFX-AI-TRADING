# Review — `backtest` v0.1.0

Reviewer: HOPEFX platform review · Date: 2026-10-16 · State: **reviewed**
Handler bytes: `handler.py`, digest measured by `scripts/build_kit_catalog.py` into
both catalogues.

## What it is

One fixed strategy over one approved snapshot, reporting measured metrics beside
three same-window baselines. It places no order anywhere: the effect class is
`simulation`, and the strongest thing it can do is emit an artifact. Standard
library only.

## The strategy is pinned, not chosen

    sma_trend_long_only_v1
        position(t) = 1 if SMA(close, 50)[t] > SMA(close, 200)[t] else 0
        the position decided at bar t's close earns bar t+1's close-to-close return
        long-only, no leverage, no shorting, no pyramid, no stop in v0.1.0

`strategy_ref` is optional on the wire, and the control plane already reports the
honest consequence when it is absent: "the bounded runner selects its own default
strategy". A default chosen at runtime is not a default, so the choice is written
down here and versioned with the bytes. An unimplemented `strategy_ref` is refused
by name rather than falling back — returning the default's results to a caller who
pinned something else would be the worst possible answer.

## Lookahead

The one defect that makes an equity curve meaningless, so it is checked twice: by
construction (positions are built from `closes[:t+1]` and earn `closes[t] →
closes[t+1]`) and by test (`test_backtest_is_free_of_lookahead` recomputes the
position series on a truncated file and requires the overlap to be identical).

`_sma` uses a running sum with subtraction rather than a cumulative one, because the
subtraction form drifts over 15k bars and a drift large enough to flip one
comparison would silently change a signal.

## Costs, and what is not modelled

`COST_BPS_PER_SIDE = 2.0`, charged on every position change in proportion to the
notional moved, echoed into the artifact. The test recomputes the drag from the
position changes the handler itself reports, so the model cannot become a label
without a test failing.

Not modelled, and named in the artifact: slippage as a function of size, market
impact, latency, borrow/financing, taxes.

## What it refuses to claim

The artifact carries two `unavailable` entries — `tradeable edge` and
`out-of-sample performance` — because a single in-window simulation of a fixed rule
contains no train/test split and cannot show generalisation. A truncated window is
recorded as truncated, with the actual span, instead of being reported as the
longer test the caller asked for.

## Limits of this release, stated

* **One strategy.** A second needs its own review, and adding one to `strategy_ref`
  without a review would be the capability-declared-into-existence defect.
* **No stop loss.** Stated rather than half-implemented: an untested stop is a
  different strategy, not a safety feature.
* **Bar-level only.** No intrabar path, so a bar that touches both the entry and a
  hypothetical stop cannot be resolved.
