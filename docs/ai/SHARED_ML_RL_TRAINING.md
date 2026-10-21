# Shared ML/RL Training Data and Candidate Lifecycle

**Status:** implementation contract; a candidate build is not a production model release.

## What is shared

The supervised ML pipeline and the RL policy share a provenance-backed **experience dataset and prediction stream**, not optimizer weights. A calibrated XGBoost classifier and PPO policy have different architectures, objectives, and parameter spaces; copying gradients or raw weights between them would be mathematically invalid and unsafe. Instead, each RL observation receives a frozen, out-of-fold ML probability, normalized binary entropy, and an availability bit. The ML prediction's artifact hash, fold, dataset manifest, source bar, and decision bar travel with it. RL transitions then record the action, reward, next state, model identity, and source sample in the same tenant-scoped event store.

Only matured, labeled market observations train the supervised fold estimators. Decisions and outcomes are retained as separate, decision-linked events for calibration, evaluation, and future explicitly approved research; free-form LLM text is not fed into the price-direction target. This keeps market truth distinct from user satisfaction, tool success, or realized trading P&L.

## End-to-end lifecycle

1. **Ingest:** timestamped OHLCV candles are sorted and checked for required columns, duplicate timestamps, numeric features, and timezone-aware timestamps.
2. **Prepare:** `build_extended_features(..., use_filtered_target=True, drop_unlabelled=False)` retains feature-complete bars while leaving low-move and not-yet-mature labels missing. Features are fitted/transformed inside each fold; no global scaler is fitted across future rows.
3. **Validate/split:** use expanding chronological folds. A training label is admitted only when `label_end_at < first_test_timestamp`. The latest 20% is reserved as final OOS and is never used to fit fold models or the final OOS model. The default initial supervised warmup is 40% of the full row timeline, with five OOF blocks in the pre-holdout prefix.
4. **Predict:** each fold model predicts every feature-complete bar in its future test block, including bars whose filtered target is missing. `normalized_binary_entropy(p)` gives uncertainty in `[0,1]`. A separate final-prefix model predicts the final OOS suffix. OOF and final-OOS outputs are distinct roles and artifacts.
5. **Align to RL:** a prediction made after bar `t` closes is supplied to the RL state on the next decision bar, not on bar `t`. In the evaluation environment, the final pre-boundary OOF signal may initialize the first holdout state. Training transitions whose reward-end timestamp reaches the final OOS boundary are excluded.
6. **Persist:** write a content-addressed dataset manifest, market-observation events, labels with their future `available_at`, and model-attributed prediction events. The append-only store is tenant-scoped, idempotent, secret-screened, size-limited, and payload-hashed. RL transitions use a stable `decision_id` and share dataset/sample/model provenance.
7. **Train candidate:** call `RLAgentTrainer.train_shared_candidate(candles=..., bundle=..., experience_store=...)` as an explicit offline operation. It requires the exact tenant-persisted dataset manifest, complete prediction events, and the matching OHLCV snapshot hash. PPO trains in a separate candidate artifact path against OOF signals only, persists decision-linked transitions, then evaluates once on the final OOS range. Candidate metrics and artifact checksum are persisted in a second immutable manifest with `promotion_state="candidate_requires_review"` and `serving_state="not_serving"`.
8. **Review and promote:** compare against an approved baseline, review drawdown, costs, calibration, leakage checks, drift and robustness, then use an explicit superadmin-plus-verified-2FA approval flow. Dataset creation, training, evaluation, or a passing score does not activate a model. The shared PPO candidate is not currently wired to a production activation adapter; normal `RLAgent.load()` rejects its review-only sidecar, `candidate_only` agents cannot use the production `predict()` interface, and `NuclearHopeFXSupervisor` refuses review-only artifacts and policies outside its separate 7-observation/4-action contract.

The legacy raw-bar `/api/ml/rl/train`, `/api/ml/rl/walk-forward`, background ML router triggers, `RLAgentTrainer.train()`, `walk_forward_eval()`, and `TrainingManager` PPO dispatch are retired and fail closed. Ordinary `RLAgent` instances cannot train into a serving artifact directory. This avoids a second, unproven path that bypasses the durable OOF/final-OOS contract.

## Durable schema

Alembic revision `f3c4d5e6a7b8` adds:

- `training_dataset_manifests`: immutable content-addressed dataset/candidate manifests, tenant, manifest type, optional source manifest, canonical JSON and SHA-256.
- `learning_experience_events`: append-only observation, label, ML prediction, decision/outcome, and RL-transition events with event/idempotency identity, `occurred_at`, `available_at`, tenant, dataset/sample, decision/parent, symbol/timeframe, model hash, fold, canonical payload JSON, payload hash and event hash.

A decision and its eventual outcome use the same `decision_id`. An RL transition's `decision_id` names the RL action; its payload carries the source ML sample and the action/reward/next-state. `available_at` is the point at which the fact could have been known; a label becomes available only when its forward horizon has matured. PostgreSQL RLS uses `app.current_tenant_id`; immutable triggers reject update/delete. SQLite unit tests verify application contracts and schema only, not PostgreSQL RLS behavior.

## Manifest fields

`hopefx.shared_learning_manifest.v1` records at least:

- tenant, symbol, timeframe, UTC creation time, source code revision;
- feature/target source SHA-256 plus, for candle-built bundles, the ordered timestamped OHLCV snapshot SHA-256; feature-set version and ordered feature-name hash/count;
- exact target rule and target-rule hash, target class/unlabelled counts, label horizon;
- split policy, warmup/OOF/holdout boundaries, each fold's train/test sizes and dates, purged indices, last label-availability time, model artifact path and SHA-256;
- final-OOS model identity and labeled-only evaluation metrics;
- probability-uncertainty formula and RL state schema version/dimension contract;
- candidate-only/promotion state and reproducibility settings.

The manifest ID is SHA-256 of its canonical JSON excluding `manifest_id`. A candidate manifest names the source dataset manifest and separately hashes the RL artifact. It does not replace the source data manifest.

## Current target semantics and timing

The current filtered target enters at `open[t+1]`, exits at `close[t+horizon]`, and assigns 1 when the return is positive. Bars with `abs(exit-entry) < min_move_atr * ATR14` are unlabelled, not mislabeled as down; the newest horizon bars also remain unlabelled. `label_end_at` is the timestamp of the exit bar. This maturity timestamp, rather than a row-count-only gap, drives purging.

A feature row at `t` is available after the close of `t`; the corresponding RL state is keyed to the next decision bar. Training transitions are kept only if their next reward mark remains strictly before the final holdout. Missing, mis-role, invalid, future-available, or hash-invalid signals fail closed when shared-signal mode is enabled. The legacy 35-dimensional RL state remains unchanged unless the versioned shared-signal mode is explicitly selected; v2 adds three features and has 38 dimensions.

## Example entry points

```python
from ai.learning.experience_store import DurableLearningStore
from database.connection import SessionLocal
from ml.shared_learning import build_shared_learning_bundle_from_candles

store = DurableLearningStore(session_factory=SessionLocal, tenant_id=tenant_id)
bundle = build_shared_learning_bundle_from_candles(
    candles,
    tenant_id=tenant_id,
    symbol="XAU_USD",
    timeframe="H1",
    code_revision=git_revision,
    artifact_dir=model_dir / "shared-learning" / run_id,
)
store.persist_bundle(bundle)
train_state_signals = bundle.to_rl_signal_map("oof")
evaluation_state_signals = bundle.to_rl_signal_map("final_oos", include_oof_context=True)

# After `store.persist_bundle(bundle)`, candidate training is offline and writes
# into a new candidate-only artifact directory. It never replaces a serving file.
from ml.rl_agent import RLAgentTrainer

candidate = RLAgentTrainer().train_shared_candidate(
    candles=candles,
    bundle=bundle,
    experience_store=store,
    timesteps=20_000,
    seed=42,
)
assert candidate.promotion_state == "candidate_requires_review"
```

The shared RL trainer is an explicit offline operation. It requires the durable store and a tenant-scoped dataset; it does not run at service startup. It rejects modified candle snapshots, incomplete persisted ML prediction events, and any final-OOS environment used for fitting. Operators should first run the pipeline with a fixed historical snapshot, validate the manifest and splits, and compare the OOS candidate to the approved baseline. Do not run long training, download broker data, or promote a candidate as part of CI.

## Reproducibility and safety checks

- Preserve source candles and candidate artifacts; never rewrite the approved serving artifact during candidate training.
- Pin the code revision, target/feature versions, data hash, split boundaries, feature order, random seed, estimator recipe, model hashes, and tenant.
- Require increasing, unique timestamps, finite numeric features, mature labels, both classes in every fit, no duplicate idempotency key with different content, and no feature/event payload containing a credential-shaped value.
- Test label maturity at irregular gaps, purge boundaries, OOF/final role separation, next-bar availability, holdout reward isolation, cross-tenant reads, immutable updates/deletes, duplicate writes, event-to-decision linkage, manifest tampering, missing signal, and legacy-state compatibility.
- Report failures and insufficient evidence. Do not convert missing results to zero, infer that a model learned successfully from artifact creation, or present a local SQLite test as PostgreSQL proof.
