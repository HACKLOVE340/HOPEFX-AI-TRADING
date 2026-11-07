# 0041. The ML's value is as a veto over the rule, and that is not a promotion

- Status: accepted
- Date: 2026-11-05

## Context

Gate M compares a calibrated XGBoost classifier against an EMA20/50 trend rule on
the same out-of-sample bars, and it reads **directional accuracy** only. On the
refreshed data (2026-11-05, 756 OOS bars) the ML scores 58.3% against the rule's
59.5%, a lift of −0.0119, so the gate fails and nothing is promoted (ADR 0040).

The same run also produced a third number nobody had followed up: the rule's trades
taken **only when the ML agrees with them** — `ml_as_filter` — scored 61.7% accuracy
with a Sharpe of 3.89 against the rule's 2.86. One split, one window, one
calibration. Setting aside a single result that contradicts a headline while
keeping a single result that flatters one is not a standard; it is a preference.

So the filter was measured properly or not at all. `scripts/measure_ml_filter_walkforward.py`
walks the split forward across six anchored windows on `data/XAUUSD_40Y.csv`
(60%…100% of the series, 252 OOS bars each, horizon 5), reporting per fold rather
than pooled.

## Options considered

- **Ignore the filter reading, keep Gate M as accuracy, ship nothing.** Costs: throws
  away the only configuration measured to beat the rule on risk-adjusted return,
  and leaves the platform with no direction on what to build next.
- **Re-scope Gate M to risk-adjusted return and promote a filter candidate.** Costs:
  the gate is re-specified after seeing the result it would admit — the exact move
  the platform has refused everywhere else, and the filter is not yet qualified.
- **Record the filter as a lead, keep the accuracy floor, and require a second
  series and horizon before any filter candidate is proposed.** Costs: nothing is
  promoted this month; the lead sits unexercised until someone measures it again.
- **Ship rule-plus-filter in paper mode, labelled as an experiment.** Costs: a live
  configuration on one series, with a losing fold (Sharpe −1.75 against the rule's
  −1.30) and an agreement rate swinging 42%–92%.

## Decision

The third, for now. The filter's result is recorded as the strongest lead the model
line has, and it changes no gate: Gate M still reads accuracy, the accuracy floor is
unchanged, nothing is promoted, and `gate-m-ml-edge` still fails. Any proposal to
adopt rule-plus-filter must arrive with its own walk-forward on a second series and
horizon, and must state what the losing fold does.

The fourth option is the owner's to take, not an engineer's, because it puts an
unqualified configuration in front of paper trades.

## Consequences

Easier: the search has a direction — "can a veto make the rule's trades better?" is
a question the data can answer, and it is cheaper to answer than "can a classifier
beat a trend rule at labelling bars?", which six windows just answered "not
reliably" (3 of 6).

Harder: the platform now carries a number that looks promotable (2.00 mean Sharpe
against 1.08) and must not promote it. Every surface that reports the model state —
registry, `/health`, the council's `model_serving` reading, the ML panel — still
reports no promoted model, and the filter is not in any of them.

## Evidence

`python scripts/measure_ml_filter_walkforward.py --csv data/XAUUSD_40Y.csv --folds 6 --horizon 5 --oos-years 1.0`
— 6/6 folds readable; filter beat the rule on trade Sharpe in 5 of 6 and on mean
return per trade in 5 of 6; mean Sharpe 2.00 against 1.08; ML alone beat the rule's
accuracy in 3 of 6. Report: `ml/saved_models/ab_filter_walkforward.json` (marked
`"promotion": "none"`). Written up in `docs/AB_ML_VS_BASELINE.md`
§ "Walk-forward 2026-11-05".
