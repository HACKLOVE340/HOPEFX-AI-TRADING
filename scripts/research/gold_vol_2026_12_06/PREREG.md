# PRE-REGISTRATION: gold (XAUUSD) volatility forecasting, 2026-12-06

Research only. Nothing trained here may be registered, promoted, approved or activated, or written
into `ml/saved_models` or any registry. No gate, threshold or registry changes. Both datasets have
licences marked NEEDS REVIEW (owner decision 2026-12-06: research only).

This file was written after the data build (step 0) and the power check (step 1, `power.json`), and
before any candidate model (TTM, HAR-RS, HAR-CJ, combination, sizing rule, ACI) was scored. The burn-in
power check scored baseline-versus-baseline differentials only (Log-HAR vs HAR, EWMA, persistence),
on sessions before 2015-01-01 that are never out-of-sample. Its sha256 is recorded in `summary.json`
and in every ledger run (`prereg_sha256`).

## 0. Sealed window

The frozen test window starting **2024-07-10 00:00 UTC stays sealed**. Every source is cut at parse
time (`vol_data.py`, single loader). The session labelled 2024-07-10, truncated by the seal, is dropped.
The last complete session is 2024-07-09. **No result here comes from the sealed window, and the sealed
window is not opened by this study.**

## 1. Data (built in step 0, see DATA_VALIDATION.md)

* Primary: `bunqi/OANDA_XAUUSD_Gold` M1 at `aeec698ea5214c9a7dcfd8b47767cafade68e1b2`, sessions
  2010-01-04 to 2024-07-09; 3,744 sessions after cleaning.
* Cross-check only (not used for any trial): `Henrik404/dukascopy-ticks` XAUUSD at
  `5b39dfc0a8f0eb7196bf092807aba9a15912d54a`, 2016-01 to 2024-07-09, ticks to 1-minute mid.
* Session D = 5-minute marks with end time in (D-1 21:00, D 21:00] UTC. 5-minute last-price grid.
  A return whose marks are >15 minutes apart is a GAP return (daily break, weekend, holiday, hole).
* Per session: `rv` = sum of squared intraday 5-min log returns; `gap2` = sum of squared gap returns;
  **target variable `rv_total` = rv + gap2** (the session's close-to-close variance);
  `rs_pos`/`rs_neg` = positive/negative semivariances; `bpv` = (pi/2) sum |r_i||r_{i-1}| scaled by
  n/(n-1 pairs); `r_cc` = close-to-close log return.
* Coverage: a weekday session is dropped when it has fewer than 80% of 264 intraday 5-minute returns
  (264 = 22 h, the shortest regular session). Weekend-keyed stubs are dropped.

## 2. Power (step 1, `power.json`), stated up front

One-sided DM on QLIKE vs Log-HAR, Newey-West HAC (lag = max(h-1, floor(4(n/100)^(2/9)))), 80% power,
n_oos ~ 2,450 origins. The long-run variance of the loss differential was estimated on the burn-in
from baseline pairs. Minimum detectable relative QLIKE gain over Log-HAR:

| h | best case (a competitor as close to Log-HAR as level-HAR), m = 1 | same, m = 9 | EWMA-like competitor, m = 9 |
|---|---|---|---|
| 1 | 4.0% | 5.5% | 11.6% |
| 5 | 5.1% | 6.9% | 16.9% |
| 22 | 7.1% | 9.6% | 86% |

Power to detect the published **1.3-1.8%** gain (arXiv 2607.05291, pooled over 50 assets) on gold
alone: **at most 30% (h=1, single test, best case) and at most 8% in the declared family of 9**.

**The published effect is undetectable with this sample.** Consequences, declared now:
1. The family is shrunk from the 12 allowed to **9** (dropped: TTM-r3, the combination at h=5/22,
   HAR-RS/HAR-CJ at h=5/22). TTM-r3 exists (`ibm-granite/granite-timeseries-ttm-r3`, Apache-2.0) but
   is not in the paper and would only add a trial with no power.
2. A non-rejection is **not** evidence of no effect. Results are reported as effect sizes with 95%
   CIs; only CIs that exclude gains of a stated size count as evidence against them.
3. A rejection would mean a gain far larger than published, which would itself be suspicious
   (see contamination, section 6).

## 3. Forecasting set-up (all trials T01-T07)

* Origin t uses information through session t only. Horizon h in {1, 5, 22}. Target
  Y_t(h) = mean(rv_total[t+1..t+h]) (level). Sessions are positions (calendar gaps ignored).
* Out-of-sample origins: every session from **2015-01-02** to the last origin whose target ends by
  2024-07-09. Sessions before 2015 are training/burn-in only.
* Walk-forward: expanding window; HAR-family refit every 63 sessions; training rows i satisfy
  i + h + 5 < a (a = first origin of the block): purge of h plus an embargo of 5 sessions.
* Log-to-level rule (one rule for every log model, HAR and TTM alike): level forecast =
  exp(mu) x Duan smearing factor, factor = mean over TRAINING rows of Y / exp(mu_hat). For HAR models
  mu_hat on training rows is in-sample; for zero-shot TTM it is TTM's own earlier forecast (out of
  sample); for fine-tuned TTM it is the fine-tuned model's forecast on its training rows. Every level
  forecast is floored at the smallest training target.
* Losses: **QLIKE(Y, F) = Y/F - log(Y/F) - 1 (primary)**; MSE on log (secondary):
  (log Y - m)^2, m = the model's log-scale forecast (uncorrected mu for log models; log F for level models).

### Models

| Name | Role | Specification |
|---|---|---|
| HAR | baseline (reported, not a trial) | OLS of Y on rv_total_d, mean_5, mean_22 (levels) |
| **Log-HAR** | **the benchmark every trial is tested against** | OLS of log Y on log rv_d, log mean_5, log mean_22 |
| Log-HAR-RS | T06 | log(rs_pos + gap2/2), log(rs_neg + gap2/2), log mean_5, log mean_22 |
| Log-HAR-CJ (BPV) | T07 | C = min(rv, bpv) + gap2; log C_d, log C_5, log C_22, jump share 1 - C/rv_total |
| EWMA (RiskMetrics) | baseline (reported) | lambda 0.94 on r_cc^2, flat over the horizon |
| TTM zero-shot | T01-T03 | `ibm-granite/granite-timeseries-ttm-r2`, branch `512-48-ft-r2.1` at `b972f0c22190b7502764526004d16e2b4ed39e8c` (r2.1 = the release Brini used; Apache-2.0; 805K parameters). Input: log rv_total, last 512 sessions; daily frequency token 8; built-in std scaling. Output path p_1..p_48 (log); mu = log(mean_{j<=h} exp(p_j)); then the Duan rule |
| TTM fine-tuned | T05 | same weights, head-only fine-tune per calendar year of origins, on windows whose whole 48-step future ends before a - 5 (a = first origin of the year); 5 epochs, AdamW lr 1e-4, batch 64, seed 42; model MSE loss over 48 steps; CPU |
| Equal weight | T04 | F = (F_TTM-ZS + F_Log-HAR)/2; m = (mu_TTM + mu_Log-HAR)/2 |

If granite-tsfm, torch or the weights cannot be installed or run on this machine, TTM trials are
recorded **UNMEASURED** with the reason and count in the family with p = 1. (Install succeeded in a
separate venv under `.cache/ttm-venv`; nothing was added to the repository requirements.)

## 4. Trials (family of 9; Holm across all 9 at one-sided alpha = 0.05)

| ID | Hypothesis H1 | Test series d_t (positive = candidate better) |
|---|---|---|
| T01 | TTM zero-shot beats Log-HAR, h=1 | QLIKE(Log-HAR) - QLIKE(TTM) |
| T02 | same, h=5 | same |
| T03 | same, h=22 | same |
| T04 | Equal-weight TTM + Log-HAR beats Log-HAR, h=1 | same |
| T05 | Fine-tuned TTM beats Log-HAR, h=1 | same |
| T06 | Log-HAR-RS beats Log-HAR, h=1 | same |
| T07 | Log-HAR-CJ (BPV) beats Log-HAR, h=1 | same |
| T08 | Volatility-targeted sizing reduces risk instability (experiment 3) | per 21-session block b: abs deviation of log realized vol of unscaled returns from its OOS mean minus the same for scaled returns |
| T09 | Adaptive conformal VaR beats static conformal VaR at 5% (experiment 4) | pinball loss(static) - pinball loss(ACI), tau = 0.05 |

* p-value: one-sided DM on d with Newey-West HAC (lag above) and the Harvey-Leybourne-Newbold factor.
  Robustness (not decisive): moving-block bootstrap CI, block 22, 2,000 draws, seed 42.
* 95% CI for the mean of d and for the relative gain mean(d)/mean(QLIKE Log-HAR) reported for every trial.
* MSE-on-log differential and its DM p reported as secondary (not in the Holm family).

### T08: sizing (experiment 3)

* Forecaster: the h=1 model of T04-T07 or T01 that passes its Holm-corrected test with the largest
  QLIKE gain; if none passes, **Log-HAR** h=1. Declared now, so the choice is not post hoc.
* Position for session t+1: w_t = sigma* / sqrt(F_t(1)), capped to [0, 2]; sigma* = std of r_cc over
  the burn-in (sessions before 2015-01-01), fixed. Unscaled: w = 1. Returns r_cc of session t+1.
  Weights use information through t only.
* Test series: non-overlapping 21-session OOS blocks; RVol_b = sqrt(mean r^2) per block;
  d_b = |log RVol_b^u - mean(log RVol^u)| - |log RVol_b^s - mean(log RVol^s)|. Each series is centred
  on its own mean, so the metric does not reward lower average exposure.
* Descriptive only (no test, no return claim): annualised vol, vol-of-vol, kurtosis, and the maximum
  drawdown and 97.5% expected shortfall **after both series are rescaled ex post to the same full-OOS
  realised vol** (exposure matched); mean weight; share of days at the cap; turnover.

### T09: adaptive conformal VaR (experiment 4; Gibbs & Candes, arXiv 2106.00170)

* Base: the same forecaster as T08. z_{t+1} = r_{t+1} / sqrt(F_t(1)).
* Static: VaR_t = Q_{0.05}(last 500 realised z up to t) x sqrt(F_t). ACI: same with level alpha_t,
  alpha_{t+1} = alpha_t + gamma (0.05 - 1{r_{t+1} < VaR_t}), gamma = 0.005, alpha_1 = 0.05, the
  quantile level clipped to [0.001, 0.5].
* Reported for both: hit rate, Kupiec POF p, Christoffersen independence p and conditional-coverage p.
  "Calibrated" = Kupiec p > 0.05 and independence p > 0.05. The 1% level is reported descriptively.

## 5. Decision rule

A trial **passes** iff its Holm-adjusted one-sided p < 0.05 in the family of 9. In addition, the
deflated Sharpe ratio of the best ledger run (N = every finished run of the entrypoint) must exceed
0.95 for the study to report a pass "after correction". For a TTM pass, the contamination rule in
section 6 applies before anything else.

## 6. Contamination and holdout

TTM's pretraining cutoff and corpus are undocumented on the card (UNVERIFIED). **Any pre-seal TTM
result is "possibly contaminated" and cannot be deciding evidence.** Because the sealed window stays
sealed by owner decision, a TTM pass here could only justify a new forward holdout (data after
2026-12-06), declared in advance; it could never justify production use. HAR-family results are not
affected by pretraining contamination.

## 7. Trial ledger and deflated Sharpe

One `ml/experiment_tracker.py` run per declared trial, entrypoint
`research/gold_vol_2026_12_06/run_trials.py`, store `<worktree>/data/lineage/experiments/runs.jsonl`
(gitignored). Development and dry runs use a scratch store. Each run records `sharpe` = mean(d)/sd(d)
of its own test series (per observation), `n_obs` = effective sample size n x var(d)/LRV(d),
`skew`, `kurtosis` (non-excess) and its p-values. The DSR deflates the best of the 9 by all 9.
UNMEASURED trials are recorded with metric `unmeasured = 1` and no `sharpe`.

## 8. No-look-ahead checks (step 4)

1. Prefix truncation over the whole pipeline: rebuild sessions, coverage filter, features and every
   HAR-family forecast from M1 data truncated at 2018-06-29 and 2021-12-31; every value for sessions /
   origins whose information ends before the cut must be identical to the full-sample run (targets
   excepted). The same for TTM zero-shot forecasts (context is past-only).
2. Perturbation: multiply every M1 close after a cut by noise; values before the cut must not change.
3. A failure invalidates the affected trials (recorded, not hidden).

## 9. Deviations

Any deviation from this document is disclosed in RESULTS.md section "Deviations".
