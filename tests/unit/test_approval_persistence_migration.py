"""Verification for the approval persistence migration.

These tests exercise the real Alembic environment rather than importing the
revision in isolation.  In particular, reaching ``head`` on an empty database
proves the new revision is attached to the canonical chain.
"""

from __future__ import annotations

from pathlib import Path

import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

REPO = Path(__file__).resolve().parents[2]
REVISION = "d1e2f3a4b5c6"  # pragma: allowlist secret
PARENT = "b7c8d9e0f1a2"  # pragma: allowlist secret
# Later revision layered on top of the approval schema (user session 2FA claim).
# The approval tables must survive it; the head is whatever comes last.
CHILD = "e2f3a4b5c6d7"  # pragma: allowlist secret


def _config(url: str) -> Config:
    config = Config(str(REPO / "alembic.ini"))
    config.set_main_option("script_location", str(REPO / "alembic"))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return config


def _tables(engine: sa.Engine) -> set[str]:
    with engine.connect() as connection:
        return set(sa.inspect(connection).get_table_names())


def test_approval_revision_has_one_canonical_parent_and_a_single_linear_successor() -> None:
    script = ScriptDirectory.from_config(_config("sqlite://"))
    revision = script.get_revision(REVISION)
    assert revision.down_revision == PARENT
    # The chain stays linear: exactly one head, and it descends from the approval revision.
    heads = script.get_heads()
    assert len(heads) == 1
    assert script.get_revision(CHILD).down_revision == REVISION
    assert REVISION in {r.revision for r in script.iterate_revisions(heads[0], "base")}


def test_empty_database_upgrade_and_downgrade_are_reversible(tmp_path: Path, monkeypatch) -> None:
    url = f"sqlite:///{tmp_path / 'approval-chain.db'}"
    # The Alembic environment gives DATABASE_URL precedence over its Config;
    # prevent a CI-provided PostgreSQL URL from escaping this isolated test DB.
    monkeypatch.setenv("DATABASE_URL", url)
    engine = sa.create_engine(url)
    try:
        config = _config(url)
        command.upgrade(config, "head")
        assert "approval_records" in _tables(engine)
        assert "approval_revocations" in _tables(engine)
        head = _single_head(ScriptDirectory.from_config(config))
        with engine.connect() as connection:
            version: str = connection.execute(sa.text("SELECT version_num FROM alembic_version")).scalar_one()
            assert version == ScriptDirectory.from_config(config).get_heads()[0]
            columns = {column["name"] for column in sa.inspect(connection).get_columns("approval_records")}
            assert {"approval_id", "checks_json", "state", "expires_at"} <= columns

        # Stepping back only past the later revision keeps the approval schema intact.
        command.downgrade(config, REVISION)
        assert "approval_records" in _tables(engine)
        assert "approval_revocations" in _tables(engine)

        command.downgrade(config, PARENT)
        assert "approval_records" not in _tables(engine)
        assert "approval_revocations" not in _tables(engine)
        with engine.connect() as connection:
            rolled_back = connection.execute(sa.text("SELECT version_num FROM alembic_version")).scalar_one()
            journal_columns = {column["name"] for column in sa.inspect(connection).get_columns("trade_journal")}
        assert rolled_back == PARENT
        # This is the only test in the suite that downgrades through the revisions
        # above PARENT, so it is the only place a later migration's `downgrade()` can be
        # exercised at all. F-49's snapshot columns are one of them: if its downgrade
        # silently stopped dropping them, the schema on the way back would keep columns
        # the model no longer declares.
        assert "symbol" not in journal_columns, (
            "downgrading to PARENT must unwind every later revision, including the "
            "journal snapshot columns added by a9b8c7d6e5f4"
        )
    finally:
        engine.dispose()


def test_upgrade_over_create_all_database_keeps_approval_schema(tmp_path: Path, monkeypatch) -> None:
    from database.models import Base

    url = f"sqlite:///{tmp_path / 'create-all.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    engine = sa.create_engine(url)
    try:
        Base.metadata.create_all(engine)
        command.upgrade(_config(url), "head")
        assert {"approval_records", "approval_revocations"} <= _tables(engine)
    finally:
        engine.dispose()
