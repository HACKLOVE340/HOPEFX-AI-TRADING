"""Durable authorized-scan approval storage tests."""

from __future__ import annotations

from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import sessionmaker

from database.models import Base
from security.authorized_scan import approvals
from security.authorized_scan.approval_db import ApprovalStorageRefused
from security.authorized_scan.store import ScanStore

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]


def _alembic_config(url: str) -> Config:
    config = Config(str(REPO / "alembic.ini"))
    config.set_main_option("script_location", str(REPO / "alembic"))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return config


def _db_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[ScanStore, sa.Engine]:
    monkeypatch.setenv("APP_ENV", "test")
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'approvals.db'}")
    # alembic/env.py intentionally lets DATABASE_URL override alembic.ini;
    # keep this test's migration on its own temporary SQLite database.
    monkeypatch.setenv("DATABASE_URL", str(engine.url))
    command.upgrade(_alembic_config(str(engine.url)), "head")
    store = ScanStore(root=tmp_path / "json-state", session_factory=sessionmaker(bind=engine))
    return store, engine


def test_request_approve_consume_survives_new_store_instance(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store, engine = _db_store(tmp_path, monkeypatch)
    try:
        requested = approvals.request_approval(
            store, host="staging.example.com", checks=["tls_configuration"], requester="alice"
        )
        approved = approvals.approve(store, requested["id"], "bob")
        assert approved["state"] == "approved"

        restarted = ScanStore(root=tmp_path / "other-json-state", session_factory=sessionmaker(bind=engine))
        persisted = approvals.get_approval(restarted, requested["id"])
        assert persisted is not None
        assert persisted["state"] == "approved"
        consumed = approvals.consume(restarted, requested["id"], "bob", "run-1")
        assert consumed["state"] == "consumed"
        assert not (store.root / "approvals.json").exists()
    finally:
        engine.dispose()


def test_revocation_is_state_and_append_only_row(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store, engine = _db_store(tmp_path, monkeypatch)
    try:
        requested = approvals.request_approval(
            store, host="staging.example.com", checks=["tls_configuration"], requester="alice"
        )
        revoked = approvals.revoke(store, requested["id"], "bob", "host ownership changed")
        assert revoked["state"] == "revoked"
        assert approvals.usability(revoked) == (False, "Approval was revoked.")
        with engine.connect() as connection:
            row = connection.execute(
                sa.text("SELECT revoked_by, reason FROM approval_revocations WHERE approval_id = :approval_id"),
                {"approval_id": requested["id"]},
            ).one()
            assert tuple(row) == ("bob", "host ownership changed")
    finally:
        engine.dispose()


def test_create_all_then_migration_can_be_used_by_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'create-all.db'}")
    try:
        Base.metadata.create_all(engine)
        store = ScanStore(root=tmp_path, session_factory=sessionmaker(bind=engine))
        record = approvals.request_approval(
            store, host="staging.example.com", checks=["tls_configuration"], requester="alice"
        )
        assert store.approvals()[0]["id"] == record["id"]
    finally:
        engine.dispose()


def test_production_refuses_ephemeral_or_unverifiable_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'ephemeral.db'}")
    monkeypatch.delenv("BACKUP_DIR", raising=False)
    monkeypatch.delenv("APPROVAL_DB_BACKUP_VERIFIED", raising=False)
    with pytest.raises(ApprovalStorageRefused, match="PostgreSQL|SQLite"):
        ScanStore(root=tmp_path)
