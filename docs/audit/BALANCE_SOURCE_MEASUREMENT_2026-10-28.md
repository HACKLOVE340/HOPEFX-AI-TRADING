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

**Flag on (`WITHDRAWAL_DEBITS_LEDGER=true` in the local `.env`, decided 2026-10-28).**
Second run, after the restart fix in section 3. One synthetic credit of 40.00 was
written to the journal and the server was restarted so the balance was restored from
it. Every row created for the run was reversed afterwards (section 2, reversal).

| Step | Result |
|---|---|
| Balance after restart | **40.00**, `source: wallet_ledger`, `sources_agree: true`, `wallet_exists: true` |
| Withdraw 50.00 | **402** \"Insufficient funds (available 40.00)\" |
| Withdraw 10.00 | **202**, `WDR-7B7FDDEBDB484D7E`, `balance_deducted: true`; ledger debit, 40.00 → 30.00 |
| Balance after 10.00 | 30.00 shown and ledger; `sources_agree: true` |
| Withdraw 10.00 again | **202**, `WDR-D49994F959364956`; ledger debit, 30.00 → 20.00 |
| Withdraw 25.00 | **402** \"Insufficient funds (available 20.00)\" |
| Final balance | 20.00 shown and ledger; `sources_agree: true` |

Repeated withdrawals are reserved with the flag on: the second 10.00 was debited
against the first's remaining balance, and the 25.00 was refused against what was left.
This is the gap the flag-off run above does not close.

The 202 message no longer says \"queued\". It says what the ledger did: \"The amount
has been deducted from your wallet balance and is awaiting processing\" (flag on), or
\"no funds have been deducted\" (flag off). No payout provider is configured
(`FIAT_PROVIDER`), so no payout is sent in either mode. The response no longer carries
`estimated_arrival`, because it stated a payout time that nothing sends. It carries
`balance_deducted` (true with the ledger on, false off), and the wallet page reads that
field, so it no longer says the balance is unchanged when it has been debited.

**Restart finding (fixed in section 3).** Before the fix, a restarted process showed a
funded user **0.00** with `balance_known: true` and refused every withdrawal as
"Wallet not found", although the journal held 40.00. The balance restore ran only when
a wallet was created, and nothing created it for an existing user after a restart. The
flag-off guard has the same dependency, so this was not caused by the flag. Measured on
the server before the fix, against the same journal row.

**Dev reversal note.** The three rows of the flag-on run (the synthetic credit and the
two debits) were deleted from `wallet_transactions` and the server restarted; the ledger
reads 0 rows and nothing else in the database referenced those references. Deleting rows
does not clear a wallet held in memory, so the restart is required after any reversal.

## 3. What changed in the code (same date)

- `api/payments.py::_refuse_withdrawal_above_ledger_balance` — runs for every
  withdrawal, whatever the flag. It refuses above the ledger balance with 402, a
  missing wallet with 404, and an unwired ledger with 503 (fail closed). It never
  writes.
- `tests/unit/test_withdrawal_is_checked_against_the_ledger_with_the_flag_off.py` —
  five tests covering each refusal, the boundary, and the accepted case.
- `tests/unit/test_withdrawal_is_screened_by_aml.py` — stubs only the new guard, with
  a comment pointing to the new tests. The AML gate is not stubbed.
- `payments/wallet.py::_restore_from_ledger` — `get_wallet`, `get_balance`, and the
  freeze and unfreeze paths restore a user's wallet from the journal when this process
  has not loaded it. A user with no ledger rows still has no wallet (404). This is the
  restart fix described above.
- `tests/unit/test_wallet_restored_after_restart.py` — three tests. Without the fix two
  fail (a restarted manager shows no wallet for a funded user, and a debit after restart
  is not checked against the restored balance); with it all three pass.
- `api/payments.py::_withdrawal_received_message` — replaces "queued" with a message
  that states what the ledger did, in both modes.
- `frontend/src/pages/Wallet.tsx` — the withdrawal confirmation says what the server
  reports (`balance_deducted`), instead of "unchanged until the payout is processed".
- The local `.env` sets `WITHDRAWAL_DEBITS_LEDGER=true`. The file is git-ignored, so
  this is a local setting, not a committed one.

Result: after the restart fix, the 12 wallet, withdrawal, balance, billing and payment
test files plus the new restart test pass: 166 passed, 1 skipped, 0 failed (serial run).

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
