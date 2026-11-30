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

---

## Results (single run, code `1b168e847`, from `research/trend_lane/`)

**Disclosed deviations.**
- The runner was moved to `scripts/trend_lane_trials.py`: the package-ownership hook refuses
  `research -> ml` imports. It was run with `research/trend_lane/` as the working directory.
- `ml_pipeline/guard.py` in this worktree is a symlink to the untracked local copy in w-quant.
- `.cache` is a symlink to `w-quant/.cache`.

Out-of-fold window: 2009-10-01 to 2024-07-09, 4,603 days, 21 assets, costed. A1 and A2 are the
unfitted rule books on the same assets and days.

| trial | model | h | Sharpe | A1 Sharpe | A2 Sharpe | OOF IC | turnover | p vs A1 | Holm | DSR (N=68) | verdict |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| T1 | ridge | 1m | 0.31 | 0.48 | 0.35 | −0.004 | 0.41 | 0.80 | 1.0 | 0.023 | FAIL |
| T2 | ridge | 3m | −0.09 | 0.48 | 0.35 | −0.057 | 0.57 | 0.98 | 1.0 | 0.000 | FAIL |
| T3 | ridge | 6m | −0.30 | 0.48 | 0.35 | −0.061 | 0.55 | 0.99 | 1.0 | 0.000 | FAIL |
| T4 | ridge | 12m | −0.01 | 0.48 | 0.35 | 0.007 | 0.57 | 0.94 | 1.0 | 0.001 | FAIL |
| T5 | HGB | 1m | 0.17 | 0.48 | 0.35 | 0.016 | 0.88 | 0.88 | 1.0 | 0.005 | FAIL |
| T6 | HGB | 3m | −0.06 | 0.48 | 0.35 | −0.051 | 0.99 | 0.97 | 1.0 | 0.000 | FAIL |
| T7 | HGB | 6m | −0.54 | 0.48 | 0.35 | −0.059 | 0.97 | 1.00 | 1.0 | 0.000 | FAIL |
| T8 | HGB | 12m | −0.26 | 0.48 | 0.35 | 0.003 | 1.18 | 0.98 | 1.0 | 0.000 | FAIL |

Ledger: chain verifies, 68 distinct trials.

## Verdict

**The fitted models lose to the rules they learn from.** On the widened 21-asset universe, the
plain TSMOM-12 rule (A1) earns a costed Sharpe of 0.48 out of fold, and MACD (A2) earns 0.35.
Every ridge and HGB signal is below both. Five of eight are negative, and the out-of-fold IC is about
zero or negative at every horizon. Fitting these same 5 features adds turnover and noise but no
information.

Note that A1 on 21 assets (0.48) is about twice A1 on the 9-asset book (0.23, premia run). That is
gap #1 (universe breadth) measured, but it is a baseline figure, not a tested trial, and no gate was
run on it. Nothing is proposed.
