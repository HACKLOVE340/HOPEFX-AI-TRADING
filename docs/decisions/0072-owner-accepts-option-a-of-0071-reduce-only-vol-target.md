# 0072. Owner accepts option (a) of 0071 (reduce-only volatility target, paper only)

- Status: accepted
- Date: 2026-11-30
- Decided by: the platform owner, in the coordinating session's question dialog
  on 2026-11-30, after the T0/T0b re-measurement. Recorded by the coordinating
  session. ADR 0071 (proposed) holds the design and options and is not edited;
  committed records are immutable.
- Extends: ADR 0071. Leaves in force: every risk gate, kill switch, staleness and
  drift check; live trading stays disabled.

## Context

ADR 0071 designed a portfolio volatility target that may only reduce paper size,
plus a reduce-only trimmer. Its build gate was the pre-registered T0b re-run with
a [0, 1] clip: max drawdown -0.459 vs -1.826, Sharpe 0.141 vs 0.089 (development
data only). It fails the edge gates, so it is a risk control, not an edge.

## Options considered

- **(a) Cap at the end of `size_order` plus a refusal on the order route** (chosen).
- **(b) Refuse-only `PreTradeGate` check.** Not chosen.
- **(c) Overlay in `pms.py` or the allocator.** Not chosen.
- **(d) Do nothing.** Not chosen.

## Decision

Build option (a) for paper trading only, test-first (tests T0-T24 in
`docs/risk/VOL_TARGET_LAYER_DESIGN.md`), with the owner's 2026-11-30 answers:
user-chosen quantities refused with 409 and the largest allowed size (D2); both
new-order sizing and a reduce-only trimmer (D3), each behind its own flag,
default off; `allocator_target_volatility` as the portfolio target (cap 0.10) and
`position_sizing_volatility_target` as the per-position cap (cap 0.01), each able
only to tighten and failing closed when unreadable or out of range (D5); defaults
D1, D4, D6 as recorded in 0071. Switching either flag on is a separate owner step.

## Consequences

Paper drawdowns should fall roughly as T0b measured. A new automatic order path
(the trimmer) exists, gated and reduce-only. No gate moves.

## Evidence

- docs/decisions/0071-a-portfolio-volatility-target-that-can-only-reduce-paper-size.md
- docs/risk/VOL_TARGET_LAYER_DESIGN.md
