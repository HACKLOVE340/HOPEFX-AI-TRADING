# ML Serving Verdict — original analysis 2026-11-14; re-measured 2026-12-12; paper serving reverted 2026-12-13

**Current status: no ML model is promoted or allowed to make trading decisions. Live trading remains NO-GO.** On 2026-12-13 the owner decided to go back to the previous paper model, `xgb_horizon5_v3`. The feature contract refuses it, so paper scoring has no servable model. The feature-set-2 candidate stays registered as staging and is not served.

## Current remeasurement — 2026-12-12 (supersedes any conflicting figures below)

The active `xgb_horizon5_v3` still cannot produce a prediction because its feature contract is version 1 while the builder is version 2. On 2026-12-12 the registry pointed paper-only scoring at the distinct, tracked `xgb_horizon5_fs2_clean_candidate` artifact. It is hash-verified and feature-set-compatible, but its own OOS accuracy is **0.5206** versus a **0.6508** majority baseline (AUC **0.481**); its realized-trade Sharpe is unmeasured. On 2026-12-13 the owner decided to go back: the registry's paper serving names `xgb_horizon5_v3` again. Its recorded OOS accuracy **0.5734** comes from a window containing synthetic flat bars; on clean data it scores 0.534 against that window's 0.5578 baseline, so it is not evidence of edge. The candidate stays registered as staging with its committed, hash-bound files; it is not served, promoted or deleted.

The committed Gate M report (`ml/saved_models/ab_baseline_report.json`, 756 OOS bars, horizon 5, window ending 2024-07-09) measures baseline accuracy **0.5079**, ML accuracy **0.5026**, lift **−0.53 percentage points** (**−0.5 pp** at the table's one-decimal precision), and `ml_beats_baseline: false`. Raw predictions pass the prediction-health check (66.53% up, 756 distinct outputs); the calibrated output is refused and the raw branch is used. Gate M **fails** its accuracy floor. This measures classifier behavior; it does not establish trading edge, promotion, or readiness.

**The three historical sections below explain the original finding. Where their numbers or serving description conflict with this dated remeasurement, use this section and the current registry/report instead.**

**Live trading NO-GO. The candidate is not served; never use it for live sizing or a trading decision.**

This document exists because the three things wrong with the ML path were recorded
in three different places, in three different vocabularies, and each read as a
separate solvable bug. They are not separate. Together they say one thing: **there
is no version of the current ML path that should be making a trading decision, and
no amount of retraining on this feature set changes that.**

Anyone reading one of the three on its own will draw a weaker conclusion than the
evidence supports. Read them together, in this order.

---

## 1. The active model cannot produce a prediction at all

| | |
|---|---|
| Served version | `xgb_horizon5_v3` (`active_version` and `authoritative_version` in `registry.json`) |
| Its feature set | 1 — 193 features, including `inst_poc`, `inst_vah`, `inst_val` |
| What the builder emits | feature set 2 — those three were **removed** by D4 (raw price levels, \|corr(close)\| > 0.9, replaced by ATR distances) |
| Result | every scorer refuses it |

`assert_feature_set_compatible` refuses to score `xgb_horizon5_v3` and every scorer
calls it (`ml/live_inference.py`, `ml/advanced_predictor.py`, `ml/continuous_learning.py`).
Measured: `_probabilities(frozen_series, "xgb_horizon5_v3")` → `None`, with the
reason *"The model expects 193 features but the builder produced 230 (3 missing...)
Refusing to score rather than zero-filling."*

**The refusal is correct and must not be relaxed.** Zero-filling the three missing
columns would let a model emit a confident number from inputs it was never trained
on. What the refusal proves is that the shipped model is unreachable, not that it is
weak.

Serving therefore degrades safely rather than silently: the inference engine answers
`{'direction': 'neutral', 'probability': None, 'confidence': 0.0,
'model_version': 'ineligible', 'fallback': True}`. It does not invent a probability.
That is the right behaviour and it is also the whole of the current ML capability in
production: **nothing.**

---

## 2. The only model that CAN be scored is a near-constant predictor

`xgb_horizon5_fs2` is stamped feature set 2 and is the one artifact that scores.
Its own sidecar (`xgb_horizon5_fs2_meta.json`) reports:

| Metric | Value | Reading |
|---|---|---|
| OOS window | 2023-10-24 → 2026-10-23 | 679 bars |
| OOS accuracy | **0.5876** | |
| Same-window majority baseline | **0.5862** | +0.0014, about **0.07σ** |
| OOS AUC | **0.525** | 95% CI **[0.4681, 0.5886]** — includes 0.5 |
| p vs majority baseline | **0.4854** | indistinguishable from chance |
| Predicted "up" rate | **0.9249** | |
| Sharpe gate | **BLOCKED** | "unmeasured OOS trade outcomes" |

It is registered to make paper evidence *possible*, and its own notes say it "Does
NOT beat the window's own majority baseline" and "Registered to make paper evidence
POSSIBLE, not to claim edge."

Gate M measures the same object on a different window and calls it **DEGENERATE**:
97.0% of predictions "up", 15 distinct values, p05/p50/p95 = 0.551/0.551/0.553. An
output that barely moves with its input is not a model of anything.

**These two measurements agree despite different windows and different harnesses.**
A classifier that predicts "up" for 92-97% of bars scores the base rate by
construction. Its accuracy figure is a description of the label's prior, not of
skill.

---

## 3. The pipeline, as a whole, loses to a rule baseline

`ml/saved_models/ab_baseline_report.json`, Gate M, 756 OOS bars, horizon 5, 2.5 bps
per trade, window ending 2026-10-30 (historical: the current report ends 2024-07-09 and is summarised at the top). **Re-measured 2026-11-14 on the validated
artifact** — the first run of this comparison was computed on `data/XAUUSD_40Y.csv`,
which fails two of its own blocking dataset checks (463 bars, 7.01%, with impossible
OHLC geometry and 31 weekend bars). Both runs are shown because the difference is
itself a finding: the contaminated input was flattering the ML arm.

| | Accuracy | ML lift | Sharpe (rule / ML) | ML prediction health |
|---|---|---|---|---|
| raw `XAUUSD_40Y.csv` (superseded) | 0.595 / 0.583 | **−1.2 pp** | 2.72 / 2.89 | DEGENERATE — 97.0% up, 15 distinct |
| frozen artifact, before the calibration fix | 0.586 / 0.578 | **−0.8 pp** (−0.79) | 2.57 / 2.76 | DEGENERATE — 97.4% up, 18 distinct |
| frozen artifact, after the calibration fix (2026-11-14; superseded by the 2026-12-12 re-measurement at the top of this file) | 0.586 / 0.581 | −0.5 pp (−0.53) | 2.57 / 2.97 | HEALTHY — 55.3% up, 756 distinct |

Three runs, each isolating one defect, and each one narrows the deficit without
ever reversing it:

1. **Contaminated input** (F245). Cleaning the bars moved the lift from −1.2 pp to
   −0.79 pp. The raw file was flattering the model.
2. **Calibration collapse** (F246). Fixing the fitting moved it from −0.79 pp to
   **−0.53 pp**, and — this is the part that matters — turned a constant into an
   actual classifier: up-share 97.4% → 55.3%, distinct values 18 → 756.
3. **Still negative.** `ml_beats_baseline` remains false. The measured conclusion
   is not "the model is good after all"; it is that the model now genuinely loses
   to a rule baseline by half a percentage point, where before it was not
   measurable at all.

The progression −1.2 → −0.79 → −0.53 pp is worth stating plainly because it is
tempting to read as convergence on a win. It is not: each step removed a defect
that was suppressing the true figure, and the true figure is still negative.

Gate M's own verdict: *"ML UNDERPERFORMS the rule baseline (-0.8pp) — investigate
before trusting Phase 2"*, followed by *"the ML's predictions are unusable —
prediction health: DEGENERATE"*. Gate M fails on this, correctly.

Note the honesty trap in that table and do not walk into it: **the ML's Sharpe is
higher (2.76 vs 2.57 on the validated artifact) while its accuracy is lower.** A single-metric reading would
promote the model. The Sharpe difference comes from the same 15-distinct-value
output being traded into a handful of lucky windows; with `ml_beats_baseline: False`
and a degenerate prediction vector, reporting the Sharpe as evidence of edge would be
the exact "promote on one metric" failure this project forbids.

---

## 4. The 82-trade result is not distinguishable from simply being long

`ml/saved_models/always_long_baseline.json`, produced by
`scripts/measure_always_long_baseline.py`, same window (2023-10-24 onward), same
5-bar horizon, same 2.5 bps per side.

The ledger is **76 long and 6 short** — a long share of 0.927. On a window where
gold rose, a nearly-always-long strategy makes money whether or not it has any
skill, so the win rate and the Sharpe must be compared against indiscriminate
long exposure before either means anything.

| | Per-trade mean | Win rate | Sharpe | n |
|---|---|---|---|---|
| Always long, every bar | 0.4532% | 0.5916 | 1.585 | 759 |
| The strategy | 0.7412% | 0.5976 | 2.880 | 82 |
| **Difference** | **+0.2880 pp** | +0.0060 | | |

**The difference is 0.95 standard errors from zero (t = 0.952).** It is not
distinguishable from noise. Stated plainly: on this evidence the strategy has
not been shown to beat being long gold.

Two cautions, both of which cut against reading the table as a win and against
reading it as a precise loss:

- The two rows are **not like-for-like**. The baseline takes 759 full-exposure
  entries; the strategy takes 82 selective ones. Their means must not be
  subtracted as if they measured the same thing — the t-statistic above is
  indicative, not a matched-exposure test, because the campaign does not emit
  per-trade entry bars. **That gap is recorded rather than closed.**
- The baseline uses the gate's 2.5 bps, while the fills actually paid a measured
  **4.106 bps** (`paper_evidence.json.summary.measured_cost_bps_per_trade`). So
  the baseline is generous to itself, and a properly costed one would be lower —
  which would make the strategy look *better*, not worse. That direction does not
  rescue the result: a 0.95σ difference stays inconclusive either way.

The Sharpe CI is worth seeing in full: **2.880 ± 0.2505, so [2.389, 3.371]**. The
baseline's 1.585 falls outside it — but a Sharpe interval computed from 82
overlapping 5-bar trades, with `sqrt((1+S²/2)/n)` (the optimistic i.i.d. bound),
is exactly the kind of single number that must not be promoted on. The accuracy
tests, the AUC interval containing 0.5, the negative lift against the rule
baseline, and the 0.95σ difference above all point the same way.

**This section was added because the external review asked what the 76/6 long
tilt would look like against buy-and-hold.** It looks like this: nothing to
claim.

---

## The single verdict

1. No model can serve → the ML path produces nothing.
2. The scorable one has no measurable skill → a served version would be noise wearing
   a probability.
3. The pipeline loses to the rule baseline → even a working version would be worse
   than what the platform already has.

**Therefore: ML is not the edge, and retraining will not make it the edge on this
feature set.** Fifty-eight configurations, a 56-scenario ablation and an 8-symbol
walk-forward all landed at or below their own baseline (see
`docs/audit/MODEL_METRICS_RECONCILIATION.md`). The blocker is the information
content of daily price-only features on this window, not tuning, not freshness, and
not hyperparameters. `MODEL-166-DAYS-OLD` is real but it is the least of the three:
a retrain clears the age limit and fails the base-rate gate, which is why the owner
decision was to keep the 30-day block rather than raise it.

## What "using all three together" means operationally

- **Serving** returns `ineligible`/`fallback` with no probability. It does not
  substitute a different artifact, because a silent model substitution would hide
  claim 1.
- **Gate D stays red.** It fails on the Sharpe quarantine and on trade evidence
  being derived from OOS probabilities rather than realised trades.
- **Gate M stays red.** It fails on negative lift and on prediction health.
- **Paper evidence** accumulates against `xgb_horizon5_fs2` at its measured
  82 trades / 0.5976 win rate, which is a real result and explicitly *not* a claim of
  edge (`EVIDENCE-BAR-UNREACHABLE-ON-COMMITTED-DATA`).
- **No promotion.** Gate D, Gate M, the Sharpe gate and the staleness block all
  refuse independently. Removing any one of them changes nothing about the verdict,
  which is the property a gate set should have.
- **The forward path is a different input set**, not a different model: funding,
  positioning and venue flow are what could carry signal that daily OHLC alone does
  not. That is a research question with an unknown answer, and this document does not
  claim it would succeed.

## What this document does not claim

It does not claim the code is wrong — the refusal in claim 1 is the correct
behaviour, and the integrity gates around model loading (48 tests) all pass. It does
not claim the platform has no edge: Gate M measured the *rule baseline* at 0.595 and
2.72 Sharpe, and that is a separate question this document is not answering. It
claims exactly one thing: **the ML path, as shipped and as retrained on this feature
set, is not a candidate for a trading decision.**
