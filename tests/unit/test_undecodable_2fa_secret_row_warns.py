"""An undecodable ``2fa:secret:*`` row is logged at WARNING, never silently.

A legacy row holding plaintext, or ciphertext under a lost key, makes
``api.db_store._decode_value`` raise. ``db_get`` then returned None and logged
only at DEBUG, which is off in production. The account looked as if it had no
second factor and nothing said why (owner decision 2026-11-30). The warning
must not carry the value or the key, because the key names the user.
"""

from __future__ import annotations

import json
import logging

import pytest

LEGACY_PLAINTEXT = "JBSWY3DPEHPK3PXP"  # pragma: allowlist secret -- RFC 4648 test vector
USER = "legacy-user-123"


@pytest.fixture()
def legacy_row(monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    import database.connection as dbc
    from database.models import Configuration

    monkeypatch.setenv("CONFIG_ENCRYPTION_KEY", "t" * 40)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Configuration.__table__.create(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as s:
        s.add(
            Configuration(
                environment="production",
                config_key=f"2fa:secret:{USER}",
                config_value=json.dumps(LEGACY_PLAINTEXT),
                changed_by="legacy",
                change_reason="test",
            )
        )
        s.commit()
    monkeypatch.setattr(dbc, "SessionLocal", factory)
    yield
    engine.dispose()


def test_an_undecodable_secret_row_warns(legacy_row, caplog):
    from api.db_store import db_get

    with caplog.at_level(logging.WARNING, logger="api.db_store"):
        assert db_get(f"2fa:secret:{USER}") is None
    warnings = [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert warnings, "an undecodable 2FA secret row was not logged at WARNING"


def test_the_warning_carries_neither_the_value_nor_the_key(legacy_row, caplog):
    from api.db_store import db_get

    with caplog.at_level(logging.DEBUG, logger="api.db_store"):
        db_get(f"2fa:secret:{USER}")
    text = "\n".join(r.getMessage() for r in caplog.records)
    assert LEGACY_PLAINTEXT not in text
    assert USER not in text
