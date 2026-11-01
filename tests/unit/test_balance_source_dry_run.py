"""BALANCE-SOURCE-SPLIT dry run: the journal check is read-only and catches breaks."""

from __future__ import annotations

import hashlib
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import scripts.balance_source_dry_run as dry


def _make_db(path: Path, rows: list[tuple]) -> None:
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE wallet_transactions (id INTEGER PRIMARY KEY, transaction_id TEXT, "
        "user_id TEXT, transaction_type TEXT, amount NUMERIC, balance_after NUMERIC, "
        "notes TEXT)"
    )
    conn.executemany(
        "INSERT INTO wallet_transactions (transaction_id, user_id, transaction_type, amount, "
        "balance_after, notes) VALUES (?, ?, ?, ?, ?, ?)",
        [(f"t{i}", *r) for i, r in enumerate(rows)],
    )
    conn.commit()
    conn.close()


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_a_consistent_journal_reports_no_breaks(tmp_path):
    db = tmp_path / "ok.db"
    _make_db(
        db,
        [
            ("u1", "deposit", 100.0, 100.0, "subscription"),
            ("u1", "withdrawal", 40.0, 60.0, "subscription"),
            ("u1", "commission", 5.0, 5.0, "commission"),
        ],
    )
    report = dry.dry_run(f"sqlite:///{db}")

    assert report.unreadable is None
    assert report.break_count == 0
    assert report.exit_code == dry.EXIT_OK
    sub = next(w for w in report.wallets if w.wallet_type == "subscription")
    assert sub.final_balance == dry.Decimal("60.00"), "the journal balance is the last balance_after"


def test_a_movement_without_a_matching_balance_is_a_break(tmp_path):
    db = tmp_path / "broken.db"
    _make_db(
        db,
        [
            ("u1", "deposit", 100.0, 100.0, "subscription"),
            # Balance moved by 30 but the row says 40: a movement recorded wrongly.
            ("u1", "withdrawal", 40.0, 70.0, "subscription"),
        ],
    )
    report = dry.dry_run(f"sqlite:///{db}")

    assert report.break_count == 1
    assert report.exit_code == dry.EXIT_BREAKS
    assert "row 2" in report.wallets[0].breaks[0]


def test_the_dry_run_writes_nothing(tmp_path):
    db = tmp_path / "ro.db"
    _make_db(db, [("u1", "deposit", 10.0, 10.0, "subscription")])
    before = _digest(db)

    dry.dry_run(f"sqlite:///{db}")

    assert _digest(db) == before, "the dry run modified the database"


def test_the_connection_refuses_writes(tmp_path):
    db = tmp_path / "ro2.db"
    _make_db(db, [("u1", "deposit", 10.0, 10.0, "subscription")])
    conn = dry._open_read_only(db)
    try:
        try:
            conn.execute("INSERT INTO wallet_transactions (user_id) VALUES ('x')")
        except sqlite3.OperationalError:
            return
        raise AssertionError("the connection accepted a write")
    finally:
        conn.close()


def test_an_empty_journal_says_there_is_no_history(tmp_path):
    db = tmp_path / "empty.db"
    _make_db(db, [])
    report = dry.dry_run(f"sqlite:///{db}")

    assert report.total_rows == 0
    assert report.exit_code == dry.EXIT_OK
    assert "no ledger history" in dry.render(report)


def test_a_missing_database_is_unreadable_not_consistent(tmp_path):
    report = dry.dry_run(f"sqlite:///{tmp_path / 'nope.db'}")

    assert report.exit_code == dry.EXIT_UNREADABLE
    assert report.unreadable is not None


def test_non_sqlite_urls_are_refused_rather_than_guessed(tmp_path):
    report = dry.dry_run("postgresql://user:pw@host/db")

    assert report.exit_code == dry.EXIT_UNREADABLE
    assert "SQLite only" in (report.unreadable or "")


def test_the_report_states_what_it_cannot_measure(tmp_path):
    db = tmp_path / "note.db"
    _make_db(db, [])
    text = dry.render(dry.dry_run(f"sqlite:///{db}"))

    assert "NOT MEASURED" in text and "live process" in text
