# 0077. Owner accepts 0075 and 0076 (Gate M needs a real edge; Gate D charges the measured cost)

- Status: accepted
- Date: 2026-12-13
- Decided by: the platform owner (Hop), on a voice call on 2026-12-13. Asked
  "tell me plainly if you're approving ADR 0075", Hop answered "I approve it".
  Asked "Do you approve ADR 0076 too? That's the Gate D cost change to 4.1 bp",
  Hop answered "Yes, I approve it". Recorded by the session that wrote both.
  ADRs 0075 and 0076 hold the designs and are not edited; committed records are
  immutable, and 0075 itself says its acceptance goes in a separate record, as
  0071/0072 did.
- Accepts: ADR 0075 and ADR 0076. Does not accept ADR 0078 (the 6 bps check on
  the live order path), which stays proposed.
- Leaves in force: every risk gate, kill switch, staleness and drift check; live
  trading stays disabled; no model is registered or promoted.

## Context

ADR 0075 adds an edge requirement to Gate M on top of the ADR 0058 verdict: the
model must beat always-up, always-down and the trend rule beyond noise (paired
moving-block bootstrap lower bounds above zero), show ranking skill (AUC lower
bound above 0.5), make money after the measured cost of 4.106 bps a trade and
beat always-long and the rule there, and pass the luck-check in every case. On
the committed data Gate M fails (hosted run: ML accuracy 0.503 against 0.533
for always-up, Sharpe -0.15 after costs).

ADR 0076 makes Gate D's trade gate charge at least the same measured 4.106 bps
(the committed reconstruction falls from Sharpe 0.6822 at its recorded 2.5 bps
to 0.6262; the bar is 1.0) and makes both gates always print a 6 bps stress
figure that never changes their verdict.

## Options considered

- **Accept 0075 and 0076 as written** (chosen).
- **Leave them proposed.** Not chosen: the owner approved both.

## Decision

ADRs 0075 and 0076 are accepted as written, including the cost figure, which is
measured by the paper simulator, so real fills may cost more. The code in
`scripts/ci/gate_m_ml_edge.py`, `ml/verify_model.py` and `ml/trade_costs.py` is
the accepted rule.

## Consequences

Gate M fails any model with no real edge, including the shipped one, and Gate D
judges every ledger at what trades actually cost. That is the gates working; it
is not a reason to loosen them. Merging PR #441 is a separate step the owner
takes.

## Evidence

- docs/decisions/0075-gate-m-requires-a-real-edge-after-measured-costs.md
- docs/decisions/0076-gate-d-charges-the-measured-cost-and-both-gates-report-a-6-bps-stress.md
- tests/unit/test_gate_m_requires_real_edge.py
- tests/unit/test_gate_d_charges_the_measured_cost.py
