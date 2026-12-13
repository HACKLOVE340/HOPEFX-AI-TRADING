# Rerun rule for interrupted pre-registered trials (2026-12-13)

Status: standing rule for every pre-registered trial family (for example the 21-asset
U1-U4 family in `QUANT_UNIVERSE21_2026-11-30.md` and the Asia vs US hours test).
Source: relayed on 2026-12-13 by the coordinating session as the owner's rule, given on a
voice call. The owner's own words were not attached to the relay, so this file records
the rule as relayed.

## The rule

If a pre-registered run is interrupted (usage limit, crash, network loss) and is redone,
the rerun is the same trial, under the same pre-registered trial id. It counts once, and
the results section notes the interruption.

## Limits (what keeps the rule honest)

1. **Only when no result was seen.** The rule applies only if the interrupted run printed,
   wrote or showed no result of any trial in the family: no Sharpe, p-value, drawdown,
   per-asset figure or verdict. If anything was seen, the rerun is a second look and is a
   new trial.
2. **Only when the trial definition is unchanged.** The universe, data sources, signal,
   sizing, costs, window and pass rule must be exactly as pre-registered. A change to any
   of them is a new trial, whatever the reason.
3. **A code change is allowed only to make the run finish** (for example a crash fix or a
   file path), and the results section names both code hashes and the change.

## What the ledger already does, and the gap

- `ml/validation/trial_ledger.append` counts a trial once per configuration hash, so an
  identical rerun adds nothing. An interrupted run adds nothing either, because `append`
  needs finite metrics.
- **Gap:** the configuration that `ml/benchmark/research.finalize` hashes includes
  `code_sha256`. A rerun after a code change made under limit 3 would therefore enter the
  ledger as a second trial and raise N. Changing how the ledger keys trials is a change to
  Gate M mechanics, so it has not been made. Until it is, such a rerun must be recorded in
  the results section with both ledger entries named, and the extra entry stays (the
  ledger is append-only).

## Recording an interruption

In the family's results section, add one line per interruption: date and time (UTC),
cause, what had been printed or written before it stopped (must be "no result" for the
rule to apply), the code hash before and after, and the rerun's date and time.
