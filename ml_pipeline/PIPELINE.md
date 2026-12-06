# ML pipeline record — frozen GBPUSD C1 forward model

Scope: ONE fit of the frozen C1 logistic model (`docs/ai/research/QUANT_RESEARCH_2026-11-30_C1.md`)
on GBPUSD development rows (every bar before 2024-07-10), used only by the read-only forward
recorder (`ml/forward/`). No trading, nothing registered, no test split is opened. Phase-gate
lines are recorded by the owner (via the coordinating session), not by the agent that wrote this file.

## Steps done (what, with evidence)

1. **Data inspection** — `scripts/quant_research_r3.py --dump-table GBPUSD` builds the round-3 table
   from the bunqi OANDA H1 mirror (pinned in `.cache/hf-data/MANIFEST.json`), Treasury real/nominal
   curves and CFTC COT (`.cache/primary/SHA256SUMS`); 5,055 days, 2005-01-03 to 2024-06-28, last bar
   before the protected split. `ml_pipeline/data_profile.json` from `guard.profile`: 5,054 labelled
   rows, 24 features, binary target, minority 49.3%, datetime present, no groups, no leakage suspects.
2. **EDA** — `guard.eda_figures` (figures below). Missingness comes from warm-up windows (gsr_d5
   worst at 6.8%); target nearly balanced (50.7% down days); strongest single correlation with the
   label is 0.04 (y2_d1) — there is no strong univariate signal, consistent with rounds 1–3.
3. **Prediction problem** — label `y_dir1` = next UTC daily close above today's close; decision at the
   last H1 bar of day t; features use bars <= t only (perturbation tests in
   `tests/unit/test_quant_research_lane.py`); macro inputs lagged (Treasury one trading day, COT
   as-of + 4 days). Metric and pass rule as pre-registered (below).
4. **Cleaning** — none beyond the benchmark's session rules (`ml.benchmark.data.daily_from_h1`):
   weekday days with >= 18 H1 bars and positive RV; rows with any non-finite feature dropped.
5. **Engineering** — the 23 frozen C1 features (`ml.forward.gbpusd_c1.FEATURES`); no new ones.
6. **Split** — dates, never rows: purged expanding walk-forward (5 folds, min 500 train dates,
   purge = label horizon 1 day, embargo 5 days, `ml.benchmark.harness.folds_by_date`); figure 04.
   The final forward model is fitted on all 4,712 usable dev rows; its out-of-sample check is the
   forward log from 2026-12-01 (bars 2024-07-10..2026-11-30 stay protected).
7. **Feature selection** — none; the frozen set is used as registered, to avoid a further look.
8. **Preprocessing** — `StandardScaler` inside the `ml.benchmark.models` logistic pipeline, learned
   on training rows only.

Measured (development OOF, C1 = R3a_GBPUSD): accuracy 0.526 vs majority 0.508, AUC 0.526 (95% low
0.508), block-bootstrap p 0.051, DSR 0.006 with N = 49 ledger trials — **FAIL** on the unchanged
gates. The forward model exists to test it out of sample, not because it passed.

Model rationale:
- traits: 5,054 daily rows, 23 numeric features, balanced binary label, strong time order, weak signal (max |corr| 0.04)
- baseline: always-majority on the same OOS rows (0.508), the skill rule's reference
- candidates: logistic C=0.1 with standardisation (frozen, pre-registered); HGB was tested in rounds 1-3 and never beat logistic
- ruled out: deeper/neural models (no skill shown by simpler ones, overfit risk on ~5k rows), stacking (Q10/Q11/Q13 added nothing), any re-tuning (dev data already looked at 49 times)
- metric: OOS accuracy vs majority plus AUC lower bound (skill rule), block-bootstrap p with Holm, DSR > 0.95 on costed returns

## Figures

- Figure 01_missingness.png: 10 of 25 columns have missing values; worst is gsr_d5 at 6.8%.
- Figure 02_target_balance.png: y_dir1=0 is 50.7% of 5,054 rows, so a majority-class dummy scores 50.7%; the minority share is 49.3%.
- Figure 02_distributions.png: Histograms of 12 numeric features; 2 are strongly skewed (h1_ret1, range_d), which matters for scaling and outliers.
- Figure 02_correlations.png: Strongest correlation with y_dir1: y2_d1 (0.04); anything above 0.95 is a leakage suspect.
- Figure 02_temporal_coverage.png: date spans 2005-01-03 to 2024-06-27 over 234 months; a chronological split must hold out the latest period.
- Figure 04_walk_forward_split.png: 5 expanding folds over 4,712 usable GBPUSD dev rows with purge = 1 day and a 5-day embargo; out-of-fold windows 2008-03-04..2011-06-06 (842 rows), 2011-06-07..2014-09-10 (842 rows), 2014-09-11..2017-12-15 (843 rows), 2017-12-18..2021-03-25 (842 rows), 2021-03-26..2024-06-27 (843 rows). No random split: rows are dates.

## Gate record

Gate A: approved 2026-11-30 - by the platform owner in the coordinating session's question dialog; scope: the C1 GBPUSD spec above only.
Gate B: approved 2026-11-30 - by the platform owner (same dialog); scope: exactly ONE fit of the frozen C1 logistic model for the read-only forward recorder; it is never registered, promoted or traded.
Gate C: not approved - the protected split (2024-07-10 to 2026-11-30) stays untouched.
