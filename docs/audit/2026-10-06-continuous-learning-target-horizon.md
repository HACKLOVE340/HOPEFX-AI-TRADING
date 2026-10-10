# Continuous-learning target-horizon alignment — 2026-10-06

## Finding

The active registry version is xgb_horizon5_v3. Its registry provenance records
horizon=5 and hold_period_bars=5, and advanced_oos_meta.json records the same
five-bar target. Continuous learning nevertheless trained challengers with a
one-bar target, admitted only one-bar shadow models, and resolved each pending
prediction against the first later bar.

That made champion/challenger evidence incomparable to the serving objective.
A prediction may be wrong one bar ahead and correct five bars ahead, so the
mismatch could reverse paired wins/losses and distort shadow returns.

## Repair

- ModelRegistry now resolves one unambiguous target horizon from
  target_horizon_bars, horizon, and hold_period_bars. Multiple present fields
  must agree. Missing, contradictory, non-integral, or non-positive values are
  unmeasured.
- AdvancedModelPredictor carries the active registry horizon with the exact
  serving path/version identity.
- Real prediction events carry target_horizon_bars. Production does not emit
  continuous-learning evidence if the scorer cannot prove that horizon.
- Retraining inherits the active champion horizon. Feature labels, the purge
  gap, AUC bootstrap block length, and registered challenger provenance all use
  that same horizon.
- Shadow prediction compares only matching symbol, timeframe, and target
  horizon contracts.
- Pending observations persist their horizon. Outcome resolution requires the
  exact bar at anchor + H * timeframe and never substitutes another later bar.

No ModelRegistry promotion, OOS/base-rate, P&L reconciliation, trade-evidence,
artifact-integrity, risk, broker, or live-money gate is weakened.

## Verification boundary

Source regression coverage pins legacy five-bar provenance, active-horizon
inheritance, exact fifth-bar outcome resolution where the one-bar direction is
opposite, wrong-horizon shadow refusal, and five-bar training/bootstrap
configuration. No test-pass claim is made without executable runner evidence.
