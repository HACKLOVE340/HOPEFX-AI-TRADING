# Production-reachable shadow outcome chain — 2026-10-06

The continuous-learning subscriber now accepts only `type=prediction` events
that explicitly carry `scored=true`, a non-fallback model version, a decision
ID, instrument, measured timeframe, bar timestamp/close, probability, and named
numeric scored features.

A challenger score is staged by decision ID and does not count as evidence.
The pipeline resolves it from the configured AsyncTickStore only when the exact
anchor bar timestamp is present, a later bar exists, and that next bar has
completed.

The realized one-bar return then scores both champion and challenger on the same
market observation. Missing or expired anchors are discarded as unmeasured,
never substituted with an arbitrary bar. Duplicate decision IDs are ignored
within the pipeline instance.

Newly trained challengers are deployable to shadow only while their registry
state is `staging` and their symbol, positive serving timeframe, and one-bar
target provenance are complete. Loading still goes through the registry's
SHA-verified `load_model()`.

The monitoring loop resolves real outcomes before checking promotion. The final
promotion still calls the existing ModelRegistry trade/OOS/P&L/integrity gates.
No real-money trading is enabled.

Verification classification: source regression tests are committed, but hosted
normal CI is not claimed as passing until GitHub jobs execute real steps.


## Same-bar sample integrity

A market bar is the statistical unit. Repeated inference calls on the same
symbol/timeframe/bar timestamp — including calls with fresh decision IDs — do
not create additional shadow samples. While unresolved, a newer score replaces
the pending view for that bar; after resolution or expiry, that bar is closed
and cannot be reopened. This prevents API/request frequency from inflating the
shadow sample count or paired significance test.


## Cross-worker mutation safety

Production can launch several Uvicorn workers, so the Python singleton is not
treated as a cluster singleton. Retraining/registration and promotion now share
one owned Redis mutation lease. The lease uses an owner token with compare-and-
renew and compare-and-delete semantics, so one process cannot release another
process's lock. A successful retrain also leaves a shared Redis cooldown marker
for the configured cooldown period, preventing a second worker from retraining
sequentially as soon as the operation lease is released.

When `APP_ENV=production` or `WEB_CONCURRENCY>1`, missing/degraded Redis
coordination refuses model mutation. Ordinary inference may degrade
independently, but retraining, registry writes, and promotion never fall back to
unsafe per-process coordination.
