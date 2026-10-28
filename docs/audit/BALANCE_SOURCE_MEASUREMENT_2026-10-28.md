# BALANCE-SOURCE-SPLIT — measurement, 2026-10-28

Status: **measured on the local development server only.** No production data was
read. This record does not close BALANCE-SOURCE-SPLIT; the production comparison is
still unmeasured (see "Not measured"). Decision owner: the owner.

Environment: development server, SQLite dev database, no broker configuration beyond
the paper default, Stripe simulated. Section 1 was measured with
`WITHDRAWAL_DEBITS_LEDGER` **off** (the code default). Section 2 was measured both ways.
The flag is now on in this deployment's local `.env`; the code default is still off. Every credit below is a **synthetic** webhook event, not a payment. Dev
records created for the test were reversed afterwards, except where noted.

## 1. Shown balance versus ledger, per account

The shown balance (`GET /api/billing/balance`) reads, in order: the account's paper
broker, the subscription manager, then the ledger. The first source that answers
wins, and the ledger is reported alongside it as `ledger_balance`.

| Account | Broker figure | Ledger figure | Shown | Source | Agree |
|---|---|---|---|---|---|
| Fresh harness user, no wallet | 100000.00 (paper) | none (no wallet) | 100000.00 | `broker` | n/a |
| Superadmin, after a 20.00 synthetic credit | refused: process broker owned by another account | 20.00 | 20.00 | `wallet_ledger` | yes |
| Dev test user, before any credit | not configured | none | unknown (`balance_known: false`) | none | n/a |

The first row is the split the register describes, reproduced in the live server. A
new account is shown a **paper** broker balance of 100000.00 that the ledger does not
hold. Nothing in the ledger backs it. The shown figure is held in process memory and
is lost on restart.

The second row is the reverse: the process-wide broker belongs to another account,
so it is refused, and the ledger figure is shown and agrees.

## 2. Withdrawal against the ledger (live, over HTTP)

Superadmin account (KYC exempt by role, so the request reaches the handler).

**Flag off (the code default), ledger 20.00:**

| Request | Result | Why |
|---|---|---|
| 50.00 | **402** "Insufficient funds (available 20.00)" | the balance guard, before any payout |
| 10.00 | **202**, `WDR-…`, no debit row written | accepted; the flag is off, so nothing is reserved |
| (no wallet, 50.00) | **404** "Wallet not found" | the balance guard |

Gap while the flag is off: repeated requests are not reserved. Several 10.00
requests against a 20.00 balance would each pass.

**Flag on (`WITHDRAWAL_DEBITS_LEDGER=true` in the local `.env`, decided 2026-10-28),
ledger 40.00 after a synthetic credit:**

| Request | Result |
|---|---|
| 50.00 | **402** "Insufficient funds (available 40.00)" |
| 10.00 | **202**, `WDR-49EE66F9A4644917`; ledger debit row, balance 40.00 → 30.00 |

After the 10.00 debit, shown and ledger both read 30.00 and `sources_agree` is true.
The shown figure is the ledger figure by construction when the flag is on.

The 202 message no longer says "queued". It says what the ledger did: "The amount
has been deducted from your wallet balance and is awaiting processing" (flag on), or
"no funds have been deducted" (flag off). No payout provider is configured
(`FIAT_PROVIDER`), so no payout is sent in either mode. The response still carries
`estimated_arrival` is no longer returned, because it stated a payout time that nothing
sends. The response carries `balance_deducted` (true with the ledger on, false off), and
the wallet page reads that field, so it no longer says the balance is unchanged when it
has been debited.

**Dev reversal note.** Deleting ledger rows from the database does not clear the
wallet held in the running server's memory. The server must be restarted after any
dev ledger reversal. This was found after a reversal and fixed by a restart.

## 3. What changed in the code (same date)

- `api/payments.py::_refuse_withdrawal_above_ledger_balance` — runs for every
  withdrawal, whatever the flag. It refuses above the ledger balance with 402, a
  missing wallet with 404, and an unwired ledger with 503 (fail closed). It never
  writes.
- `tests/unit/test_withdrawal_is_checked_against_the_ledger_with_the_flag_off.py` —
  five tests covering each refusal, the boundary, and the accepted case.
- `tests/unit/test_withdrawal_is_screened_by_aml.py` — stubs only the new guard, with
  a comment pointing to the new tests. The AML gate is not stubbed.
- `api/payments.py::_withdrawal_received_message` — replaces "queued" with a message
  that states what the ledger did, in both modes.
- `frontend/src/pages/Wallet.tsx` — the withdrawal confirmation says what the server
  reports (`balance_deducted`), instead of "unchanged until the payout is processed".
- The local `.env` sets `WITHDRAWAL_DEBITS_LEDGER=true`. The file is git-ignored, so
  this is a local setting, not a committed one.

Result: the withdrawal test files pass (42 tests), and 917 withdrawal-related tests
passed before the message change.

## 4. Not measured

- A production account's shown and ledger balances.
- Divergence after real deposits, withdrawals or fees.
- A withdrawal past KYC for a non-exempt user (KYC needs an external provider).

## Reproduce

```
python scripts/balance_source_dry_run.py --database-url sqlite:///hopefx.db
curl -H "Authorization: Bearer <token>" http://127.0.0.1:8000/api/billing/balance
curl -X POST -H "Authorization: Bearer <token>" -H "content-type: application/json" \
     -d '{"amount":50,"destination":"bank"}' http://127.0.0.1:8000/api/payments/withdraw
```
