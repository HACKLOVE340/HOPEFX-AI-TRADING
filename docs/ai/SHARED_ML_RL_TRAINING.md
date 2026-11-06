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
8. **Review-only suggestion approval:** the separate `/api/mlops/shared-rl/candidates/{candidate_manifest_id}/approve` route records a superadmin+2FA review with three bounded evidence references. It creates an immutable activation manifest for the prevalidated suggestion API; it does not set the tenant production pointer or touch the normal model registry. The matching `/activations/{id}/predict` path checks persisted signal/decision provenance, logs the exact 38-value `rl_state` and linked `component_output`, and returns only `execution="not_submitted"`. Revocation appends an immutable event and makes that activation unusable.
9. **Production activation:** use `/api/mlops/shared-rl/candidates/{candidate_manifest_id}/activate` as superadmin with verified 2FA. The request requires a written note, explicit leakage/final-OOS/cost-and-risk/live-feed checklist, and the expected current manifest ID for compare-and-swap. Activation appends an immutable tenant event and transactionally updates the tenant/symbol/timeframe pointer. Training, evaluation, the review-only approval flow, or a passing score never activates a production policy. The pointer is checked on every serving call; audited deactivation clears it and invalidates cached adapters.
10. **Serve live advice:** `SharedRLServingAdapter` resolves only the tenant pointer, verifies the PPO and bundled final-OOS classifier bytes against the immutable candidate manifest/checksum sidecar, then builds the exact 38-value v2 vector: 32 market features, position, clipped fractional unrealized return (same `(mark-entry)/entry` measure as `ForexTradingEnv`), normalized held steps, ML up-probability, normalized entropy, and availability bit. It reproduces the bundled classifier feature order/version/horizon/threshold. A candle is unavailable until its explicit close time, or—when the feed provides only a timestamp—timestamp plus timeframe. The 32 technical features require at least 100 OHLCV bars; shorter histories, missing symbols, or incomplete/invalid fields cause an explicit no-advisory result. The system never pads, fabricates, or borrows another symbol/tenant's history. With `SHARED_RL_ADVISORY_ENABLED=true`, a deployment injects a trusted tenant context provider and tenant-private sink into the signal engine; outputs are not added to global broadcasts and never alter trade direction, submit orders, or bypass consensus, kill-switch, risk, sizing, or human-approval controls. The flag defaults off.
11. **Explain:** the platform facts supplied to both the online assistant and its keyless offline-text fallback describe both review-only suggestion approval and pointer-based production serving. These facts are explanatory only: the assistant cannot activate a model, inspect another tenant's events, or approve a trade.

The legacy raw-bar `/api/ml/rl/train`, `/api/ml/rl/walk-forward`, background ML router triggers, `RLAgentTrainer.train()`, `walk_forward_eval()`, and `TrainingManager` PPO dispatch are retired and fail closed. Ordinary `RLAgent` instances cannot train into a serving artifact directory. This avoids a second, unproven path that bypasses the durable OOF/final-OOS contract.

## Durable schema

Alembic revision `f3c4d5e6a7b8` adds the immutable manifests/events; revision `7e3a9c2f6b41` adds the active-policy projection:

- `training_dataset_manifests`: immutable content-addressed dataset/candidate manifests, tenant, manifest type, optional source manifest, canonical JSON and SHA-256.
- `learning_experience_events` (from `f3c4d5e6a7b8`): append-only market observation, live `rl_state`, label, ML prediction, decision/outcome, component output, and RL-transition events with event/idempotency identity, `occurred_at`, `available_at`, tenant, dataset/sample, decision/parent, symbol/timeframe, model hash, fold, canonical payload JSON, payload hash and event hash.
- `shared_rl_serving_pointers`: mutable per-tenant/symbol/timeframe active-candidate projection used for bounded serving lookups. Each pointer update is in the same transaction as its append-only `rl_policy_activation` event; PostgreSQL RLS scopes it to `app.current_tenant_id`.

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

Each PPO candidate also contains its exact final-OOS classifier as
`shared_ml_final_oos.joblib`, plus its relative path, SHA-256, ordered feature
names/hash, feature-set version, horizon and `min_move_atr`. The PPO zip and
classifier are covered by the candidate directory's `model_checksums.json`.
`HOPEFX_RL_CANDIDATE_ROOT` must resolve to the same candidate root used by the
offline trainer; paths are relative to that root and traversal/symlink escapes
are refused.

## Current target semantics and timing

The current filtered target enters at `open[t+1]`, exits at `close[t+horizon]`, and assigns 1 when the return is positive. Bars with `abs(exit-entry) < min_move_atr * ATR14` are unlabelled, not mislabeled as down; the newest horizon bars also remain unlabelled. `label_end_at` is the timestamp of the exit bar. This maturity timestamp, rather than a row-count-only gap, drives purging.

A feature row at `t` is available after the close of `t`; the corresponding RL state is keyed to the next decision bar. Training transitions are kept only if their next reward mark remains strictly before the final holdout. Missing, mis-role, invalid, future-available, or hash-invalid signals fail closed when shared-signal mode is enabled. The legacy 35-dimensional RL state remains unchanged unless the versioned shared-signal mode is explicitly selected; v2 adds three features and has 38 dimensions.

## Example entry points

```python
from ai.learning.experience_store import DurableExperienceStore
from database.connection import SessionLocal
from ml.shared_learning import build_shared_learning_bundle_from_candles

store = DurableExperienceStore(SessionLocal, tenant_id=tenant_id)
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

The superadmin-only activation API is `POST /api/mlops/shared-rl/candidates/{candidate_manifest_id}/activate`.
Its body includes `tenant_id`, `expected_active_manifest_id` (null only when no
policy is active), an idempotency key, an approval note, and four explicit review
booleans: `reviewed_leakage`, `reviewed_oos`, `reviewed_costs_and_risk`, and
`reviewed_live_feed`. A stale expected ID returns a conflict; artifact or
provenance failures reject activation. The read-only status route is
`GET /api/mlops/shared-rl/{tenant_id}/{symbol}/{timeframe}` and has the same
superadmin-plus-2FA guard. Fail-closed deactivation is
`POST /api/mlops/shared-rl/{tenant_id}/{symbol}/{timeframe}/deactivate`; it
requires the expected currently active candidate, an idempotency key, and an
audit note, then atomically clears the pointer and appends a deactivation event.
Replaying the same operation is safe even if server-generated timestamps differ;
reusing the key with different intent is rejected. Re-activation of an earlier
reviewed candidate is a separate explicit activation request with a fresh
compare-and-swap expectation. No promotion request is made by training code or
by the assistant.

The shared RL trainer is an explicit offline operation. It requires the durable store and a tenant-scoped dataset; it does not run at service startup. It rejects modified candle snapshots, incomplete persisted ML prediction events, and any final-OOS environment used for fitting. Operators should first run the pipeline with a fixed historical snapshot, validate the manifest and splits, and compare the OOS candidate to the approved baseline. Do not run long training, download broker data, or promote a candidate as part of CI.

## Reproducibility and safety checks

- Preserve source candles and candidate artifacts; never rewrite the approved serving artifact during candidate training.
- Pin the code revision, target/feature versions, data hash, split boundaries, feature order, random seed, estimator recipe, model hashes, and tenant.
- Require increasing, unique timestamps, finite numeric features, mature labels, both classes in every fit, no duplicate idempotency key with different content, and no feature/event payload containing a credential-shaped value.
- Test label maturity at irregular gaps, purge boundaries, OOF/final role separation, next-bar availability, holdout reward isolation, cross-tenant reads, immutable updates/deletes, duplicate writes, event-to-decision linkage, manifest tampering, missing signal, and legacy-state compatibility.
- Report failures and insufficient evidence. Do not convert missing results to zero, infer that a model learned successfully from artifact creation, or present a local SQLite test as PostgreSQL proof.

## Cross-engine experience and assistant feedback

ML predictions, RL transitions, operational decisions, assistant outputs, and explicit user feedback use the same tenant-scoped, append-only experience store; they do not share optimizer weights. Online and offline answers from both `/api/chat` and `/api/brain/chat` register an `assistant_context` manifest tied to the curated knowledge and prompt-template digests, then append an `assistant_turn` plus a versioned component output. Only provider/model labels, mode, image-attached boolean, tool count, output SHA-256, and safe status fields are retained. Raw user prompts, assistant text, image bytes, tool results, and conversation transcripts are never written to this training store. The assistant returns the opaque output event ID; `POST /api/chat/feedback` accepts only `helpful` or `needs_correction` for an output owned by the authenticated tenant.

These feedback labels remain a distinct task and are never converted into price-direction labels, trade rewards, or RL actions. The shared store enables provenance-aware joins and separately supervised objectives, not gradient/weight transfer between an LLM, an agent, XGBoost and PPO. Offline `ai.assistant.service.offline_text` is grounded in curated code-backed facts, including this lifecycle and its current serving boundary; online answers receive the same operational knowledge brief through the assistant reference layer.

## External design references (patterns only)

No external source code, assets, prompts, branding, or schemas were copied. The implementation keeps the project’s pinned references and licensing boundaries:

- [OrgoAI/BOPS at `62c7f98d8873707cf792ee518e06868d4f622cde`](https://github.com/OrgoAI/bops/tree/62c7f98d8873707cf792ee518e06868d4f622cde) — governed, explicit task/approval boundaries. FSL-1.1-ALv2: patterns only; no code reuse.
- [morluto/REA at `093ce695f0a7c3407c7fde520ed8b20c0981b408`](https://github.com/morluto/rea/tree/093ce695f0a7c3407c7fde520ed8b20c0981b408) — evidence-linked inspection and traceable claims. MIT; no code copied.
- [NautilusTrader at `6875261266758e379d7af4213b327ea78fa8da01`](https://github.com/nautechsystems/nautilus_trader/tree/6875261266758e379d7af4213b327ea78fa8da01) — deterministic time/replay and separation of backtest outputs from live decisions. LGPL-3.0; patterns only.
- [Freqtrade/FreqAI at `23eeadc864352d3c1af8b6cf80bdf30ff17849a3`](https://github.com/freqtrade/freqtrade/tree/23eeadc864352d3c1af8b6cf80bdf30ff17849a3) and its [pinned feature-engineering guide](https://github.com/freqtrade/freqtrade/blob/23eeadc864352d3c1af8b6cf80bdf30ff17849a3/docs/freqai-feature-engineering.md) — train/live feature parity and explicit prediction lifecycle. GPL-3.0; patterns only.

## Serving API contracts

- Approval body: `tenant_id` and exactly three safe references: `final_oos_evidence`, `baseline_comparison`, `state_compatibility`. Approval requires the authenticated superadmin token’s verified 2FA claim.
- Prediction body: `tenant_id`, the 32 technical values, position/PnL/held steps, the version-2 `LiveStateSignal`, timezone-aware decision/source timestamps, and both `decision_id` and `decision_event_id`. The event must be a stored `decision` in the same tenant/dataset and carry the same sample ID. The adapter verifies that request timestamps match persisted decision and ML-source event times, and checks the signal’s source dataset/model/sample hashes, exact preceding bar, availability, age, probability and normalized entropy before constructing `[32 technical, position, clipped PnL, normalized held steps, probability, entropy, 1]` using server time.
- The exact 38-value input is persisted as an idempotent `rl_state` child of the market decision, with the source ML uncertainty and model provenance. The PPO `component_output` references that state event and the root `decision_event_id`; retries return the original immutable records. Failure to verify or persist means no suggestion is served. The route has no broker/order dependency and returns `execution="not_submitted"`; order submission remains a separately authorized operation through the existing risk manager, kill switch, and broker controls.
- Revocation body: `tenant_id` and a bounded `reason_code`; the actor must again be superadmin plus verified 2FA. The event is append-only and idempotent.
