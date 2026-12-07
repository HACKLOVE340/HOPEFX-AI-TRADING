# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""`database/backup.py` — the scheduled snapshot, measured at last.

This file exists because the coverage gate started telling the truth. Before
Phase R5 it resolved `tests/unit/test_database.py` as this module's test — the
`test_{parent}.py` fallback — and that file never imports `database.backup`. So
coverage collected no data, produced no table, and the gate's parser returned
`None`, which took the "warn but don't block" branch.

The effect: **the module that takes every database backup had no effective
coverage check at all**, and nothing said so. Now that an unmeasurable module
fails, the gate resolves `test_database_backup.py` first and measures it.
"""

from __future__ import annotations

import gzip
import os
import sqlite3
from pathlib import Path

import pytest

from database.backup import _BACKUP_SUFFIXES, _rotate, _timestamp, run_backup

pytestmark = [pytest.mark.unit]


def _sqlite_with_rows(path: Path, rows: int = 3) -> None:
    con = sqlite3.connect(path)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE trades (id INTEGER PRIMARY KEY, symbol TEXT)")
    con.executemany("INSERT INTO trades VALUES (?, ?)", [(i, "XAUUSD") for i in range(1, rows + 1)])
    con.commit()
    con.close()


class TestTheTimestamp:
    def test_it_is_utc_and_sortable(self) -> None:
        # Backups are rotated by mtime but named by timestamp; a name that does
        # not sort lexicographically makes a directory listing lie about order.
        stamp = _timestamp()
        assert stamp.endswith("Z") and "T" in stamp
        assert len(stamp) == len("20260908T120000Z")


class TestRotation:
    def test_it_keeps_the_newest_and_spans_both_suffixes(self, tmp_path: Path) -> None:
        names = [f"db_2026090{i}T000000Z.sql.gz" for i in range(1, 5)]
        names += [f"db_2026091{i}T000000Z.db.gz" for i in range(0, 3)]
        for i, name in enumerate(names):
            path = tmp_path / name
            path.write_bytes(b"x")
            os.utime(path, (1000 + i, 1000 + i))

        _rotate(tmp_path, "db", keep=2)
        remaining = sorted(p.name for p in tmp_path.iterdir())
        assert len(remaining) == 2, remaining
        assert all(n.endswith(".db.gz") for n in remaining), remaining

    def test_keep_zero_rotates_nothing(self, tmp_path: Path) -> None:
        for i in range(3):
            (tmp_path / f"db_20260{i}101T000000Z.db.gz").write_bytes(b"x")
        _rotate(tmp_path, "db", keep=0)
        assert len(list(tmp_path.iterdir())) == 3

    def test_both_suffixes_are_declared(self) -> None:
        # If a third artefact naming scheme appears, rotation must learn it or
        # the volume fills silently. Pinning the pair makes that a decision.
        assert set(_BACKUP_SUFFIXES) == {".sql.gz", ".db.gz"}


class TestTheSqlitePath:
    def test_it_writes_a_consistent_snapshot_of_a_live_wal_database(self, tmp_path: Path) -> None:
        source = tmp_path / "live.db"
        con = sqlite3.connect(source)
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("CREATE TABLE trades (id INTEGER PRIMARY KEY)")
        con.execute("INSERT INTO trades VALUES (1)")
        con.commit()
        try:
            assert (tmp_path / "live.db-wal").exists(), "no WAL sidecar — this proves nothing"
            out = run_backup(f"sqlite:///{source}", backup_dir=tmp_path / "backups")
        finally:
            con.close()

        assert out.name.endswith(".db.gz"), f"misleading extension: {out.name}"
        with gzip.open(out, "rb") as fh:
            assert fh.read(16).startswith(b"SQLite format 3")

    def test_a_missing_source_raises(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            run_backup(f"sqlite:///{tmp_path / 'absent.db'}", backup_dir=tmp_path)

    def test_the_destination_is_created_if_absent(self, tmp_path: Path) -> None:
        source = tmp_path / "live.db"
        _sqlite_with_rows(source)
        nested = tmp_path / "a" / "b" / "backups"
        assert run_backup(f"sqlite:///{source}", backup_dir=nested).parent == nested


class TestUrlHandling:
    def test_an_unsupported_scheme_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="Unsupported database scheme"):
            run_backup("mysql://user@host/db", backup_dir=tmp_path)

    def test_no_url_anywhere_is_refused(self, tmp_path: Path, monkeypatch) -> None:
        # Rule 3: backing up "whatever the default is" is how the wrong database
        # gets snapshotted and the right one is lost.
        monkeypatch.delenv("DATABASE_URL", raising=False)
        monkeypatch.setattr("database.backup._db_manager_url", lambda: None)
        with pytest.raises(RuntimeError, match="DATABASE_URL is not set"):
            run_backup(backup_dir=tmp_path)

    def test_the_configured_url_outranks_a_manager_this_process_opened(self, tmp_path: Path, monkeypatch) -> None:
        """The target is what the operator configured, not what leaked open first.

        ``run_backup`` read ``database.connection._db_manager`` before
        ``DATABASE_URL``. In any process that had already opened a manager — a
        long-lived worker, or a test session where an earlier module imported the
        ORM — the scheduled task snapshotted *that* file and ignored the
        environment. This test is the reproduction: two databases, the manager
        pointing at the wrong one, and the artefact's name says which was read.
        """
        configured = tmp_path / "configured.db"
        _sqlite_with_rows(configured)
        stray = tmp_path / "stray.db"
        _sqlite_with_rows(stray)

        monkeypatch.setenv("DATABASE_URL", f"sqlite:///{configured}")
        monkeypatch.setattr("database.backup._db_manager_url", lambda: f"sqlite:///{stray}")

        out = run_backup(backup_dir=tmp_path / "backups")
        assert out.name.startswith("configured_"), f"backed up the wrong database: {out.name}"

    def test_the_manager_is_still_the_fallback_when_nothing_is_configured(self, tmp_path: Path, monkeypatch) -> None:
        """Env-absent processes keep working: the manager is what remains."""
        managed = tmp_path / "managed.db"
        _sqlite_with_rows(managed)

        monkeypatch.delenv("DATABASE_URL", raising=False)
        monkeypatch.setattr("database.backup._db_manager_url", lambda: f"sqlite:///{managed}")

        assert run_backup(backup_dir=tmp_path / "backups").name.startswith("managed_")

    def test_a_driver_suffix_is_stripped(self, tmp_path: Path) -> None:
        source = tmp_path / "live.db"
        _sqlite_with_rows(source)
        assert run_backup(f"sqlite+aiosqlite:///{source}", backup_dir=tmp_path).exists()


class _FakePgDump:
    """A stand-in for the `pg_dump` process.

    The real command is exercised against a live PostgreSQL server in
    `tests/integration/test_database_restore_postgres.py`, which is where "does
    pg_dump actually work" belongs. What is tested here is the logic around it —
    the argument list, the streaming, and what happens when it fails — none of
    which a server would exercise any better, and all of which a server would
    make slow and conditional.
    """

    instances: list[_FakePgDump] = []

    def __init__(self, cmd, stdout=None, stderr=None, env=None, **kwargs):
        self.cmd = cmd
        self.env = env or {}
        self.returncode_value = _FakePgDump.next_returncode
        self._chunks = list(_FakePgDump.next_chunks)
        self.stdout = self
        self.stderr = _Stream(_FakePgDump.next_stderr)
        _FakePgDump.instances.append(self)

    next_returncode = 0
    next_chunks: list[bytes] = [b"-- PostgreSQL database dump\nCREATE TABLE t ();\n"]
    next_stderr = b""

    def read(self, _size=-1):
        return self._chunks.pop(0) if self._chunks else b""

    def wait(self):
        return self.returncode_value


class _Stream:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def read(self, _size=-1):
        return self._payload


@pytest.fixture
def fake_pg(monkeypatch):
    _FakePgDump.instances.clear()
    _FakePgDump.next_returncode = 0
    _FakePgDump.next_chunks = [b"-- PostgreSQL database dump\nCREATE TABLE t ();\n"]
    _FakePgDump.next_stderr = b""
    monkeypatch.setattr("database.backup.subprocess.Popen", _FakePgDump)
    return _FakePgDump


class TestThePostgresPath:
    def test_the_dump_is_written_gzipped(self, tmp_path: Path, fake_pg) -> None:
        out = run_backup("postgresql://u:p@host:5432/tradingdb", backup_dir=tmp_path)
        assert out.suffix == ".gz"
        with gzip.open(out, "rb") as fh:
            assert b"PostgreSQL database dump" in fh.read()

    def test_the_connection_details_reach_the_command(self, tmp_path: Path, fake_pg) -> None:
        run_backup(
            "postgresql://alice:secret@db.internal:6543/tradingdb",  # pragma: allowlist secret
            backup_dir=tmp_path,
        )
        cmd = fake_pg.instances[0].cmd
        assert cmd[0] == "pg_dump"
        assert "--no-password" in cmd, "pg_dump must never block on an interactive prompt"
        for expected in ("-h", "db.internal", "-p", "6543", "-U", "alice", "tradingdb"):
            assert expected in cmd, f"{expected!r} missing from {cmd}"

    def test_the_password_travels_in_the_environment_not_the_arguments(self, tmp_path: Path, fake_pg) -> None:
        # A password in argv is visible to every process on the host via `ps`.
        run_backup(
            "postgresql://alice:hunter2@db.internal:5432/tradingdb",  # pragma: allowlist secret
            backup_dir=tmp_path,
        )
        instance = fake_pg.instances[0]
        assert "hunter2" not in " ".join(instance.cmd)
        assert instance.env.get("PGPASSWORD") == "hunter2"

    def test_a_failing_dump_raises_and_leaves_no_artefact(self, tmp_path: Path, fake_pg) -> None:
        # A half-written .gz left behind after a failed dump is worse than none:
        # it looks like a backup, and rotation will happily keep it.
        fake_pg.next_returncode = 1
        fake_pg.next_stderr = b"FATAL: database does not exist"
        with pytest.raises(RuntimeError, match="pg_dump failed"):
            run_backup("postgresql://u@host/nope", backup_dir=tmp_path)
        assert list(tmp_path.glob("*.gz")) == [], "a failed dump left an artefact behind"

    def test_the_dump_is_streamed_rather_than_buffered(self, tmp_path: Path, fake_pg) -> None:
        # Several chunks must all reach the file. `capture_output=True` would
        # have held the whole dump in memory — the defect fixed in Phase R1.
        fake_pg.next_chunks = [b"-- dump\n", b"CREATE TABLE a ();\n", b"CREATE TABLE b ();\n"]
        out = run_backup("postgresql://u@host/db", backup_dir=tmp_path)
        with gzip.open(out, "rb") as fh:
            body = fh.read()
        assert b"CREATE TABLE a ();" in body and b"CREATE TABLE b ();" in body

    def test_pg_dump_missing_from_the_host_is_reported(self, tmp_path: Path, monkeypatch) -> None:
        def _boom(*_args, **_kwargs):
            raise OSError("No such file or directory: 'pg_dump'")

        monkeypatch.setattr("database.backup.subprocess.Popen", _boom)
        with pytest.raises(RuntimeError, match="could not be run"):
            run_backup("postgresql://u@host/db", backup_dir=tmp_path)
        assert list(tmp_path.glob("*.gz")) == []

    def test_a_non_postgres_scheme_reaches_the_guard(self, tmp_path: Path) -> None:
        from database.backup import _backup_postgres

        with pytest.raises(ValueError, match="Unsupported scheme"):
            _backup_postgres("mysql://u@host/db", tmp_path)


class TestTheConnectionLocationIsHonoured:
    """Where pg_dump connects, and what happens when it is not told.

    `_backup_postgres` used to read only `parsed.hostname`. The Cloud
    SQL/Cloud Run spelling — `postgresql://user@/db?host=/cloudsql/instance` —
    has an empty authority and carries the location in the query, so the flag
    vanished and libpq fell back to /var/run/postgresql:5432. With nothing
    listening that is a connection error naming a host nobody configured; with
    something listening it is a successful backup of the wrong cluster, which
    `verify_backup` waves through because the artefact is full of statements.
    """

    def test_a_socket_url_still_names_its_socket(self, tmp_path: Path, fake_pg) -> None:
        run_backup(
            "postgresql://u:p@/tradingdb?host=/cloudsql/hopefx-prod", backup_dir=tmp_path
        )  # pragma: allowlist secret
        cmd = fake_pg.instances[0].cmd
        assert "-h" in cmd, f"the socket directory was dropped; pg_dump will use the default socket: {cmd}"
        assert cmd[cmd.index("-h") + 1] == "/cloudsql/hopefx-prod", cmd
        assert cmd[-1] == "tradingdb", f"the database name must still be the last argument: {cmd}"

    def test_a_socket_url_can_carry_its_port_in_the_query_too(self, tmp_path: Path, fake_pg) -> None:
        run_backup(
            "postgresql://u:p@/tradingdb?host=/var/run/postgresql&port=5433", backup_dir=tmp_path
        )  # pragma: allowlist secret
        cmd = fake_pg.instances[0].cmd
        assert cmd[cmd.index("-h") + 1] == "/var/run/postgresql", cmd
        assert cmd[cmd.index("-p") + 1] == "5433", cmd

    def test_an_authority_host_beats_a_query_host_and_is_not_duplicated(self, tmp_path: Path, fake_pg) -> None:
        # libpq would let the two disagree; a backup tool must not silently pick
        # the less specific one, and it must not emit -h twice and let pg_dump
        # keep the last one.
        run_backup(
            "postgresql://u:p@db.internal:6543/tradingdb?host=/var/run/postgresql", backup_dir=tmp_path
        )  # pragma: allowlist secret
        cmd = fake_pg.instances[0].cmd
        assert cmd.count("-h") == 1, cmd
        assert cmd[cmd.index("-h") + 1] == "db.internal", cmd
        assert cmd[cmd.index("-p") + 1] == "6543", cmd

    def test_the_dump_is_refused_when_it_names_another_database(self, tmp_path: Path, fake_pg, monkeypatch) -> None:
        """The dangerous half: a dump that succeeds against the wrong cluster.

        Statements alone cannot catch this — see the test below, which shows
        `verify_backup` passing the very artefact this one rejects. So the source
        database is read out of the dump's own header while the answer is still
        cheap, and a mismatch deletes the artefact instead of filing it.
        """
        import pytest

        fake_pg.next_chunks = [
            b'-- PostgreSQL database dump\n\\connect "otherdb"\nCREATE TABLE t ();\nINSERT INTO t VALUES (1);\n'
        ]
        with pytest.raises(RuntimeError, match="while the URL named"):
            run_backup(
                "postgresql://u:p@/tradingdb?host=/var/run/postgresql", backup_dir=tmp_path
            )  # pragma: allowlist secret
        assert list(tmp_path.glob("*.gz")) == [], "the wrong-cluster dump was left where a restore could find it"

    def test_the_dump_is_accepted_when_the_markers_agree(self, tmp_path: Path, fake_pg) -> None:
        """Positive control: a matching \\connect must not be refused.

        Without this, "the artefact was deleted" would look like success for the
        wrong reason — a check that rejects everything passes the negative test.
        """
        fake_pg.next_chunks = [b'-- PostgreSQL database dump\n\\connect "tradingdb"\nCREATE TABLE t ();\n']
        out = run_backup(
            "postgresql://u:p@/tradingdb?host=/var/run/postgresql", backup_dir=tmp_path
        )  # pragma: allowlist secret
        assert out.exists()

    def test_a_dump_with_no_marker_is_kept_and_warned_about(self, tmp_path: Path, fake_pg) -> None:
        """Absence is a warning, not a refusal.

        Refusing when no \\connect line is present would fail valid dumps from
        pg_dump versions that omit it, and a backup tool that breaks on its own
        format differences is a backup tool that gets disabled.
        """
        fake_pg.next_chunks = [b"-- PostgreSQL database dump\nCREATE TABLE t ();\n"]
        out = run_backup(
            "postgresql://u:p@/tradingdb?host=/var/run/postgresql", backup_dir=tmp_path
        )  # pragma: allowlist secret
        assert out.exists(), "a valid dump was destroyed for a header difference"

    def test_verify_backup_alone_cannot_see_a_wrong_cluster_dump(self, tmp_path: Path) -> None:
        """Why the provenance check lives at backup time, measured.

        A wrong-database dump is a *well-formed* dump. `verify_backup` asks
        "does it contain statements", answers yes, and reports it restorable —
        which is exactly how a backup of the wrong cluster survives to be used
        during an incident. This is the assertion that keeps the check from being
        "simplified" into the verifier later.
        """
        import gzip as _gzip

        from database.restore import detect_format
        from database.restore import verify_backup

        bogus = tmp_path / "tradingdb_2026-11-18T000000Z.sql.gz"
        with _gzip.open(bogus, "wb") as gz:
            gz.write(b'-- PostgreSQL database dump\n\\connect "some_other_cluster"\nCREATE TABLE t ();\n')
        assert detect_format(bogus).name == "POSTGRES_SQL", detect_format(bogus)
        report = verify_backup(bogus)
        assert report.statements > 0, "the verifier should be fooled here - that is the point"
