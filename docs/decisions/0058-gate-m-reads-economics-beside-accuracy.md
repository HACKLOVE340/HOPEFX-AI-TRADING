# 0058. Gate M reads economics beside accuracy

- Status: accepted (owner decision, 2026-11-07)
- Date: 2026-11-07
- Requires: the 2026-11-05 history refresh finding (docs/AB_ML_VS_BASELINE.md,
  §"Re-measurement 2026-11-05"); 0041's rule that re-scoping a gate is the
  owner's call, which is why this is an ADR and not a commit.
- Reads: `scripts/ci/gate_m_ml_edge.py`; `ml/ab_baseline.py`; the walk-forward
  evidence in docs/AB_ML_VS_BASELINE.md §"Walk-forward 2026-11-05".

## Context

Gate M exists to answer one question: does Phase 2 (the ML) still beat the
Phase 1 rule baseline on the leakage-safe out-of-sample split? Until
2026-11-07 it answered that question with directional accuracy alone.

The 2026-11-05 history refresh made that single-metric answer untenable. On
the refreshed window the ML classifies direction *worse* than the trend rule
(58.33% against 59.52%, lift −1.2pp) while trading *better* on the same bars
(Sharpe 3.03 against 2.86; mean return per trade 0.00553 against 0.00523),
and the walk-forward shows the ML-as-filter beating the rule on trade Sharpe
in five of six folds. The gate's own document recorded the consequence: a
gate that reads only accuracy cannot see the edge it exists to guard, and the
CI job has been red ever since — a standing, correct-by-its-lights failure
that measured one fact about the model and called it the whole verdict.

The owner was asked to choose (recorded in the re-measurement section): keep
the accuracy floor and stop shipping the ML, pin the A/B to a fixed window, or
gate on post-cost trade economics. The owner chose the re-scope, on this
branch, with the accuracy record kept — this ADR is that decision.

## Decision

**One.** The verdict "the ML beats the rule baseline" is carried by the FIRST
clause that holds:

1. **Accuracy** — `ml_accuracy_lift >= AB_MIN_LIFT` (default 0.0, unchanged);
2. **Economics** — `ml.sharpe > baseline.sharpe` AND
   `ml.mean_return > baseline.mean_return`.

Economics carries the verdict only when it wins on **both** measures. A model
may not pass by cherry-picking one flattering metric; a model that trades
better on risk-adjusted return *and* per-trade expectation is better at the
thing the platform asks of it, whatever a 0/1 labelling says.

**Two.** The coin floor is absolute. `AB_MIN_ML_ACC` (default 0.52) fails the
gate regardless of economics: high variance around a coin is a coin, and no
Sharpe rescues an unmeasured direction. The floor's precedence over the
economics clause is pinned by test.

**Three.** The report must carry the economics fields. A report that lacks
`sharpe`/`mean_return` on either side fails closed — never reverts to
accuracy-only measurement by accident of schema drift.

**Four.** The measurement window is pinned in CI. `AB_END_DATE` (the
workflow sets `2026-10-30`, the newest committed bar) is forwarded to
`ml.ab_baseline --end-date`, so a history refresh appends bars without moving
the out-of-sample window or silently re-litigating the verdict. The re-freeze
policy: re-pin at the quarterly retrain lane, never silently, and re-argue the
thresholds at the same time. Local runs without `AB_END_DATE` measure the
newest data — what an investigation wants.

**Five.** The accuracy lift is still measured, printed, and recorded. The
gate output shows accuracy, Sharpe, and mean return side by side and names
which clause carried a pass (`carried by economics`), so a green run states
its reason and cannot be mistaken for the old gate.

## What this does not do

- It does not touch the accuracy record. `ml_accuracy_lift` keeps its
  threshold, its printout, and its place in the report; a model that loses
  accuracy and both economics measures fails exactly as before.
- It does not promote the ML. Gate M is a regression guard on the pipeline,
  not a promotion proof (ADR 0041's separation stands). The active model's
  freshness and the contaminated pointer remain owner-side findings.
- It does not change what the A/B measures — only which of the measured
  facts can carry the verdict, and over which window the measurement runs.

## Evidence

- `tests/unit/test_gate_m_ml_edge_injections.py::TestTheRescopedVerdict` —
  the decision table against crafted reports (accuracy-only pass; the live
  2026-11-05 numbers carried by economics; one flattering metric refused;
  neither wins → fail; coin floor absolute; missing economics → fail closed;
  non-finite → fail).
- The live positive control, un-xfailed: `_run()` passes with
  `carried by economics` in its output on the committed data. The strict
  xfail that pinned the old failure is removed by design — its own wording
  required exactly that once the defect did not outlive it.
- `scripts/ci/gate_m_ml_edge.py` with `AB_END_DATE=2026-10-30` exits 0:
  `window_end=2026-10-30`, lift −0.012, sharpe 3.026 vs 2.857, mean_ret
  0.00553 vs 0.00523, `PASSED — carried by economics`.
