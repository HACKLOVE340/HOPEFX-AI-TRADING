# 0075. Gate M requires a real edge after measured costs

- Status: proposed
- Date: 2026-12-12
- Asked for by: the platform owner (Hop), "Gate M first", 2026-12-12, after a
  review found the gate could pass a model with no edge. The exact standard
  below (the baselines, the test, the cost figure, required-always luck-check)
  is the session's proposal and waits for the owner's acceptance in a separate
  record, as 0071/0072 did. Nothing here is accepted until then.
- Requires: ADR 0058 (Gate M reads economics beside accuracy), whose verdict is
  kept unchanged; OD-05 (Gate M charges a cost); the owner's 2026-11-30
  luck-check decision; MASTER_OUTSTANDING §A28.1 ("any change to Gate M needs an
  ADR").
- Reads: `scripts/ci/gate_m_ml_edge.py`, `ml/ab_baseline.py`, `ml/oos_skill.py`,
  `ml/validation/block_bootstrap.py`, `ml/saved_models/paper_evidence.json`.
- Leaves in force: every risk gate, kill switch, staleness and drift check; live
  trading stays disabled; no model is registered or promoted.

## Context

Gate M exists to fail a model that has stopped having an edge. Read against
that purpose, the ADR 0058 verdict had three holes, each shown by execution on
2026-12-12 (the pre-change gate, `main()` with the A/B replaced by a crafted
report, the same fixtures as `tests/unit/test_gate_m_requires_real_edge.py`):

1. **The accuracy clause compared the ML only with the trend rule, at a 0.0
   floor.** The strongest trivial predictor, always predicting the window's
   majority class, was never consulted. A model scoring 0.591 on a window where
   gold rose on 65% of bars loses to always-up by six points; it beat a
   coin-flip trend rule by 11 points, so the old gate printed `PASSED — carried
   by accuracy` (exit 0).
2. **Nothing asked whether a win was larger than noise.** Labels are 5-bar
   forward returns, so neighbouring rows overlap. `AB_MIN_LIFT = 0.0` means a
   one-bar win passes.
3. **The luck-check and the economics applied only when economics carried.** A
   model with a 69% hit rate on 1 bp moves loses money at any realistic cost
   (Sharpe -35.3 at 2.5 bps in that run, PSR 0.0); accuracy carried it, the
   luck-check was skipped, and the old gate passed it (exit 0).

The cost was also optimistic. The gate charged the configured 2.5 bps. The
paper broker's own closed trades measured **4.106 bps** per trade, fill against
mid, over 82 trades (`ml/saved_models/paper_evidence.json`,
`summary.measured_cost_bps_per_trade`, recorded 2026-11-18). That figure comes
from the simulator's slippage model, not a real venue, but it is the only
measured cost the platform has, and it is 64% higher than the assumption.

## Options considered

- **Raise `AB_MIN_LIFT` above zero.** Costs: a lift over the trend rule is still
  not a lift over always-up, and any fixed number is a guess at the noise level
  rather than a measurement of it. Rejected.
- **Replace the ADR 0058 verdict with a new one.** Costs: rewrites a decided and
  tested decision table, and every existing test of it, to add a requirement
  that can sit beside it. Rejected: nothing in 0058 needs to be weaker or
  removed.
- **Add an edge requirement that must hold in addition to the 0058 verdict,
  recomputed from per-bar data.** Chosen.

## Decision

Proposed; it binds only once the owner accepts it.

**One. An edge requirement, checked in addition to ADR 0058's verdict.** A pass
needs the 0058 verdict AND all of:

1. **Accuracy above every simple baseline, beyond noise.** For each of
   always-up, always-down (one of which is always the majority class) and the
   trend rule, the 95% lower bound of a paired moving-block bootstrap of
   `hit_ml - hit_baseline` is above zero. Block length is the label horizon
   (5); 2,000 resamples; seed 42 (`ml/validation/block_bootstrap.py`).
   Requiring every comparison to reject is an intersection-union test, so the
   level stays 5% with no multiple-comparison correction.
2. **Ranking skill.** The block-bootstrap 95% lower bound of OOS AUC is above
   0.5 (`ml.oos_skill.block_bootstrap_auc_ci`, the repo's base-rate rule).
3. **Money after measured costs.** With the cost charged on every trade, the
   ML's mean net return and Sharpe are above zero and above always-long and the
   trend rule, on both measures.
4. **The luck-check is required whichever clause carried** (PSR, trial-count
   DSR, purged split; owner decision 2026-11-30).

**Two. The cost is the measured one.** Gate M reads
`summary.measured_cost_bps_per_trade` from the committed paper evidence and
charges it to the A/B and to the edge check. `AB_COST_BPS` may only raise it. A
missing or unreadable measurement fails the gate closed.

**Three. The A/B records the per-bar OOS series** (`oos_series`: labels, ML
probabilities, trend-rule calls, gross forward returns), and the gate recomputes
the edge check from it, so no precomputed boolean in the report can carry a
pass. A report without it fails closed.

## Consequences

- Positive: a model that loses to always-predict-the-majority, wins only inside
  the noise, or loses money after measured costs, fails. Shown by the injection
  tests below, each of which the pre-change gate passed or could not run.
- Positive: a model with a real edge still passes (positive control), so the
  gate is a measurement, not a permanent red flag.
- Cost: Gate M stays red on the committed data, as it already was (the honest
  classifier scores 0.503, below the 0.52 coin floor). No green is lost.
- Cost, and a decision for the owner: Gate D's ledger and `ml.ab_baseline`'s
  `DEFAULT_COST_BPS` still say 2.5 bps. Gate M now charges 4.1, so the two
  gates' Sharpe figures are no longer computed at the same cost, which
  `docs/audit/MODEL_METRICS_RECONCILIATION.md` relied on. Either Gate D moves to
  the measured cost too, or the comparability claim is withdrawn.
- Known limit: every arm of the A/B trades every bar, so a per-trade cost shifts
  every arm's mean by the same amount. Costs therefore decide whether the ML
  makes money and its Sharpe, but cannot change which arm has the higher mean.
- Known limit: the 4.1 bps is a simulator's measurement. A real venue's spread
  and slippage replace it once a practice order is recorded.

## What this does not do

- It does not change ADR 0058's table, the coin floor, the prediction-health
  check, the development-only window or the trial ledger.
- It does not touch Gate D, any risk gate, live trading or any model artifact.
- It does not use the frozen test window from 2024-07-10.

## Evidence

- `tests/unit/test_gate_m_requires_real_edge.py`: 39 tests, all failing before
  the change; a no-edge model, a majority copier, a rule-only win, a win inside
  the noise and a cost-free-only edge each fail; the same cost-free-only edge
  passes at 0 bps (the control showing the cost refused it); a strong model
  passes; missing, ragged, non-finite and non-binary series refuse; the cost
  resolver refuses an override below the measurement.
- The pre-change gate, run on two of those reports (scratch script, not
  committed): exit 0 on both, as described in Context.
- The new gate logic on the committed data, 2026-12-12 (Python 3.13, xgboost
  3.4.1, scikit-learn 1.9.1, scipy 1.18.1; window pinned at 2024-07-09,
  development bars only; 756 OOS bars from 2021-03-02; trial ledger read from a
  copy so the committed one was not appended). `ml.ab_baseline`'s dataset audit
  was skipped because its import chain needs `aiohttp`, which was not installed;
  the frozen file is the one the repo's own tests show passing that audit.
  Result: **FAIL**, ten reasons. ML accuracy 0.4947 against always-up 0.5331,
  always-down 0.4669 and the rule 0.5079, with paired lower bounds -0.099,
  -0.064 and -0.093; AUC lower bound 0.4255; after 4.106 bps the ML's mean net
  return is -0.000220 and Sharpe -0.169, against always-long +0.001919 / 1.486
  and the rule +0.000494 / 0.380; PSR 0.429 and DSR 0.619 over N=69 trials;
  the ADR 0058 coin floor also fails (0.495 < 0.52). Prediction health OK.
