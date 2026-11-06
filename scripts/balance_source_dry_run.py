#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""BALANCE-SOURCE-SPLIT — a read-only dry run of the wallet journal.

The balance a user is shown and the balance a withdrawal is checked against can
come from different places (`api/billing.py::get_balance`). The wallet ledger is
`wallet_transactions`, and ADR 0021 makes it the ledger a withdrawal debits. This
script answers the part of the question a database CAN answer:

  * Is each wallet's journal internally consistent? Every row stores an UNSIGNED
    `amount` and the `balance_after` it produced, so
    `|balance_after - previous balance_after|` must equal `amount` for every row.
    A break means a movement was recorded without the balance that matches it.
  * What balance does the journal support? The last `balance_after` per wallet
    is what `WalletManager._load_balance_from_db` restores after a restart.

It cannot answer the other half: the figure a live process SHOWS. That lives in
memory (`WalletManager._wallets` and the broker or subscription manager), so the
shown-versus-ledger comparison has to be taken from a running server. This script
says so in its report rather than pretending otherwise.

It writes nothing. SQLite is opened with `mode=ro`, and every statement is a
SELECT. Exit codes: 0 consistent, 1 chain breaks found, 2 the database could not
be read.

    python scripts/balance_source_dry_run.py --database-url sqlite:///hopefx.db
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlparse

EXIT_OK, EXIT_BREAKS, EXIT_UNREADABLE = 0, 1, 2
CENT = Decimal("0.01")


@dataclass
class WalletReport:
    user_id: str
    wallet_type: str
    rows: int = 0
    final_balance: Decimal | None = None
    breaks: list[str] = field(default_factory=list)


@dataclass
class DryRunReport:
    database: str
    wallets: list[WalletReport] = field(default_factory=list)
    unreadable: str | None = None

    @property
    def total_rows(self) -> int:
        return sum(w.rows for w in self.wallets)

    @property
    def break_count(self) -> int:
        return sum(len(w.breaks) for w in self.wallets)

    @property
    def exit_code(self) -> int:
        if self.unreadable:
            return EXIT_UNREADABLE
        return EXIT_BREAKS if self.break_count else EXIT_OK


def _sqlite_path(url: str) -> Path:
    parsed = urlparse(url)
    if parsed.scheme not in ("sqlite", "sqlite+pysqlite"):
        raise ValueError(f"this dry run reads SQLite only; got scheme {parsed.scheme!r}")
    # sqlite:///relative.db -> path "/relative.db"; sqlite:////abs/x.db -> "//abs/x.db"
    return Path(parsed.path[1:] if parsed.path.startswith("/") and not parsed.path.startswith("//") else parsed.path)


def _open_read_only(path: Path) -> sqlite3.Connection:
    if not path.is_file():
        raise FileNotFoundError(f"no database at {path}")
    return sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)


def replay(rows: list[tuple[str, str, str, str]]) -> dict[tuple[str, str], WalletReport]:
    """Replay journal rows, ordered by insertion, for each (user, wallet_type).

    Each row is (user_id, wallet_type, amount, balance_after) as stored. The
    first row of a wallet must equal its own amount from a zero opening balance.
    """
    reports: dict[tuple[str, str], WalletReport] = {}
    previous: dict[tuple[str, str], Decimal] = defaultdict(lambda: Decimal("0"))
    for user_id, wallet_type, amount_raw, after_raw in rows:
        key = (user_id, wallet_type)
        report = reports.setdefault(key, WalletReport(user_id, wallet_type))
        report.rows += 1
        amount = Decimal(str(amount_raw)).quantize(CENT)
        after = Decimal(str(after_raw)).quantize(CENT)
        delta = (after - previous[key]).copy_abs()
        if delta != amount:
            report.breaks.append(f"row {report.rows}: balance moved by {after - previous[key]} but amount is {amount}")
        previous[key] = after
        report.final_balance = after
    return reports


def dry_run(database_url: str) -> DryRunReport:
    report = DryRunReport(database=database_url)
    try:
        path = _sqlite_path(database_url)
        conn = _open_read_only(path)
    except (ValueError, FileNotFoundError, sqlite3.Error) as exc:
        report.unreadable = str(exc)
        return report

    try:
        # Stable order: the journal's own insertion order, which is the order the
        # balances were produced in.
        rows = conn.execute(
            "SELECT user_id, COALESCE(notes, 'subscription'), amount, balance_after "
            "FROM wallet_transactions ORDER BY id"
        ).fetchall()
    except sqlite3.Error as exc:
        report.unreadable = f"could not read wallet_transactions: {exc}"
        return report
    finally:
        conn.close()

    report.wallets = sorted(replay(rows).values(), key=lambda w: (w.user_id, w.wallet_type))
    return report


def render(report: DryRunReport) -> str:
    lines = [
        "BALANCE-SOURCE-SPLIT dry run (read-only)",
        f"database: {report.database}",
    ]
    if report.unreadable:
        lines.append(f"RESULT: could not read the database — {report.unreadable}")
        return "\n".join(lines)

    lines.append(f"journal rows: {report.total_rows} across {len(report.wallets)} wallet(s)")
    if not report.wallets:
        lines.append("the journal is empty: there is no ledger history to reconcile here")
    for w in report.wallets:
        status = "consistent" if not w.breaks else f"{len(w.breaks)} break(s)"
        lines.append(f"  {w.user_id} [{w.wallet_type}] rows={w.rows} journal_balance={w.final_balance} {status}")
        for b in w.breaks:
            lines.append(f"      {b}")
    lines.append(
        "NOT MEASURED here: the balance a live process shows. That is held in memory and must be "
        "compared against the journal figure above from a running server (GET /api/billing/balance "
        "reports ledger_balance and sources_agree)."
    )
    if report.break_count:
        result = "chain breaks found"
    elif report.total_rows == 0:
        result = "nothing to check: the journal is empty"
    else:
        result = "journal internally consistent"
    lines.append(f"RESULT: {result}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--database-url", required=True, help="sqlite:///path/to/db (read-only)")
    args = parser.parse_args(argv)
    report = dry_run(args.database_url)
    print(render(report))
    return report.exit_code


if __name__ == "__main__":
    sys.exit(main())
