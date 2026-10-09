# Continuous-learning observation integrity — 2026-10-06

Drift and shadow statistics now use a completed market bar as the statistical
sample instead of an API-call count.

Repeated real scores for the same symbol/timeframe/bar are admitted to the PSI
window only once, preventing request frequency from manufacturing feature-drift
evidence.

Pending outcome resolution is also protected by an in-process asyncio lock.
The prediction subscriber and hourly monitor can therefore overlap without
crediting the same realized bar twice.

This is additive safety hardening. It does not relax ModelRegistry promotion,
trade-evidence, P&L reconciliation, broker, or live-trading gates. Tests are
committed as source regression coverage; hosted CI remains separately verified.
