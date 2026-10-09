# Quant validation research — 2026-10-09

Status: research note with working offline code. It is not a trading recommendation, and it changes no live path.

Scope: how the repository currently checks whether a backtest result is real, what the published literature recommends, what was built in `research/validation/`, and what is still missing. It also records the free-tier model access options for the AI assistant. Those options are unverified until checked against each provider's own page.

## 1. Why this matters

A backtest that tries many configurations and reports the best one is biased upward. Three problems compound:

- **Selection bias.** Trying N configurations and keeping the best inflates the Sharpe ratio even when no skill exists.
- **Non-normal returns.** Skew and fat tails make the usual Sharpe standard error too small.
- **Leakage.** Labels that span several bars overlap with neighbouring training samples, so ordinary k-fold cross-validation leaks information.

## 2. Sources

- Bailey, D. H. & López de Prado, M. (2014). *The Deflated Sharpe Ratio: Correcting for Selection Bias, Backtest Overfitting and Non-Normality.* Journal of Portfolio Management 40(5), pp. 94–107. SSRN: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2460551 (DOI 10.2139/ssrn.2460551).
- Bailey, D. H., Borwein, J. M., López de Prado, M. & Zhu, Q. J. (2017). *The Probability of Backtest Overfitting.* Journal of Computational Finance 20(4). SSRN: https://ssrn.com/abstract=2326253. The CSCV method and the logit-based PBO are described here.
- Bailey, D. H., Borwein, J. M., López de Prado, M. & Zhu, Q. J. (2014). *Pseudo-Mathematics and Financial Charlatanism.* Notices of the AMS 61(5), pp. 458–471. SSRN: https://ssrn.com/abstract=2308659.
- López de Prado, M. (2018). *Advances in Financial Machine Learning*, ch. 7 (purged k-fold cross-validation and embargo). Book; no open URL.
- Reference implementations consulted for design only (no code copied, and the numbers were not cross-checked against them): `esvhd/pypbo` (https://github.com/esvhd/pypbo) and CRAN `pbo` (https://cran.r-project.org/web/packages/pbo/vignettes/pbo.html).
- Sharpe-ratio inference review: Lopez de Prado, Lipton & Zoonekynd, *How to Use the Sharpe Ratio*, SSRN: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5520741. Seen in search results only; not read in full and not used in the code.

## 3. What the repository already has

- `backtesting/walk_forward.py` with tests in `tests/unit/test_walk_forward*.py`. Walk-forward testing is present.
- No deflated Sharpe ratio, no probability of backtest overfitting (PBO), and no purged or embargoed cross-validation. A repository search (keywords: DSR, PBO, purged, embargo, CSCV, combinatorial) found no implementation. Unrelated test files matched some keywords and were not reviewed in detail. This is the gap.

## 4. What was built (offline, research-only)

Package `research/validation/`:

| Module | Provides | Behaviour on insufficient input |
|---|---|---|
| `sharpe.py` | `moments`, `probabilistic_sharpe` (PSR), `expected_max_sharpe`, `deflated_sharpe` (DSR) | Returns `Unmeasured(reason)`. Never returns 0.0. |
| `purged_cv.py` | `purged_kfold_splits` (purge plus embargo), `assert_no_leakage` | Raises `ValueError` for bad arguments. |
| `pbo.py` | `probability_of_backtest_overfitting` (CSCV) | Returns `Unmeasured` for fewer than 2 configurations, odd or too few blocks, too few periods, or NaN input. |

Notes on the implementation:

- The expected maximum Sharpe ratio uses the published Gumbel-based closed form. It is an approximation. For 10 trials it gives 1.575 against an exact Monte Carlo value of about 1.539. It overstates the benchmark slightly, so the DSR is conservative.
- Zero-variance series are detected with a relative tolerance. A constant series produces floating-point noise, and an earlier version reported a Sharpe ratio of about 5.6e15 for it. The test that caught this is in place.
- PBO uses sums and sums of squares per block, so the cost is C(S, S/2) × N and not one pass over the data per split.
- Nothing in `research/validation/` is imported by the live trading path, the live feature builder, `ml/saved_models/`, or a model registry.

Tests: `tests/unit/test_research_validation_sharpe.py` and `tests/unit/test_research_validation_purged_pbo.py`, 49 tests, all passing. Module coverage is 97%. Two defect-injection tests confirm the leakage and embargo checks fail when a leak is planted. A pure-noise test gives PBO near 0.5, and a test with a genuine edge gives PBO below 0.1.

## 5. What this does not prove

- A high DSR or low PBO is evidence, not a guarantee. Both assume the set of tried configurations is complete. Any configuration that was tried and not logged makes the result optimistic.
- Both statistics assume roughly stationary returns and independence across blocks. Autocorrelated returns need the effective sample size corrected. That is not implemented.
- PBO compares configurations inside one experiment. It does not say anything about live performance after deployment.
- Nothing has been run on the repository's real strategy returns yet. That needs a documented experiment log of every configuration tried.

## 6. Remaining gaps (next steps, owner decision where marked)

1. Wire a trial log so every backtest configuration is recorded with its returns. Without it, N for the DSR is unknown. (Owner decision: where the log lives and what counts as a trial.)
2. Apply DSR and PBO to one existing strategy's trial history, reported as research output only.
3. Add a purged-CV option to the research workbench. Live training is unaffected. (Owner decision: whether any model retrained with purged CV may replace the live model. This is a retrain and live-affecting change and needs approval under the plan's phase 4.)
4. Add the effective-sample-size correction for autocorrelated returns.

## 7. Free model access for the AI assistant

Verified as of this note, using secondary sources. Provider pages must be checked before use, because limits change often.

- **Google AI Studio (Gemini).** Free tier with no card. Reported at about 1,000–1,500 requests per day and 1M context. Gemini 2.0 Flash was retired in June 2026 according to the reports.
- **Groq.** OpenAI-compatible endpoint with a free plan. Limits are per model. The reports disagree: one page gives 1,000 requests per day for chat models and 250 for Compound (https://itsfree.ai/provider/groq/, https://benchlm.ai/free-tier/groq). Another gives 14,400 requests per day (https://tokenmix.ai/blog/groq-api-pricing, dated April 2026). Reports also say Llama 3.3 70B and Llama 3.1 8B were retired on 16 August 2026. The provider's own rate-limit page is the authority.
- **OpenRouter.** About 20 requests per minute and 50 requests per day on free `:free` models. The daily cap rises after a small account top-up. Roughly 25 free models, which rotate.
- **Mistral.** Free tier, requires phone verification.
- **Cerebras.** Free daily token allowance, reported at about 1M tokens per day.
- **Local (Ollama).** No external limits. Requires local hardware.

Design consequences:

- Keys come from environment variables only. None are written to the repository.
- Model identifiers must be read from configuration and checked at run time. They must never be hard-coded, because free models are retired often.
- The assistant must fail closed when a provider is unavailable and must not fall back silently to a paid endpoint.

## 8. Review status

No implementation in this note has been reviewed by the owner. Live-affecting work (phase 4 of `docs/ai/plans/QUANT_AI_UPGRADE_PLAN_2026-10-09.md`) stays blocked until the owner decides on the items in section 6.
