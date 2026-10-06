# Daily serving session-boundary integrity — 2026-10-06

## Finding

The advanced daily model was trained from committed/Yahoo-style daily bars whose
source records a trade Date but no exchange-session close timestamp. The serving
helper used pandas resample("1D") on broker intraday bars, which defines UTC
calendar-day buckets. There is no repository evidence proving those UTC buckets
match the GC=F daily bars used for training, and the previous implementation
also included a developing partial current day.

That is train/serve skew, not a harmless formatting conversion.

## Repair

ensure_daily() no longer synthesizes a serving daily bar from intraday input in
daily mode. Intraday input now returns None so every repaired caller abstains or
uses its existing non-ML fallback. Native daily-like input remains eligible when
its cadence is measurable and sufficient. Explicit INFERENCE_TIMEFRAME=intraday
still passes through for a model that was deliberately retrained on intraday
bars.

to_daily() remains available as a transformation utility for research/offline
uses, but it is no longer the proof used by serving code.

A future daily live model may safely consume intraday data only after training
provenance records a session/bar-alignment contract and serving implements that
same boundary. This repair deliberately does not invent such metadata.

## Verification boundary

The unit contract now asserts that daily serving refuses H1 input instead of
calendar-resampling it. No passing-test claim is made without executable runner
output.
