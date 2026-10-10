# Registry-bound live serving identity — 2026-10-06

## Finding

The shipped registry names xgb_horizon5_v3 as the active version, but
AdvancedModelPredictor hard-coded advanced_oos_v1 for every model it loaded.
The live inference engine copied that label into real ml:prediction events,
health, metrics, and drift evidence. A promoted artifact could therefore be
scored under the wrong version identity.

There was a second reachability defect: the live predictor singletons were
cached for process life. ModelRegistry.promote() changed the registry/current
pointer, but long-lived workers did not necessarily replace the object they
were serving. InferenceEngine.reload_model() also defaulted back to the
advanced_oos.pkl filename instead of the registry active artifact.

## Repair

A default AdvancedModelPredictor now resolves both path and version from the
active ModelRegistry entry. Immediately before deserialisation, it verifies
that the path is the active entry and ModelRegistry.verify(active_name) accepts
the exact bytes. Production-like environments refuse missing/unreadable
registry identity and inactive/unregistered paths. Local fixture/research paths
remain possible but use an explicit unregistered:<stem> label.

The module singleton notices registry identity changes and replaces its lazy
predictor. InferenceEngine and LiveInferenceLoop refresh against that singleton,
so promotion/rollback reaches long-lived workers on their next inference cycle.
InferenceEngine.reload_model() now defaults to the registry active model,
forces integrity verification/load before success, installs the verified
predictor into the singleton, and labels metrics with the registry version.

No promotion, OOS, base-rate, P&L reconciliation, trade-evidence, artifact,
risk, broker, or live-trading gate is bypassed or relaxed.

## Verification boundary

Source regression tests cover active identity selection, exact registry
binding, production refusal of a non-active path, singleton rotation, and
InferenceEngine cache rotation. No test-pass claim is made without executable
runner evidence.
