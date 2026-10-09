# LiveInferenceLoop eligibility and filter fail-closed repair — 2026-10-06

## Finding

InferenceEngine already calls ml.model_eligibility.active_model_eligibility()
before scoring. The separate LiveInferenceLoop did not. It refreshed the active
predictor and called predict_signal() directly, so an artifact rejected by the
authoritative eligibility gate could still be scored through this alternate
loop.

The same loop also caught SignalFilter failures and set filtered=True. In this
API, filtered mirrors FilterResult.passed, so True is permission to pass. A
missing/broken safety filter therefore failed open.

The currently committed active registry entry is explicitly marked
oos_leakage_contaminated=true, so preserving one authoritative eligibility
boundary matters even while that incumbent is blocked from normal inference.

## Repair

- LiveInferenceLoop now runs active_model_eligibility(symbol, expected_path=...)
  before every model score.
- An ineligible model is never called. The loop publishes only a neutral,
  explicitly blocked status signal with the eligibility code/reason for
  observability.
- SignalFilter exceptions now neutralize the signal and set filtered=False with
  filter_gate=signal_filter.
- Loop status exposes last_eligibility_code.
- Promotion/rollback identity refresh remains intact.

No model-promotion, risk, broker, live-money, artifact-integrity, OOS, P&L, or
trade-evidence gate is weakened.

## Verification boundary

Source regression coverage pins both alternate-path eligibility refusal and
SignalFilter fail-closed behavior. No test-pass claim is made without an
executable runner.
