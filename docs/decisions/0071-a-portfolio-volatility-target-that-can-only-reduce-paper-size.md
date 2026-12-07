# 0071. A portfolio volatility target that can only reduce paper size

- Status: proposed
- Date: 2026-11-30
- Decided by: **nobody yet.** On 2026-11-30 the owner approved *designing* a
  volatility-targeting risk layer for paper trading, and gave preferences for
  D0–D6 (see Decision). Those preferences wait on the T0 result. Nothing is
  built or switched on. An outcome file is added only if an option is
  accepted.
- Design: [docs/risk/VOL_TARGET_LAYER_DESIGN.md](../risk/VOL_TARGET_LAYER_DESIGN.md)

## Context

The research lane (branch `claude/quant-research`, trial B4 in
QUANT_PREMIA_REPLICATION_2026-11-30.md (in docs/ai/research on that branch, not on this one)) measured portfolio
vol targeting at 10% on an equal-risk 9-instrument book, development data to
2024-07-09: max drawdown −0.46 against −1.83 for the unscaled book, Sharpe
0.15 against 0.06 (raw p 0.044, Holm 0.35, DSR 0.004). It failed the edge
gates. It is a risk control, not an edge.

The study's scaling was clipped to [0, 3], so it also levered up in calm
periods. A layer on this platform may only reduce size. The reduce-only
variant has not been measured.

Today nothing on the order path targets portfolio volatility.
`risk/manager.py::size_order` is the one engine sizing funnel.
`portfolio/pms.py` has a 15% target inside a weight optimiser, not on the order
path. The superadmin keys `allocator_target_volatility` and
`position_sizing_volatility_target` have no reader that a grep could find.

## Options considered

- **(a) A final reduce-only cap at the end of `size_order`, plus a refusal on
  the user order route (recommended).** `final = min(existing, existing × s)`,
  where `s = min(1, 0.10 / σ̂_portfolio_after_order)` uses an EWMA estimator
  (com 60). Missing, stale or non-finite vol gives size 0. It is paper only,
  behind `VOL_TARGET_PAPER_ENABLED` (default false). Every engine caller is
  covered through one hook. User-chosen quantities are refused, not resized.
  Costs: the dict-order path (`RiskManagerGate`) sizes the wrong instrument
  until that defect is fixed. The hedge, algo, mobile and copy-trading paths
  stay uncovered and are listed as uncovered.
- **(b) A new refuse-only check in `PreTradeGate` (`GATE_CHECKS`).** This
  covers `execution/engine.py` and the order route uniformly, but it only
  refuses and never scales down. A check that only refuses turns a vol spike
  into no trading at all, not smaller trading. Adding a check also changes a
  pinned tuple whose drift blocks every order. It is better as phase 2, on top
  of (a).
- **(c) Portfolio-level overlay in `portfolio/pms.py` / the allocator.** This
  reuses the existing `target_volatility`. But it is not on the order path, it
  zero-fills NaN (`nan_to_num`), which is the opposite of fail-closed, and
  nothing would stop an order that bypasses the allocator. Rejected as the
  control, though it could be a reporting view.
- **(d) Do nothing.** The evidence is a single development-data study whose
  reduce-only variant is unmeasured. This is the outcome if T0b fails.

## Decision

None accepted; this record stays **proposed**. Below are the **owner
preferences of 2026-11-30, pending the T0 result**. They become the decision
only if the pre-registered T0b passes and the owner then accepts option (a).

- **D0 (owner answer):** measure again first. T0 (B4 with a reduce-only
  `clip(0, 1)`) and T0b (covariance-based ex-ante portfolio vol) are
  pre-registered in QUANT_VOLTARGET_REDUCE_ONLY_2026-11-30.md on branch
  `claude/quant-research`. Build only if T0b survives the pre-registered rule.
  **Result 2026-11-30 (`f227a5d0e`): T0b survives** (max DD −0.459 vs −1.826,
  Sharpe 0.141 vs 0.089). T0 is identical to B4, so the [0, 3] clip never bound.
  Both still fail the edge gates. The build gate is open; accepting (a) is the
  owner's step.
- **D1 (default (i), owner may change):** with the flag on in a live-looking
  environment, the sizing cap applies with a WARNING. The trimmer does not
  start there.
- **D2 (owner answer):** the user order route answers 409 with
  `max_allowed_quantity` and the binding reason. A user's quantity is never
  shrunk silently.
- **D3 (owner answer): both.** New orders are sized, and open positions are
  trimmed when vol rises. The trimmer is a new automatic order path. It is
  reduce-only partial closes that never reverse and never add. It goes through
  the kill switch, halt, staleness, invariants and the ledger. It has a rate
  limit, never retries an unknown outcome on any key, and runs paper only
  behind `VOL_TARGET_TRIM_PAPER_ENABLED` (default off). Design section 9a.
- **D4 (default (i), owner may change):** D1-bar staleness limit of 1 trading
  day + 6 h.
- **D5 (owner answer):** `allocator_target_volatility` (default 0.10) becomes
  the portfolio target, capped at 0.10. `position_sizing_volatility_target`
  (default 0.01) becomes the per-position budget on a position's contribution
  to portfolio vol, capped at 0.01. Both can only tighten. They are read with
  fail-closed status, validated on both write routes, and audited with old and
  new values. Design section 7a.
- **D6 (default (i), owner may change):** EWMA primary, with HAR in shadow and
  TimesFM at weight 0.

## Consequences

If (a) is accepted, paper accounts with the flag on take smaller positions in
volatile regimes, and with the trim flag on they also cut existing positions
automatically. New orders refuse when vol cannot be measured, and the trimmer
then does nothing. That can mean no
paper trading at all while D1 history is missing or stale. That is the control
failing closed, and the fix is the data, not the layer. No limit, kill switch
or staleness threshold changes. Live trading is unaffected until a separate
decision.

## Evidence

- QUANT_PREMIA_REPLICATION_2026-11-30.md (in docs/ai/research on that branch, not on this one) (B4 row and
  verdict) and `ml/benchmark/premia.py::equal_risk` / `ewma_vol` on branch
  `claude/quant-research`. Read, not re-run here.
- `risk/manager.py` l.795 (`assess`), l.1235 (`size_order`), l.1710
  (`calculate_position_size`). `api/trading.py` l.1449 (refuse-only size gate).
  `portfolio/pms.py` l.273. `api/superadmin/_shared.py` l.400/569.
- `tests/unit/test_no_order_route_skips_the_gate.py` (`NON_LIVE_ROUTES`) for
  the route inventory.
