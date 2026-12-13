# 0078. A live order needs a profit at the 6 bps stress cost

- Status: proposed
- Date: 2026-12-13
- Asked for by: the platform owner (Hop), "Fix it", 2026-12-13, after being told
  the 6 bps rule of ADR 0076 was written down but not wired into code. The way
  it is wired (below) is the session's proposal and waits for the owner's
  acceptance in a separate record.
- Extends: ADR 0076 (accepted by 0077), which records that a model must stay profitable
  at 6 bps before it is considered for live trading, and keeps the 6 bps figure
  out of Gate M's and Gate D's verdicts. Neither verdict changes here.
- Reads: `ml/verify_model.py`, `ml/trade_costs.py`, `api/trading.py`.
- Leaves in force: every risk gate, kill switch, staleness and drift check; live
  trading stays disabled; no model is registered or promoted. This only adds a
  refusal.

## Context

ADR 0076 made Gate D charge the measured 4.106 bps and made both gates print a
6 bps stress figure that never changes their verdict. It also wrote down, in
`docs/production/release-gates.md`, that a model must make money at 6 bps before
it trades live, and said that rule was not wired. A rule that only lives in a
document is a rule nothing enforces.

## Options considered

- **A separate check on the live order path** (chosen). Gate D's verdict stays as
  0076 recorded; live orders get one more hard block.
- **Fold the 6 bps check into `verify()`.** Not chosen: it would change Gate D's
  full-mode verdict, which 0076 keeps at the measured cost.
- **Leave it in the document.** Not chosen: the owner asked for it in code.

## Decision

`ml.verify_model.live_cost_stress_failures()` reads the same artifact-bound,
realised trade ledger `verify()` reads and refuses unless its mean net return at
`STRESS_COST_BPS` (6.0) is above zero. Anything it cannot measure refuses: no
registry, no ledger, a reconstruction instead of realised fills, a ledger bound
to another artifact, a ledger that does not reconcile, or no measured cost.
`api.trading._check_live_deployment_gates` calls it after `verify()` on every
real-broker order and answers 503 on any refusal, or if the check itself raises.
Paper orders are unaffected.

## Consequences

A model that clears Gate D at 4.1 bps but loses money at 6 bps cannot place a
live order. The shipped model already cannot (its ledger is a reconstruction,
not realised fills, and it fails Gate D). Live trading stays off; turning it on
is still the owner's separate step after every release gate.

## Evidence

- tests/unit/test_live_orders_need_a_profit_at_the_stress_cost.py
- tests/system/test_deployment_gates.py
- docs/decisions/0076-gate-d-charges-the-measured-cost-and-both-gates-report-a-6-bps-stress.md
