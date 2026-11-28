#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Reverse wallet opening balances that were seeded from a simulated (paper) broker.

OPERATOR PROCEDURE — do not run against data without the owner's go-ahead.

Background: before commit 2a3c8cdf4, `GET /api/billing/balance` seeded the wallet
ledger from whichever broker answered, so a paper broker's simulated balance
(e.g. 100,000 USD) became an `opening_balance` row with reference
`reconciliation:broker:PaperTradingBroker`. Rows are never deleted. Each such row
is answered by a reversal debit citing it (`reversal:<transaction_id>`).

Steps:
1. Back up the database (docs/runbooks/database-restore.md).
2. Dry run (default; writes nothing):
       python scripts/reverse_simulated_wallet_seeds.py
   Review every listed row: user, amount, reference, already_reversed.
3. Apply:
       python scripts/reverse_simulated_wallet_seeds.py --apply --confirm REVERSE-SIMULATED-SEEDS
4. Re-run the dry run: every row must show already_reversed=true. A row listed
   under "refused" (the wallet balance is now below the seed: simulated money was
   moved on) needs a human decision; it is never forced.

Exit status: 0 nothing refused, 1 something refused, 2 usage error.
"""

from __future__ import annotations

import argparse
import json
import sys

CONFIRM_TOKEN = "REVERSE-SIMULATED-SEEDS"  # noqa: S105  # nosec B105 - a confirmation phrase, not a secret


def main(argv: list[str] | None = None, *, session_factory=None, wallet_manager=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true", help="write the reversal rows (default: dry run)")
    parser.add_argument("--confirm", default="", help=f"must be {CONFIRM_TOKEN!r} with --apply")
    args = parser.parse_args(argv)
    if args.apply and args.confirm != CONFIRM_TOKEN:
        print(f"--apply needs --confirm {CONFIRM_TOKEN}", file=sys.stderr)
        return 2

    from payments.wallet_reconciliation import plan_simulated_seed_reversals, reverse_simulated_seeds

    if session_factory is None:
        from database.connection import SessionLocal

        session_factory = SessionLocal
    candidates = plan_simulated_seed_reversals(session_factory)
    report: dict = {"mode": "apply" if args.apply else "dry_run", "candidates": candidates}
    if args.apply:
        if wallet_manager is None:
            from payments.wallet import WalletManager

            wallet_manager = WalletManager(session_factory=session_factory)
        report.update(reverse_simulated_seeds(wallet_manager, candidates))
    print(json.dumps(report, indent=2, default=str))
    return 1 if report.get("refused") else 0


if __name__ == "__main__":
    sys.exit(main())
