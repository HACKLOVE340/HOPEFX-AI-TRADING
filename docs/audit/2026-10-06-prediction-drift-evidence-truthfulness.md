# Prediction-drift evidence truthfulness — 2026-10-06

## Finding

`ml/drift_detector.py` backed the admin model-drift endpoints, but when a model had no measured OOS probability distribution it generated a seeded random distribution around 0.5 and treated that synthetic data as the training reference. The service could then present an unmeasured model as statistically stable. Its SciPy failure path also replaced a failed KS test with a mean-shift heuristic while still emitting fields named `ks_statistic` and `p_value`, including a fabricated p-value of 0.01 or 0.5.

The service also loaded metadata from a working-directory-relative `ml/saved_models` path, bypassing the repository's configured-first model path resolver.

## Repair

- Missing reference metadata now remains `reference_insufficient`; no random neutral prior is created.
- Reference probabilities are required to be finite values in [0, 1].
- Missing/broken SciPy now yields `evaluation_unavailable` with `p_value=None`, `ks_statistic=None`, and no drift verdict. No heuristic is relabelled as a KS test.
- Default metadata discovery uses `ml.model_paths.find_model_file()`, respecting `ML_MODEL_DIR` and packaged fallback semantics. Tests can inject an isolated directory explicitly.
- Invalid live probabilities are ignored rather than admitted as statistical evidence.
- Aggregate status now refuses to call the deployment `stable` unless every reported model is measured and stable. It exposes measured/unmeasured counts and per-status counts.

## Scope boundary

This commit repairs the truthfulness of the model-output drift service itself. It does not claim that every production scorer is already feeding that process-local service. Production reachability/shared-state wiring remains a separate verification item and must not be inferred from the existence of these classes or endpoints.

## Verification evidence

Regression tests were updated to pin the fail-closed semantics above. They are source coverage only until an executable runner provides actual test output; this audit note does not claim they passed.
