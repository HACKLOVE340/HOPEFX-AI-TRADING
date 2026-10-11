# Model Identity & Evaluation Truth

**Authority:** `ml/saved_models/registry.json` is the sole serving identity and
evaluation manifest. Its `authoritative_version` and SHA-256 bind model bytes
to one identity. `advanced_oos_meta.json` is retained as hash-bound training
evidence; it is not an independent source of serving metrics.

## Current artifact

| Property | Authoritative value |
|---|---|
| Registry key | `xgb_horizon5_v3` |
| Artifact | `advanced_oos.pkl` |
| SHA-256 | `dc7454d8b0cae44e34d2d6b2f2882021e24a01062500cf30792447b546c87ed4` |
| Trained at | `2026-06-26T22:30:43.543760+00:00` |
| Training data end | `2026-03-25` |
| Instrument / timeframe | `GC=F` / 86,400 seconds |
| Target horizon | 5 bars |
| Features | 193 |
| OOS accuracy | **57.34%** (`N=2016`) |
| OOS majority baseline | **55.16%** (same window) |
| OOS AUC | 0.582 |
| Sharpe evidence | 1.52, `N=2016`, gate recorded as passed |
| Serving state | **quarantined; no model is promoted by this change** |

The OOS result is marked `measured_but_contaminated`: the evaluation window
contains synthetic/flat bars and the clean-data result is below its majority
baseline. No AUC confidence bound is recorded, so the base-rate skill gate
refuses promotion. The 57.34% figure is evidence about these bytes, not a
claim of deployable edge.

## Conflict handling

The other registry rows that reference this digest are retained as historical
records and explicitly marked `authoritative: false`. They cannot supply
freshness, identity, or evaluation evidence. An unmarked duplicate with a
different metric, an artifact hash mismatch, missing timestamps, or a sidecar
whose `artifact_sha256` disagrees is a fail-closed refusal.

The model is stale against the default `MODEL_MAX_AGE_DAYS=30` limit because
its training data ended on 2026-03-25 and its training timestamp is
2026-06-26. Touching or copying the file cannot make it fresh. Keep
`STALE_MODEL_BLOCK=true`; retraining and a fresh, leakage-safe evaluation are
required before any promotion decision.

## Verification

```bash
python3 - <<'PY'
from ml.model_registry import get_registry

registry = get_registry()
print(registry.audit_manifest())
print(registry.verify_active())
PY
```

The audit must report no contradictory authoritative metadata and the digest
must verify. A clean hash audit does **not** promote a model or establish
profitability, live execution, or production readiness.
