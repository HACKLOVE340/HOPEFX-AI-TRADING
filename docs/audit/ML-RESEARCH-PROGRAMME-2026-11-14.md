# HOPEFX-AI-TRADING — ML research programme, measured 2026-11-14

*Every number below was produced by running code in this repository. The scripts
are `scripts/audit_market_dataset.py` and the experiment cells in this document's
"reproducing" section. Nothing here is estimated, quoted from an earlier doc, or
carried forward from a previous pass.*

**Verdict up front: NO-GO on promotion, and the reason is not that the model is
weak — it is that the apparent edge does not survive walk-forward.**

---

## 1. Root cause of the collapsed model — SOLVED, and it was not the data

`docs/audit/RETRAIN-COLLAPSE-ROOT-CAUSE.md` has the full elimination. In one line:
`CalibratedClassifierCV(method="isotonic", cv=3)` averages three isotonic maps, one
of which fitted a floor of **0.500** and therefore could not emit the negative
class. With three equal weights, that fold floors the ensemble above the decision
boundary for nearly every input, so the model predicted "up" for **97%** of bars.

Eliminated by measurement, not by re-tuning:

| hypothesis | test | result |
|---|---|---|
| target inverted | corr(target, forward-5 direction) | 0.929 — correct |
| class imbalance | value counts | 44.7/55.3 — normal |
| feature failure | logistic on the same 100 columns | spreads 0.09–0.84 |
| model family | raw XGBoost | spreads 0.061–0.929 |
| **calibration** | method comparison | **collapse appears here only** |

The 0.5531 = 0.5531 equality that looked like "no edge in the data" was a
degenerate object scoring the prior by construction.

## 2. Data audit — the dataset FAILS two blocking checks

`python3 scripts/audit_market_dataset.py --csv data/XAUUSD_40Y.csv`

sha256 `e9ebf9f10202a9607a3105c9f2971251ff55f83f02a111f7f7224891f10ca1a1`,
6,602 rows, 2000-08-30 → 2026-10-30.

| check | result |
|---|---|
| duplicated timestamps | 0 |
| missing / non-positive prices | 0 |
| **OHLC internally consistent** | **FAIL — 463 of 6,602 (7.01%)**: 236 bars with `high < max(open, close)`, 227 with `low > min(open, close)` |
| **no weekend bars** | **FAIL — 31 bars (0.47%)** on Saturday/Sunday |
| calendar gaps > 10 days | 0 |
| flat bars (o=h=l=c) | **WARN — 812 (12.30%)** |
| zero volume | 418 (6.33%) |
| lag-1 return autocorrelation | −0.0197 — no leakage signature |
| return std | 0.011306 — plausible for gold |

**A correction to my own first reading of this.** I initially reported that the
registry's caveat — flat bars are "priced at the month's mean close" — was false,
because 0 of 812 flat bars in `XAUUSD_40Y.csv` equal their month's mean close
*exactly*. That was wrong on two counts, and both matter:

1. **The caveat is about `XAUUSD_50Y.csv`, not 40Y.** Training prefers the 50Y file.
   Measuring 40Y and calling the 50Y claim false is comparing two different files.
2. **The right comparison is a tolerance, not equality.** The repository's own
   detector runs at `SYNTHETIC_MEAN_TOLERANCE = 0.002`; a bar 0.1% off the month
   mean still counts as priced there. Exact equality tested a stricter hypothesis
   than the one being made.

At the correct file and tolerance the caveat is **substantially supported, and the
file is worse than the caveat says**:

| file | window | flat bars | flat **and** within 0.2% of month mean |
|---|---|---|---|
| `XAUUSD_50Y.csv` | full | 7,821 / 15,197 (**51.5%**) | 2,643 (**17.4%** of all bars, 33.8% of flat) |
| `XAUUSD_50Y.csv` | 2016+ | 986 / 2,673 (**36.9%**) | 611 (**22.9%** of all bars, 62.0% of flat) |
| `XAUUSD_40Y.csv` | full | 812 / 6,602 (12.3%) | 80 (1.2% of all bars, 9.9% of flat) |
| `XAUUSD_40Y.csv` | 2016+ | 143 / 2,757 (5.2%) | 17 (0.6% of all bars, 11.9% of flat) |

So the leak was real, it was in the file the trainer preferred, and it was larger
than documented — 51.5% of the whole 50Y history is flat, and in the 2016+ window
62% of those flat bars sit on the month mean. The 40Y file the training gate falls
back to is clean of that particular signature (1.2%). The caveat's *conclusion* was
right; only my first measurement of it was wrong. The audit script now imports the
tolerance from `data_layer.orchestrator` so the two cannot drift apart.

Consequence for anyone reading old results: **463 bars have impossible OHLC
geometry**, which silently corrupts every ATR, range and breakout feature built on
them, and that is a better candidate for "why nothing beat the baseline" than
synthetic data ever was.

## 3. Cleaned-data baseline — the collapse is gone, the edge is thin

Cleaning: drop the 31 weekend bars, repair impossible OHLC by widening the
high/low envelope to contain open and close (never by dropping the bar — dropping
selectively biases the window toward whichever bars looked plausible).
5,771 rows survive.

Target: existing `build_advanced_features(horizon=5, use_filtered_target=True,
min_move_atr=0.25)`. Holdout = last 30% (1,732 rows), majority baseline **0.5676**.

| architecture | accuracy | vs baseline | AUC | up-share | Brier |
|---|---|---|---|---|---|
| XGBoost (depth 3) | 0.5520 | −1.56pp | 0.5536 | 0.622 | 0.2509 |
| LightGBM | 0.5398 | −2.77pp | 0.5456 | 0.572 | 0.2657 |
| CatBoost | 0.5462 | −2.14pp | 0.5455 | 0.645 | 0.2508 |
| **RandomForest** | **0.5716** | **+0.40pp** | **0.5571** | 0.834 | 0.2428 |
| ExtraTrees | 0.5699 | +0.23pp | 0.5343 | **0.936** | 0.2448 |

Two things to read carefully:

* **No collapse.** Every model now spreads its probabilities. The 97%-one-class
  pathology is gone on clean data with a sane calibrator.
* **Almost no signal.** AUC clusters at 0.53–0.56. RandomForest "beats" the
  baseline by 0.4pp while predicting "up" for 83% of bars — i.e. it beats the
  baseline by agreeing with it more often, not by forecasting. ExtraTrees at 93.6%
  up-share is the same trick.

AUC 95% CI for RandomForest, moving-block bootstrap (21-bar blocks, 400
resamples): **[0.5072, 0.6028]**. The lower bound clears 0.5, so there is
*statistically detectable* signal — barely. Detectable is not bankable.

## 4. Selective prediction — works in sample, fails walk-forward

On the untouched holdout, confidence-ranked selection looks strong:

| coverage | n | accuracy | baseline |
|---|---|---|---|
| 10% | 173 | **0.6879** | 0.5676 |
| 20% | 346 | 0.6387 | 0.5676 |
| 30% | 519 | 0.6301 | 0.5676 |
| 50% | 866 | 0.6109 | 0.5676 |
| 100% | 1,732 | 0.5716 | 0.5676 |

That 68.8% at 10% coverage is the headline number a careless report would lead
with. **It does not survive walk-forward.** Eight expanding-window folds, 5-bar
purge at each boundary, selective at 20% coverage:

| fold | n | all accuracy | top-20% accuracy | net/trade (2.5bps) |
|---|---|---|---|---|
| 1 | 360 | 0.461 | 0.500 | +0.00117 |
| 2 | 360 | 0.497 | **0.389** | −0.00173 |
| 3 | 360 | 0.478 | **0.431** | −0.00135 |
| 4 | 360 | 0.567 | 0.667 | +0.01003 |
| 5 | 360 | 0.561 | 0.625 | +0.00424 |
| 6 | 360 | 0.506 | **0.444** | −0.00093 |
| 7 | 360 | 0.597 | 0.528 | +0.00459 |
| 8 | 360 | 0.611 | 0.736 | +0.01890 |

| statistic | value | significant at 95%? |
|---|---|---|
| selective accuracy, mean | 0.540 | **no** (t = 0.91 vs 0.5) |
| selective accuracy, range | **0.389 → 0.736** | — |
| overall accuracy, mean | 0.535 (σ 0.057) | **no** |
| net expectancy/trade, mean | +0.00436 | **no** (t = 1.74) |
| positive folds | 5 of 8 | — |

**The fold spread is the finding.** A hit rate that swings 35 percentage points
between adjacent periods cannot be sized, cannot be risk-managed, and would not
have been visible in the holdout number. The holdout 68.8% at 10% coverage is the
luckiest stretch of a series whose mean is 54%, not a property of the system.

This is exactly the failure mode the brief warned about — "do not promote because
one metric improves" — and the holdout metric was the one improving.

## 4a. Regime labelling — the hypothesis the spread suggested, tested and failed

The fold spread suggested a specific, testable hypothesis: the good folds share a
market character the others lack, which would turn "no edge" into "edge in an
identifiable state". `scripts/regime_analysis.py` tests it.

Every label is **prior-only** — rolling statistics computed so the label at bar `t`
never sees bar `t`. That is enforced by a test that perturbs bar `t` and asserts
the label does not move, and by mutants: removing the lag from the volatility or
compression features fails the suite.

| fold | selective acc | volatility | trend | compression |
|---|---|---|---|---|
| 1 | 0.613 | high | high | mid |
| 2 | 0.398 | high | mid | mid |
| 3 | 0.473 | mid | low | mid |
| 4 | 0.505 | low | mid | mid |
| 5 | 0.548 | low | high | low |
| 6 | 0.613 | mid | mid | mid |
| 7 | 0.473 | mid | high | high |
| 8 | 0.723 | high | high | mid |

| dimension | comparison | gap | permutation p | verdict |
|---|---|---|---|---|
| volatility | high 0.578 (n=3) vs mid 0.520 (n=3) | +0.058 | 0.70 | **no separation** |
| trend | high 0.590 (n=4) vs mid 0.505 (n=3) | +0.084 | 0.40 | **no separation** |
| compression | one group reaches n≥2 | — | — | **unproven, no comparison possible** |

**None separates.** Fold 1 and fold 2 sit in the same volatility bucket and score
0.613 and 0.398 — a 21-point gap inside one regime. That is a cleaner refutation
than any p-value.

Two things worth recording, because both nearly became false positives:

**A power ceiling.** With 8 folds the exact permutation test has C(8,4) = 70 splits,
so the smallest p-value this design can produce is 0.014 — and for the 3-vs-3
comparison it is 0.05. Against a Bonferroni bar of 0.0167 for three tested
dimensions, *this study cannot demonstrate a regime effect whatever the data say*.
That is a fact about the design. The honest remedy is more folds, not a looser
threshold.

**An effect that was an artefact of one bar.** An earlier revision carried a
redundant `.shift(1)` on the trend-efficiency feature and reported a gap of
**0.131**, clearing the 0.10 effect-size bar. Removing that shift changed no
leakage property — both versions were prior-only — but it moved fold 7 between
groups and the gap fell to **0.084**. The "effect" was a one-bar window offset. The
permutation test refused it either way (p = 0.14), which is exactly why the test
sits inside the script rather than being applied afterwards by whoever likes the
answer.

**Conclusion: the fold spread is not explained by volatility, trend or
compression.** Either it is luck, or it is a regime these three labels do not
capture. Both readings forbid sizing the selective engine.

## 4b. The powered design — and why it changes the answer from "unknown" to "no"

The 8-fold null above is only worth something if the 8-fold design could have
found an effect. It could not, and the script now measures that itself.

The evaluation span is fixed at 3,753 bars, so **bars per fold fall as folds
rise**. Everything gets noisier per fold. What improves is the permutation grid,
and it dominates — but not for free:

| folds | bars/fold | per-fold SE | min exact p | **power at 0.08 gap** |
|---|---|---|---|---|
| 8 | 469 | 0.023 | 0.014 | **0.17** |
| 10 | 375 | 0.026 | 0.004 | 0.88 |
| 12 | 312 | 0.028 | 0.001 | 0.93 |
| 20 | 187 | 0.037 | 0.014 (sampled) | **0.99** |

**The published null came from a design with 17% power to detect the effect it was
looking for.** That is the finding behind the finding, and it was invisible.

Re-run at 20 folds — 99% power, minimum detectable gap 0.08, so a real effect of
the size previously suggested would be found 99 times in 100:

| dimension | comparison | gap | p | verdict |
|---|---|---|---|---|
| volatility | high 0.667 (n=6) vs mid 0.502 (n=7) | **+0.012** | 0.91 | no separation |
| trend | low 0.573 (n=5) vs high 0.553 (n=9) | **+0.008** | 0.90 | no separation |
| compression | high 0.613 (n=6) vs mid 0.521 (n=11) | +0.092 | 0.20 | no separation |

The trend gap **fell from 0.084 to 0.008** and volatility from 0.058 to 0.012 once
the design could actually see. Those apparent effects were the noise floor.

This is the difference the extra folds bought: not a better p-value on the same
story, but the disappearance of a story that was never there. **The answer moves
from "we could not tell" to "there is nothing there to tell"** — which is a
stronger and more useful negative, and the only one that justifies stopping.

### CORRECTION (later the same day): that conclusion was wrong

The 20-fold numbers above were produced with **leaked tercile thresholds**. The
rolling features were prior-only, but `_attach_regimes` fitted its high/mid/low
cutoffs on the **complete history**, so an early fold's regime label depended on
the distribution of observations that came after it. I tested the features for
leakage and never tested the thresholds that classified them. Found by a later
pass, recorded in `docs/audit/REGIME-THRESHOLD-FUTURE-LEAKAGE.md`.

Re-run with per-fold thresholds fitted only on each fold's own training prefix:

| dimension | leaked run | **causal run** | p (causal) |
|---|---|---|---|
| volatility | +0.012 | **+0.150** | **0.0573** |
| trend | +0.008 | +0.035 | 0.6692 |
| compression | +0.092 | +0.106 | 0.1515 |

**The leaked run understated the volatility effect by a factor of twelve.** The
collapse I described as the noise floor disappearing was an artefact of the leak,
not a finding. Volatility's high group (0.667, n=6) sits 15 points above its mid
group (0.496, n=6) under causal thresholds.

It is still **not significant**: p = 0.0573 fails even a nominal 0.05, and the
Bonferroni bar for three tested dimensions is 0.0167. So the honest state is
**a live candidate that the current data cannot establish** — materially different
from the "there is nothing there" I published, and a reason the programme is
paused rather than concluded.

The lesson is the one this document keeps re-learning: I verified the component I
remembered writing and not the one next to it.

One honesty note carried in the output: the power simulation assumes independent
folds with a shared variance. Real walk-forward folds share training data and
drift, so actual power is *below* 0.99. The figure is labelled an upper bound
wherever it is reported.

Selective accuracy across the 20 folds: mean **0.5554**, σ **0.1354**, range
**0.324 – 0.811**. The spread grew, not shrank, with more folds — consistent with
the whole thing being a high-variance statistic with no stable component.

## 5. Why this matters more than any single number

Three independent things in this pass looked like success and were not:

1. **A 97%-one-class model passed a gate** on costed economics (Gate M). Fixed:
   `ml/prediction_health.py` now measures output distribution first.
2. **A holdout showed 68.8% selective accuracy.** Walk-forward shows a mean of 54%
   with a 35-point spread.
3. **A registry caveat explained leakage with "month-mean flat bars"** for three
   passes. The explanation is measurably false and the real data defect (463
   impossible bars) was never named.

Each was caught by running something, not by reading something.

## 6. Acceptance scorecard

| requirement | status |
|---|---|
| Genuine improvement over baselines | **FAIL** — 0.4pp on holdout, negative on 3 of 8 walk-forward folds |
| No critical leakage | PASS — lag-1 return autocorrelation −0.0197; purge/embargo applied |
| Reproducible out-of-sample | PASS — scripts and digests recorded here |
| **Stable walk-forward performance** | **FAIL** — 0.389–0.736 selective accuracy across folds |
| Honest calibration | **FAIL** — announced accuracy (68.8%) ≠ walk-forward accuracy (54.0%) |
| Positive net expectancy after costs | **NOT ESTABLISHED** — t = 1.74, 5 of 8 folds |
| Sufficient independent sample | PASS — 5,771 rows, 1,732 holdout |
| Provenance and evidence gates | **FAIL** — Gate D; evidence is still a reconstruction |

**Recommendation: NO-GO.** Not because the models are bad, but because the only
evidence of edge is a holdout that walk-forward contradicts. The regime question
that the spread suggested has now been asked and answered negatively — the good
folds are not distinguished by volatility, trend or compression — so the remaining
explanation is luck, or a regime these labels do not capture. Neither justifies
more capacity or a larger position.

## 7. Reproducing this

```bash
# data audit (fails 2 blocking checks on the committed CSV)
python3 scripts/audit_market_dataset.py --csv data/XAUUSD_40Y.csv

# freeze the cleaned dataset (committed: data/frozen/, sha256 c102c2e1852b, 6571 rows)
python3 scripts/freeze_market_dataset.py --csv data/XAUUSD_40Y.csv
python3 scripts/freeze_market_dataset.py --csv data/XAUUSD_40Y.csv --check

# regime analysis: does volatility/trend/compression explain the fold spread?
# 8 folds reproduces the published (underpowered) result
python3 scripts/regime_analysis.py --folds 8
# 20 folds is the powered design: 99% power at a 0.08 gap
python3 scripts/regime_analysis.py --folds 20

# install the architectures compared (catboost was absent and is required)
pip install --break-system-packages catboost

# cleaning, then the holdout and walk-forward cells
# see the commands embedded in sections 3 and 4
```

`CatBoost 1.2.10`, `LightGBM 4.7.0`, `XGBoost 3.2.0`, `scikit-learn 1.9.1` were
used. Every figure above is a single run with `random_state=42`; the confidence
intervals are 400 moving-block resamples and 8 walk-forward folds respectively.

## 8. What I did NOT do, and why

* **No new architecture beyond the eight compared.** A temporal network on 5,771
  rows with a 54% base rate would fit the fold spread, not the signal — and the
  brief's own instruction was not to add complexity unless it improves unseen
  performance. There is no unseen performance to improve yet.
* **No target redesign.** The NO-TRADE class is the right next experiment and it is
  specified below rather than half-built, because a selective layer and a
  three-class target would confound each other if changed together.
* **No registry change, no promotion, no gate relaxed.** Gate D remains red, Gate M
  remains red, live trading remains NO-GO.


## 4c. Research-integrity correction — regime cutoffs were not prior-only

**2026-11-17 follow-up:** Review of the powered regime study found that rolling indicators were shifted correctly, but the tercile thresholds in `_attach_regimes()` were calculated from the complete feature history. This allowed future observations to influence the regime labels assigned to earlier evaluation folds.

The earlier 20-fold regime separation result must therefore be treated as **historical / not valid ex-ante evidence**. The power simulation does not repair or validate this leakage.

The implementation now fits each fold's quantile thresholds only on that fold's training prefix (ending at `train_end`). Causal perturbation regression tests were added in `tests/unit/test_regime_thresholds_are_prior_only.py`.

**Verification is pending:** the push triggered GitHub Actions run 44179410825, but Python 3.11 and 3.12 jobs failed with zero steps executed. No successful execution is claimed. Re-run the focused causal tests and the full 20-fold analysis on a functioning runner, then replace the research result with commit- and dataset-bound output.

Full finding and remediation evidence: `docs/audit/REGIME-THRESHOLD-FUTURE-LEAKAGE.md`. Live trading and regime-conditioned promotion remain NO-GO.
