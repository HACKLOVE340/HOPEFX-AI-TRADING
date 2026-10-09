# Continuous-learning distributed evidence leadership — 2026-10-06

## Finding

The production event bus uses Redis pub/sub. Pub/sub broadcasts each `ml:prediction` message to every subscribed API worker. The continuous-learning pipeline previously kept `_pending_predictions`, `_closed_bar_keys`, `_drift_bar_keys`, and shadow counters only in process memory. Local same-bar deduplication therefore prevented duplicate samples inside one worker but could not prevent the same real market bar being counted once per worker.

That is unsafe evidence amplification: worker count must not change the statistical sample size used for drift, shadow qualification, or eventual promotion decisions.

## Repair

A dedicated renewable Redis evidence-leadership lease now elects exactly one worker as the writer for drift/shadow evidence whenever distributed coordination is required (`APP_ENV=production` or `WEB_CONCURRENCY>1`). The prediction handler and monitoring loop both fail closed unless that lease is held. Non-leader monitor loops retry leadership on a short interval so a new worker can take over after the lease expires or is released.

The existing registry-mutation lease remains separate. Evidence leadership does not bypass or weaken ModelRegistry promotion, OOS, P&L reconciliation, artifact-integrity, trade-evidence, broker, or live-trading gates.

If shared Redis coordination is unavailable in distributed mode, the pipeline records no new drift or shadow sample and exposes the leadership error through health instead of silently falling back to per-process evidence.

## Regression coverage added

- Two pipeline instances sharing the same Redis coordination backend cannot both count the same prediction bar.
- Distributed evidence fails closed when Redis is degraded/unavailable.
- A second worker can acquire evidence leadership after the first releases it.

These are source regression tests added to the repository. This commit does not claim they executed successfully; GitHub Actions runner evidence must be evaluated separately.

## Conservative failover behavior

Pending/shadow observation state remains process-local. A leader loss can therefore discard uncommitted in-memory evidence and slow qualification, but the new lease prevents duplicate evidence from being manufactured across workers. Lost evidence is conservative; duplicated evidence is not. Durable evidence checkpointing can be added later if operational recovery requirements demand preserving in-flight shadow samples across worker replacement.
