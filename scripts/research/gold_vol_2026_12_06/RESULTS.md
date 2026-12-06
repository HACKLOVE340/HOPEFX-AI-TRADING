# RESULTS: gold (XAUUSD) volatility forecasting, 2026-12-06

Research only: nothing was registered, approved, promoted or activated, nothing was written to
`ml/saved_models` or a registry, and no gate or threshold was changed. Both datasets: licence **NEEDS REVIEW**.
**The sealed window (from 2024-07-10) was not opened.** Every number is out-of-sample on
2015-01-02..2024-07-09 (purged expanding walk-forward, embargo 5). Pre-registration: `PREREG.md`,
sha256 `31e925a19c0d42a399bbbc0a79fe3a82025f22365bbcf3534df1c31f52d8b123`, recorded before any candidate
was scored (`PREREG.sha256`, 2026-12-06T16:20:25Z). Machine-readable: `summary.json`, `results.jsonl`.

## 1. Verdict (corrected)

* **T10 (added by `PREREG_ADDENDUM_T10.md`, family now 10): daily-bar volatility targeting with 2 bp
  costs FAILS its pre-registered rule.** The risk test passes (vol-of-vol, Holm p = 0.015 at m = 10), and so does
  ES97.5 (2.28% vs 2.42%). But the exposure-matched net max drawdown is **27.2% vs 26.5% unsized**, which is worse,
  so the switch `RISK_VOL_TARGETING_ENABLED` stays OFF. See section 11.

* **No forecasting trial passes.** TTM r2.1 (zero-shot or fine-tuned), the TTM + Log-HAR combination,
  Log-HAR-RS and Log-HAR-CJ all fail to beat Log-HAR on gold after Holm correction (family of 9).
* **TTM did not beat Log-HAR on gold at any horizon.** Point estimates are negative at h=1, 5 and 22,
  and clearly worse at h=22 (-13.8%). At h=1 and h=5 the CIs are wide enough that the published
  1.3-1.8% gain can be **neither confirmed nor ruled out** (zero-shot h=1: ex-post power 26-40% as a
  single test, section 2).
* The **equal-weight TTM + Log-HAR** combination gave **+1.1%** QLIKE at h=1 (95% CI -0.2% to +2.4%,
  raw p = 0.048, Holm p = 0.38). Its sign and size match the published finding, but it is not significant.
  It is also a pre-seal TTM result, so it is "possibly contaminated" and could not decide anything even if it were significant.
* **One trial passes: T08, volatility-targeted sizing (experiment 3).** Holm p = 2e-7, and the study DSR
  is 0.998 (best of 9 = T08). This is a **risk-measurement** result, mostly mechanical: dividing positions by a
  skilful variance forecast stabilises realised volatility. It is not a forecasting or return edge.
  If only the seven forecasting trials are counted, the DSR is 0.23 (descriptive).
* **Adaptive conformal VaR (T09) did not help**: the static conformal VaR on Log-HAR was already
  calibrated (5.01% hits at 5%, 0.98% at 1%), and ACI had slightly worse pinball loss.

## 2. Power (step 1, before pre-registration; `power.json`)

Burn-in 2010-2014 (never out-of-sample), baseline-vs-baseline differentials only. Minimum detectable
relative QLIKE gain over Log-HAR at 80% power, one-sided 5%, n ~ 2,450:

| h | best case (as close to Log-HAR as level-HAR), single test | same, family of 9 | less similar competitor (EWMA-like), family of 9 |
|---|---|---|---|
| 1 | 4.0% | 5.5% | 11.6% |
| 5 | 5.1% | 6.9% | 16.9% |
| 22 | 7.1% | 9.6% | 86% |

Power to detect the published 1.3-1.8% on gold alone: **20-30%** for a single test at h=1 in the best
case and **4-8%** in the family of 9. The published effect is a loss ratio pooled over 50 assets; for one
asset with about 2,450 daily origins it is **undetectable**. The family was therefore shrunk from 12 to 9.

**Ex-post correction (added after the trials; `summary.json` `ex_post_power`).** The bracket above was
right for the TTM-only trials but **too pessimistic for candidates that track Log-HAR closely**. From each
trial's own standard error (half-width of its DM CI / t quantile), the MDE at 80% power and the power to
detect a 1.3% / 1.8% gain:

| trial | se of rel. gain | MDE single | MDE family of 9 | power 1.3% / 1.8%, single | power 1.3% / 1.8%, family |
|---|---|---|---|---|---|
| T01 TTM-ZS h=1 | 1.3% | 3.2% | 4.4% | 26% / 40% | 6% / 13% |
| T02 TTM-ZS h=5 | 3.3% | 8.2% | 11.1% | 11% / 14% | 2% / 2% |
| T03 TTM-ZS h=22 | 12.2% | 30% | 41% | 6% / 7% | 1% / 1% |
| T04 EW TTM+Log-HAR h=1 | 0.66% | 1.6% | 2.2% | **63% / 86%** | **29% / 58%** |
| T05 TTM-FT h=1 | 1.3% | 3.4% | 4.6% | 25% / 38% | 6% / 11% |
| T06 Log-HAR-RS h=1 | 0.34% | 0.9% | 1.2% | 98% / 100% | 89% / 100% |
| T07 Log-HAR-CJ h=1 | 0.8% | 2.0% | 2.7% | 49% / 72% | 18% / 38% |

So the published-size effect was **not** undetectable for the combination (T04) or for Log-HAR-RS (T06):
T04's +1.1% is a fair but under-powered test in the family of 9 (about 40% power at 1.5%), and T06
effectively rules out a 1.3% gain for RS. Pre-stated numbers are kept unchanged above.

## 3. Trials (OOS 2015-01-02..2024-07-09; d > 0 = candidate better)

Relative gain = mean(QLIKE Log-HAR - QLIKE candidate) / mean QLIKE Log-HAR. CIs: DM / Newey-West
(HLN-adjusted). The bootstrap column is the moving-block bootstrap (block 22, 2,000 draws) 95% CI of the
absolute mean difference.

| ID | Candidate vs Log-HAR | h | n | QLIKE rel. gain [95% CI] | DM t | p (1-sided) | Holm p | MSE-log rel. gain [95% CI] | bootstrap CI (abs.) | pass |
|---|---|---|---|---|---|---|---|---|---|---|
| T01 | TTM r2.1 zero-shot | 1 | 2,454 | -0.17% [-2.69, +2.36] | -0.13 | 0.551 | 1.00 | -0.74% [-2.69, +1.20] | [-0.0036, +0.0037] | no |
| T02 | TTM r2.1 zero-shot | 5 | 2,450 | -2.79% [-9.23, +3.65] | -0.85 | 0.802 | 1.00 | -2.66% [-9.11, +3.78] | [-0.0108, +0.0042] | no |
| T03 | TTM r2.1 zero-shot | 22 | 2,433 | -13.8% [-37.7, +10.0] | -1.14 | 0.872 | 1.00 | -13.2% [-34.0, +7.6] | [-0.0468, +0.0058] | no |
| T04 | equal weight TTM-ZS + Log-HAR | 1 | 2,454 | **+1.10%** [-0.19, +2.38] | 1.67 | 0.048 | 0.38 | +0.99% [-0.10, +2.07] (p 0.037) | [-0.0001, +0.0037] | no |
| T05 | TTM r2.1 fine-tuned (head, per year) | 1 | 2,454 | -0.30% [-2.95, +2.34] | -0.22 | 0.589 | 1.00 | -0.69% [-2.64, +1.25] | [-0.0042, +0.0037] | no |
| T06 | Log-HAR-RS (semivariances) | 1 | 2,454 | -0.24% [-0.92, +0.43] | -0.70 | 0.759 | 1.00 | -0.39% [-0.86, +0.08] | [-0.0013, +0.0007] | no |
| T07 | Log-HAR-CJ (BPV jumps) | 1 | 2,454 | -0.14% [-1.73, +1.44] | -0.17 | 0.569 | 1.00 | +0.17% [-1.20, +1.53] | [-0.0028, +0.0026] | no |
| T08 | vol-targeted sizing (Log-HAR h=1) vs unscaled | 1 | 116 blocks | see section 4 | 5.84 | 2.5e-8 | 2.2e-7 | | | **yes** |
| T09 | ACI vs static conformal VaR 5% (Log-HAR) | 1 | 2,454 | pinball -9.4e-6 [-1.8e-5, -4e-7] (ACI worse) | -2.05 | 0.980 | 1.00 | | | no |

Every TTM row is **possibly contaminated** (pretraining cutoff undocumented), so none of them can be deciding evidence.

Read-outs:
* The HAR refinements are tightly estimated: Log-HAR-RS cannot add more than about 0.4% QLIKE at h=1
  (CI upper bound), and the semivariance and jump decompositions add nothing on gold at 5-minute sampling.
* TTM zero-shot at h=1 is statistically indistinguishable from Log-HAR, and the CI excludes neither
  -2.7% nor +2.4%. At h=22, zero-shot TTM is much worse on average (QLIKE 0.130 vs 0.114).
* Fine-tuning the head per year did not help (T05 vs T01).

### OOS loss table (common sample, all models; baselines not tested)

| model | QLIKE h=1 | h=5 | h=22 | MSE-log h=1 | h=5 | h=22 |
|---|---|---|---|---|---|---|
| HAR (levels) | 0.1507 | 0.1035 | 0.1150 | 0.293 | 0.200 | 0.210 |
| **Log-HAR** | **0.1478** | **0.0985** | **0.1141** | 0.244 | 0.161 | 0.171 |
| Log-HAR-RS | 0.1482 | 0.0985 | 0.1138 | 0.245 | 0.161 | 0.170 |
| Log-HAR-CJ | 0.1480 | 0.0980 | 0.1141 | 0.243 | 0.162 | 0.174 |
| EWMA 0.94 (daily r^2) | 0.1904 | 0.1421 | 0.1811 | 0.308 | 0.215 | 0.242 |
| TTM zero-shot | 0.1481 | 0.1012 | 0.1298 | 0.245 | 0.165 | 0.193 |
| TTM fine-tuned | 0.1483 | 0.1018 | 0.1323 | 0.245 | 0.168 | 0.198 |
| EW TTM + Log-HAR | 0.1462 | 0.0977 | 0.1171 | 0.241 | 0.157 | 0.167 |

Intraday RV-based HAR models beat the daily-return EWMA by 22-37% QLIKE (descriptive). The EW rows
at h=5 and h=22 were dropped from the confirmatory family at pre-registration, so they are descriptive only
(as are the TTM-FT, Log-HAR-RS and Log-HAR-CJ cells at h=5/22). Those 8 extra candidate-vs-Log-HAR cells
are scored in `summary.json` `sensitivity_holm_m17`; none has raw p < 0.05 (smallest: Log-HAR-RS h=22, +0.22%,
p = 0.053), and Holm over all 17 leaves T08 passing (p ~ 0) and T04 failing (Holm p 0.76).

## 4. Experiment 3: volatility-targeted sizing (T08)

Rule: w_t = sigma*/sqrt(F_t), with F_t the Log-HAR h=1 forecast (no forecasting trial passed, so the
pre-declared fall-back applies), capped to [0, 2]. sigma* = burn-in daily vol 1.11%. Applied to the next
session's close-to-close return. Weights use information through t only.

| | unscaled | vol-targeted |
|---|---|---|
| Vol-of-vol: sd of log 21-session realised vol (116 blocks) | 0.302 | **0.171** (ratio 0.57) |
| Mean absolute deviation of log block vol from its own mean: difference [95% CI] | | **0.105 [0.069, 0.140]**, DM t 5.84 |
| Kurtosis of daily returns | 6.16 | 4.73 |
| Annualised vol (not exposure-matched) | 13.8% | 17.1% |
| Max drawdown, both rescaled ex post to the same OOS vol | 26.5% | 24.8% |
| 97.5% ES (daily), same rescaling | 2.42% | 2.32% |
| Mean weight / days at cap / mean abs. daily weight change | 1 / - / 0 | 1.35 / 2.7% / 0.087 |

The tested metric centres each series on its own mean, so the higher average exposure (mean weight 1.35,
because sigma* comes from the more volatile 2010-2014 burn-in) does not count in the rule's favour.
Drawdown and ES are compared only after exposure-matching and are descriptive (no test). **No return or
Sharpe claim is made.**

## 5. Experiment 4: adaptive conformal VaR (T09)

Base: Log-HAR h=1; standardised residuals z = r/sqrt(F); trailing 500-residual calibration window
(pseudo-OOS Log-HAR forecasts from 2012 supply the first windows); ACI gamma = 0.005.

| level | method | hit rate | Kupiec p | Christoffersen ind. p | cond. coverage p | calibrated | mean pinball |
|---|---|---|---|---|---|---|---|
| 5% | static | 5.01% | 0.98 | 0.61 | 0.88 | yes | 9.640e-4 |
| 5% | ACI | 5.01% | 0.98 | 0.33 | 0.62 | yes | 9.734e-4 |
| 1% | static | 0.98% | 0.91 | 0.49 | 0.78 | yes | 2.873e-4 |
| 1% | ACI | 0.98% | 0.91 | 0.49 | 0.78 | yes | 2.922e-4 |

The static conformal band on the Log-HAR forecast was already calibrated over 2015-2024, so ACI had
nothing to correct, and its adaptation added a little pinball loss (5%: CI of the difference excludes 0 in
ACI's disfavour, one-sided p for an ACI gain 0.98). **Calibration of the Log-HAR-based VaR is the measured
positive result here; ACI is not needed on this sample.** The regime shift ACI targets (for example after
2024-07) is in the sealed window and untested.

## 6. Multiple testing and deflated Sharpe

* Holm across all 9 trials (one-sided alpha 0.05): only T08 passes.
* Ledger: `data/lineage/experiments/runs.jsonl` (gitignored), entrypoint
  `research/gold_vol_2026_12_06/run_trials.py`, exactly 9 finished runs (copy:
  `experiment_ledger_runs.jsonl`). Each run's `sharpe` = mean/sd of its own test series, with
  `n_obs` = effective n (n x var/LRV).
* `trial_deflated_sharpe`: N = 9, best = T08 (per-observation Sharpe 0.61, n_eff 91), DSR = **0.998** > 0.95.
  This pass rests entirely on T08. Descriptive, not a criterion: with T01-T07 only, best T04 (0.037,
  n_eff 2,065) gives DSR 0.23.

## 7. No-look-ahead checks (PREREG section 8; `checks.json`)

* Prefix truncation of the M1 input at 2018-06-29 and 2021-12-31 rebuilt sessions, the coverage filter,
  every realized measure and every HAR-family forecast (4 models x 3 horizons; 878-1,803 OOS origins
  compared per cut): **identical, max difference 0**, same session set, no NaN mismatch.
* Perturbation: every M1 close after the cut multiplied by exp(N(0, 0.002)): **identical** before the cut.
* TTM zero-shot input truncated, or perturbed (+N(0, 0.5) on log RV) after the cut: forecasts for all
  1,678 / 2,582 earlier origins **identical** (max abs diff 0).

## 8. What is UNVERIFIED

* Licences and redistribution rights of both datasets (**NEEDS REVIEW**). Research only.
* TTM's pretraining corpus and cutoff (undocumented): every TTM score is possibly contaminated. Brini's
  exact checkpoint (r2.1, but which context/horizon branch) is not stated in what was read. Brini's
  gold-specific result was not extracted.
* Whether any result holds after 2024-07-09: the sealed window was not opened and no forward holdout
  exists yet. A TTM claim would need a new forward holdout declared in advance (PREREG section 6).
* The power analysis bracketed the loss-differential variance with baseline pairs from 2010-2014. It
  matched the TTM-only trials (T01, T05) but overstated the variance for close-tracking candidates
  (T04, T06, T07) by 2-5x (section 2, ex-post table).
* The fine-tuned TTM has no truncation/perturbation check of its own; it is past-only by construction
  (training windows end before each year minus 48 + 5 sessions), which was read, not executed.
* The block bootstrap was run for the forecasting trials only, not for T08 or T09.
* Quote-based data (no exchange trades); no noise-robust RV estimator; one session convention (21:00 UTC).
* T08 is a risk measurement on one asset, without costs, financing or slippage, and no claim that sizing improves returns.

## 9. Deviations from the pre-registration (all disclosed)

1. **Code ran from an uncommitted worktree** (HEAD `691eeb5f2`); the ledger records that HEAD as
   `git_commit`. The scripts in this folder are the code that ran.
2. **Added after the trials (not trials):** the `check` mode of `ttm_forecast.py` (the TTM part of
   PREREG section 8, which was declared), and the descriptive DSR over T01-T07 in `summary.json`. Neither changed any trial.
3. **The sizing/ACI forecaster selection** applied Holm with p = 1 for the not-yet-computed T08/T09
   (conservative). No forecasting trial passed under any ordering, so the declared fall-back (Log-HAR)
   was used either way.
4. **Missing minutes** per session are reported against a nominal 23 h (Tue-Fri) / 22 h (Mon) day,
   a rule defined in `validate_data.py` after pre-registration. It is descriptive and does not drive any filter.
5. MCS was not computed; Holm was the declared correction (PREREG section 4).
6. T06's and T09's effective n exceeds n (negative autocorrelation in their differentials); recorded as computed.
7. The raw OANDA 2024-07 chunk, which contains sealed rows, is on disk in the gitignored cache
   (unmodified download, to keep its hash). Every read goes through the loader that cuts at the seal.
8. **The loss table scores 8 candidate-vs-benchmark cells outside the declared family** (EW, TTM-FT,
   Log-HAR-RS, Log-HAR-CJ at h=5 and h=22), so N = 9 undercounts what was looked at. Sensitivity
   (added after the trials): Holm at m = 17 still passes T08 and still fails T04 (`sensitivity_holm_m17`).
9. **Ex-post power and `any_forecasting_trial_passes`** were added to `summary.json` after the trials;
   the `summarise` stage writes nothing to the ledger (still 9 runs).

## 10. Deviations from the brief

* **TTM-r3 was not run**, although it exists (`granite-timeseries-ttm-r3`, Apache-2.0); only r2.1 (the
  checkpoint family the cited paper used) was evaluated.
* The TTM + Log-HAR combination is confirmatory **at h=1 only**.
* **No GARCH-family baseline and no Model Confidence Set** were computed (EWMA 0.94 is the only
  return-based baseline).
* The first granite-tsfm install pulled CUDA torch wheels and briefly **filled the shared disk (ENOSPC)**;
  it was removed and replaced with CPU torch 2.11 in `.cache/ttm-venv` (1.3 GB).

## 11. T10: daily-bar volatility targeting with costs (`PREREG_ADDENDUM_T10.md`)

The addendum's sha256 is `3d163e0ea88137b07de146a0cba246a31fcf26556dab56f9d05cf2f75b244fae`, written
2026-12-06T16:42:23Z, before any T10 number was computed. It is recorded in the T10 ledger run as
`addendum_sha256`. The ledger run id is `7038839c264e4279a00ad5a622b4f276`.

### Definitions (as production must implement them)

Bars are 21:00 UTC sessions built from OANDA M1: O = first open, H = max high, L = min low, C = last close, and
C_prev = the previous session's C. The study's 3,744 cleaned sessions are used.

    v_t      = (ln O_t - ln C_prev)^2 + 0.5 (ln H_t - ln L_t)^2 - (2 ln 2 - 1)(ln C_t - ln O_t)^2 ;  v_t = max(v_t, 1e-8); gap term 0 if no previous bar
    F_t      = Log-HAR h=1 on v only (log v_t, log mean5 v, log mean22 v -> log v_{t+1}); expanding, refit every 63,
               train rows i+1+5 < block start, >= 250 rows; level = exp(mu) x Duan factor (training rows), floored at min training target
    sigma_t  = sqrt(F_t)
    target_t = median(sigma_{t-251..t})        (252 most recent forecasts, t included; walk starts 2012-01-01)
    factor_t = clip(target_t / sigma_t, 0, 2.0);  1.0 until 252 finite forecasts exist
    pos_t    = factor_t x 1, held over session t+1
    net_{t+1}= pos_t r_{t+1} - c |pos_t - pos_{t-1}|, r = ln(C/C_prev), c = 2 bp (5 bp sensitivity), cost charged in t+1

There were 0 floor hits. ln(C/C_prev) equals the study's `r_cc` exactly (max |diff| 0).

### Results (OOS 2015-01-05..2024-07-09, 2,454 origins, 116 blocks; net 2 bp unless stated)

| | unsized | sized, raw | sized, exposure-matched (k = 0.9986) |
|---|---|---|---|
| vol-of-vol (sd log 21-session vol) | 0.302 | **0.236** (ratio 0.78) | |
| block test d (abs-dev log block vol) [95% CI] | | **0.051 [0.017, 0.085]**, DM t 2.99, p 0.0017 | |
| **Holm p, m = 10** | | **0.015 (pass)** | |
| max drawdown | **26.5%** | 27.2% | **27.2% (worse: FAIL)** |
| ES97.5 (daily) | 2.42% | 2.29% | **2.28% (better)** |
| kurtosis | 6.16 | 5.53 | |
| annualised vol | 13.8% | 13.2% | 13.1% |
| net mean log return / Sharpe, annualised (descriptive) | 6.47% / 0.47 | 6.11% / 0.46 | 6.10% / 0.46 |

**T10 rule = Holm pass AND MDD no worse AND ES no worse, so T10 FAILS (on drawdown).** Gross of costs the drawdown is
already worse (26.7% vs 26.5%), so this is not a cost artefact. Under T08's vol-matching the sized MDD is 28.5% and its ES is 2.39%
(descriptive only).

The factor's mean is 1.001, with range 0.34-1.69. It hit the 2.0 cap on 0% of origins and was below 1 on 45%. Turnover is 0.042 per session
(10.6x per year), and the cost drag is 0.21%/yr at 2 bp and 0.53%/yr at 5 bp.

**5 bp sensitivity:** block p is 0.0017 (Holm-equivalent pass). Matched MDD is 28.0% (worse) and matched ES is 2.28% (better).
Net return is 5.78%/yr and the Sharpe is 0.44. The verdict is the same: fail on drawdown.

### Multiple testing

* Holm, m = 10: T08 2.5e-7 (pass), T10 0.015 (risk test passes), T04 0.38, and all others 1.0. The m = 18 sensitivity, which adds
  the 8 descriptive cells, gives T08 4.5e-7, T10 0.029 and T04 0.76.
* Ledger DSR, N = 10: the best run is still T08 (per-observation Sharpe 0.61), and its DSR is **0.996**. T10's own DSR at N = 10 is 0.44
  (per-block Sharpe 0.33, n_eff 83).
* Cumulative across the three 2026-12-06 studies: 23 gold-model runs + 22 features runs + 10 here = **55 including T10**
  (54 before it).
  * At N = 55: T10 Bonferroni p is 0.093 and Holm p is 0.088, and T10's DSR is 0.73. T08's Bonferroni p is 1.4e-6, and its DSR is 0.9997 (best run).
  * At N = 54 (T10 excluded from the set): T08's Bonferroni p is 1.3e-6, and its DSR is 0.9999. T10's p x 54 would be 0.091.
  * The cumulative Sharpe variance mixes quantities that are not alike (trading-return Sharpes with test-series Sharpes), so it is illustrative only.

### Tracking diagnostic (descriptive): daily-bar forecast vs the 1-minute RV target

| | T10 (daily GK, Log-HAR) | T08 forecaster (1-min RV Log-HAR) |
|---|---|---|
| Pearson corr(log F, log RV_{t+1}) | 0.668 | 0.706 |
| Spearman | 0.668 | 0.701 |
| QLIKE vs RV target | 0.1692 raw; 0.1696 burn-in scaled (s = 1.005) | 0.1478 |

The daily-bar forecast is **14.8% worse in QLIKE** than the 1-minute forecaster (95% CI -18.9% to -10.6%, DM t -7.0). It is still
far better than EWMA (0.190). corr(log F_T10, log F_T08) is 0.956, and corr(log factor_T10, log weight_T08) is 0.76.

### No-look-ahead (`checks_t10.json`, run BEFORE scoring)

The M1 OHLC input was truncated at 2018-06-29 and 2021-12-31, and separately perturbed after the cut. Sessions, cleaning, bars, v, F, sigma, target and factor
were all **identical** (max diff 0, no NaN mismatch). 2,189 / 3,093 sessions were compared, with 899 / 1,803 out-of-sample origins.

### Why it fails, and what this does and does not say

T08's drawdown gain came from a fixed burn-in sigma* and higher average exposure. With a symmetric, self-normalising target
(the trailing median of the forecast vol), mean exposure is about 1. Volatility-of-volatility and tail ES improve, but the
2015-2024 drawdown is slightly deeper: de-levering in high-vol periods and re-levering in calm periods did not cut
the worst peak-to-trough on this sample. This is one asset, one path and one drawdown, and it is a point comparison with no CI. The rule was fixed in
advance, so it is applied as written.

### T10 deviations (disclosed)

1. **Data incident:** after the original build, the raw OANDA chunk `2024-07-01_to_2024-07-31.parquet` had been deleted
   from the cache. The first T10 build found 3,737 sessions instead of 3,744 and refused (an assertion). The chunk was
   re-downloaded at the pinned revision into the scratchpad. The aggregate file hash with it present matched the original
   build exactly (`bf00dfb8...`; raw file sha256 `8f532e40...`). Its rows were then **cut at the seal (2024-07-10 00:00 UTC) before
   being written to the cache** (9,474 of 31,487 rows kept), and the raw file was deleted. Rows after the seal were never read by any
   analysis. The loader output is identical (6,350,260 rows), but the cache's aggregate `files_sha256` is now `9ddc57ca...`.
2. The cleaned session set relies on an intraday coverage count that production does not have (17 sessions, 0.4%).
   Results are for 21:00 UTC bars; other bar alignments are UNVERIFIED.
3. The study's TTM venv `.cache/ttm-venv` was deleted for disk space. T10 does not use it, but the TTM stages cannot be re-run as-is.
4. `summarise` now also writes `holm_family9_original`, `sensitivity_holm_m18_with_T10`, `t10_own_dsr_n10` and
   `cumulative_three_studies`. `stage_trials` keeps the family of 9 for its forecaster selection (`FAMILY9`), unchanged.
5. The ledger now holds 10 runs (copy: `experiment_ledger_runs.jsonl`).
