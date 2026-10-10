# Shadow comparison semantics — 2026-10-06

Shadow sample counts now represent resolved paired observations, not raw model
scores. A score without a realized outcome does not increase the denominator.

For each resolved observation the challenger and champion are scored against the
same direction, with paired challenger-only wins, champion-only wins, ties, and
simulated one-unit directional returns. The shadow pre-screen requires both
accuracy improvement and return improvement over the champion.

Statistical significance is a one-sided paired binomial test over discordant
outcomes. If the significance dependency is unavailable, the gate fails closed.

A challenger can no longer be marked promoted without an authoritative
ModelRegistry `promote()` call. The registry's existing OOS, recency, Sharpe,
trade-evidence, P&L reconciliation, and artifact-integrity requirements remain
the final gate; shadow returns are not broker P&L.

Tests in this commit are source regression coverage only until GitHub runners
actually execute. No hosted test pass is claimed here.
