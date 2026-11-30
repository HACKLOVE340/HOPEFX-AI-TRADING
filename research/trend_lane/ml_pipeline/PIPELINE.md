# ML pipeline record — trend-signal lane (continuous, vol-scaled, 1–12 month horizons)

Scope: a new training lane, ranked 2 and 3 in `docs/ai/research/QUANT_GAP_ANALYSIS_2026-11-30.md`.
Development rows only: every bar before 2024-07-10. Nothing is trained yet. Phase-gate lines are
recorded by the owner (via the coordinating session), not by the agent that wrote this file.
Lane scripts run with `research/trend_lane/` as the working directory, so the ml-pipeline hook
judges this lane against this file.

## Steps done

1. **Data inspection.** `scripts/trend_lane_artifacts.py` builds daily closes for 21 assets:
   - the 8 platform symbols, from approved Dukascopy and Coinbase H1;
   - XAGUSD and 12 CFD mirrors (SPX500, US2000, DE30, UK100, EU50, US 2Y/10Y/30Y, WTI, Brent,
     natgas, copper), from bunqi OANDA H1 under the owner's HF-mirror exception
     (`.cache/hf-data/MANIFEST*.json`).

   The result is a month-end panel of 3,327 asset-months, 2004-09-30 to 2024-06-30.
   `data_profile.json`: regression target, no missing values after warm-up, datetime present,
   no leakage suspects.
2. **EDA** (figures below). The target is a vol-normalised next-month return, median 0.06,
   range −8.9 to 5.1. The strongest single correlation is 0.06 (1-month vol-normalised return).
   As in the classifier lane, there is no strong univariate signal.
3. **Prediction problem.**
   - **Target** `tgt_h` = (log close at month-end t+h − log close at t) / (daily σ̂_t · √(21h)),
     for h = 1, 3, 6, 12. `tgt_1m` is the primary target.
   - **Features**, known at month-end t: `vnret_{1,3,6,12}m`, the same normalisation backwards,
     and `macd`, the Baz et al. combined signal at t.
   - **Output:** a continuous score. Position = clip(score) × 40% / σ̂, judged on the costed
     portfolio Sharpe of the next-h-month P&L, against the A1/A2 rule books (the same features,
     with no fitting).
4. **Cleaning.** The session rules of `daily_from_h1`. Rows without the 12-month warm-up or
   without a next-month close are dropped.
5. **Engineering.** As in step 3. No macro or COT columns yet: their coverage differs by asset.
6. **Split.** Dates, not rows, with all assets in each fold: a purged expanding walk-forward on
   238 month-ends, 5 folds, minimum 60 months of training, purge 12 months (the longest horizon),
   embargo 1 month (figure 04).
7. **Feature selection.** None.
8. **Preprocessing.** Standardise on training folds only. The target is already scale-free.

**Known limits:**
- The last month-end is the partial month ending 2024-07-09, the last development bar. Its
  `tgt_1m` covers 7 trading days, still normalised by √21.
- Mixed sources: one source per asset, never within one.
- CFD mirror licences: OANDA-derived, with no card licence.

Model rationale:
- traits: about 3.3k asset-months across 21 assets, 5 numeric features, a continuous heavy-tailed target, strong time order, weak signal (max |corr| 0.06)
- baseline: the unfitted rule books on the same rows, A1 sign(12m) and A2 MACD, scored by costed portfolio Sharpe; a zero-signal (flat) book for the target
- candidates: ridge on standardised features (the cleared regressor set), then HGB regressor with the fixed benchmark settings
- ruled out: deep sequence models (DMN) until a linear signal beats the rule books; direction classifiers (49 classifier trials, no skill)
- metric: costed portfolio Sharpe of the vol-scaled signal per horizon, with PSR, Holm across horizons and models, and DSR with ledger-wide N

## Figures

- Figure 01_missingness.png: No column has missing values.
- Figure 02_target_balance.png: tgt_1m ranges -8.85 to 5.1 with median 0.0615; a mean-predictor baseline is the number to beat.
- Figure 02_distributions.png: Histograms of 6 numeric features; 0 are strongly skewed (none), which matters for scaling and outliers.
- Figure 02_correlations.png: Strongest correlation with tgt_1m: vnret_1m (0.06); anything above 0.95 is a leakage suspect.
- Figure 02_temporal_coverage.png: date spans 2004-09-30 to 2024-06-30 over 238 months; a chronological split must hold out the latest period.
- Figure 04_walk_forward_split.png: 5 expanding folds over 238 month-ends and 21 assets; purge = 12 months (the longest target horizon), embargo 1 month; split by date, all assets together.

## Gate record

Gate A: approved 2026-11-30 - by the platform owner in the coordinating session's question dialog ("Fix the ML target"); scope: this trend lane's data, target and features as recorded above, small_data accepted as a known limit.
Gate B: approved 2026-11-30 - by the platform owner (same dialog); scope: training the ridge model first, then HGB, on development data before 2024-07-10, each fit pre-registered and entered in the ledger; never registered, promoted or traded.
Gate C: not approved - the protected split (2024-07-10 to 2026-11-30) stays untouched.
