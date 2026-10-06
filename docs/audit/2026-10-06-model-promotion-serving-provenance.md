# Model promotion serving-provenance gate — 2026-10-06

## Finding

ModelRegistry.register() could record symbol, timeframe_s, and
target_horizon_bars, but ModelRegistry.promote() did not require them. A
candidate could therefore pass statistical, P&L, artifact and trade-evidence
checks, become the active version, and only then discover at inference time that
nobody could prove which instrument, bar duration, or forecast horizon it was
valid for.

## Repair

Promotion now has a fail-closed serving-provenance gate immediately after
training-data recency and before statistical quality. A candidate must record:

- at least one explicit instrument in symbol/symbols;
- a positive integer timeframe_s;
- one unambiguous positive target horizon resolved from target_horizon_bars and
  any legacy horizon/hold_period_bars fields.

Conflicting horizon fields are a refusal. Missing provenance does not receive a
default.

bootstrap_from_meta() now carries symbol(s), timeframe_s, and the explicit
target horizon into registration when metadata actually contains them. It does
not infer missing values.

Rollback remains the existing emergency pointer operation, but runtime model
eligibility independently requires serving provenance before a restored model
can score. No OOS/base-rate, P&L reconciliation, artifact-integrity,
trade-evidence, risk, broker, or live-money gate is weakened.

## Regression coverage

Promotion fixtures that are intended to reach later gates now carry explicit
serving provenance. New source tests assert that missing instrument, timeframe,
or horizon and contradictory horizons refuse before activation, while a
complete contract reaches the later P&L gate. No test-pass claim is made without
executable runner output.
