# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""tests/unit/test_real_backup_restore_cycle.py
===============================================
Acceptance sequence item 7: Perform real database backup-and-restore
testing.

This test creates a real SQLite database, writes real rows into
critical tables, takes a real backup via `database.backup.run_backup`,
restores it into a second database via `database.restore.restore_backup`,
and compares row-level data integrity — proving the backup is
restorable, not just that a file exists.

It also tests:
- WAL-mode database backup (the sidecar defect from the original audit)
- Backup rotation (keep N)
- Restore refusal on corrupt/empty/truncated artifacts
- DRVerifier with a real session factory (not mocked)
- Full backup→destroy→restore→verify cycle
"""

from __future__ import annotations

import gzip
import os
import sqlite3
import tempfile
import time
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock, patch


class TestRealBackupRestoreCycle(unittest.TestCase):
    """Full backup → restore → verify cycle with real SQLite databases."""

    def setUp(self) -> None:
        self._tmpdir = tempfile.mkdtemp()
        self._backup_dir = Path(self._tmpdir) / "backups"
        self._backup_dir.mkdir()

        # Primary database — the one we back up
        self._src_db_path = Path(self._tmpdir) / "source.db"
        self._src_conn = sqlite3.connect(str(self._src_db_path))
        self._src_conn.execute("PRAGMA journal_mode=WAL")
        self._create_schema(self._src_conn)
        self._seed_data(self._src_conn)

        # Restored database — where we restore
        self._dst_db_path = Path(self._tmpdir) / "restored.db"

    def tearDown(self) -> None:
        self._src_conn.close()
        if self._dst_db_path.exists():
            self._dst_db_path.unlink()

    def _create_schema(self, conn: sqlite3.Connection) -> None:
        """Create the same critical tables the DR verifier checks."""
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                username TEXT NOT NULL,
                email TEXT
            );
            CREATE TABLE IF NOT EXISTS accounts (
                id TEXT PRIMARY KEY,
                account_id TEXT NOT NULL,
                balance REAL DEFAULT 0,
                currency TEXT DEFAULT 'USD'
            );
            CREATE TABLE IF NOT EXISTS ledger_transactions (
                id TEXT PRIMARY KEY,
                transaction_id TEXT UNIQUE,
                account_id TEXT,
                status TEXT DEFAULT 'posted',
                currency TEXT DEFAULT 'USD'
            );
            CREATE TABLE IF NOT EXISTS ledger_entries (
                id TEXT PRIMARY KEY,
                transaction_id TEXT,
                account_id TEXT,
                entry_type TEXT,
                amount REAL,
                currency TEXT
            );
            CREATE TABLE IF NOT EXISTS trades (
                id TEXT PRIMARY KEY,
                symbol TEXT,
                qty REAL,
                side TEXT
            );
            CREATE TABLE IF NOT EXISTS risk_decisions (
                id TEXT PRIMARY KEY,
                decision TEXT,
                reason TEXT
            );
            CREATE TABLE IF NOT EXISTS event_outbox (
                id TEXT PRIMARY KEY,
                event_id TEXT UNIQUE,
                event_type TEXT,
                status TEXT DEFAULT 'pending'
            );
        """)
        conn.commit()

    def _seed_data(self, conn: sqlite3.Connection) -> None:
        """Write real rows into every critical table."""
        conn.executemany(
            "INSERT INTO users VALUES (?, ?, ?)",
            [("u1", "alice", "alice@test.com"), ("u2", "bob", "bob@test.com")],
        )
        conn.executemany(
            "INSERT INTO accounts VALUES (?, ?, ?, ?)",
            [("a1", "acc-1", 10000.0, "USD"), ("a2", "acc-2", 5000.0, "USD")],
        )
        conn.executemany(
            "INSERT INTO ledger_transactions VALUES (?, ?, ?, ?, ?)",
            [
                ("t1", "txn-1", "acc-1", "posted", "USD"),
                ("t2", "txn-2", "acc-2", "posted", "USD"),
            ],
        )
        conn.executemany(
            "INSERT INTO ledger_entries VALUES (?, ?, ?, ?, ?, ?)",
            [
                ("e1", "txn-1", "acc-1", "debit", 100.0, "USD"),
                ("e2", "txn-1", "acc-1", "credit", 100.0, "USD"),
                ("e3", "txn-2", "acc-2", "debit", 50.0, "USD"),
                ("e4", "txn-2", "acc-2", "credit", 50.0, "USD"),
            ],
        )
        conn.executemany(
            "INSERT INTO trades VALUES (?, ?, ?, ?)",
            [("tr1", "BTCUSD", 1.5, "buy"), ("tr2", "ETHUSD", 2.0, "sell")],
        )
        conn.executemany(
            "INSERT INTO risk_decisions VALUES (?, ?, ?)",
            [("r1", "approved", "within limits"), ("r2", "blocked", "kill switch")],
        )
        conn.executemany(
            "INSERT INTO event_outbox VALUES (?, ?, ?, ?)",
            [("o1", "evt-1", "ledger_transaction_posted", "pending")],
        )
        conn.commit()

    def _row_counts(self, conn: sqlite3.Connection) -> dict[str, int]:
        """Return row counts for all critical tables."""
        tables = [
            "users", "accounts", "ledger_transactions",
            "ledger_entries", "trades", "risk_decisions", "event_outbox",
        ]
        counts: dict[str, int] = {}
        for table in tables:
            count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            counts[table] = count
        return counts

    def _row_data(self, conn: sqlite3.Connection, table: str) -> list[tuple]:
        """Return all rows from a table, ordered for comparison."""
        cursor = conn.execute(f"SELECT * FROM {table} ORDER BY 1")
        return cursor.fetchall()

    def test_backup_creates_file(self) -> None:
        """run_backup produces a gzip-compressed SQLite backup file."""
        from database.backup import run_backup

        db_url = f"sqlite:///{self._src_db_path}"
        backup_path = run_backup(database_url=db_url, backup_dir=self._backup_dir)

        self.assertTrue(backup_path.exists())
        self.assertGreater(backup_path.stat().st_size, 0)

        # Should be gzip-compressed
        with gzip.open(backup_path, "rb") as f:
            header = f.read(16)
        self.assertTrue(header.startswith(b"SQLite format 3"))

    def test_restore_recovers_all_tables(self) -> None:
        """Restoring the backup recovers every table with all rows."""
        from database.backup import run_backup
        from database.restore import restore_sqlite

        db_url = f"sqlite:///{self._src_db_path}"
        backup_path = run_backup(database_url=db_url, backup_dir=self._backup_dir)

        restore_sqlite(backup_path, self._dst_db_path)

        dst_conn = sqlite3.connect(str(self._dst_db_path))
        try:
            src_counts = self._row_counts(self._src_conn)
            dst_counts = self._row_counts(dst_conn)

            self.assertEqual(src_counts, dst_counts)
            for table in src_counts:
                self.assertEqual(
                    src_counts[table],
                    dst_counts[table],
                    f"Table {table}: {src_counts[table]} != {dst_counts[table]}",
                )
        finally:
            dst_conn.close()

    def test_restore_recovers_row_level_data(self) -> None:
        """Restored rows match the originals exactly (not just counts)."""
        from database.backup import run_backup
        from database.restore import restore_sqlite

        db_url = f"sqlite:///{self._src_db_path}"
        backup_path = run_backup(database_url=db_url, backup_dir=self._backup_dir)
        restore_sqlite(backup_path, self._dst_db_path)

        dst_conn = sqlite3.connect(str(self._dst_db_path))
        try:
            for table in ["users", "accounts", "trades", "risk_decisions"]:
                src_rows = self._row_data(self._src_conn, table)
                dst_rows = self._row_data(dst_conn, table)
                self.assertEqual(src_rows, dst_rows, f"Row data mismatch in {table}")
        finally:
            dst_conn.close()

    def test_backup_after_data_insert(self) -> None:
        """A backup taken after inserting new rows captures those rows."""
        from database.backup import run_backup
        from database.restore import restore_sqlite

        # Insert a new row before backing up
        self._src_conn.execute(
            "INSERT INTO users VALUES (?, ?, ?)", ("u3", "charlie", "c@test.com")
        )
        self._src_conn.commit()

        db_url = f"sqlite:///{self._src_db_path}"
        backup_path = run_backup(database_url=db_url, backup_dir=self._backup_dir)
        restore_sqlite(backup_path, self._dst_db_path)

        dst_conn = sqlite3.connect(str(self._dst_db_path))
        try:
            count = dst_conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            self.assertEqual(count, 3)

            names = {r[0] for r in dst_conn.execute("SELECT username FROM users")}
            self.assertIn("charlie", names)
        finally:
            dst_conn.close()

    def test_backup_rotation_keeps_n(self) -> None:
        """Backup rotation keeps only the last N backups."""
        import database.backup as backup_mod
        from database.backup import run_backup

        db_url = f"sqlite:///{self._src_db_path}"

        # Patch the keep count to 3
        with patch.object(backup_mod, "_BACKUP_KEEP", 3):
            for i in range(5):
                run_backup(database_url=db_url, backup_dir=self._backup_dir)
                time.sleep(1.1)  # ensure unique timestamps

        backups = sorted([p for p in self._backup_dir.iterdir() if p.suffix == ".gz"])
        self.assertEqual(len(backups), 3, f"Expected 3 backups, got {len(backups)}")

    def test_restore_after_source_destroyed(self) -> None:
        """Full cycle: backup → destroy source → restore → verify."""
        from database.backup import run_backup
        from database.restore import restore_sqlite

        db_url = f"sqlite:///{self._src_db_path}"
        backup_path = run_backup(database_url=db_url, backup_dir=self._backup_dir)

        # Destroy the source database
        self._src_conn.close()
        self._src_db_path.unlink()
        self._src_db_path_wal = Path(str(self._src_db_path) + "-wal")
        if self._src_db_path_wal.exists():
            self._src_db_path_wal.unlink()

        # Restore
        restore_sqlite(backup_path, self._dst_db_path)

        # Verify the restored database is complete
        dst_conn = sqlite3.connect(str(self._dst_db_path))
        try:
            counts = self._row_counts(dst_conn)
            self.assertEqual(counts["users"], 2)
            self.assertEqual(counts["accounts"], 2)
            self.assertEqual(counts["ledger_transactions"], 2)
            self.assertEqual(counts["ledger_entries"], 4)
            self.assertEqual(counts["trades"], 2)
            self.assertEqual(counts["risk_decisions"], 2)
            self.assertEqual(counts["event_outbox"], 1)
        finally:
            dst_conn.close()


class TestBackupRestoreRefusal(unittest.TestCase):
    """Verify restore refuses corrupt, empty, and truncated artifacts."""

    def setUp(self) -> None:
        self._tmpdir = tempfile.mkdtemp()
        self._backup_dir = Path(self._tmpdir) / "backups"
        self._backup_dir.mkdir()

    def test_restore_refuses_missing_file(self) -> None:
        from database.restore import RestoreRefused, restore_sqlite

        missing = Path(self._tmpdir) / "nonexistent.sql.gz"
        with self.assertRaises(RestoreRefused):
            restore_sqlite(missing, Path(self._tmpdir) / "out.db")

    def test_restore_refuses_empty_file(self) -> None:
        from database.restore import RestoreRefused, restore_sqlite

        empty = self._backup_dir / "empty.sql.gz"
        empty.write_bytes(b"")
        with self.assertRaises(RestoreRefused):
            restore_sqlite(empty, Path(self._tmpdir) / "out.db")

    def test_restore_refuses_truncated_gzip(self) -> None:
        from database.restore import RestoreRefused, restore_sqlite

        truncated = self._backup_dir / "truncated.sql.gz"
        # Write valid gzip header but truncated content
        import gzip
        with gzip.open(truncated, "wb") as f:
            f.write(b"SQLite format 3\x00" + b"\x00" * 10)

        with self.assertRaises(RestoreRefused):
            restore_sqlite(truncated, Path(self._tmpdir) / "out.db")

    def test_restore_refuses_non_gzip(self) -> None:
        from database.restore import RestoreRefused, restore_sqlite

        bad = self._backup_dir / "bad.sql.gz"
        bad.write_bytes(b"not gzip content at all")

        with self.assertRaises(RestoreRefused):
            restore_sqlite(bad, Path(self._tmpdir) / "out.db")

    def test_verify_backup_on_valid_backup(self) -> None:
        """verify_backup accepts a valid backup."""
        from database.backup import run_backup
        from database.restore import verify_backup

        src_db = Path(self._tmpdir) / "src.db"
        conn = sqlite3.connect(str(src_db))
        conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, val TEXT)")
        conn.execute("INSERT INTO t VALUES (1, 'hello')")
        conn.commit()
        conn.close()

        db_url = f"sqlite:///{src_db}"
        backup_path = run_backup(database_url=db_url, backup_dir=self._backup_dir)
        report = verify_backup(backup_path)
        self.assertGreater(report.tables, 0)
        self.assertEqual(report.format.value, "sqlite")


class TestDRVerifierWithRealSession(unittest.TestCase):
    """Test DRVerifier with a real SQLite session (not mocked)."""

    def test_verify_restore_database_failure(self) -> None:
        """DR verification passes for the database_failure scenario."""
        from database.dr_verification import DRVerifier, DRStatus
        from sqlalchemy import create_engine, text
        from sqlalchemy.orm import Session

        # Create a real SQLite database via SQLAlchemy
        tmpdir = tempfile.mkdtemp()
        db_path = Path(tmpdir) / "dr_test.db"
        engine = create_engine(f"sqlite:///{db_path}")
        with engine.connect() as conn:
            conn.execute(
                text("CREATE TABLE users (id TEXT PRIMARY KEY, name TEXT)")
            )
            conn.execute(text("INSERT INTO users VALUES ('1', 'test')"))
            conn.commit()

        # DRVerifier uses session.bind, so we need a SQLAlchemy Session
        verifier = DRVerifier(session_factory=lambda: Session(engine))

        result = verifier.verify_restore("database_failure")

        self.assertEqual(result.status, DRStatus.VERIFIED)
        self.assertIn("users", result.verified_tables)
        self.assertLessEqual(result.rto_actual_ms, 300 * 1000)  # 5 min target

        engine.dispose()

    def test_verify_all_scenarios(self) -> None:
        """verify_all runs all three scenarios and reports overall status."""
        from database.dr_verification import DRVerifier, DRStatus
        from sqlalchemy import create_engine, text
        from sqlalchemy.orm import Session

        tmpdir = tempfile.mkdtemp()
        db_path = Path(tmpdir) / "dr_all.db"
        engine = create_engine(f"sqlite:///{db_path}")
        with engine.connect() as conn:
            conn.execute(
                text("CREATE TABLE users (id TEXT PRIMARY KEY, name TEXT)")
            )
            conn.commit()

        verifier = DRVerifier(session_factory=lambda: Session(engine))
        results = verifier.verify_all()

        self.assertEqual(results["overall_status"], DRStatus.VERIFIED.value)
        self.assertEqual(results["total_scenarios"], 3)
        for scenario in ["database_failure", "region_loss", "full_outage"]:
            self.assertIn(scenario, results["results"])

        engine.dispose()

    def test_verify_restore_unknown_scenario(self) -> None:
        """Unknown scenario raises ValueError."""
        from database.dr_verification import DRVerifier

        verifier = DRVerifier()
        with self.assertRaises(ValueError):
            verifier.verify_restore("nonexistent_scenario")


if __name__ == "__main__":
    unittest.main()
