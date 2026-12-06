# Pre-registration — gold direction model, more data and a pretrained forecaster

Written 2026-12-06, at commit `db7fc2812478d7ec061a2a2313504acbaa48e96f`, BEFORE any
dataset was compared with the reference and BEFORE any model was scored. Datasets
had been downloaded and their column layouts inspected; no close-to-close
comparison, no label, no prediction had been computed.

Nothing here registers, promotes or activates a model. No gate, threshold,
staleness check or registry file is changed. Live trading stays disabled.

## 0. Frozen test split

`ml/benchmark/data.py::FROZEN_TEST_START = 2024-07-10` (Gate C not approved;
`DirectionDataset.from_cached` applies the same cutoff to XAUUSD by owner decision
2026-11-29). **Every frame, from every source, is cut at `< 2024-07-10 00:00 UTC`
immediately after parsing**, for validation, D1, H1 and Chronos alike. Labels whose
window would reach past the cutoff are dropped (they have no value). Consequence:
the WP-1 figures in CLAUDE.md (OOS to 2026-10) are NOT reproduced here; the
replication arm below uses the shorter window.

## 1. Data validation rule (declared before looking)

Reference: the committed series `ml.cached_series.load_cached_daily("XAUUSD",
exclude_flat=True)`, **2020-01-01 to 2024-07-09 only** (the `CLEAN_SINCE` window;
before 2020 the committed file has 441 repaired bars and ~12% flat/gap-filled bars,
so it is not a reference).

Each candidate is resampled to daily closes at each of four declared day boundaries
— 00:00 UTC, 21:00 UTC, 22:00 UTC, 17:00 America/New_York (DST-aware) — and all four
are reported. Compared on overlapping weekdays:

* `med` = median |close_src / close_ref − 1|; `w05` = share of days within 0.5%.
* Coverage = overlapping days / reference days in 2020-01-01..2024-07-09.
* Integrity on the source's own bars (pre-cutoff): duplicate timestamps, OHLC
  violations (high < max(open, close) or low > min(open, close) or high < low),
  non-positive prices.

**PASS** iff, at the best-matching boundary: `med <= 0.15%` AND `w05 >= 90%` AND
coverage `>= 90%` AND OHLC violations `< 0.5%` of bars (after dropping exact
duplicates, which are counted). Otherwise REJECT.

**Pre-2020 history** may be used only if two independent HF sources agree with
each other on 2010-01-01..2019-12-31 under the same `med`/`w05` thresholds.
Sources are not independent when one is derived from the other (vichetkao's
reference bars are built from HistData M1 + Pcitycrypto, ZombitX64 is a Kaggle
re-upload of unknown origin, bunqi is OANDA). A dataset whose rows reproduce the
committed file (JonusNattapong `XAUUSD_full_dataset.csv`, which starts with the
same 2000-08-30/31 rows as `XAUUSD_40Y`) is not independent evidence of anything.

**Licence**: recorded from the dataset card. Missing, "other", or non-commercial
(e.g. Dukascopy, HistData terms) → `NEEDS REVIEW`. Use here is research only.

**Primary-source rule** (declared now): among H1 sources that PASS, the first in
this order is the primary for both H1 and long-D1 experiments: (1) bunqi/OANDA
(same venue as the platform's commercial feed), (2) vichetkao reference H1,
(3) ZombitX64, (4) alshahri (ends 2023-05, too short to be primary). Only the
primary is used for experiments; the others only validate.

## 2. Protocol shared by every trial

* Features causal (row t uses bars <= t). D1: `ml.trainers.direction.build_features`
  unchanged. H1: features listed in §3B.
* Labels: 1 if close[t+h] > close[t], h in **bars** (not clock time).
* Folds: expanding walk-forward over a **fixed OOS date window**, 5 contiguous test
  folds. Training rows i satisfy i + h + embargo < test_start (purge + embargo);
  `ml.validation.purged_cv.assert_no_leakage(train, test, t1)` is called on every
  fold with `t1[i] = min(i + h, n − 1)` and embargo 0 in that call (the embargo is
  applied by construction before the call, so it is strictly stricter).
* Models (fixed, not tuned): `hgb` = `ml.trainers.direction._make_model("hgb")`,
  `logistic` = `_make_model("logistic")`, seed 42. No hyperparameter search.
* Metrics: `ml.oos_skill.oos_skill_metrics(y, p, block_len=B, n_boot=1000, seed=42)`
  on the pooled OOS predictions, with `B = max(5, h)` for D1 and `B = max(24, h)` for
  H1 (block at least the label horizon). Raw verdict:
  `ml.oos_skill.skill_over_base_rate_check`.

## 3. Trials (N = 23)

### A. D1, longer history (12 trials)
OOS window fixed to bars dated 2022-01-03 .. 2024-07-09 (last label must end before
the cutoff). Arms differ only in training start / source:

| arm | series | train from |
|---|---|---|
| A-ref | committed `XAUUSD_40Y_frozen` (exclude_flat) | 2020-01-01 |
| A-prim20 | primary source, D1 at the boundary that best matched the reference | 2020-01-01 |
| A-primlong | same primary D1 | earliest validated date |

× model {hgb, logistic} × h {1, 5}. Embargo 5 bars.

### B. H1 intraday (6 trials)
Primary H1, from its earliest validated date to 2024-07-09. OOS window fixed to bars
dated 2019-01-01 .. 2024-07-09. h in {1, 4, 24} bars × {hgb, logistic}. Embargo 24 bars.
Features: log returns over 1, 2, 4, 8, 24, 120 bars; rolling std of 1-bar returns over
24 and 120; their ratio; close/SMA24 − 1, close/SMA120 − 1; (high−low)/close;
(close−open)/close; RSI-14; hour-of-day sin/cos (UTC); day of week; session dummies
(UTC hour: asia 0–6, london 7–11, overlap 12–15, ny_late 16–20, else none).

### C. Chronos-Bolt zero-shot (5 trials)
`amazon/chronos-bolt-small` (fallback `-tiny` only if small cannot run), pinned
revision, CPU, `chronos-forecasting` in a separate venv. Context = last 512 closes of
the same series up to and including t (no future). One forecast per origin gives
all horizons. Scored on exactly the OOS rows of A-primlong (h 1, 5) and B (h 1, 4, 24).
P(up) = the forecast CDF at close[t], obtained by linear interpolation over the 9
returned quantile levels (0.1..0.9), clamped to [0.05, 0.95] outside them; prediction
= P(up) >= 0.5. If runtime would exceed 60 min, origins are subsampled every k-th
row, k chosen from timing alone, and the reduced n is reported.
Caveat recorded in advance: the OOS window predates the model's release, so its
pretraining corpus may contain these very prices; "zero-shot" is not provably OOS.

## 4. Selection-adjusted verdict (declared before scoring)

A trial "passes after correction" only if ALL hold:

1. Raw `skill_over_base_rate_check` passes;
2. **Bonferroni AUC bound**: AUC − z(1 − 0.025/N)·SE > 0.5, where SE is the
   standard deviation of a chunked moving-block bootstrap (block B as above,
   n_boot = 1000, seed 42) and N = 23. This lower bound is substituted for
   `oos_auc_ci_low` and `skill_over_base_rate_check` is run again on it;
3. **Holm**: `ml.validation.multiple_testing.holm_adjust` over the 23
   `oos_p_value_vs_majority` values (unmeasured = 1) gives adjusted p < 0.05;
4. **Deflated Sharpe** of the best trial (by daily Sharpe) > 0.95, with N and the
   trial-Sharpe variance taken from the experiment ledger
   (`ml.validation.trials.trial_deflated_sharpe`, one entrypoint for all 23).

Returns mapping for (4): signal s_t = +1 if P(up) >= 0.5 else −1. Position at bar
t+1 = mean of the signals issued at t, t−1, …, t−h+1 (overlapping holdings each
1/h). Bar P&L = position × log(close[t+1]/close[t]) − 0.0002 × |Δposition| (2 bp per
unit turnover). Bar P&L is summed per UTC day, so every trial is measured in daily
returns. Sharpe per day; skew and (non-excess) kurtosis recorded.

Minimum detectable effect, stated in advance: the D1 OOS window has ≈ 630 rows; an
AUC SE ≈ 0.023 means the raw rule needs AUC ≳ 0.546 and the Bonferroni rule
AUC ≳ 0.57. The H1 window (≈ 33,000 rows) can resolve AUC ≈ 0.51.

## 5. Recording

Every trial is recorded in `ml.experiment_tracker.ExperimentStore` at
`<worktree>/data/lineage/experiments/runs.jsonl` (gitignored; verified with
`git check-ignore`), entrypoint `research/2026-12-06-gold-model/run_trials.py`,
with the dataset sha256 and only finite numeric metrics. Nothing is approved.
`docs/audit/evidence/gate_m_trials.jsonl` is NOT touched.

Every trial that is started is reported, including failures (UNMEASURED with the error).

## Addendum A — 2026-12-06, after data validation, BEFORE any model was scored

Written after `validate_data.py` ran (results in DATA_VALIDATION.md) and before any
label, prediction or skill metric was computed. Each item follows from the
validation output, not from model results.

1. **Primary source = bunqi/OANDA** (first PASS in the declared order).
   D1 from it uses the best-matching declared alignment, `21:00UTC|shift1`.
2. **Earliest validated date = 2010-01-01.** Pre-2020 data is admitted only on the
   2010-2019 window where OANDA and the independent HistData-based vichetkao bars
   were cross-checked (med 0.023%, 100% within 0.5%). 2006-2009 OANDA is not used.
3. **Off-session stubs dropped (counted).** OANDA 2011 contains 987 Saturday/Sunday
   H1 bars, almost all flat with volume 1 (weekend stub ticks). Rule, as the
   committed file's `drop_weekend_bars`: drop H1 bars opening on Saturday, and on
   Sunday before 21:00 UTC. Daily sessions built from fewer than 6 H1 bars are dropped.
4. **Rejected / excluded**: alshahri (coverage 47%, w05 88.8%); JonusNattapong
   `XAUUSD_data.csv` (median 26% off the reference, 15% OHLC violations,
   13-decimal prices: not recorded market data); JonusNattapong
   `XAUUSD_full_dataset.csv` (identical to the committed file, 441 OHLC
   violations = the committed source's 441: a copy, not evidence).
5. ZombitX64 passes but its clock is broker time (agrees with OANDA at med 0.027%
   when read as Europe/Athens vs 0.073% as UTC); it is validation-only, so this
   does not affect any trial.

6. **Disclosed deviation.** §1 declared four day boundaries. `validate_data.py` also
   tried, for each boundary, labelling a session by its start date as well as its end
   date (`shift0`/`shift1`), i.e. 8 alignments, and took the best. This was not declared.
   It does not change any verdict: at the declared `00:00UTC|shift0` alignment alone
   OANDA (0.145% / 90.4%), vichetkao (0.142% / 90.5%) and ZombitX64 (0.129% / 91.3%)
   still pass, and alshahri (0.145% / 90.0%, coverage 47%) still fails on coverage.
   The D1 series built for experiments uses `21:00UTC|shift1` (best match).
7. Counts from the cleaning rule (A.3), OANDA 2010-01-01..2024-07-09: 88,245 H1 bars
   read, 960 off-session bars dropped, 0 duplicates; 10 daily sessions with < 6 bars
   dropped; 3,751 D1 sessions remain.
