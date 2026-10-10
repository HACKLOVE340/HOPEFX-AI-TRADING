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


The isolated challenger artifact is stamped with the repository's current
`FEATURE_SET_VERSION` before serialization. Shadow deployment also runs
`assert_feature_set_compatible()` after the SHA-verified registry load, so a
stale or redefined feature contract cannot accumulate comparison evidence and
cannot become a candidate that later fails immediately when served.


Startup wiring is fail-closed for this optional component: the component registry
now declares both `model_registry` and `event_bus` as dependencies, and the
factory refuses to report a running continuous-learning pipeline when either
instance is absent. Redis outage is still supported through the EventBus local
fallback; an absent EventBus object is not.
