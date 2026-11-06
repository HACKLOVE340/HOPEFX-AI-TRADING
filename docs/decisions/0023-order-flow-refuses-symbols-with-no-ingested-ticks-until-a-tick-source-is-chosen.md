# 0023. Order flow refuses symbols with no ingested ticks until a tick source is chosen

- Status: accepted
- Date: 2026-10-28

## Context

F147. `analysis/order_flow.py` answered a symbol with no ticks as though it had measured:
cumulative delta 0, an empty level set, and a dashboard bias of "neutral / weak". No tick
source is subscribed, and choosing one is a product decision (which symbols, rate, retention).

## Options considered

- **Refuse until a tick source is chosen.** `/delta`, `/levels` and `/footprint` return a refusal for a symbol with no ingested ticks; `/stats` reports `ingesting`. Costs: order-flow endpoints return nothing useful until a feed is wired.
- **Subscribe a tick source now.** Costs: a vendor, symbol list, rate and retention must be chosen first, and a new live data dependency is added without that choice having been made.

## Decision

Refuse. The endpoints say a feed is missing instead of answering zero. Wiring a tick source is a separate, later task that needs its own decision. Decided by the owner on 2026-10-28 (answered the register's decision question with the recommended option).

## Consequences

Easy: the platform cannot show a false order-flow reading, and the refusal names the missing input. Hard: no order-flow output exists until a feed is chosen and subscribed.

## Evidence

`python scripts/correction_register.py --id F147`, which checks the refusal, the `ingesting` status, and that one analyzer instance is shared.
