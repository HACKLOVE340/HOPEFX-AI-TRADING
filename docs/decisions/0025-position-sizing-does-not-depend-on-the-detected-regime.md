# 0025. Position sizing does not depend on the detected regime

- Status: accepted
- Date: 2026-10-28

## Context

F94. The 0.5x unknown-regime multiplier was removed from `risk/`, and regime detection has
consumers, but no sizing path in `risk/manager.py` or `risk/position_sizing.py` reads the regime.
Whether sizing should be regime-aware is a strategy decision.

## Options considered

- **Regime-agnostic sizing (current).** Costs: sizing does not adapt when the regime changes.
- **Regime-aware sizing.** Costs: needs a strategy specification of multipliers per regime, and changes every position's size once live.

## Decision

Regime-agnostic. The unknown-regime penalty stays removed, and regime detection is informational until a strategy specifies otherwise. Decided by the owner on 2026-10-28 (answered the register's decision question with the recommended option).

## Consequences

Easy: sizing is predictable and the 0.5x penalty cannot return silently. Hard: regime changes do not reduce risk automatically.

## Evidence

`python scripts/correction_register.py --id F94`, which checks that no `0.5 unknown` multiplier remains in `risk/`.
