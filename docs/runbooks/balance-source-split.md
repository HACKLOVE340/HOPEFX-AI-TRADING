# Runbook: the balance source split

**Closes:** `BALANCE-SOURCE-SPLIT` (Money). **Owner:** the account holder — every
step reads or writes money records.
**What it changes:** `WITHDRAWAL_DEBITS_LEDGER`, which makes the wallet ledger the
source the withdrawal check consults, instead of the broker's number.

The code half is done (`76c48c9`, ADR 0028): the ledger is authoritative for the
shown balance once it has history, an immature ledger falls back to the broker and
says `needs_reconciliation`, the reconciliation seeds opening balances idempotently
and attributed, and `--readiness` refuses to call a ledger ready until it is. What
cannot be done from a commit is the operator step: the figures only exist inside a
process that holds the broker accounts.

## 0. Before you start

- Run this from a process that has the accounts materialised. `--export-figures`
  reads the account registry with `peek()` and **never** `resolve()`: an export
  that connects a new broker is not an export, and it would create a paper account
  with a starting balance for every user you asked about.
- The owner's answer to "which venue" is **any connected broker**, so the export
  names the broker class that answered each figure (`broker:OandaBroker`), and a
  mixed estate stays readable in the file.

## 1. Capture the figures

```bash
python scripts/wallet_reconciliation.py --all-users \
    --export-figures /var/tmp/broker-figures.json
```

`--all-users` comes from `AccountRegistry.known_user_ids()`. It exits **1** if the
registry knows nobody: an empty file would otherwise look like a complete capture
of no accounts.

Read the skipped lines. Each one is an account with **no** figure, and each says
why:

| reason | what it means |
| --- | --- |
| `no broker is materialised … in this process` | the account exists but its broker is in another worker or was never created. Run the export there, or capture the figure by hand. |
| `broker read failed: …` | the broker raised. That is not a zero balance. |
| `broker returned no balance` | the broker answered without the field. |
| `broker balance is not a finite number` | NaN or Infinity. Not money; it would poison every later sum. |
| `unreadable broker balance: …` | the value is not a decimal. |

**No figure is written as `0.00`.** A skipped account is left out of the file. If
an account really holds zero, the broker says `0` and that *is* written — zero from
a broker that answered is a measurement.

Then check the file by hand:

```bash
python -c "import json;d=json.load(open('/var/tmp/broker-figures.json'));print(len(d));print(json.dumps(d,indent=2)[:2000])"
```

Every entry must have `amount`, a `source` naming the broker, and a `detail` with
the timestamp it was read. An entry you cannot attribute is an entry you should
delete: an unattributed opening balance cannot be told apart from money the
reconciler made up.

## 2. Dry run the seeds

```bash
python scripts/wallet_reconciliation.py \
    --users-file /var/tmp/users.txt \
    --from-json /var/tmp/broker-figures.json
```

Expected output is one line per account, `SEED` or `skip`, and then the count that
*would* be seeded. Anything skipped says why. Do not proceed while an account you
expect to seed is skipped: seeding it later writes a second opening balance only if
the first did not land, and `--readiness` will tell you which accounts are still
immature.

## 3. Write the seeds

```bash
python scripts/wallet_reconciliation.py \
    --users-file /var/tmp/users.txt \
    --from-json /var/tmp/broker-figures.json \
    --apply --confirm RECONCILE
```

`--apply` needs the literal word because it writes money records. A second run
writes nothing: the seed is idempotent, and the apply re-checks the wallet's
history at write time rather than trusting the plan, which can be minutes old.

## 4. Read the readiness gate

```bash
python scripts/wallet_reconciliation.py \
    --users-file /var/tmp/users.txt --readiness
```

It exits **0** only when `ready: true`. `ready` means every requested account has
ledger history and the opening balance is attributed. Anything else is a named
remainder, not a rounding error.

## 5. Flip the flag

Only when step 4 printed `ready: true`, and note what changes: **the ledger becomes
the number the withdrawal check consults.** A mature ledger is the shown balance
and the broker is not asked; an immature one falls back to the broker and the
response carries `needs_reconciliation: true` instead of showing a zero.

```bash
# in the deployment environment, not in this repository
WITHDRAWAL_DEBITS_LEDGER=true
```

Then verify in the app, not in a log:

1. `GET /billing/balance` for an account with history → `source` is
   `wallet_ledger`, and the figure equals the ledger's.
2. The same call for an account with no history → the broker's figure, plus
   `needs_reconciliation: true`.
3. Place a paper order and confirm the debit appears in the ledger.
4. Re-run step 4; it must still say `ready: true`.

## 6. Close the finding

The register closes itself: `python scripts/correction_register.py --id
BALANCE-SOURCE-SPLIT` measures the flag and the ledger, so it reports `FIXED` from
the state rather than from a note. **Editing the register is not a step in this
runbook.**

## If something goes wrong

- **A seed wrote the wrong amount.** It is a money record; do not delete it. Add a
  correcting entry with a source naming this runbook and the date, then re-run
  readiness. The ledger is append-only by design and `--readiness` will show the
  account as reconciled once the correcting row is attributed.
- **`ready` stays false for one account.** Read the readiness payload's reason for
  that account; it is one of "no history", "opening balance unattributed", or "the
  wallet has no ledger". Each is a different fix, and none of them is raising the
  gate.
- **The flag is on and a user with funds sees zero.** That is the exact defect the
  maturity branch exists to prevent: check that the account's ledger has history
  and that the code still takes the maturity branch (`tests/unit/
  test_the_balance_says_where_it_came_from.py` holds both directions).
