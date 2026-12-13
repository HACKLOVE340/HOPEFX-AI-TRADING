#!/usr/bin/env python3
"""Build the wallet opening-entry reconciliation report (A20, step 1). Read-only.

Usage:
    python scripts/wallet_opening_reconciliation.py \
        --shown shown_balances.jsonl \
        --database-url "$WALLET_DB_URL" \
        --out reports/wallet_opening/

Writes ``report.json`` and ``report.csv`` under ``--out``. It does not post
anything. The database URL is required, has no default, and is never printed.
Posting is step 2 and is run by the operator; it is not in this script.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from payments.wallet_opening_reconciliation import (
    load_ledger_state,
    load_shown_balances,
    reconcile,
    to_jsonable,
)

CSV_FIELDS = [
    "user_id",
    "wallet_type",
    "shown_balance",
    "shown_currency",
    "ledger_balance",
    "ledger_currency",
    "ledger_rows",
    "proposed_amount",
    "status",
    "reason",
]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--shown", required=True, type=Path, help="displayed-balance snapshot (JSON lines)")
    parser.add_argument("--database-url", required=True, help="ledger database URL (read only; not printed)")
    parser.add_argument("--out", required=True, type=Path, help="output directory")
    args = parser.parse_args(argv)

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    shown = load_shown_balances(args.shown)
    from database.dsn import sync_database_url

    engine = create_engine(sync_database_url(args.database_url))
    try:
        ledger = load_ledger_state(sessionmaker(bind=engine))
    finally:
        engine.dispose()

    report = to_jsonable(reconcile(shown, ledger))
    report["snapshot_file"] = args.shown.name
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "report.json").write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
    with (args.out / "report.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for entry in report["entries"]:
            writer.writerow({k: entry.get(k) for k in CSV_FIELDS})

    print(f"accounts={report['accounts']} counts={report['counts']} writes_performed=False")
    print(f"wrote {args.out / 'report.json'} and {args.out / 'report.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
