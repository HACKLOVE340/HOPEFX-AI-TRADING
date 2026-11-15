# Model candidate, 2026-11-04: trained, registered, not promotable

**Owner decision it answers:** retrain and register a fresh model rather than raise
`MODEL_MAX_AGE_DAYS` (`MODEL-166-DAYS-OLD`, decided 2026-11-04).
**Outcome:** the retrain ran and the artifact is registered as a **staging
candidate**. Promotion is refused, and the refusal is about the market window, not
the fit. `MODEL-166-DAYS-OLD` stays `OWNER`; a new finding,
`DATA-STALE-HISTORY`, now names the actual blocker.

## What was trained

```
scripts/retrain_horizon5.py --years 6 --oos-years 2
```

| | |
|---|---|
| horizon | 5 bars (matches the execution engine's hold period) |
| features | 224 |
| samples | 1 165 |
| training window | six years of the cached `data/XAUUSD_40Y.csv` |
| OOS period | 2024-03-19 → 2026-03-18, n = 461 |
| OOS accuracy | 0.5488 (p = 0.0202) |
| OOS F1 | 0.629 |
| walk-forward accuracy | 0.440 ± 0.098 |
| `trained_at` | 2026-11-04T20:05:47Z |
| artifact | `ml/saved_models/candidates/advanced_oos.73c9958fc098.pkl` |

The artifact is kept as a candidate rather than swapped in because it is a fresh
fit on stale data, and installing it would have replaced one unverified model with
another. The shipped `ml/saved_models/advanced_oos.pkl` is unchanged, still
matches the authoritative registry entry `xgb_horizon5_v3`, and still measures
**131 days** old against the 30-day policy — which is what `STALE_MODEL_BLOCK`
refuses on.

## Why promotion is refused

`ml/model_registry.py::promote("xgb_horizon5_v4_candidate")` returns
`StaleTrainingDataError`:

> Promotion gate BLOCKED for 'xgb_horizon5_v4_candidate': training data ends
> 2026-03-18, 231 days old > MODEL_MAX_AGE_DAYS (30)

Four gates stand in the way, and only the first is close to being engineering's to
fix:

1. **Gate 0 — training-data recency.** The newest cached bar is 2026-03-25, 224
   days old against the 30-day limit. No retrain can close this; it is the data.
2. **Gate 1 — statistical quality.** OOS accuracy 0.5488 is below
   `REGISTRY_MIN_OOS_ACC` 0.60.
3. **Gate 1b — skill over the base rate.** No majority-class baseline and no
   AUC confidence bound were measured for this window, and a missing one fails
   closed.
4. **Gate 2 — P&L reconciliation.** No broker reconciliation snapshot exists and
   this model has no trade-bound ledger.

Making any of these pass by loosening it would be the same move the owner already
refused when they chose retraining over raising `MODEL_MAX_AGE_DAYS`.

## What would actually close it

A backfill from a market-data source the build can reach. Concretely:

1. Extend the cached history past 2026-03-25 (`data.scheduler --backfill`, or any
   export written to `data/XAUUSD_40Y.csv` in the same shape).
2. Re-run `scripts/retrain_horizon5.py --years 6 --oos-years 2`.
3. Re-measure the baseline and AUC bound for the new OOS window, then register and
   promote. `scripts/correction_register.py --id DATA-STALE-HISTORY` turns green
   on step 1 alone, and `--id MODEL-166-DAYS-OLD` on step 3.

## What was learned about the runbook

The documented command in `docs/runbooks/model-retrain-and-register.md` was
`scripts/retrain_model.py --symbol XAU_USD --timeframe H1 --years 8`. Run as
written in an offline build it fails: with no H1 CSV present it falls back to
Yahoo Finance and dies on the TLS handshake. That is how this pass discovered the
runbook's path was wrong rather than merely inconvenient — it has been corrected,
and it now names `--csv` for the offline case and the horizon-5 script for a
promotable candidate.

Its warning was also right on the first attempt: the default `--years 50` window
reaches back past `ml.cached_series.CLEAN_SINCE`, and `train_advanced.py` refused
to train on the 441 malformed bars rather than dropping them. That refusal is the
behaviour the owner is paying for; the fix was to narrow the window, not to
override `TRAIN_ALLOW_CORRUPT_HISTORY`.
