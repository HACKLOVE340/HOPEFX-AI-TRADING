# 0024. An affiliate is granted the next tier up, not the highest tier they qualify for

- Status: accepted
- Date: 2026-10-28

## Context

AFF-TIER. `monetization/affiliate.py::check_level_upgrade` returns the first qualifying tier
above the current one, so an affiliate whose numbers already clear a higher tier is granted one
step. Whether tiers should be skippable changes what the platform pays, which is commercial.

## Options considered

- **One step per conversion (current policy).** Costs: an affiliate may be paid below the tier their numbers earn, until later conversions trigger further checks.
- **Grant the highest qualifying tier.** Costs: raises commission cost immediately; the pinned test must be rewritten, and the change needs a commercial sign-off on the new spend.

## Decision

One step per conversion. The shortfall is visible through `highest_qualifying_level()` and `tiers_behind()`, so paying below the earned tier is a visible choice. Decided by the owner on 2026-10-28 (answered the register's decision question with the recommended option).

## Consequences

Easy: no change to what is paid today, and the gap is measurable. Hard: an affiliate who clears two tiers at once waits for later conversions to reach the higher one.

## Evidence

`python scripts/correction_register.py --id AFF-TIER` and `tests/unit/test_affiliate_commissions_conserve.py`.
