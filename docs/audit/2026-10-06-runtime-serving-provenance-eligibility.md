# Runtime serving-provenance eligibility — 2026-10-06

## Finding

The active-model eligibility gate proved artifact identity, leakage status,
instrument and OOS skill, but it did not require a declared model timeframe or
target horizon. Serving code could therefore accept a statistically eligible
artifact whose bar regime was unknown, or accept a measured serving frame whose
bar duration disagreed with the model's registry provenance.

## Repair

active_model_eligibility() now requires a positive registry timeframe_s and an
unambiguous target horizon. Callers may supply the measured serving timeframe;
a mismatch is rejected with TIMEFRAME_MISMATCH. Contradictory legacy/new target
fields are rejected through the same horizon resolver used by continuous
learning.

InferenceEngine now aligns/proves its serving frame first and then runs
eligibility against the measured interval. AdvancedModelPredictor independently
measures the frame passed directly to it and supplies that interval to the same
gate. LiveInferenceLoop applies the gate to its already-aligned frame.

The current incumbent remains blocked for its already-recorded leakage issue;
this change does not rewrite or bless its missing legacy timeframe metadata.

## Verification boundary

Source tests cover missing timeframe, missing/contradictory target horizon,
timeframe mismatch, and a complete eligible contract. No passing-test claim is
made without executable runner output.
