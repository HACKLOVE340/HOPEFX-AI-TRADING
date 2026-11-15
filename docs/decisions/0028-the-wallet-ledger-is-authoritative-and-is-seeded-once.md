# 0028. The wallet ledger is authoritative for the shown balance, and it is seeded once with a recorded opening balance

- Status: accepted
- Date: 2026-11-04

## Context

`BALANCE-SOURCE-SPLIT` (P1, Money). ADR 0021 made the fiat wallet the ledger a
withdrawal writes through. `api/billing.py::get_balance` never read it: it read the
broker account and then let the subscription manager overwrite that. So the number
the UI showed and the number `debit_wallet` refused against came from different
sources, and `WITHDRAWAL_DEBITS_LEDGER` shipped default-false for that reason —
turning it on would have refused a user the UI said had funds, a 402 that looks
like a money bug and whose cheapest "fix" is to weaken a gate that is correct.

The finding left the choice open: make `get_balance` read the ledger, or seed the
ledger from it. The owner was asked on 2026-11-04.

## Options considered

- **Broker stays authoritative, ledger reported alongside.** Costs: the number a
  withdrawal checks stays different from the number shown, which is the defect.
- **Ledger authoritative with no seeding.** Costs: existing users are shown 0.00
  the moment the ledger has no rows, and every withdrawal is refused. That is the
  outage the finding warned about, shipped deliberately.
- **Ledger authoritative, existing balances seeded once with a recorded opening
  balance (chosen).** Costs: a one-time operator action against production data,
  and money records written in a batch that must be idempotent.

## Decision

The wallet ledger is authoritative. `get_balance` reads
`wallet_transactions` first; when the ledger holds history for the account it is
the only source consulted, so the two numbers cannot disagree.

An account whose ledger holds no rows is not read as an account holding nothing.
The response carries `needs_reconciliation: true` and the legacy figure, because a
ledger that cannot speak for an account is a different state from a measured zero
(rule 2: unmeasured is absent, never zero). Those accounts are exactly the work
list for the reconciliation.

`payments/wallet_reconciliation.py` seeds an opening balance per account. It is
idempotent (a user with any ledger row is skipped, at plan time and again at write
time), attributed (`transaction_type="opening_balance"`,
`reference="reconciliation:<source>"`), and refuses an unestablished figure — a
broker that timed out has told us nothing, and a zero from silence is a
confiscation. `scripts/wallet_reconciliation.py` is dry-run by default and writes
only with `--apply --confirm RECONCILE`; it is a script, not a route, because it
writes money for every account at once.

`WITHDRAWAL_DEBITS_LEDGER` stays off until `--readiness` reports zero unmatured
wallets. That is the last step and it needs broker balances only an operator can
read, so it is the owner's action rather than a repository change.

## Consequences

Easy: the display and the refusal now read one figure. An account the ledger
cannot speak for is labelled instead of silently misread, and the reconciliation
has a measurable target and a readiness gate.

Hard: `WITHDRAWAL_DEBITS_LEDGER` cannot be flipped on the strength of this code
alone; the seeding has to run against production first. The finding therefore stays
`PARTIAL` with that exact remainder rather than being marked fixed by the refactor.

## Evidence

- `tests/unit/test_wallet_reconciliation_seeds_opening_balances.py` — 10 cases:
  attribution, idempotency, the stale-plan re-check, an unestablished figure, an
  unrecognised source, a negative balance, a zero balance, half-up rounding,
  readiness, and the injected double-seed.
- `tests/unit/test_the_balance_says_where_it_came_from.py` — the mature-ledger case
  (rewritten: it used to assert the broker's figure was shown) and the labelled
  immature-ledger fallback.
- `tests/unit/test_correction_register_gate.py` — the register probe reports
  `PARTIAL` with the remaining flip named, reports "one side only" when the display
  half is removed, and `UNVERIFIED` when it cannot read the route.
- Rows `balance_shown_is_the_ledger_the_withdrawal_checks` and
  `opening_balance_reconciliation_is_idempotent` in `docs/GATE_EVIDENCE.toml`, each
  with its mutation.
