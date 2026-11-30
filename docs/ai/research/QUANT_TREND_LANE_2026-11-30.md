# Trend-signal ML lane: trials T1–T8 (2026-11-30)

Status: **PRE-REGISTRATION**, committed before any fit. The record is
`research/trend_lane/ml_pipeline/PIPELINE.md`; the owner's Gates A and B are in `b05aeebd5`.
Development data only (before 2024-07-10). Every trial goes into the Gate M ledger. Holm runs over
these 8 trials; gates unchanged.

## Trials

| id | model | target horizon h |
|---|---|---|
| T1 | ridge (α = 1, standardised; `ml.benchmark.models`) | 1 month |
| T2 | ridge | 3 months |
| T3 | ridge | 6 months |
| T4 | ridge | 12 months |
| T5 | HGB regressor (fixed benchmark settings) | 1 month |
| T6 | HGB | 3 months |
| T7 | HGB | 6 months |
| T8 | HGB | 12 months |

**Common to all eight**
- **Panel:** `.cache/trend_panel.parquet` (21 assets, month-ends 2004-09 to 2024-06).
- **Features:** `vnret_1m`, `vnret_3m`, `vnret_6m`, `vnret_12m`, `macd`. Target: `tgt_hm`.
- **Folds:** purged expanding walk-forward on month-end dates (5 folds, at least 60 training
  months, purge = h months, embargo 1 month), all assets together.
- **Fitting:** on training rows only; out-of-fold predictions for the validation months.
- **Position:** at month-end t, w = clip(prediction, −2, 2) × 40% / σ̂_t, held until the next
  month-end, with monthly rebalancing for every h.
- **P&L:** daily, with the costs of `ml.benchmark.premia.portfolio` (2.5 bps round trip), on the
  out-of-fold months only.
- **Baselines** on the same 21 assets and the same out-of-fold dates:
  - A1, the TSMOM-12 sign rule;
  - A2, Baz MACD (daily rebalance).

**Primary metric:** Sharpe(candidate) − Sharpe(A1), by date-block bootstrap of standardised daily
returns. The difference against A2 and the out-of-fold IC (Spearman, per month, averaged) are
reported but are not pass criteria.

**Pass rule:** Holm-adjusted p < 0.05 over T1–T8 AND DSR > 0.95 on the candidate's costed returns,
with ledger-wide N.
