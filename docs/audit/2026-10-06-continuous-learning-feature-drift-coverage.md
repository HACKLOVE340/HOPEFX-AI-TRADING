# Continuous-learning feature-drift coverage truthfulness — 2026-10-06

## Finding

The continuous-learning PSI baseline is built from causal historical OHLCV features, while the live scorer can include additional real-time/data-layer features. The detector correctly refused to fabricate historical values, but it silently iterated only the reference keys. A live-only scored feature could therefore accumulate observations forever without appearing in the drift report, and an empty PSI set was represented by score `0.0`, which could be mistaken for measured stability.

## Repair

`DriftDetector.coverage()` now compares the feature names actually observed from the scored model input with the feature names that have measured historical references. Drift reports include an explicit `measurement_status` of `unmeasured`, `partial`, or `measured`, plus measured, warming, and unreferenced feature counts/names. The continuous-learning health payload exposes the same coverage.

No historical values are invented for live-only features. If no PSI feature is actually measurable, the Prometheus drift gauge is written as NaN instead of zero while the compatibility `DriftReport.score` remains 0.0 and the details explicitly mark it unmeasured. Retraining is not triggered from unmeasured coverage.

## Regression coverage

Source tests pin fresh/unmeasured behavior, live-only feature visibility, partial coverage, and fully measured coverage. No test-pass claim is made without an executable runner.
