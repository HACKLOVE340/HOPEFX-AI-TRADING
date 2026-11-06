# 0026. The order-flow directional vote needs pressure and the oscillator to agree

- Status: accepted
- Date: 2026-10-28

## Context

OF-VOTER. `OrderFlowDashboard._bias_vote_advanced` called `self._adv.analyze()`, a method
the advanced analyzer never had, so the advanced voter could never vote and the bias was a
majority of two presented as three. The dashboard also never fed the advanced analyzer
trades, so even a correct read would have been empty. Both defects are fixed in this change.

## Options considered

- **Pressure only.** `buy_pressure` over 15 minutes, bullish at 60% or more and bearish at 40% or less. Costs: a single volume-share read can flip on one large print.
- **Oscillator only.** `(buy - sell) / total` over the last trades, bullish above +20 and bearish below -20. Costs: it counts trades rather than time, so a quiet market and a busy one produce the same read.
- **Both must agree (chosen).** The vote is bullish or bearish only when both reads agree, and abstains otherwise. Costs: it abstains more often, so the bias reports fewer votes; the quorum shows this.

## Decision

Both must agree. The thresholds are:

- Pressure: `PRESSURE_BULLISH_PCT = 60.0`, `PRESSURE_BEARISH_PCT = 40.0`, over `PRESSURE_LOOKBACK_MINUTES = 15`.
- Oscillator: `OSCILLATOR_THRESHOLD = 20.0`, the same value the analyzer uses for its own `signal`.

Decided by the owner on 2026-10-28: both reads, with pressure at 60/40 over 15 minutes. The oscillator threshold was delegated to the agent, which set it to +/-20, the analyzer's own signal threshold.

## Consequences

Easy: a directional vote now needs two independent reads to agree, and an absent read is an
abstention, not a guess. Hard: the thresholds are unbacktested. The 60/40 and +/-20 values
are reasonable starting points, not measured optima, so the outcome record is pending until
a backtest or live review exists.

## Evidence

`python -m pytest tests/unit/test_order_flow_says_when_it_has_no_data.py -q`, which covers
both-agree, disagreement, no ticks, and the dashboard feeding the advanced analyzer. Lint and
the rest of the order-flow suite pass.
