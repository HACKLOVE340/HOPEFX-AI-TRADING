# Prediction-drift production wiring — 2026-10-06

## Finding

The admin prediction-drift endpoints instantiated `ml.drift_detector`, but no production scoring path called `record_prediction()`. Even if one process had recorded values manually, every API worker owned a separate singleton, so a request routed to another worker could return a different empty window. Class existence and endpoint reachability were therefore not evidence that prediction drift was being measured.

## Repair

The existing `ml:prediction` stream is now the source. Only the continuous-learning evidence leader records model-output drift, and only after the event has passed the real-score contract and the symbol/timeframe/bar deduplication gate. This preserves the one-real-market-bar/one-statistical-sample invariant across Redis pub/sub workers.

After each admitted probability, the leader publishes the complete prediction-drift report to `hopefx:ml:prediction-drift:report` in Redis. Both admin API surfaces now read that deployment-shared snapshot. If a distributed/production deployment cannot read shared state, the API reports `shared_state_unavailable`; it does not present process-local state as a deployment-wide verdict.

The live predictor identifies the packaged advanced model as `advanced_oos_v1` while its measured OOS probabilities live in `advanced_oos_meta.json`. That exact known serving-version alias now resolves to the measured sidecar. Unknown versions remain `reference_insufficient` rather than borrowing another model's distribution.

## Failover semantics

The shared report survives ordinary request routing and worker disagreement. The evidence leader's in-memory sliding window is still conservative across a leader replacement: a new leader starts a fresh window and publishes the resulting warming/unmeasured state after the next admitted bar. It does not inherit or fabricate samples it cannot prove.

## Verification evidence

Source regression coverage was added for versioned reference resolution, shared report publication/reading, and fail-closed behavior when deployment-shared Redis state is unavailable. No test-pass claim is made without executable runner output.
