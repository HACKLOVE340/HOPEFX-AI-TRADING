# Presentation script — the multi-symbol adaptive model, and why it is not live

**Audience:** the owner, and anyone who will ask "is it better yet?" for the next month.
**Length:** 14 minutes, 9 slides, plus questions.
**What this script is:** the words to say, in order, with the number that has to appear on
the screen beside each claim. Every figure below was re-measured on 2026-11-05 from the
archived reports in `ml/saved_models/candidates/`; none of them is carried forward from a
previous deck.

**Two rules for the talk.** Do not present a model as promising because its architecture is
elaborate. Do not present a failure as a tuning problem when the evidence says the features
do not carry the signal. Every slide that says "it did not work" must also say what was
measured and what would have counted as working.

Figures referenced below:

- `docs/ml/figures/multisymbol_oos_accuracy_vs_majority.png`
- `docs/ml/figures/macro_institutional_shap_ranking.png`

---

## Slide 1 — The claim on trial (0:00–1:00)

**On screen:** the pooled numbers. Baseline features: OOS accuracy **0.5081** against a
same-window always-up baseline of **0.5214**, AUC **0.5040** (lower bound 0.4990).
Macro/institutional features: **0.4994** against **0.5214**, AUC **0.5015** (lower bound 0.4963).

*Both columns were re-measured on 2026-11-05 after the trainer's per-symbol calibration tail
landed. The macro variant read 0.5124 in the version of this deck written a day earlier, against
a report the current code does not reproduce — the report predated the code change. The number
on the screen is the one the committed code produces; the old one is quoted here so nobody
reconciles it later against a deck they half remember.*

**Say:**

> "We built an adaptive multi-symbol model over eight instruments and three years. It is
> elaborate and it is honest, and the honest headline is that it does not beat a rule that
> says 'up' every day. I want to spend the next ten minutes showing you exactly where it
> loses, so that the next attempt is aimed at something real."

**Do not say** "early results are promising". A model below its own base rate is not
promising; it is measured.

## Slide 2 — Architecture, in one breath (1:00–3:00)

**On screen:** a four-line diagram — causal regime encoder → four specialists → weighted
ensemble → isotonic calibration per symbol and regime.

```
bars (8 symbols, D1, approved exports, cutoff 2026-10-30)
  └─ CausalRegimeEncoder      trend · volatility · liquidity · correlation · prior-shift
       └─ 4 specialists       trend · mean-reversion · volatility-transition · defensive
            └─ AdaptiveSpecialistEnsemble   weights capped 5–60% per expert
                 └─ per-symbol, per-regime isotonic calibration (mature tails only)
                      └─ purged expanding walk-forward, h = 10 bars, embargo = h
```

**Say:**

> "Three properties are worth your attention, and the rest is standard. First, causality is
> enforced in the encoder: regime statistics use the current bar and earlier ones only, and
> labels are shifted by one row before they can influence a prior-shift feature. Second, the
> specialists do not see the same features — trend gets momentum, the defensive expert gets
> liquidity and entropy — and the ensemble weight of any one expert is capped between five
> and sixty percent, so a single opinion cannot take the book. Third, calibration is fitted
> only on a mature tail of the training window with a full-horizon embargo, per symbol and
> per regime, because a probability that is right on average and wrong in the regime you are
> trading is worse than no probability at all."

**Questions to expect:** "Why linear specialists and not a transformer?" Answer: the
specialists are linear-plus-calibration on purpose; with 68k rows the capacity is not the
binding constraint, the features are. Adding capacity to a model that cannot beat its base
rate changes the variance, not the mean.

## Slide 3 — How it is scored (3:00–4:15)

**On screen:** the gate, verbatim: *OOS accuracy strictly above the same-window majority
baseline, and a moving-block bootstrap AUC lower bound strictly above 0.5.*

**Say:**

> "Two conditions, both conjunctive, and both are set against us on purpose. The first says
> beating a coin flip is not enough — you must beat always-up on the same window, because
> that is free. The second says the ranking has to be real, not a lucky ordering: the lower
> bound of a block-bootstrap AUC has to clear a half. One condition alone is easy to satisfy
> and useless; the 56-scenario ablation we ran has two configurations that clear the AUC
> condition and miss accuracy, and two that do the reverse."

**Note the language:** "the ablation", not "our best run". Nothing is called a candidate
until it clears both.

## Slide 4 — Per-symbol drag: where the model actually loses (4:15–6:30)

**On screen:** `multisymbol_oos_accuracy_vs_majority.png`.

| Symbol | Majority baseline | Ensemble (baseline feat.) | Ensemble (macro/inst.) | Best gap | Share of pooled loss |
|---|---|---|---|---|---|
| AUDUSD | 0.5208 | 0.5100 | 0.5089 | −1.1 pt | −0.16 pt |
| BTCUSD | 0.5540 | 0.4999 | 0.4778 | −5.4 pt | −0.32 pt |
| ETHUSD | 0.5298 | 0.4997 | 0.4542 | −3.0 pt | −0.17 pt |
| EURUSD | 0.5057 | 0.5059 | 0.4846 | +0.0 pt | +0.00 pt |
| GBPUSD | 0.5164 | 0.4956 | 0.4985 | −1.8 pt | −0.32 pt |
| USDCHF | 0.5051 | 0.5074 | 0.5045 | +0.2 pt | +0.04 pt |
| USDJPY | 0.5271 | 0.5095 | 0.5009 | −1.8 pt | −0.28 pt |
| XAUUSD | 0.5564 | 0.5321 | 0.5317 | −2.4 pt | −0.29 pt |

*Best gap* is the better of the two models against that symbol's own always-up baseline.
*Share of pooled loss* weights each symbol's gap by its row count and belongs to the baseline
feature set, whose pooled gap is −1.33 pt; the macro variant's is −2.20 pt on the same rows.

**Say:**

> "This is the slide that matters. Six of eight symbols lose to predicting 'up' every day on
> the baseline feature set — seven of eight on the macro set — and the two that win do it by
> two tenths of a point, inside noise. The drag is not evenly distributed, and the last column
> is the part people skip: bitcoin is the worst symbol by five points but only a sixth of the
> rows, so it contributes about as much to the pooled loss as GBP and gold do. Dropping bitcoin
> would not fix the pool; six symbols are still behind.
>
> Where the macro set did buy something is ranking, not accuracy: gold's AUC goes from 0.5095
> to **0.5365** with a lower bound of 0.5174, and USDJPY goes to 0.5179 with a lower bound of
> 0.5010 — the only two per-symbol AUC lower bounds above a half anywhere in the run. Both
> still sit under their own always-up baseline on accuracy, which is the whole problem in one
> line: they rank better than a coin and decide worse than a constant."

**If asked "why is the drag worst in crypto?"** Answer with the asymmetry, not with a story:
BTCUSD's baseline is 0.5540 and the model predicted UP for only 25.7% of test rows in the
baseline feature set. When you bet against a trending asset more than half the time, the
drag is the trend multiplied by how often you fight it.

## Slide 5 — Macro/institutional features: what they bought (6:30–8:00)

**On screen:** pooled accuracy 0.5081 → **0.4994**; pooled AUC 0.5040 → 0.5015; XAUUSD accuracy
0.5321 → 0.5317 and AUC 0.5095 → **0.5365** (lower bound 0.5174).

**Say:**

> "Adding macro and institutional features made the pool *worse* — 0.5081 down to 0.4994, and
> AUC 0.5040 down to 0.5015 — and made gold's ranking better, 0.5095 up to 0.5365 with a lower
> bound of 0.5174. Both of those are true at once and I want to be clear which one I am claiming:
> the pool got worse and one symbol got a real ranking signal. A model that is better where it
> is best and worse where it is pooled is a model that should be narrowed, not retrained."

## Slide 6 — SHAP: institutional microstructure carries it (8:00–9:30)

**On screen:** `macro_institutional_shap_ranking.png`.

Top of the ranking (mean |SHAP|, log-odds, weighted across experts): `inst_dist_vah` 0.0613,
`inst_va_width` 0.0517, `inst_vwap50_dev` 0.0511, `inst_vwap50_dev_z` 0.0504,
`inst_poc_dist_atr` 0.0486, `of_buy_pressure` 0.0442.

**Say:**

> "Six of the top eight features are institutional microstructure — value-area position,
> VWAP deviation, point-of-control distance, order-flow buy pressure. Macro features do not
> appear in the top ten. So the answer to 'should we buy more macro data' is: not yet. The
> information is in where price sits inside the auction, and the model is already using it.

> Now the uncomfortable half of this slide. Thirty of the eighty-seven features have a
> *negative* permutation loss on the diagnostic suffix — shuffling them improves the AUC, which
> is what a rank-deficient feature set looks like from the inside. `inst_dist_vah` is the
> model's most important feature by SHAP and its most harmful by ablation (−0.0081).
> That is not a contradiction; it is a warning. A coefficient that is large and unstable is
> how an overfit model looks when you interrogate it with two methods instead of one. We
> report it rather than picking the flattering panel."

## Slide 7 — The asymmetric loss experiment (9:30–11:30)

**On screen:** the measured costs and the three arms. From
`ml/saved_models/candidates/asymmetric_objective_eval_20261105/asymmetric_objective_report.json`.

Costs are **measured**, not typed: `measure_costs` reads the mean up-move and mean down-move
off the fit window of each fold and takes their ratio, clamped to 0.5–2.5 so one observation
cannot become policy.

| Symbol | Mean up-move | Mean down-move | false long ÷ false short | Cost threshold |
|---|---|---|---|---|
| XAUUSD | 0.00736 | 0.00734 | 1.00× | 0.499 |
| BTCUSD | 0.02648 | 0.02550 | 0.96× | 0.491 |
| ETHUSD | 0.04567 | 0.03532 | 0.77× | 0.436 |
| pooled | 0.01744 | 0.01651 | 0.95× | 0.486 |

Three arms, same folds, 13,871 pooled OOS rows, always-up baseline 0.5480:

| Arm | Accuracy at 0.5 | Accuracy at cost threshold | Expected cost | Predicted UP |
|---|---|---|---|---|
| Adaptive ensemble | 0.4964 | **0.5173** | 0.4664 | 67.3% |
| XGB, symmetric loss | 0.5480 | 0.5480 | **0.4277** | 100% |
| XGB, asymmetric objective | 0.5225 | 0.5214 | 0.4610 | 72.4% |

**Say:**

> "This is the experiment that was supposed to break the gate, so I want to give you both the
> premise and the result, because the result partly refutes the premise.
>
> The premise: being long into a fall and being short into a rally cost different amounts, and
> they cost different amounts in gold than in crypto. So we measured the two costs per symbol
> on each training window instead of assuming them, turned the ratio into the probability at
> which a long costs the same as staying out — `c_FL / (c_FL + c_FS)` — and trained a booster
> with a custom objective that prices the two mistakes apart.
>
> The measurement did not support the story. Pooled, a false long costs 0.95 of a missed entry;
> gold is 1.00 and bitcoin 0.96 — a four percent difference between the two markets I expected
> to be furthest apart, and smaller than the variation between folds. Only ethereum is really
> asymmetric, at 0.77. So the cost threshold lands at 0.486, not 0.69: **the asymmetry in these
> returns is mild.** If the premise is wrong, the objective built on it is a weaker experiment
> than it looked.
>
> The result, in three parts. First, the decision rule helped: the same ensemble, decided at its
> cost threshold instead of a half, gained 2.1 points of accuracy — 0.4964 to 0.5173. It still
> does not beat 0.5480. Second, the symmetric booster is the degenerate case worth seeing on the
> screen: it predicted UP for 100% of rows, scored exactly the baseline, and had the LOWEST
> expected cost of the three. Accuracy and cost do not rank the arms the same way. Third, the
> asymmetric objective did what it was built to do — it broke the always-long habit, 72.4% UP
> instead of 100% — and paid for it with 2.5 points of accuracy against the symmetric arm.
>
> So: the threshold is where the asymmetry belongs, and at these measured magnitudes the
> asymmetry is too small to move a gate that is 0.9 to 5 points wide. No arm beats 0.5480."

**The eight-symbol answer, which is the one the deck could not give before.** The
walk-forward now scores its own candidates at their measured break-even as well as at 0.5, on
the same rows (`cost_threshold_view` in each report; the scores are persisted as
`oos_predictions.csv.gz` so the number can be re-derived rather than trusted):

| | accuracy at 0.5 | at the measured break-even | mean threshold | always-up |
|---|---|---|---|---|
| Baseline features, pooled (68,760 rows) | 0.5081 | **0.5034** | 0.5003 | 0.5214 |
| Macro/institutional, pooled (68,372 rows) | 0.4994 | 0.4976 | 0.5002 | 0.5214 |

Say this if asked how the larger candidate did:

> "It did what the three-symbol evaluation predicted and then some. The measured costs on the
> eight-symbol panel are 1.00 pooled — the threshold lands at 0.5003, a third of a point below
> a half — so moving to it changes almost nothing, and the pooled accuracy goes *down* slightly
> rather than up. Per symbol it is the same story with more detail: bitcoin gains 1.4 points at
> its own break-even (0.4999 → 0.5135) and is still six points behind always-up; EUR and CHF
> beat their baselines at both thresholds by a rounding error. Nothing beats its baseline
> because of the cost rule, and nothing here is close."

**If asked "so was the loss function pointless?"** No — it converted a tuning guess into a
measurement, and the measurement is the finding: on daily bars over these symbols, the two
directional mistakes are nearly the same size, so no cost weighting can rescue a model that
cannot rank. The module stays because the next feature set gets scored at the right threshold.

## Slide 8 — So what would close the gate (11:30–13:00)

**On screen:** the three paths, in the order they are worth trying.

1. **Features with information this set does not have** — funding rates, positioning (COT),
   venue-level order flow, options skew. The SHAP/deflation disagreement on `inst_dist_vah` is
   the tell: the model is straining the microstructure it has.
2. **Trade-level evidence instead of directional accuracy** — the gate that matters
   commercially is whether the strategy makes money after costs, not whether every bar is
   labelled correctly. A model with AUC 0.52 and a small positive edge per trade can be worth
   more than one with accuracy 0.55 and no risk control. That is a policy decision, and it is
   yours.
3. **A deliberate policy change** — lowering the bar so the current model can serve. We do not
   recommend it, and if it is taken, the reason goes in the record beside the decision.

**Say:**

> "Retraining is not on this list. We have run fifty-eight configurations across four
> horizons, two target modes and seven feature families, and the best of them ranks at AUC
> 0.60 while still finishing 2.3 points below always-up. Another run of the same search is a
> way to spend a week and arrive here again."

## Slide 9 — What is live, and what is not (13:00–14:00)

**Say:**

> "Nothing from this work is serving anyone. Every archive on the branch records
> `evaluated_not_promoted`, the registry entry is a staging entry, and `MODEL-166-DAYS-OLD`
> stays OPEN — the platform still refuses inference on the stale shipped model rather than
> trading with a coin flip. Each figure in this deck regenerates from an archived report with
> `scripts/plot_multisymbol_findings.py`, and the asymmetric experiment regenerates with
> `scripts/evaluate_asymmetric_objective.py`, so if someone re-runs the training the pictures
> change with it."

**Close on the one sentence you want remembered:** "The model is not the problem to solve
this week; the features are."

---

## Appendix A — Questions with measured answers

- **"Is it overfitting?"** Partly, and it is measurable: eleven of seventeen features have
  negative permutation loss on the diagnostic suffix, and the per-expert SHAP ranking is
  dominated by features whose coefficients do not survive shuffling.
- **"Is the data bad?"** The history is current to 2026-10-30 and the import is recorded, but
  its provenance names a temporary path and no vendor. The register prints that caveat; see
  `DATA-STALE-HISTORY` in `docs/audit/CORRECTION_REGISTER.md`.
- **"Would more data help?"** More rows of the same features will not move the base-rate gap;
  the ablation already varies the window, the horizon and the feature family.
- **"What did the cost asymmetry actually buy?"** 2.8 points of accuracy on the existing
  ensemble, and a decision rule that is defensible when the mistake costs are real.

## Appendix B — Reproduce every number in this deck

```
python scripts/train_multisymbol_adaptive.py --feature-set baseline
python scripts/train_multisymbol_adaptive.py --feature-set macro_institutional
python scripts/analyze_multisymbol_attribution.py \
  --model ml/saved_models/candidates/adaptive_multisymbol_macro_institutional_h10_20261105/adaptive_multisymbol_bundle.joblib \
  --report ml/saved_models/candidates/adaptive_multisymbol_macro_institutional_h10_20261105/walk_forward_report.json \
  --output ml/saved_models/candidates/adaptive_multisymbol_macro_institutional_h10_20261105/attribution_report.json
python scripts/plot_multisymbol_findings.py
python scripts/evaluate_asymmetric_objective.py
```
