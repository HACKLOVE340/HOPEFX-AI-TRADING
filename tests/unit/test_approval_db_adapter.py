"""The approval database adapter, against a real (temporary) SQLite session.

These tests cover what `test_approval_db_store.py` does not reach: the production
storage rules that refuse an implicit or unbacked database, timestamp handling,
the replace contract (duplicates, missing ids, removed rows), revocation rules,
and the refusal, rather than silent JSON fallback, when a read or write fails.
Only the two approval tables are created, so this stays fast and independent of
the rest of the schema.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from typing import cast

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import sessionmaker

from database.models import ApprovalRecord, ApprovalRevocation
from security.authorized_scan import approval_db as adb
from security.authorized_scan.approval_db import ApprovalDatabase, ApprovalStorageRefused

pytestmark = pytest.mark.unit

UTC = timezone.utc


@pytest.fixture
def engine(tmp_path: Path):
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'approvals.db'}")
    cast(sa.Table, ApprovalRecord.__table__).create(engine)
    cast(sa.Table, ApprovalRevocation.__table__).create(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def db(engine) -> ApprovalDatabase:
    return ApprovalDatabase(sessionmaker(bind=engine))


def _record(approval_id: str, **overrides) -> dict:
    record = {
        "id": approval_id,
        "host": "staging.example.com",
        "checks": ["tls_configuration"],
        "state": "pending",
        "requested_by": "alice",
        "requested_at": "2026-10-20T09:00:00+00:00",
        "note": "",
        "expires_at": "2026-10-21T09:00:00+00:00",
    }
    record.update(overrides)
    return record


class TestProductionStorageRules:
    def _production(self, monkeypatch, **env: str | None) -> None:
        monkeypatch.setenv("APP_ENV", "production")
        for key in ("DATABASE_URL", "BACKUP_DIR", "APPROVAL_DB_BACKUP_VERIFIED"):
            monkeypatch.delenv(key, raising=False)
        for key, value in env.items():
            if value is not None:
                monkeypatch.setenv(key, value)

    def test_outside_production_nothing_is_required(self, monkeypatch):
        monkeypatch.setenv("APP_ENV", "test")

        result = adb.validate_production_storage()

        assert result is None

    def test_production_without_a_database_url_is_refused(self, monkeypatch):
        self._production(monkeypatch)
        with pytest.raises(ApprovalStorageRefused, match="DATABASE_URL"):
            adb.validate_production_storage()

    def test_production_on_sqlite_is_refused(self, monkeypatch):
        self._production(monkeypatch, DATABASE_URL="sqlite:///tmp/a.db")
        with pytest.raises(ApprovalStorageRefused, match="PostgreSQL"):
            adb.validate_production_storage()

    def test_production_without_a_backup_directory_is_refused(self, monkeypatch):
        self._production(monkeypatch, DATABASE_URL="postgresql://db/app")
        with pytest.raises(ApprovalStorageRefused, match="BACKUP_DIR"):
            adb.validate_production_storage()

    def test_a_backup_path_that_is_not_a_directory_is_refused(self, monkeypatch, tmp_path):
        self._production(monkeypatch, DATABASE_URL="postgresql://db/app", BACKUP_DIR=str(tmp_path / "missing"))
        with pytest.raises(ApprovalStorageRefused, match="durable directory"):
            adb.validate_production_storage()

    def test_an_unverified_backup_is_refused(self, monkeypatch, tmp_path):
        self._production(monkeypatch, DATABASE_URL="postgresql+psycopg://db/app", BACKUP_DIR=str(tmp_path))
        with pytest.raises(ApprovalStorageRefused, match="APPROVAL_DB_BACKUP_VERIFIED"):
            adb.validate_production_storage()

    @pytest.mark.parametrize("value", ["true", "1", "YES", " on "])
    def test_an_attested_backup_passes(self, monkeypatch, tmp_path, value):
        self._production(
            monkeypatch,
            DATABASE_URL="postgresql://db/app",
            BACKUP_DIR=str(tmp_path),
            APPROVAL_DB_BACKUP_VERIFIED=value,
        )
        result = adb.validate_production_storage()
        assert result is None

    def test_from_canonical_applies_the_same_rules_first(self, monkeypatch):
        self._production(monkeypatch)
        with pytest.raises(ApprovalStorageRefused, match="DATABASE_URL"):
            ApprovalDatabase.from_canonical()


class TestTimestamps:
    def test_a_naive_timestamp_is_taken_as_utc(self):
        moment = adb._as_datetime("2026-10-20T09:00:00", field="requested_at")
        assert moment.tzinfo is not None and moment.utcoffset().total_seconds() == 0

    def test_an_aware_timestamp_is_converted_to_utc(self):
        moment = adb._as_datetime("2026-10-20T10:00:00+01:00", field="requested_at")
        assert moment == datetime(2026, 10, 20, 9, 0, tzinfo=UTC)

    def test_an_unreadable_timestamp_is_refused_by_field(self):
        with pytest.raises(ApprovalStorageRefused, match="expires_at"):
            adb._as_datetime("not a time", field="expires_at")

    def test_an_empty_optional_timestamp_is_none(self):
        assert adb._optional_datetime("", field="used_at") is None
        assert adb._optional_datetime(None, field="used_at") is None


class TestSchemaAndSessions:
    def test_a_missing_schema_is_refused_with_the_migration_named(self, tmp_path):
        empty = sa.create_engine(f"sqlite:///{tmp_path / 'empty.db'}")
        try:
            with pytest.raises(ApprovalStorageRefused, match="d1e2f3a4b5c6"):  # pragma: allowlist secret
                ApprovalDatabase(sessionmaker(bind=empty))
        finally:
            empty.dispose()

    def test_a_session_that_cannot_open_is_refused(self):
        def no_session():
            raise OSError("pool exhausted")

        with pytest.raises(ApprovalStorageRefused, match="session unavailable"):
            ApprovalDatabase(no_session)

    def test_a_failing_read_is_refused_not_served_from_json(self, db):
        class Broken:
            def query(self, *_args):
                raise RuntimeError("connection reset")

            def rollback(self):
                pass

            def close(self):
                pass

        db._session_factory = lambda: Broken()
        with pytest.raises(ApprovalStorageRefused, match="refusing JSON fallback"):
            db.approvals()


class TestReplaceContract:
    def test_a_written_approval_reads_back(self, db):
        db.replace([_record("a1")])
        (row,) = db.approvals()
        assert row["id"] == "a1" and row["checks"] == ["tls_configuration"]
        assert row["requested_at"] == "2026-10-20T09:00:00+00:00"

    def test_a_duplicate_id_is_refused_before_anything_is_written(self, db):
        with pytest.raises(ApprovalStorageRefused, match="duplicate"):
            db.replace([_record("a1"), _record("a1")])
        assert db.approvals() == []

    def test_a_missing_id_is_refused(self, db):
        with pytest.raises(ApprovalStorageRefused, match="missing"):
            db.replace([{"host": "x"}])

    def test_a_rewrite_removes_approvals_that_are_no_longer_listed(self, db):
        db.replace([_record("a1"), _record("a2")])
        db.replace([_record("a2", state="approved")])
        rows = db.approvals()
        assert [row["id"] for row in rows] == ["a2"]
        assert rows[0]["state"] == "approved"

    def test_an_unreadable_timestamp_rolls_the_whole_write_back(self, db):
        db.replace([_record("a1")])
        with pytest.raises(ApprovalStorageRefused):
            db.replace([_record("a1", state="approved"), _record("a2", requested_at="garbage")])
        rows = db.approvals()
        assert [row["id"] for row in rows] == ["a1"]
        assert rows[0]["state"] == "pending"  # the good row in that write did not land


class TestStoredRowIntegrity:
    def test_corrupt_checks_json_is_refused(self, db):
        row = SimpleNamespace(approval_id="a1", checks_json="{not json")
        with pytest.raises(ApprovalStorageRefused, match="corrupt checks_json"):
            db._to_dict(row)

    def test_checks_that_are_not_a_list_of_names_are_refused(self, db):
        row = SimpleNamespace(approval_id="a1", checks_json='{"a": 1}')
        with pytest.raises(ApprovalStorageRefused, match="invalid checks_json"):
            db._to_dict(row)

    def test_checks_that_are_not_all_strings_are_refused(self, db):
        row = SimpleNamespace(approval_id="a1", checks_json="[1, 2]")
        with pytest.raises(ApprovalStorageRefused, match="invalid checks_json"):
            db._to_dict(row)


class TestRevocation:
    def test_revocation_needs_an_actor_and_a_reason(self, db):
        db.replace([_record("a1")])
        with pytest.raises(ApprovalStorageRefused, match="non-empty"):
            db.revoke("a1", "  ", "reason")
        with pytest.raises(ApprovalStorageRefused, match="non-empty"):
            db.revoke("a1", "bob", "")

    def test_an_unknown_approval_cannot_be_revoked(self, db):
        with pytest.raises(ApprovalStorageRefused, match="not found"):
            db.revoke("ghost", "bob", "reason")

    def test_a_consumed_approval_cannot_be_revoked(self, db):
        db.replace([_record("a1", state="consumed")])
        with pytest.raises(ApprovalStorageRefused, match="Consumed"):
            db.revoke("a1", "bob", "reason")

    def test_a_revoked_approval_cannot_be_revoked_twice(self, db):
        db.replace([_record("a1")])
        db.revoke("a1", "bob", "host ownership changed")
        with pytest.raises(ApprovalStorageRefused, match="already revoked"):
            db.revoke("a1", "bob", "again")

    def test_a_revocation_records_who_when_and_why(self, db):
        db.replace([_record("a1")])
        revoked = db.revoke("a1", "bob", "host ownership changed")
        assert revoked["state"] == "revoked"
        (row,) = db.approvals()
        assert row["revoked_by"] == "bob"
        assert row["revocation_reason"] == "host ownership changed"
        assert row["revoked_at"] is not None
