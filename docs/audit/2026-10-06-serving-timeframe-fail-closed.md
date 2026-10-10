# Serving timeframe fail-closed alignment — 2026-10-06

## Finding

The daily-model serving path could fail open. ml/daily_aggregator.py returned the
original frame when timestamps were missing, required OHLCV columns were absent,
or resampling raised. ensure_daily() could therefore leave an unknown, weekly,
or failed intraday frame eligible for a model trained on daily bars.

Several callers compounded the issue. InferenceEngine, StrategyEngine, and the
advanced SignalEngine path conditioned alignment on needs_resampling() and
swallowed alignment errors. LiveInferenceLoop did not perform daily alignment
before direct scoring at all. A failed or unprovable timeframe could therefore
reach a daily-trained model.

## Repair

- to_daily() now returns None when a daily serving frame cannot be proved:
  non-DatetimeIndex, missing OHLCV columns, or a resampling failure.
- ensure_daily() in daily mode requires measurable timestamp cadence. It
  resamples sub-20-hour input, accepts only a daily-like 20–36-hour median
  cadence, and rejects wider/irregular cadence such as weekly bars. Intraday
  mode remains an explicit pass-through for models configured for that regime.
- InferenceEngine always calls ensure_daily() and abstains on None or alignment
  exceptions instead of continuing with the original frame.
- LiveInferenceLoop aligns the frame before macro features, prediction, and the
  signal filter; an unproven timeframe emits no model score.
- StrategyEngine's ML branch falls back to its existing EMA path when the
  serving timeframe is unproven rather than scoring the raw frame.
- SignalEngine's advanced ML path returns neutral when alignment fails or the
  timeframe contract is unproven.

This repair does not change ModelRegistry promotion, OOS/base-rate, P&L
reconciliation, artifact-integrity, trade-evidence, broker, risk, or live-money
gates.

## Verification boundary

Unit/source regression coverage was updated for missing timestamps, missing
OHLCV fields, resampling failure, and weekly cadence refusal. No passing-test
claim is made until an executable runner supplies actual test output.
