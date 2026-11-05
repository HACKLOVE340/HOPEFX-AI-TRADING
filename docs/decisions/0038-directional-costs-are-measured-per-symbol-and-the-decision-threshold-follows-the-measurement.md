# 0038. Directional costs are measured per symbol, and the decision threshold follows the measurement

- Status: accepted
- Date: 2026-11-05

## Context

Every candidate on this branch has been scored the same way: accuracy of
P(up) ≥ 0.5 against the same-window always-majority baseline. That comparison
prices two different mistakes as one — saying UP and being wrong (a long into a
fall) and saying DOWN and being wrong (an entry not taken) — and the gate has
refused the model fifty-eight times on it.

The obvious correction is to price the two mistakes apart, per market: crypto
trades through the weekend and gaps on the reopen, gold carries gap risk on a
leg that is often held as a hedge, FX mean-reverts inside a tight spread. That
story is plausible enough that it was written into a module before anyone
measured it, with typed per-asset-class priors (crypto 1.8 : 0.8, gold
1.3 : 1.0, FX 1.1 : 1.0). The priors produced a crypto break-even of 0.69 and a
gold one of 0.565 — large enough that they changed the decision the gate would
have made.

A typed asymmetry is a preference. Whether it is also a property of the
instrument is an empirical question with a cheap answer: on each fit window,
the mean losing down-move is what a false long pays, and the mean up-move is
what a missed entry forgoes. Their ratio is the asymmetry.

## Options considered

- **Type the costs per asset class.** Costs: the numbers are a preference dressed
  as a measurement, they cannot be re-checked against the data, and they are
  wrong where the market disagrees — which, measured on the last fold of this
  data, it does: gold 1.00, bitcoin 0.96, ethereum 0.77, pooled 0.95. The typed
  priors moved the crypto break-even to 0.69 where the measurement puts it at
  0.49. A number that large changes decisions, which makes being wrong about it
  expensive rather than untidy.
- **Measure the costs per symbol on each fit window, and let the threshold
  follow.** Costs: the ratio is noisy on short windows, so it needs a clamp
  (0.5–2.5 here) and a stated rationale on every fold; a one-directional window
  has to fall back to symmetric costs and say so rather than invent the missing
  side; and the measured asymmetry turns out to be small, which weakens the
  original argument for doing any of this.
- **Measure the costs and train with them as sample weights or a custom
  objective (gradient/hessian), still deciding at 0.5.** Costs: reweighting
  changes what "best fit" means without changing the decision rule that judges
  it, so the two disagree; measured, the asymmetric booster moved the predicted-UP
  share from 100% to 72% and *lost* 2.5 points of accuracy against the symmetric
  arm on the same folds.
- **Leave 0.5 and accept that the gate's accuracy question is the question.**
  Costs: it ignores a real difference in what the two errors cost, and it cannot
  report the trade economics that the A/B gate already shows can diverge from
  accuracy (ML 58.3% accurate and *more* profitable than a 59.5% rule on the
  refreshed window).

## Decision

Costs are **measured**, not typed: `ml/asymmetric_objective.py::measure_costs` reads
the mean up-move and mean down-move off the window it is given, clamps the ratio
to 0.5–2.5, and records the rationale (window, magnitudes, base rate, whether it
was clamped, and which side was missing if it was). `ml/asymmetric_objective.py::cost_profiles` measures them
per symbol rather than pooling, because the whole premise is that markets differ.

The decision rule follows the measurement: `DirectionalCosts.threshold` is
`c_FL / (c_FL + c_FS)`, and `decide` compares P(up) to it. `sample_weights` and
`asymmetric_objective` exist and are tested, but the fitted objective is **not**
the default path — the evidence above says the threshold is where the asymmetry
belongs and the loss reweighting is not.

## Consequences

Easy: a candidate can be scored at its market's own break-even point as well as
at 0.5, and the two answers can differ in opposite directions — which is what
happens here, where the decision rule adds 2.1 points to the ensemble and still
does not clear the baseline. Any future claim that a market's two mistakes cost
different amounts has to be answered with a measurement and a rationale string
rather than a table in a docstring.

Hard: the measured asymmetry is small on daily bars (0.95 pooled), so this
decision does **not** close the gate, and the honest summary of the whole
experiment is a negative result that cost a pass to obtain. Every per-symbol
threshold carries the noise of its window; seven of eight symbols still have an
AUC lower bound under 0.5, which a threshold cannot fix. And the threshold now
depends on the fold, so a report that quotes one number without saying which
window it came from is unreadable — the rationale string is not decoration.

## Evidence

```bash
python scripts/evaluate_asymmetric_objective.py     # three arms, same folds
python scripts/measure_component_skill.py --check   # unrelated, same idiom: measure, never type
```

Measured on the last fold (`ml/saved_models/candidates/asymmetric_objective_eval_20261105/asymmetric_objective_report.json`):

| Symbol | Mean up-move | Mean down-move | false long ÷ false short | Break-even P(up) |
|---|---|---|---|---|
| XAUUSD | 0.00736 | 0.00734 | 1.00 | 0.499 |
| BTCUSD | 0.02648 | 0.02550 | 0.96 | 0.491 |
| ETHUSD | 0.04567 | 0.03532 | 0.77 | 0.436 |
| pooled | 0.01744 | 0.01651 | 0.95 | 0.486 |

Three arms, 13,871 pooled OOS rows, always-majority baseline 0.5480: adaptive
ensemble 0.4964 at 0.5 → 0.5173 at its cost threshold; symmetric booster 0.5480
(UP for 100% of rows); asymmetric objective 0.5225. No arm beats the baseline at
either threshold. `tests/unit/test_asymmetric_objective_costs_the_right_side.py`
has 17 cases; gate row `directional_costs_are_measured_and_the_threshold_follows_them`
is proven able to fail by mutation `directional_costs_are_measured_and_the_threshold_follows_them`.
