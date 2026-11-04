# Runbook: retrain the shipped model and register it

**Closes:** `MODEL-166-DAYS-OLD` (`OWNER`, ML). **Owner:** whoever can spend the
compute and accept a new artefact.
**Decision taken 2026-11-04:** retrain and register, rather than raising
`MODEL_MAX_AGE_DAYS` or leaving inference blocked.

## Why it is open, in one paragraph

The active model's age is measured at runtime from sha-bound `trained_at`
provenance — not file mtime, not a registry row somebody typed. The shipped
artefact is **130 days old against a 30-day policy**, and `STALE_MODEL_BLOCK`
defaults to true, so inference is refused. That refusal is correct: the finding
cannot be closed by editing a document, and lowering the check to make the platform
trade again would restore exactly the behaviour the fix removed.

## 1. Train

```bash
python scripts/retrain_model.py --symbol XAU_USD --timeframe H1 --years 8
```

It loads the H1 OHLCV history, trains Random Forest and XGBoost (and LSTM only if
TensorFlow is available — an absent LSTM is reported, not silently skipped), writes
weights to `ml/saved_models/<SYMBOL>/`, and writes `manifest.json` with accuracy
metrics next to them.

Two things to check in the output, not afterwards:

- **the training window** the script reports. A retrain on eight years ending
  yesterday is a fresh model; one ending last quarter is a fresh file.
- **any symbol or timeframe it could not load.** A model trained on three of five
  symbols is a partial artefact and the manifest should say so.

## 2. Read the manifest before registering anything

```bash
python -c "import json,glob;[print(p, json.load(open(p)).get('models',{}).keys()) for p in glob.glob('ml/saved_models/*/manifest.json')]"
```

The manifest is what the provenance gate and `scripts/model_provenance_report.py`
read. A model with no `trained_at` is the defect `MODEL-AGE-IS-MTIME` fixed, and it
must not be registered — an artefact whose age cannot be measured is not fresher,
it is unmeasured.

## 3. Check the artefact against its manifest

```bash
python scripts/model_artifact_manifest_gate.py
python scripts/model_provenance_report.py
```

The gate exists because a loader that deserialised a path rather than verified
bytes could serve a different file than the manifest describes. If it fails, do not
register: the manifest and the artefact disagree, and the disagreement is the
finding.

## 4. Register

Registering is what makes the runtime see a new model. Use the same path the
deployment uses (`ml/shared_serving.py` reads a pointer plus a manifest digest) —
never copy a `.pkl` over the old one, which changes the bytes under a pointer the
manifest still describes.

After registering:

```bash
python scripts/correction_register.py --id MODEL-166-DAYS-OLD
```

The probe measures the **current** age from the artefact's own provenance. It will
report `FIXED` only when a current model is actually registered — that is the
finding closing itself, and it is the only way this runbook ends.

## 5. Verify inference is refused for the old reason and served for the new one

1. `GET /api/ai-core/summary` (or the ML page) — the stale-model reason must be
   gone, and the served model's version must be the one you registered.
2. Force the check: set `MODEL_MAX_AGE_DAYS=1` in a scratch environment and
   confirm inference refuses with the staleness reason. That proves the block still
   works rather than having been disabled by a fresh artefact.
3. Confirm the signal engine serves a probability **only** from a valid contract
   (ADR 0027) — a fresh model with an unverified contract must still refuse.

## If something goes wrong

- **Training succeeds and accuracy is worse than the shipped model.** Do not
  register it to satisfy the freshness gate. A fresh model that is worse is a
  regression with a new date on it; record the numbers and the finding stays
  `OWNER` while knowing why.
- **The manifest has no `trained_at`.** The trainer is supposed to write it. Fix
  the trainer in the same commit as the retrain, or the next probe reports the same
  unmeasured artefact.
- **The gate reports `UNKNOWN`.** That is the honest answer for an artefact it
  cannot read. Do not treat `UNKNOWN` as fresh; treat it as absent, which is what
  the register says, and fix the read path.
