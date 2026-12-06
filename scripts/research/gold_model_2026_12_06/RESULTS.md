# Results — does more data or a pretrained forecaster beat the base rate?

**Answer: no tradeable edge.** 23 pre-registered trials (PREREG.md), all run, none
UNMEASURED. No D1 model and no Chronos forecast passes `skill_over_base_rate_check`
even before correction (two D1 h=1 HGB arms exceed majority accuracy by 0.2-1.2
points but their AUC lower bound is below 0.5). Two H1 one-bar models pass the repository's skill rule, survive the
Bonferroni AUC bound and Holm, but fail the pre-registered deflated-Sharpe step:
the effect is one-bar mean reversion worth less than the spread. Nothing was
registered, promoted or activated; no gate, threshold or registry file changed.

All OOS windows end before 2024-07-10 (frozen test split; Gate C not approved), so
these figures do NOT reproduce CLAUDE.md's WP-1 numbers, which ran to 2026-10.

## Per-trial table

Accuracy/base rate/AUC/95% low from `ml.oos_skill.oos_skill_metrics` (moving-block
bootstrap, block = max(5,h) for D1, max(24,h) for H1, 1,000 resamples); raw verdict
from `skill_over_base_rate_check`. "Bonferroni AUC low" = AUC − z(1−0.025/23)·SE(block
bootstrap). Holm over the 23 `oos_p_value_vs_majority`. SR = daily Sharpe of the
PREREG §4 mapping (±1 signal, 1/h overlapping holdings, 2 bp per unit turnover), annualised ×√252.

| trial | OOS window | n | accuracy | base rate (majority) | AUC | AUC 95% low | raw skill check | Bonferroni AUC low | Holm p | daily SR (ann., 2bp) | verdict after correction |
|---|---|---|---|---|---|---|---|---|---|---|---|
| A-ref/D1/h1/hgb | 2022-01-03..2024-07-08 | 599 | 0.5326 | 0.5309 | 0.5247 | 0.4741 | fail | 0.4494 | 1.0000 | 0.06 | FAIL |
| A-ref/D1/h1/logistic | 2022-01-03..2024-07-08 | 599 | 0.5242 | 0.5309 | 0.5206 | 0.4739 | fail | 0.4484 | 1.0000 | 0.33 | FAIL |
| A-ref/D1/h5/hgb | 2022-01-03..2024-07-01 | 595 | 0.5176 | 0.5429 | 0.5093 | 0.4417 | fail | 0.4020 | 1.0000 | -0.25 | FAIL |
| A-ref/D1/h5/logistic | 2022-01-03..2024-07-01 | 595 | 0.4824 | 0.5429 | 0.4654 | 0.3952 | fail | 0.3557 | 1.0000 | -0.60 | FAIL |
| A-prim20/D1/h1/hgb | 2022-01-03..2024-07-08 | 649 | 0.4854 | 0.5208 | 0.4885 | 0.4501 | fail | 0.4232 | 1.0000 | -0.48 | FAIL |
| A-prim20/D1/h1/logistic | 2022-01-03..2024-07-08 | 649 | 0.5069 | 0.5208 | 0.5128 | 0.4687 | fail | 0.4448 | 1.0000 | -0.24 | FAIL |
| A-prim20/D1/h5/hgb | 2022-01-03..2024-07-02 | 645 | 0.4977 | 0.5194 | 0.5015 | 0.4333 | fail | 0.3993 | 1.0000 | 0.18 | FAIL |
| A-prim20/D1/h5/logistic | 2022-01-03..2024-07-02 | 645 | 0.4884 | 0.5194 | 0.4642 | 0.3996 | fail | 0.3596 | 1.0000 | -0.22 | FAIL |
| A-primlong/D1/h1/hgb | 2022-01-03..2024-07-08 | 649 | 0.5331 | 0.5208 | 0.5291 | 0.4882 | fail | 0.4645 | 1.0000 | 0.10 | FAIL |
| A-primlong/D1/h1/logistic | 2022-01-03..2024-07-08 | 649 | 0.5162 | 0.5208 | 0.5256 | 0.4820 | fail | 0.4572 | 1.0000 | 0.46 | FAIL |
| A-primlong/D1/h5/hgb | 2022-01-03..2024-07-02 | 645 | 0.4837 | 0.5194 | 0.4711 | 0.4142 | fail | 0.3804 | 1.0000 | -0.44 | FAIL |
| A-primlong/D1/h5/logistic | 2022-01-03..2024-07-02 | 645 | 0.5085 | 0.5194 | 0.4741 | 0.4095 | fail | 0.3765 | 1.0000 | 0.41 | FAIL |
| B/H1/h1/hgb | 2019-01-01..2024-07-09 | 32650 | 0.5205 | 0.5073 | 0.5275 | 0.5214 | PASS | 0.5179 | 0.0000 | -4.95 | FAIL (1-3 pass; DSR fails) |
| B/H1/h1/logistic | 2019-01-01..2024-07-09 | 32650 | 0.5172 | 0.5073 | 0.5192 | 0.5132 | PASS | 0.5095 | 0.0036 | -3.71 | FAIL (1-3 pass; DSR fails) |
| B/H1/h4/hgb | 2019-01-01..2024-07-09 | 32647 | 0.5077 | 0.5128 | 0.5105 | 0.5015 | fail | 0.4962 | 1.0000 | -2.01 | FAIL |
| B/H1/h4/logistic | 2019-01-01..2024-07-09 | 32647 | 0.5032 | 0.5128 | 0.5107 | 0.5010 | fail | 0.4961 | 1.0000 | -1.69 | FAIL |
| B/H1/h24/hgb | 2019-01-01..2024-07-08 | 32627 | 0.4992 | 0.5331 | 0.4878 | 0.4694 | fail | 0.4592 | 1.0000 | -0.44 | FAIL |
| B/H1/h24/logistic | 2019-01-01..2024-07-08 | 32627 | 0.5210 | 0.5331 | 0.5108 | 0.4937 | fail | 0.4819 | 1.0000 | 0.31 | FAIL |
| C/D1/h1/chronos-bolt | 2022-01-03..2024-07-08 | 649 | 0.4669 | 0.5208 | 0.4640 | 0.4261 | fail | 0.3985 | 1.0000 | -0.56 | FAIL |
| C/D1/h5/chronos-bolt | 2022-01-03..2024-07-02 | 645 | 0.5163 | 0.5194 | 0.5039 | 0.4356 | fail | 0.3993 | 1.0000 | 0.72 | FAIL |
| C/H1/h1/chronos-bolt | 2019-01-01..2024-07-09 | 32650 | 0.5049 | 0.5073 | 0.5028 | 0.4966 | fail | 0.4933 | 1.0000 | -1.67 | FAIL |
| C/H1/h4/chronos-bolt | 2019-01-01..2024-07-09 | 32647 | 0.5046 | 0.5128 | 0.5017 | 0.4924 | fail | 0.4866 | 1.0000 | -0.44 | FAIL |
| C/H1/h24/chronos-bolt | 2019-01-01..2024-07-08 | 32627 | 0.5194 | 0.5331 | 0.5112 | 0.4926 | fail | 0.4807 | 1.0000 | 0.47 | FAIL |

Arms: **A-ref** committed series from 2020; **A-prim20** OANDA D1 from 2020;
**A-primlong** OANDA D1 from 2010 (same OOS dates; only the training start changes).
**B** OANDA H1 from 2010, OOS 2019-01-01..2024-07-09. **C** Chronos-Bolt-small
(rev 772f3d25), zero-shot, context 512 closes, scored on the A-primlong and B OOS rows,
all origins (no subsampling: 8.5 s for D1, 408 s for H1 on CPU).

## Best per family vs its base rate

| family | best trial (by AUC) | accuracy vs base | AUC [95% low] | raw check | after correction |
|---|---|---|---|---|---|
| A — D1, longer history | A-primlong/D1/h1/hgb | 0.5331 vs 0.5208 | 0.529 [0.488] | fail (AUC low < 0.5) | FAIL |
| B — H1 intraday | B/H1/h1/hgb | 0.5205 vs 0.5073 | 0.528 [0.521] | PASS | Bonferroni low 0.518 PASS, Holm p < 1e-4 PASS, **DSR FAIL**; SR −4.95/yr after 2 bp |
| C — Chronos-Bolt zero-shot | C/H1/h24 | 0.5194 vs 0.5331 | 0.511 [0.493] | fail | FAIL |

More history (A-primlong vs A-prim20, same OOS rows) moved h=1 AUC from 0.489/0.513
to 0.529/0.526 — inside the bootstrap noise (SE ≈ 0.024); the lower bounds stay below 0.5.
The D1 window (≈ 645 rows) cannot resolve an AUC below ≈ 0.55 (stated in PREREG).

## Selection-adjusted verdict

* **Deflated Sharpe** (`ml.validation.trials.trial_deflated_sharpe`, N = 23 from the
  experiment ledger, trial-Sharpe variance 0.0075): best trial by daily Sharpe is
  C/D1/h5/chronos-bolt (0.0456/day, 0.72 annualised), **DSR = 0.0008** (needs > 0.95).
* Without any deflation, the plain probabilistic Sharpe of that best trial against 0
  is 0.877 (645 daily obs, skew 0.24, kurtosis 5.7) — below 0.95 even before the
  selection correction; the DSR's trial variance is inflated by the high-turnover H1
  trials, but the verdict does not depend on it.
* Per PREREG §4 a trial passes only if all four criteria hold; **no trial does.**
  (`summary.json`: `passes_stat_corrections_1_to_3` true for the two B/H1/h1 trials,
  `passes_after_correction` false for all 23.)
  B/H1/h1/hgb and /logistic pass 1–3 (statistically real ranking skill) and fail 4.

## What the H1 one-bar "skill" is (post-hoc diagnostic, not a trial)

On the same OOS window: the AUC of the single feature −ret_1 (last bar's return,
reversed) is **0.5228**, against 0.5275 for the HGB model; lag-1 autocorrelation of
H1 returns is −0.014; ties are 0.07% of labels. A pure one-bar reversal rule earns an
annualised Sharpe of +0.90 before costs, −1.04 at 0.5 bp, −3.02 at 1 bp and −7.07 at
2 bp per unit turnover (it turns over ~1.0 position per bar; median |1h move| 7.9 bp).
So most of the model's ranking skill is reproduced by one-bar reversal; its cause
(bid-only candles, bounce, or genuine short-term reversal) is not established — the
dataset card does not say whether candles are bid or mid. The reversal-rule Sharpe
figures are for that proxy rule; the model's own gross (zero-cost) Sharpe was not
measured. Its net Sharpe at 2 bp is −4.95 (hgb) / −3.71 (logistic). It is not an exploitable direction edge, and this diagnostic was not
used to select anything.

## Caveats

* Chronos-Bolt was released after this OOS window and was trained on ~100 B public
  observations; its corpus may contain these prices, so "zero-shot" is not provably
  out of sample. It still showed no skill.
* Primary data = bunqi/OANDA (licence NEEDS REVIEW). D1 sessions end 21:00 UTC; the
  reference differs from every candidate day boundary by ≈ 0.12% median.
* Costs are a flat 2 bp per unit turnover; financing, slippage beyond that and
  weekend gaps are not modelled. SR figures only rank trials for the DSR.
* Trials run and recorded: 23 of 23 (46 ledger events = 23 start + 23 finish,
  `data/lineage/experiments/runs.jsonl`, gitignored). Not approved, not promoted.

## Reproduce

See the docstring of `run_trials.py` (stages prepare → trained → chronos_forecast.py in
the separate venv → chronos → summarise). `validate_data.py` regenerates validation.json.

## What would most plausibly change the answer

* **Not more of the same price series.** Ten extra years of validated OANDA history
  (A-primlong) did not move the D1 lower bound above 0.5; nor did a 48M-parameter
  pretrained forecaster. Price-only direction looks exhausted at these horizons.
* **More OOS days.** The D1 window (~645 rows) cannot resolve an AUC below ~0.55.
  The 2024-07-10+ bars exist but are the frozen test split: opening it is the owner's
  Gate C decision, not something a research run may do.
* **Exogenous inputs** with publication-lagged joins: real yields (DFII10), the dollar
  index, the CPI/NFP/FOMC calendar (vichetkao ships such a table; its licence needs review).
* **Bid/ask quotes** (or a spread series) for the H1 result: the one-bar effect is
  statistically real; whether any of it survives the actual spread can only be costed
  with quotes, not a flat 2 bp.
