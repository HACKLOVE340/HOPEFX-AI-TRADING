# PRE-REGISTRATION ADDENDUM: trial T10, daily-bar volatility targeting with costs (2026-12-06)

Addendum to `PREREG.md` (sha256 `31e925a19c0d42a399bbbc0a79fe3a82025f22365bbcf3534df1c31f52d8b123`,
unchanged). Research only: nothing is registered, promoted, approved or activated; no gate,
threshold or registry changes. The sealed window (from 2024-07-10) stays sealed. Dataset licence
NEEDS REVIEW (research only).

**Written before any T10 number was computed.** At the time of writing, the only quantities looked
at for T10 were burn-in (sessions before 2015-01-01, never out-of-sample) summaries of the existing
daily frame: the share of gap variance in `rv_total` (aggregate 1.4%; Mondays 5.3%; other days
0.5%). No daily-OHLC estimator, forecast, factor, cost or metric had been computed on any session.
This file's sha256 is in `PREREG_ADDENDUM_T10.sha256` and is recorded in the T10 ledger run
(`addendum_sha256`) next to `prereg_sha256`.

## 1. Why

Owner decision 2026-12-06: volatility-targeted sizing goes into the risk manager behind a switch
that is OFF (`RISK_VOL_TARGETING_ENABLED`). It may be turned on only if a re-test passes using what
production has: daily OHLC bars, no intraday data, with trading costs. T08 used a 1-minute-RV
forecaster, a fixed burn-in sigma*, a [0, 2] weight and no costs; it is not what production can run.
T10 is the production rule.

## 2. Family

T10 is ONE added trial. The family becomes **10** (T01-T10). Holm is recomputed across all 10 at
one-sided alpha 0.05, and every trial's new Holm p is reported (T01-T09 raw p-values are unchanged).
The ledger DSR is `trial_deflated_sharpe` over the 10 runs of the entrypoint (N = 10). Cumulative
figures across the three 2026-12-06 studies are reported in section 8.

## 3. Data: daily OHLC bars

* Source: the same `bunqi/OANDA_XAUUSD_Gold` M1 files and the same seal cut at parse
  (`vol_data.load_oanda_m1_ohlc`, reading open/high/low/close).
* Session: the same 21:00 UTC key as the study (`vol_data.session_key`). Per session:
  O = first 1-minute open, H = max 1-minute high, L = min 1-minute low, C = last 1-minute close;
  C_prev = C of the immediately preceding session in time (any session, including a weekend-keyed stub).
* Session set: the study's 3,744 cleaned sessions (2010-01-04..2024-07-09). Deviation disclosed: the
  coverage filter that defines this set counts intraday returns, which production does not have
  (17 low-coverage sessions dropped, 0.4%); production's equivalent is its own daily-bar quality check.
  Kept so the out-of-sample origins and the 116 blocks match T08 exactly.
* Production's bars may not use this alignment (e.g. broker D1 aligned to 17:00 New York, DST-aware).
  The results apply to 21:00 UTC M1-aggregated bars; this is UNVERIFIED for other alignments.
* Return: r_t = ln(C_t) - ln(C_prev,t). Build check (not scoring): it should equal the study's `r_cc`.

## 4. Estimator (declared): Garman-Klass with the overnight-gap term

    v_t = (ln O_t - ln C_prev,t)^2 + 0.5 (ln H_t - ln L_t)^2 - (2 ln 2 - 1)(ln C_t - ln O_t)^2
    v_t = max(v_t, 1e-8)                      # floor = (1 bp)^2; counted and reported
    if C_prev,t does not exist: gap term = 0

Choice made a priori plus the burn-in gap share above: overnight (and weekend) gaps are small on
average (1.4%) but not negligible on Mondays (5.3%), so the squared gap is added to Garman-Klass. The
full Yang-Zhang estimator is a multi-day window estimator (k-weighted overnight, open-to-close and
Rogers-Satchell variances); it is not used because the HAR terms already aggregate over 1/5/22 sessions.
Without the floor v_t >= 0 always (|ln C/O| <= ln H/L), and v_t = 0 only for a flat bar with no gap.

## 5. Forecaster

Log-HAR h=1 fitted on the daily estimator only: `vol_models.walk_har(kind="loghar", h=1)` on a frame
whose `rv_total` column is v. So features (log v_t, log mean_5 v, log mean_22 v), the regression
target (log v_{t+1}), the Duan smearing factor and the level floor all come from v. Expanding purged
walk-forward, refit every 63 sessions, training rows i + 1 + 5 < a (purge 1 + embargo 5), minimum 250
training rows. The walk starts at 2012-01-01 (the study's `CAL_START`), so the 252-forecast target is
full before the first out-of-sample origin; 2012-2014 forecasts feed the target only and are never scored.

    F_t       = level forecast of v_{t+1} (exp(mu) x Duan factor, floored at the smallest training target)
    sigma_t   = sqrt(F_t)                     # forecast_vol
    target_t  = median(sigma_{t-251}, ..., sigma_t)   # the 252 most recent forecasts, origin t INCLUDED
                                                      # (all known at the close of session t)
    factor_t  = clip(target_t / sigma_t, 0, 2.0)
    factor_t  = 1.0 while fewer than 252 finite forecasts exist in the window, or sigma_t is not finite
    pos_t     = factor_t x base_exposure, base_exposure = 1, held over session t+1 (applied to r_{t+1})

The factor is symmetric (can be below 1). It is scale-invariant in F, so the level difference between
v and 1-minute RV does not affect it.

## 6. Costs and series

* Cost: cost_bps x |pos_t - pos_{t-1}| per session, charged in session t+1 (the session the new
  position is held). **Primary 2 bp per unit of turnover; sensitivity 5 bp (reported, not deciding).**
* pos_{t-1} at the first out-of-sample origin is the factor of the preceding origin (2014 forecasts
  exist). No entry cost is charged to either series. The unsized series has pos = 1, zero turnover,
  zero cost.
* sized_net_{t+1} = pos_t r_{t+1} - c |pos_t - pos_{t-1}|; unsized_{t+1} = r_{t+1}.
* Out-of-sample origins: t from the first session on/after 2015-01-02 to the second-last session
  (r_{t+1} ends 2024-07-09), identical to T08.

## 7. Metrics and pass rule

Same as T08, on the **net (2 bp) sized** series versus unsized:

* **Tested risk metric:** non-overlapping 21-session blocks; RVol_b = sqrt(mean r^2);
  d_b = |log RVol_b^u - mean(log RVol^u)| - |log RVol_b^s - mean(log RVol^s)|; one-sided DM
  (Newey-West, HLN), exactly as `sizing_trial`. Ledger `sharpe` = mean(d)/sd(d), `n_obs` = effective n.
* **Matched average exposure (decision):** k = 1 / mean(pos_t) over the out-of-sample origins
  (ex post; descriptive device, not tradable). Matched sized net = k pos_t r_{t+1} - c k |pos_t - pos_{t-1}|
  (k multiplies the position, so it multiplies the cost too).
* Max drawdown and 97.5% ES use T08's own functions: MDD on the cumulative sum of daily log returns;
  ES = minus the mean of the worst floor(2.5% n) daily returns.

**T10 passes iff ALL of:**
1. Holm-adjusted one-sided p < 0.05 in the family of 10 (the tested risk metric, net 2 bp);
2. MDD(matched sized, net 2 bp) <= MDD(unsized), point estimates;
3. ES97.5(matched sized, net 2 bp) <= ES97.5(unsized), point estimates.

Also reported, descriptive only (no test, **no return claim**): vol-of-vol (sd of log block vol),
kurtosis, annualised vol, mean factor, share at cap, mean |delta pos| per session and annualised
turnover, cost drag; net-of-cost mean return and Sharpe (annualised x252 / x sqrt 252) for sized
(raw and matched) and unsized at 0, 2 and 5 bp; T08-style vol-matched MDD/ES; everything again at 5 bp.

## 8. Multiple testing beyond the family (reported, not deciding)

* **Ledger N = 10:** `trial_deflated_sharpe` (best of 10 by per-observation Sharpe), plus T10's own DSR
  with N = 10 and the variance of the 10 Sharpes.
* **Cumulative across the three 2026-12-06 studies:** gold-model 23 runs + features 22 runs (from
  `runs_cumulative.jsonl`, 45 runs) + this study's 10 = **55 including T10, 54 before it** (the owner's
  "N = 54"). Both reported. Method: (a) Bonferroni p x N for T10 and T08; (b) Holm over all N recorded
  one-sided p-values (`p_one_sided` here, `oos_p_value_vs_majority` in the direction studies);
  (c) DSR via `deflated_sharpe_from_moments` for T10 and for the best run, n_trials = N,
  trial_sharpe_variance = variance of all N recorded per-observation `sharpe` values. Caveat stated
  up front: those Sharpes are of different quantities (trading-return Sharpes vs loss-differential or
  block-deviation Sharpes), so the cumulative DSR is a conservative illustration, not a criterion.

## 9. Tracking diagnostic (descriptive, not in the family)

How well the daily-bar forecast tracks the 1-minute RV target y_t = rv_total_{t+1}, on the T08
out-of-sample origins:
* Pearson correlation of log F_t with log y_t, and Spearman rank correlation; the same for the T08
  forecaster (Log-HAR on 1-minute RV, `loghar_F_1`).
* QLIKE(y, F): raw F (level of v, not of RV), and F x s where s = sum(rv_total) / sum(v) over burn-in
  sessions (before 2015-01-01), fixed; compared with QLIKE of the T08 forecaster (DM, descriptive).
* Correlation of log factor_T10 with log of T08's weight.

## 10. No-look-ahead (run BEFORE scoring)

Prefix truncation of the M1 OHLC input at 2018-06-29 and 2021-12-31: rebuild sessions, cleaning,
daily OHLC, v, forecasts, target and factor; every value for sessions/origins whose information ends
before the cut must be identical to the full-sample build. Perturbation of all M1 prices after the
cut (common factor exp(N(0, 0.002)) per minute applied to O, H, L, C): values before the cut unchanged.
A failure is recorded and blocks scoring until fixed; a fix after scoring would be an 11th trial.

## 11. Ledger

One run, entrypoint `research/gold_vol_2026_12_06/run_trials.py` (unchanged), stage `t10`, which
refuses if a T10 run already exists. `results.jsonl` gains one line. Dev work used burn-in data only.
