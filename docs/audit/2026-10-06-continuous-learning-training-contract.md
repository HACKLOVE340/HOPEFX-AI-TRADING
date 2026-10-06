# Continuous-learning challenger training contract — 2026-10-06

This change keeps challenger training in the same bar regime served by the
production inference engine: D1 by default, or H1 only when
`INFERENCE_TIMEFRAME=intraday` is explicitly configured. It removes the former
hard-coded M15 training path.

Candidate OOS classification evidence now uses `ml.oos_skill.oos_skill_metrics`,
the same base-rate and moving-block AUC confidence definition used by the
ModelRegistry promotion gate. A staging challenger is refused when the AUC
lower confidence bound is absent or not above chance.

Registry metadata records XAUUSD plus the serving timeframe and one-bar target
horizon. Sharpe, trade count, reconciled P&L, and live-promotion evidence remain
unmeasured and unchanged; no live-trading gate is relaxed.

Verification classification: regression tests are included in source. Normal
GitHub CI execution remains unverified until hosted jobs actually execute
steps; no test-pass claim is made by this document.
