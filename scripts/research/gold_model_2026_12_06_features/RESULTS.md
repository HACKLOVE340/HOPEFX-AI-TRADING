# Results: does the feature library, cross-asset data or macro data help the gold direction model?

Study run 2026-12-06 at commit `691eeb5f2`, pre-registered in `PREREG.md` (amendments A1/A2 made
before any trial was scored). Inventory: `INVENTORY.md`. Raw rows: `results.jsonl`. Corrected
summary: `summary.json`. Runner: `run_features.py`. Ledgers (gitignored):
`data/lineage/experiments/runs_features.jsonl` (22 runs) and `runs_cumulative.jsonl` (23 + 22 = 45 runs).
**Nothing was registered, promoted, approved or activated. No gate, threshold, registry or
staleness check was changed.** Every source was cut at `< 2024-07-10`.

## 1. Verdict

**No trial passes after correction, at N = 22 or at N = 45.** One trial passes the repo's raw
rule (`L/LIB+SEL/hgb/h1`: accuracy 0.5373 vs base rate 0.5246, AUC 0.532, block-bootstrap
95% low 0.511). It fails every selection-adjusted criterion:

* Bonferroni AUC low is 0.498 at N = 22 and 0.496 at N = 45.
* Holm-adjusted p is 1.0 at both N (raw `oos_p_value_vs_majority` 0.109).
* Deflated Sharpe is 0.58 at N = 22 and 6×10⁻⁷ at N = 45 (best per-day Sharpe 0.048, annualised 0.76).

**Combining helps a little with the OHLC library at the 1-day horizon, but not enough to make a
tradeable model.** At h = 1 the library raises AUC over the 15-feature baseline by +0.031 to +0.042
(paired 95% intervals exclude 0; 9 contrasts at h1, uncorrected). The baseline itself sits at
AUC 0.49, and the improved models still do not beat always-majority once selection is corrected.
At h = 5 the library adds nothing, and in-fold selection makes it worse (−0.048 [−0.089, −0.005]).
**Cross-asset, macro, peer-strategy and everything-combined groups show no detectable gain.**

## 2. Per-trial results (OOS, purged + embargoed walk-forward, 5 folds, embargo 5)

Arm L is OANDA D1, OOS 2015-01-02..2024-07-08. Every arm-L trial is scored on the same rows
(n = 2,455 at h1, 2,451 at h5); the first fold trains on 1,240/1,236 rows from 2010.
Arm C is the committed series, OOS 2022-01-03..2024-07-08 (n = 599/595; first fold trains on 435/431 rows).

| Trial | feats | acc | base | AUC | AUC 95% low | raw rule | Bonf low N45 | ΔAUC vs G0 [95%] | Sharpe ann (2 bp) |
|---|---:|---:|---:|---:|---:|:---:|---:|---|---:|
| L/G0/hgb/h1 | 15 | 0.4982 | 0.5246 | 0.4905 | 0.4692 | fail | 0.454 | — | −0.52 |
| L/G0/hgb/h5 | 15 | 0.5067 | 0.5345 | 0.5003 | 0.4681 | fail | 0.446 | — | 0.02 |
| L/LIB/hgb/h1 | 291 | 0.5251 | 0.5246 | 0.5214 | 0.4985 | fail | 0.484 | **+0.031 [0.005, 0.054]** | 0.19 |
| L/LIB/hgb/h5 | 291 | 0.5006 | 0.5345 | 0.4968 | 0.4618 | fail | 0.439 | −0.004 [−0.040, 0.034] | 0.05 |
| L/LIB/logistic/h1 | 291 | 0.5173 | 0.5246 | 0.5247 | 0.5022 | fail (acc) | 0.486 | **+0.034 [0.007, 0.063]** | 0.12 |
| L/LIB/logistic/h5 | 291 | 0.5165 | 0.5345 | 0.5100 | 0.4784 | fail | 0.456 | +0.010 [−0.035, 0.056] | 0.10 |
| **L/LIB+SEL/hgb/h1** | 291→30 | **0.5373** | 0.5246 | **0.5321** | **0.5109** | **pass** | 0.496 | **+0.042 [0.014, 0.067]** | 0.76 |
| L/LIB+SEL/hgb/h5 | 291→30 | 0.4708 | 0.5345 | 0.4525 | 0.4191 | fail | 0.395 | **−0.048 [−0.089, −0.005]** | −0.22 |
| L/G0+XA/hgb/h1 | 33 | 0.5079 | 0.5246 | 0.5099 | 0.4875 | fail | 0.472 | +0.019 [−0.003, 0.039] | −0.36 |
| L/G0+XA/hgb/h5 | 33 | 0.4888 | 0.5345 | 0.5058 | 0.4734 | fail | 0.450 | +0.006 [−0.031, 0.040] | −0.35 |
| L/G0+MAC/hgb/h1 | 30 | 0.4929 | 0.5246 | 0.4947 | 0.4730 | fail | 0.457 | +0.004 [−0.018, 0.028] | −0.84 |
| L/G0+MAC/hgb/h5 | 30 | 0.4835 | 0.5345 | 0.4942 | 0.4604 | fail | 0.436 | −0.006 [−0.045, 0.029] | −0.36 |
| L/G0+XA+MAC/hgb/h1 | 48 | 0.5006 | 0.5246 | 0.5013 | 0.4781 | fail | 0.463 | +0.011 [−0.015, 0.033] | −0.42 |
| L/G0+XA+MAC/hgb/h5 | 48 | 0.4994 | 0.5345 | 0.5083 | 0.4722 | fail | 0.452 | +0.008 [−0.033, 0.049] | −0.27 |
| L/G0+PEER/hgb/h1 | 26 | 0.5010 | 0.5246 | 0.4948 | 0.4731 | fail | 0.456 | +0.004 [−0.008, 0.017] | −0.32 |
| L/G0+PEER/hgb/h5 | 26 | 0.5120 | 0.5345 | 0.4959 | 0.4651 | fail | 0.443 | −0.004 [−0.014, 0.005] | 0.17 |
| L/ALL+SEL/hgb/h1 | 335→30 | 0.5149 | 0.5246 | 0.5175 | 0.4935 | fail | 0.480 | +0.027 [−0.001, 0.053] | 0.12 |
| L/ALL+SEL/hgb/h5 | 335→30 | 0.4871 | 0.5345 | 0.4859 | 0.4489 | fail | 0.427 | −0.014 [−0.057, 0.028] | −0.22 |
| C/G0/hgb/h1 | 15 | 0.5326 | 0.5309 | 0.5247 | 0.4741 | fail | 0.445 | — | 0.06 |
| C/G0/hgb/h5 | 15 | 0.5176 | 0.5429 | 0.5093 | 0.4417 | fail | 0.395 | — | −0.25 |
| C/G0+XA+MAC/hgb/h1 | 48 | 0.5292 | 0.5309 | 0.5076 | 0.4591 | fail | 0.431 | −0.017 [−0.075, 0.039] | 0.41 |
| C/G0+XA+MAC/hgb/h5 | 48 | 0.4739 | 0.5429 | 0.4760 | 0.4014 | fail | 0.355 | −0.033 [−0.106, 0.040] | −0.51 |

Selection-adjusted criteria:
* **Holm** p is 1.0 for every trial, at both N.
* **Deflated Sharpe** of the best trial is 0.584 at N = 22 and 6.2×10⁻⁷ at N = 45. At N = 45 the
  cross-trial Sharpe variance includes the previous study's 23 runs, which were more dispersed
  (variance 0.0043 vs 0.0005).
* **Passes after correction: 0 of 22**, at both N.

Feature counts:
* LIB has 291 columns after excluding the 8 leaky MTF-5 columns and duplicates. 13 extended columns
  are constant without macro data and are dropped inside each fold.
* The XA and MAC groups have an exogenous NaN share of 0.6% and 1.4% on OOS rows.

## 3. Per group, against the gold-only baseline

| Group | Effective OOS obs (arm L / arm C) | Effect on AUC vs G0 (h1 / h5) | Reading |
|---|---|---|---|
| LIB (causal OHLC library, 291) | 2,455 / — | +0.031 / −0.004 (hgb); +0.034 / +0.010 (logistic) | Small lift at h1; nothing at h5. Not enough to beat the base rate after correction. |
| LIB + in-fold MI selection (k = 30) | 2,455 / — | +0.042 / −0.048 | Best h1 trial (raw pass); the h5 result is significantly worse. Selection is unstable across horizons, which is consistent with noise-fitting. |
| XA (cross-asset, 18) | 2,455 / — | +0.019 [−0.003, 0.039] / +0.006 | Not detected. |
| MAC (FRED macro, 16) | 2,455 / — | +0.004 / −0.006 | Not detected. |
| XA + MAC | 2,455 / 599 | +0.011 / +0.008 (L); −0.017 / −0.033 (C) | Not detected in either arm. |
| PEER (11 strategy P(up)) | 2,455 / — | +0.004 / −0.004 | Not detected. Only about **7 live inputs**: Pullback, MovingAverageCrossover and ITS8OS never take a view (always HOLD, so they are dropped as constant in-fold), and SMCICT has a view on 2% of bars. **ITS8OS errors on every bar** ("Error analyzing kill zones / Silver Bullet: 'str' object has no attribute 'time'") because `scripts/measure_component_skill.py::_series_for` passes `timestamp` as an ISO string (`ts.isoformat()`, `:246`). That is a defect in the **helper**, so the committed component-skill ledger's ITS8OS measurement has it too (reported, not fixed). |
| ALL + selection | 2,455 / — | +0.027 [−0.001, 0.053] / −0.014 | Not better than LIB + selection. Adding exogenous and peer columns diluted the selection. |

## 4. Power: what a null means here

Effective observations are 2,455 (h1) / 2,451 (h5) OOS rows for every arm-L group, and 599 / 595
for arm C. Exogenous NaNs were kept, so no group changes the row set. h5 labels overlap: about
n/5 ≈ 490 (L) and ≈ 120 (C) of them are independent. The block bootstrap uses block = 5 for this
reason.

Measured AUC standard errors are 0.011–0.012 in arm L (n ≈ 2,450) and about 0.024 in arm C (n ≈ 600),
which matches the pre-registered minimum detectable effect. In arm L the raw rule detects AUC ≳ 0.524,
but the Bonferroni bound at N = 45 needs AUC ≳ 0.54. In arm C those are ≳ 0.547 and ≳ 0.578.

A plausible true effect of daily macro or cross-asset inputs on next-day gold direction is
AUC 0.51–0.53. So:
* **Arm C (2022–2024, n ≈ 600) cannot detect such an effect at all.** Its XA+MAC null means
  "not measurable", not "no effect".
* **Arm L can detect about 0.53 only before correction.** The XA and MAC nulls in arm L rule out
  effects of about +0.04 AUC or more over the baseline: the paired upper bounds are 0.039 (XA h1)
  and 0.028 (MAC h1). They **do not rule out** a +0.01–0.02 effect, which is what the point
  estimates show.

## 5. Disclosures

* **A1 / A2:** see PREREG; both were made before scoring.
* **First run aborted.** The first `trained` run crashed after scoring 2 trials (L/G0 h1, h5) and
  failing 2 more, because the paired-contrast code called the batched `ml.oos_skill._rank_auc` with
  1-D arrays. The two G0 metrics (AUC 0.4905 and 0.5003) were therefore seen once. No decision
  depended on them. The results file, both ledgers and the prediction cache were deleted, the code
  was fixed (vectorised, same resampling design), and all 22 trials were re-run from scratch. The
  re-run reproduced the G0 numbers exactly. The ledgers hold 22 runs (this study) and 45 runs
  (cumulative); nothing is counted twice.
* **Information sets.**
  * H.10 FX and DTWEXBGS are published weekly, so their t−1 values are market-observable but not
    officially published by then.
  * CPI availability is month end + 20 days, used from the next day (no release-date table).
  * The silver, BTC and OANDA licences are NEEDS REVIEW: research only.
* **Network use.** The bunqi/OANDA XAUUSD dataset was re-fetched from Hugging Face at the
  previous study's pinned revision `aeec698e…` (a source already validated). FRED files were
  supplied by the coordinator under the owner's approval. No other source was opened.

## 6. Cross-sectional `correlation_score` vs other assets as predictors (written answer, no new runs)

`ml/multisymbol_adaptive.py:106-112` computes `correlation_score` as a **cross-sectional,
same-timestamp** statistic: it measures how tightly the basket of symbols moves together at bar t.
It is then used as a **regime state** for a pooled model that predicts each symbol's own direction.

It asks "is the market in a high-co-movement regime?". It does not ask "does asset X's past move
tell me gold's next move?". In MASTER_OUTSTANDING (~l.436–476) the pooled model scored 0.5081
against majority 0.5214 (and 0.5480 always-up in the asymmetric-objective comparison).

This study's XA group is a **time-series, lagged, gold-specific** design:
* returns of the dollar proxy, silver and BTC dated strictly before gold's bar;
* the rolling correlation of gold's own past returns with each;
* the change in that correlation.

These are directional lead-lag predictors of gold, aligned point-in-time.

The two are different hypotheses: a regime feature versus a predictor. One failing says little
about the other. Two facts still hold:
* The pooled multisymbol result mixed instruments, so a per-symbol effect could be diluted.
* Here, with gold alone and lagged inputs, XA adds +0.019 AUC at h1 at best (interval spans 0) and
  does not lift accuracy over the base rate.

## 7. Recommended wiring change (not made)

1. **Give `ml/trainers/direction.py` an optional feature-set parameter**, for example
   `feature_set="core15" | "lib_causal"`, which calls `build_extended_features` +
   `build_mtf_features` with the MTF-5 block excluded. Keep `core15` the default. Wire nothing to
   production until a library-backed candidate passes the selection-adjusted gate on a fresh window.
2. **Fix the leak at its source before any reuse:**
   * `ml/mtf_features.py:318` (`rank(pct=True)` should be an expanding or rolling rank).
   * The same-day, zero-filled macro joins at `ml/advanced_features.py:375` and
     `ml/macro_features.py:291` should be a t−1 as-of join with NaN for missing.
   * Add a prefix-truncation test to CI for every builder: a static look-ahead rule cannot find
     these leaks.
3. **Do not add cross-asset, macro or peer inputs to a production model on this evidence.** They
   are not detected at this power. If they are pursued, it should be with intraday or longer
   history, not more trials on this window: every new trial raises N, and the deflated Sharpe at
   N = 45 is already about 0.
