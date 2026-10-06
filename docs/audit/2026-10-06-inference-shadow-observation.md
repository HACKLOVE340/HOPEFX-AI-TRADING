# Inference-to-shadow observation contract — 2026-10-06

Source-side repair: the live inference engine now emits `ml:prediction` only
after an actual model score and serializes `last_scored_features`, the exact
named matrix the predictor scored. The event also carries the measured bar
timestamp, close, and timeframe needed for later outcome resolution.

Fallbacks, abstentions, missing scored vectors, or unmeasured bar provenance
emit no continuous-learning observation. This does not alter any trading or
ModelRegistry promotion gate.

Verification classification: regression tests are included, but hosted normal
CI remains UNVERIFIED while GitHub jobs are failing before checkout with
`steps=null` and no job log blob. No test-pass claim is made here.
