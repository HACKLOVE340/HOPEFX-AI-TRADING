# Live model input completeness — 2026-10-06

## Finding

AdvancedModelPredictor aligned live columns to feature_names_in_, but any
required column absent from the live feature frame was created with value 0.0.
It also replaced every NaN/Inf in the final model input with zero. The model was
then scored and last_scored_features recorded that synthetic vector as genuine
serving evidence.

A missing feature is not evidence that its measured value is zero. This is
especially unsafe for unavailable macro/data-layer features and for price-scale
or standardized features whose zero has a real semantic meaning.

## Repair

- If the fitted estimator records feature_names_in_, every required feature must
  be present. Any missing required column causes a neutral abstention and the
  estimator is not called.
- The final ordered model matrix is coerced to numeric only for validation.
  Any non-finite/non-numeric required value causes a neutral abstention.
- Extra live columns may still be discarded when the model records its expected
  names; this is deterministic alignment, not fabrication.
- last_scored_features is populated only after the exact complete finite matrix
  is ready to be handed to predict_proba(), so drift/continuous-learning cannot
  treat a refused vector as a real score.

No trading/risk/model-promotion gate is weakened.

## Verification boundary

Source regression tests pin refusal of missing required features, refusal of
non-finite inputs, and exact ordered scoring of a complete finite vector. No
test-pass claim is made without executable runner output.
