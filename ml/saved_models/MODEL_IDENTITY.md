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
| OOS accuracy | **57.34%** (`N=2016`; majority baseline **55.16%**) |
| OOS majority baseline | **55.16%** (same window) |
| OOS AUC | 0.582 |
| Sharpe evidence | 1.52, `N=2016`, gate recorded as passed |
| Serving state | **quarantined — nothing is promoted** |
| Promoted model | **none**: 0 of 62 scored configurations pass the base-rate gate |
| Paper substitute | this model, `serving.paper` in the registry, `modes: ["paper"]` only |

The OOS result is marked `measured_but_contaminated`: the evaluation window
contains synthetic/flat bars and the clean-data result is below its majority
baseline. No AUC confidence bound is recorded, so the base-rate skill gate
refuses promotion. The 57.34% figure is evidence about these bytes, not a
claim of deployable edge.

## What serves, given that nothing is promoted

`active_version` still names this version, and `ModelRegistry.active_version()`
returns **None** because its state is `quarantined` — a serving pointer is not a
name lookup. Read `ModelRegistry.serving_state()` for the whole answer:

```bash
python -c "from ml.model_registry import get_registry; import json; \
print(json.dumps(get_registry().serving_state(), indent=1))"
```

It returns `promoted: None`, the refused pointer and its state, the reason no
version passes, and the `serving.paper` block below. Paper inference is served
this model — same bytes, same SHA-256 check — and carries the block's `caveat`
on the predictor (`AdvancedModelPredictor.evidence_caveat`), so a prediction made
from quarantined bytes cannot be quoted without the sentence saying so. Live
mode gets nothing: `serving.paper` is `modes: ["paper"]`, and `paper_serving()`
returns None the moment `LIVE_TRADING_ENABLED` or `FEATURE_LIVE_TRADING` is true.

The council reports this as `system_ops.model_serving`, and `/health` reports it
as a degraded `ml_model` component rather than "healthy" — a loaded model is not
a promoted one.

## MTF ensemble leakage registry evidence

**Leakage bug — fixed:** the historical MTF ensemble walk-forward figure of
**99%** was spurious. The 2026-04-20 change removed base-model refitting during
calibration and separated fit, OOF, and calibration rows. An independent review
on 2026-10-11 found that disjoint row indices alone were insufficient: labels
look forward five bars, so the label horizon itself must not reach the next
partition. The MTF trainer now purges the full
`HORIZON`/`PURGE_BARS` gap before outer OOS, walk-forward validation, base-model
calibration, stacking OOF, and final calibration boundaries. Regression tests
assert that the last training label ends strictly before the first holdout
feature row. This is evidence of the separation controls, not a performance
claim, market-data quality finding, or promotion approval; model promotion
remains refused pending the independent stale-model and data-quality gates.

## Conflict handling

The other registry rows that reference this digest are retained as historical
records and explicitly marked `authoritative: false`. They cannot supply
freshness, identity, or evaluation evidence. An unmarked duplicate with a
different metric, an artifact hash mismatch, missing timestamps, or a sidecar
whose `artifact_sha256` disagrees is a fail-closed refusal.

On 2026-11-05 the two rows that sat in `staging` while pointing at this digest
(`advanced_oos_v1`, `advanced_oos_v2`) were **retired**: the artifact was
overwritten in place, so those names never held a distinct model, and `staging`
has to mean "a real candidate awaiting evidence". The three component models
(`rf_gcf_v1`, `rf_xauusd_v1`, `stacking_ensemble_v1`) were **restored to
staging** by owner decision — their files are on disk and they were retired only
because a successor was promoted. Each carries `evidence: none`: the `0.0`
accuracy recorded at registration was a placeholder, not a measurement, and the
base-rate gate refuses them for the same reason it refuses everything else.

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
