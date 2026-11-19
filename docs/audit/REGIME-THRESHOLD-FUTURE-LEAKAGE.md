# Regime threshold future-information leakage

**Date found:** 2026-11-17  
**Branch:** `arena/baccd4c0-hopefx-ai-trading`  
**First affected implementation:** `scripts/regime_analysis.py` at `4d99381`  
**Finding status:** Remediated in code; automated execution unverified  
**Severity:** P1 — research validity / ML promotion evidence

## Finding

The rolling regime measurements were shifted to use information available before each bar, but the tercile thresholds were not causal. `_attach_regimes()` called `_label()` over the complete feature series, and `_label()` calculated its quantiles from that complete series. Therefore an earlier evaluation fold's high/mid/low label could depend on the distribution of observations after that fold.

This is future-distribution leakage. It does not require a rolling feature to include a future price; the global calibration thresholds alone violate the prior-only claim.

## Remediation committed

- `_label()` now accepts an explicit calibration/reference series.
- `_attach_regimes()` fits each fold's tercile cutoffs only on the feature values before that fold's `train_end`.
- Missing/non-finite calibration data yields `unknown`, not a fabricated regime.
- Added `tests/unit/test_regime_thresholds_are_prior_only.py` with causal perturbation tests: changing observations after an evaluation window must not change that fold's labels.

Commits:
- `c1d5a8e3f99a20fc50699d06a201f9d56e670279` — remediation.
- `91b4b17bb4394ad104bc01c79fdd691416a7299e` — regression tests.

## Verification

GitHub Actions created run [44179410825](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/actions/runs/44179410825) for the branch. The Python 3.11 and 3.12 jobs were reported failed with zero executed steps; the queried step lists were empty. The gate workflow also remained queued at inspection. Therefore this is **not** a passing CI result and the new regression tests have not yet been demonstrated running in hosted CI.

Required local verification when a functioning runner is available:

```bash
pytest -q tests/unit/test_regime_thresholds_are_prior_only.py tests/unit/test_regime_labels_use_only_prior_information.py tests/unit/test_the_study_reports_its_own_power.py
python scripts/regime_analysis.py --folds 20
python scripts/correction_register.py --check
ruff check scripts/regime_analysis.py tests/unit/test_regime_thresholds_are_prior_only.py
```

## Impact on prior research claims

The previously reported 20-fold regime results were generated with thresholds calibrated against the full history. They are not valid evidence of an ex-ante regime effect. Re-run the 20-fold study after the causal threshold fix and replace the prior output only with a commit-bound, reproducible result. Keep the prior result as historical evidence; do not delete it or silently relabel it.

The 20-fold power estimate is a separate simulation result and must not be represented as validating the regime labels. Its assumptions and uncertainty remain explicit.

## Safety decision

No trading strategy, risk threshold, model promotion, position sizing, or live-execution control was changed. Regime-conditioned model promotion remains blocked. Live trading remains **NO-GO**.
