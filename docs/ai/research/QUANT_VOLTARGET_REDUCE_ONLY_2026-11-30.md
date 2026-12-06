# Reduce-only portfolio vol targeting: T0 and T0b (pre-registered 2026-11-30)

The owner answered D0 of ADR 0071 (branch `claude/vol-target-design`) on
2026-11-30: measure again before building. Trial B4 in
QUANT_PREMIA_REPLICATION_2026-11-30.md scaled the equal-risk book by
`(0.10 / pvol).clip(0, 3)`, so it could lever up to 3x. The layer being
designed may only reduce size (`clip(0, 1)`). This file is committed before
the code that runs the trials. The results section is added after one run.

## Trials

| id | candidate | baseline | statistic |
|---|---|---|---|
| T0 | equal-risk book (as B4) scaled by `(0.10 / pvol).clip(0, 1).shift(1)`, where pvol is the trailing EWMA (com 30, min 60) of the book's own daily return, annualised at 252. This is B4 with only the clip changed. | the same equal-risk book, unscaled (`B4_ER`) | Sharpe difference (date-block bootstrap, as B4) |
| T0b | the same book, with `lev_t = (0.10 / σ̂_p,t−1).clip(0, 1)`, where `σ̂_p = sqrt(wᵀ Σ̂ w)` and `Σ̂` is the EWMA covariance of daily log returns (com 60, min 60, pairwise on observed days, annualised at 252) up to t−1. This is the design's ex-ante, holdings-based estimator. | `B4_ER` | Sharpe difference |

Everything else is identical to B4: data (9 instruments, development data cut
before 2024-07-10, the same sources and hashes), costs (1.25 bps per unit
|Δw|), the bootstrap (block 20, 2,000 resamples, seed from `BenchmarkSpec`),
and the cross-sectional mean of the sleeves. Both trials are appended to the
trial ledger `docs/audit/evidence/gate_m_trials.jsonl`, so its N rises from 57
to 59 and the DSR uses N = 59.

## Pre-registered decision rule (the build gate for ADR 0071)

The drawdown benefit **survives** for a trial if both of these hold on this
single run:

1. `|maxDD(candidate)| <= 0.5 × |maxDD(baseline)|`: at least halves the
   unscaled drawdown. B4 cut it by about 75%.
2. `Sharpe(candidate) >= Sharpe(baseline)` as a point estimate: the reduction
   is not bought with a worse risk-adjusted return.

Building is allowed only if **T0b** survives, because T0b is the estimator
the layer would use. If only T0 survives, the result is reported, the build
stays blocked, and the estimator choice goes back to the owner. The edge gates
(Holm, DSR) are reported, but they are not the gate here: this is a risk
control, not an edge. Nothing in this study is re-run with different
parameters after the result is seen.

## Results (single run, code `c2012dc42`, after the pre-registration commit `4ac6bc486`)

Data hashes are the same as B4's (for example XAUUSD
`approved:5f44ae2d…`, XAGUSD `bunqi-mirror:1e034988…`). The trials were
appended to `gate_m_trials.jsonl`, whose N went from 57 to 59. Drawdown is
in the study's construction units, as for B4.

| trial | Sharpe cand vs base | max DD cand vs base | turnover cand vs base | p | Holm (2) | DSR (N=59) | edge verdict | pre-registered rule |
|---|---|---|---|---|---|---|---|---|
| T0 (B4, clip [0, 1]) | 0.152 vs 0.058 | −0.465 vs −1.826 | 0.151 vs 0.186 | 0.046 | 0.082 | 0.0044 | FAIL | **survives** |
| T0b (covariance ex-ante σ̂, clip [0, 1]) | 0.141 vs 0.089 | −0.459 vs −1.826 | 0.115 vs 0.186 | 0.041 | 0.082 | 0.0028 | FAIL | **survives** |

- **T0 matches B4 to three decimals** (B4: 0.15 / −0.46). So on this data the
  `clip(0, 3)` upper bound in B4 **never bound**: the equal-risk book's
  trailing vol stayed above 10%, and the study never levered up. The concern
  that B4's benefit came from leverage is answered: it did not.
- **T0b survives the rule** (|DD| 0.459 ≤ 0.5 × 1.826; Sharpe 0.141 ≥ 0.089).
  Under the pre-registered rule, ADR 0071's build gate is **open**. T0b's
  baseline Sharpe (0.089) differs from T0's (0.058) because the inner join
  covers more days (5,595 vs 5,535: the covariance warm-up differs).
- Both still **FAIL the edge gates** (Holm 0.082, DSR < 0.01). This remains a
  risk control, not an edge.
- Development data only, one run, no frozen-test read.
