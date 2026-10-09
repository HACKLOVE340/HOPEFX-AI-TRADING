# Continuous-learning retrain failure cooldown — 2026-10-06

## Finding

A failed continuous-learning retrain executed `await asyncio.sleep(60)` in the retraining method's `finally` block. The call runs inside the monitoring loop and while the deployment-wide ML mutation lease is still held. A routine insufficient-data, training, or validation failure could therefore pause next-bar outcome resolution/promotion checks and unnecessarily monopolise the mutation lease for a full minute.

## Repair

Failure backoff is now represented as a timestamp, not a blocking sleep. On failure the orchestrator records `last_failure_at`, sets a configurable retry deadline (`ML_RETRAIN_FAILURE_COOLDOWN_S`, default 60 seconds), returns immediately to IDLE, and releases the mutation lease through the existing outer `finally`. `can_retrain` enforces both the short failure cooldown and the existing successful-retrain cooldown. Health exposes the last failure and remaining failure cooldown.

This changes scheduling only. It does not relax model validation, distributed mutation ownership, shared successful-retrain cooldown, shadow qualification, or ModelRegistry promotion gates.

## Regression coverage

Source tests assert that the failed path does not call `asyncio.sleep`, returns to IDLE with a live cooldown, and becomes eligible again after the timestamp expires. No executed-test claim is made until a runner provides evidence.
