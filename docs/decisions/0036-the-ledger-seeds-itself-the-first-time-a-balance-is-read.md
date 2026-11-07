# 0036. The ledger seeds itself the first time a balance is read

- Status: accepted
- Date: 2026-11-04

## Context

`BALANCE-SOURCE-SPLIT` was `PARTIAL` with one step left, and that step was not
code. ADR 0028 made the fiat wallet ledger authoritative and had it seeded once
from the figures a broker reports — but the seeding was an operator procedure:
read the broker by hand, export the numbers, review the plan, run `--apply`, then
set `WITHDRAWAL_DEBITS_LEDGER=true`. It needed figures only an operator could see,
which made it a queue with a human at the end, and queues are why `PARTIAL`
findings stay `PARTIAL`.

Meanwhile the flag could not simply be turned on. It shipped off because a user
whose ledger held no rows was refused `402` against a balance the display showed
as funded — an outage that looks like a money bug — and the cheapest "fix" for
that is to weaken the check that is correct.

## Options considered

- **Leave the operator step and keep the flag off.** Costs: the split survives
  indefinitely; the display and the refusal agree only for accounts somebody
  remembered to reconcile, and nobody can say which those are.
- **Turn the flag on globally now.** Costs: exactly the `402` outage the flag
  shipped off for. The refusal lands on users whose ledger cannot speak for them.
- **Decide per account, and seed on first read.** Costs: a money row is written
  during a `GET`. That is a real cost — reads have side effects — and it is why
  the write is the same idempotent, attributed, one-per-account write the script
  performs rather than a new kind of write.
- **Seed from a fixed venue.** Costs: contradicts the standing directive that a
  balance must be attributable to whichever broker answered, and puts an OANDA
  balance in the same row as a MetaTrader one with nothing saying which.

## Decision

The read path seeds; the flag follows the rows.

1. `api/billing.py::get_balance` asks the ledger first. If the ledger holds
   history, it is the only source consulted.
2. If it does not, the broker is asked and `payments/wallet_reconciliation.py::auto_reconcile`
   writes one `opening_balance` row citing `reconciliation:broker:<ClassName>`,
   then the ledger is re-read and its figure returned. A second read writes
   nothing; a figure no source established is never seeded.
3. `payments/withdrawal_mode.py::resolve_withdrawal_mode` decides per withdrawal: an
   explicit `WITHDRAWAL_DEBITS_LEDGER` wins in both directions, otherwise an
   account with ledger history is debited against it and an account without keeps
   the legacy path instead of being refused against rows that do not exist.

## Consequences

- The two numbers are one number: what the display shows is what the refusal
  reads, because both read the ledger and the ledger was given the broker's own
  figure.
- No operator step remains between "the ledger can speak for this account" and
  "withdrawals are measured against it". `scripts/wallet_reconciliation.py` stays
  as the aggregate view and the review path; it is no longer the only path.
- A `GET` can write a ledger row. `WALLET_AUTO_RECONCILE=false` disables it and
  `WALLET_AUTO_RECONCILE_DRY_RUN=true` reports what it would write, so the first
  read in a real deployment can be watched instead of trusted.
- Seeding is per account and per read, so an account created before the ledger
  existed is reconciled when its owner next looks at their balance, not when
  somebody remembers to run a script.
- The attribution is the broker's class name. That is enough to tell an OANDA
  balance from a MetaTrader one and is not enough to prove which account at the
  venue — a gap worth naming rather than papering over.

## Evidence

- `python scripts/correction_register.py --id BALANCE-SOURCE-SPLIT` → `FIXED`,
  measuring three separate facts: the read path seeds and attributes the broker
  class; the ledger path is authoritative for accounts it holds history for; the
  withdrawal path resolves per account.
- `pytest tests/unit/test_balance_reconciliation_is_automatic.py -q` — 17 cases,
  including that a second read writes nothing, that an unestablished figure is
  never seeded, that a dry run writes nothing, and that an explicit `false` is
  not overruled by ledger history.
- `pytest tests/unit/test_withdrawal_debits_the_wallet_ledger.py -q` — 9 cases;
  the account the ledger cannot speak for is refused `402` by the balance
  pre-check and has no rows written for it.
- `pytest tests/unit/test_the_balance_says_where_it_came_from.py -q` — the
  immutable ledger adopts the broker figure on the first read and reports
  `reconciled_now` with `ledger_authoritative: true`.
