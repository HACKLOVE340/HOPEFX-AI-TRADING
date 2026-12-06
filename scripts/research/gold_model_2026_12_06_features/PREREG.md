# Pre-registration — does the feature library, cross-asset data or macro data help the gold direction model?

Written 2026-12-06 at commit `691eeb5f2`, **before any trial in this study was scored**.
What had been inspected at the time of writing: column counts of the feature builders on the
committed XAUUSD series (cut at 2024-07-10), prefix-truncation causality tests of four builders
on that series (no labels, no predictions), the headers / date ranges / row counts of the
exogenous files, the timing of strategy-signal generation on 200 OANDA bars (no scoring).
No label was joined to any new feature, no model was fitted, no OOS metric was computed.

Nothing here registers, promotes, approves or activates a model. No gate, threshold,
staleness check or registry file is changed. Live trading stays disabled.

Scope: the owner's question plus two scope additions from the coordinator (cross-asset /
correlation inputs; FRED macro data, explicitly approved by the owner).

## 0. Sealed window

`FROZEN_TEST_START = 2024-07-10`. **Every source** — OANDA H1/D1, the committed XAUUSD series,
`data/real/multi/*.csv` (FX to 2025-12, silver to 2026-02, BTC to 2026-11) and the FRED files
(to 2026-12) — is cut at `< 2024-07-10` immediately after parsing. Labels whose window reaches
the cutoff are dropped. The component-skill ledger (window to 2026-10-25) is NOT used to select
anything: all 11 strategies enter the peer group. `scripts/measure_component_skill.py::main()`
is never called (it rewrites a committed ledger); only its `_series_for` helper is imported and
fed our own cut frame.

## 1. Data

* **Primary gold series (arm L)**: bunqi/OANDA_XAUUSD_Gold @ `aeec698e…` H1 → D1 at
  `21:00UTC|shift1`, cleaned exactly as the previous study (`run_trials.oanda_h1_clean`,
  `oanda_d1`): 2010-01-04 .. 2024-07-09, 3,751 sessions. Licence NEEDS REVIEW → research only.
  A D1 bar dated t closes at 21:00 UTC on calendar date t.
* **Committed series (arm C)**: `ml.cached_series.load_cached_daily("XAUUSD", exclude_flat=True)`
  from `CLEAN_SINCE` 2020-01-01 (the window the repo's trainers are allowed to use). Its daily
  close best matches a 21:00 UTC session end (previous study, DATA_VALIDATION.md).
* **Cross-asset (committed, `data/real/multi/`)**: `EUR_USD` (DEXUSEU), `USD_JPY` (DEXJPUS),
  `USD_CHF` (DEXSZUS) — FRED H.10 noon New York buying rates, close-only, business days;
  `XAG_USD` — LBMA silver price (London noon), close-only, provenance not recorded in the repo
  (licence NEEDS REVIEW); `BTC_USD` — Bitstamp daily OHLCV, UTC days, licence unrecorded.
* **Macro (FRED, owner-approved, `macro_raw/`, provenance + sha256 in `macro_raw/PROVENANCE.json`)**:
  DFII10, DGS10, DGS2, T10YIE, DTWEXBGS (daily), CPIAUCNS (monthly, NSA).
* `data/macro/*.csv` (dxy/vix/us10y/us2y/gold_etf_flow) start 2021-03-29 (yfinance-shaped,
  no licence recorded): too short for arm L and NOT used.

## 2. Point-in-time alignment (declared)

* **Daily exogenous series** (FX, silver, BTC, yields, breakeven, broad dollar): for the gold
  bar dated t, use the most recent exogenous observation with **date strictly < t** and
  **date ≥ t − 3 calendar days**; otherwise NaN (no forward fill across a gap > 3 days).
  Derived quantities (returns, changes) are computed on the exogenous series' own observation
  sequence first, then aligned with this rule. Rationale: every one of these observations
  (noon NY FX fix, London silver, Bitstamp UTC day close at 00:00 UTC of t, H.15 yields at the
  end of US day t−1) is timestamped before 21:00 UTC on date t. Disclosure: H.10 (FX,
  DTWEXBGS) is officially published weekly, so t−1 is market-observable, not
  officially-published; this is a research-time information set, not a live one.
* **CPIAUCNS**: observation dated month M (stamped at the 1st) becomes available on
  **last day of M + 20 calendar days** (no release-date table is in the repo; conservative
  rule as instructed). One override from the public record: Sep-2013 CPI was released
  2013-10-30 (federal shutdown), so its availability is 2013-10-30. Forward-filled only from
  availability. NSA CPI is not revised after release.
* Rows dropped by the alignment are counted and reported (exogenous NaNs are kept as NaN;
  HistGradientBoosting handles NaN natively).
* **Perturbation test (must pass before scoring)**: for 30 random gold bars t, replace every
  exogenous value dated ≥ t (and every CPI value whose availability ≥ t) with random noise;
  the exogenous feature row at t must be bit-identical. A failure aborts the study.

**Amendment A1 (2026-12-06, before any trial was scored).** The first self-check failed the
perturbation test on 2 of 30 rows (L 2013-03-20, C 2021-08-20), both only in `cpi_yoy` /
`cpi_yoy_chg`: the step alignment used a CPI value ON its availability date, while the test above
hides values whose availability is ≥ t. Resolved toward the stricter rule: a CPI value is used
only for gold bars dated **strictly after** its availability date (same strict-< rule as the daily
series). No label or metric was looked at; the self-check is re-run and must pass.

**Amendment A2 (same time, before scoring).** The OANDA prefix test flagged `mtf_w_atr_pct`,
`mtf_w_vol_z20`, `mtf_m_atr_pct`, `mtf_m_vol_z20`, `mtf_m_high_vol`, `mtf_w_high_vol` and
`mtf_m_low_vol`. All eight MTF-5 columns (`atr_pct`, `high_vol`, `low_vol`, `vol_z20` for w and m)
derive from the same full-sample rank (`ml/mtf_features.py:318`), so all eight are excluded by
construction, including `mtf_w_low_vol`, which 12 cuts did not happen to catch.

## 3. Feature groups

* **G0 — gold-only baseline**: `ml.trainers.direction.FEATURE_NAMES` (15), built by
  `direction.build_features` unchanged.
* **LIB — causal OHLC library**: `ml.features_extended.build_extended_features(..., macro_df=None,
  use_filtered_target=False, drop_unlabelled=False, min_move_atr=0)` (193 columns, of which 13
  are constant without macro data) ∪ `ml.mtf_features.build_mtf_features` (91 columns) **minus
  every column that failed the prefix test** (declared rule: a column whose value at t changes
  when bars after t are removed is excluded; on the committed series that is `mtf_w_atr_pct`,
  `mtf_w_high_vol`, `mtf_w_vol_z20`, `mtf_m_atr_pct`, `mtf_m_vol_z20`, caused by a
  full-sample `rank(pct=True)` at `ml/mtf_features.py:318`; the prefix test is re-run on the
  OANDA frame and its result applies), plus G0. Duplicated names are dropped. Columns that are
  constant on a training fold are dropped inside that fold. The library's own targets are
  never used (labels come from `direction.build_labels`).
  `ml.features.AdvancedFeatureEngineer` (85) and `TechnicalFeatureEngineer` (93) are causal by
  the prefix test but are near-duplicates of the same indicator families and have no
  production training caller; they are not added (keeps LIB at one definition).
* **XA — cross-asset (18)**: dollar proxy = mean(−ΔlnEURUSD, ΔlnUSDJPY, ΔlnUSDCHF) per FX
  date: cumulative 1/5/20-observation returns; silver ln-returns 1/5/20; gold/silver ratio
  z-score over 60 gold rows (gold close of the previous gold row ÷ aligned silver); BTC ln
  returns 1/5; rolling corr (20 and 60 gold rows, min 75% non-NaN) of the previous gold row's
  return with the aligned 1-day return of each of dollar proxy, silver, BTC (6); 20-row change
  of each 20-row corr (3). Plus G0.
* **MAC — macro (16)**: DFII10 change over 1/5/20 obs; DGS10 change 1/5/20; T10YIE change 1/5;
  slope DGS10−DGS2 level and 5-obs change; DTWEXBGS ln return 1/5/20; CPI YoY of the latest
  available month and its change versus the previous month's YoY (step features). Plus G0.
* **PEER — strategy components as inputs (11)**: P(up) at t from every strategy in
  `measure_component_skill._strategies()` (8 frame-driven, 3 stream-driven), computed by its
  `_series_for` on a trailing window ending at t (HOLD → 0.5). Plus G0. (The learning-loop
  `peer:<name>` features in `ml/loop/datasets.py` come from captured live decisions; none exist
  before 2024-07-10, so these strategy outputs are the only historical peer series.)
* **ALL**: LIB ∪ XA ∪ MAC ∪ PEER.
* **SEL** (feature selection inside each fold only): on the training rows of the fold,
  `sklearn.feature_selection.mutual_info_classif(random_state=42)` (NaN → train-fold median
  for the score only), keep the top **k = 30**, fit HGB on those. Test rows never touch the
  selection.

## 4. Protocol (unchanged from the previous study unless stated)

* Labels `direction.build_labels` (close[t+h] > close[t]); h ∈ {1, 5} bars.
* Models fixed, untuned: `direction._make_model("hgb"|"logistic", 42)`. Logistic gets
  train-fold-median imputation (only LIB has none to impute).
* Expanding purged walk-forward, 5 contiguous test folds over a fixed OOS date window;
  train rows i satisfy i + h + 5 < test start (embargo 5); `assert_no_leakage` on every fold.
* **Paired contrasts**: within an arm every trial is scored on exactly the same OOS rows:
  rows where all G0 features and the label exist (exogenous NaNs are allowed, so no group
  changes the row set). The G0 baseline is re-run on that row set as a counted trial.
* Arm L OOS window: **2015-01-02 .. 2024-07-09** (≈ 2,400 rows; first-fold training ≈ 1,200 rows
  from 2010). Arm C OOS window: 2022-01-03 .. 2024-07-09 (≈ 600 rows) — the previous study's.
* Metrics `ml.oos_skill.oos_skill_metrics(y, p, block_len=max(5,h), n_boot=1000, seed=42)`;
  raw verdict `skill_over_base_rate_check`.

## 5. Trials (N_this = 22; cumulative with the previous study N = 23 + 22 = 45)

| # | arm | group | model | h |
|---|---|---|---|---|
| 1–2 | L | G0 | hgb | 1, 5 |
| 3–4 | L | LIB | hgb | 1, 5 |
| 5–6 | L | LIB | logistic | 1, 5 |
| 7–8 | L | LIB+SEL | hgb | 1, 5 |
| 9–10 | L | G0+XA | hgb | 1, 5 |
| 11–12 | L | G0+MAC | hgb | 1, 5 |
| 13–14 | L | G0+XA+MAC | hgb | 1, 5 |
| 15–16 | L | G0+PEER | hgb | 1, 5 |
| 17–18 | L | ALL+SEL | hgb | 1, 5 |
| 19–20 | C | G0 | hgb | 1, 5 |
| 21–22 | C | G0+XA+MAC | hgb | 1, 5 |

The ≤ 20 budget in the brief is exceeded by 2 because of the two scope additions; the total is
stated here and used in every correction.

## 6. Selection-adjusted verdict (same four criteria as the previous study)

A trial passes only if ALL hold: (1) raw `skill_over_base_rate_check`; (2) Bonferroni AUC
bound AUC − z(1 − 0.025/N)·SE_block-bootstrap > 0.5 and the rule re-run on it; (3) Holm-adjusted
`oos_p_value_vs_majority` < 0.05; (4) deflated Sharpe of the best trial > 0.95
(`ml.validation.trials.trial_deflated_sharpe`). Each of (2)–(4) is reported **twice**:
N = 22 (this study; ledger `data/lineage/experiments/runs_features.jsonl`, entrypoint
`research/gold_model_2026_12_06_features/run_features.py`) and N = 45 (cumulative; a gitignored
copy of the previous study's 46 ledger events with this study's runs appended under the
previous entrypoint string so `trial_deflated_sharpe` counts one family; Holm over the 23 old
p-values from the previous `results.jsonl` plus these 22). The **verdict uses N = 45**.
Returns mapping for (4) as before: ±1 signal, 1/h overlapping holdings, 2 bp per unit turnover,
summed per UTC day.

**Paired contrast vs G0** (reported, not a pass criterion): AUC difference with a paired
moving-block bootstrap (same resampled rows for both, block max(5,h), 1,000 draws, seed 42),
95% interval.

## 7. Minimum detectable effect (stated before scoring)

AUC SE ≈ 0.5/√n·(block inflation); previous study measured SE 0.024 at n ≈ 600 (D1).
* Arm L, n ≈ 2,400: SE ≈ 0.012 → raw rule needs AUC ≳ 0.524; Bonferroni at N=45
  (z ≈ 3.26) needs AUC ≳ 0.54.
* Arm C, n ≈ 600: raw ≳ 0.547, Bonferroni at N=45 ≳ 0.578.
A plausible true effect of daily macro/cross-asset inputs on next-day gold direction is
AUC 0.51–0.53. **Arm C cannot detect it at all; arm L can detect ~0.53 only before
correction.** A null here is "not detected at this power", not "no effect".

## 8. Recording

Every trial is recorded in `ml.experiment_tracker.ExperimentStore` (gitignored
`data/lineage/experiments/`), dataset sha256s included, finite metrics only. Nothing is
approved. Every started trial is reported; a failure is UNMEASURED with its error.
