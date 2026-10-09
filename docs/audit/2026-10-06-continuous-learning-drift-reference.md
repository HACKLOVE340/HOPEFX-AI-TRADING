# Measured continuous-learning drift reference — 2026-10-06

The continuous-learning startup no longer looks for a get_training_features()
method that the production AsyncTickStore does not implement.

PSI reference distributions are now built from real durable XAUUSD OHLCV bars
at the same D1/H1 serving regime used by continuous learning, using the
repository's canonical extended feature builder. A feature is admitted only
when it has enough finite historical samples.

If the durable store is unavailable, history is insufficient, or feature
construction fails, the reference remains explicitly unmeasured. The code does
not synthesize a distribution from means/standard deviations and does not report
an empty reference as evidence of "no drift".

Pipeline health now exposes drift_reference_ready and
drift_reference_feature_count so operators can distinguish measured drift
monitoring from an uninitialized detector.

This change does not alter ModelRegistry promotion gates, broker execution, or
live-trading enablement. Regression tests are source-side evidence only until
GitHub Actions executes real job steps.
