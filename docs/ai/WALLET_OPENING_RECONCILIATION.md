# Wallet opening entry: read-only reconciliation (A20, step 1)

Owner: owner. Decision: `docs/ai/MASTER_OUTSTANDING.md` §A20, answered 2026-10-24
(one reconciled opening entry per account, from the last balance users were
shown, with a report of every change before anything is posted).

## What this step does

`payments/wallet_opening_reconciliation.py` and `scripts/wallet_opening_reconciliation.py`
produce `report.json` and `report.csv`. For each account and wallet type they
show the displayed balance, the ledger balance, and the proposed opening entry.

| Status | Meaning | Proposed amount |
|---|---|---|
| `proposed` | no ledger rows | the shown balance |
| `adjust` | ledger rows exist | shown minus ledger, so the ledger ends at what the user saw |
| `no_shown_balance` | ledger rows, no snapshot | none |
| `needs_review` | missing or negative amount, currency mismatch, or two snapshots | none |

An unparseable or missing amount is `needs_review`, never zero.

## What this step does not do

- It writes nothing. The report says `writes_performed: false`. The ledger
  reader issues SELECT only, and a gate row checks that.
- It does not post. Step 2 (posting) is run by the operator against production.
- It does not change the displayed balance. Step 3 waits for step 2. Switching
  the display first would show $0 to users with pre-ledger funds.

## The input the repository does not have

"The last balance users were shown" is not stored in the ledger. `/billing/balance`
reads the broker account or the subscription manager. So the report needs a
displayed-balance snapshot exported from production, one JSON object per line:

```
{"user_id": "u1", "amount": "75.50", "currency": "USD", "wallet_type": "subscription", "as_of": "2026-10-24"}
```

`wallet_type` defaults to `subscription`. The snapshot's source and timestamp
are unverified until the operator exports it. This sandbox has no production
database and no snapshot.

## Run

```
python scripts/wallet_opening_reconciliation.py \
  --shown shown_balances.jsonl \
  --database-url "$WALLET_DB_URL" \
  --out reports/wallet_opening/
```

The database URL has no default and is never printed. Review `report.csv`, and
only then decide on step 2.
