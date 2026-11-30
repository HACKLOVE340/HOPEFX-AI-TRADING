"""The 2FA router's TOTP secret is stored encrypted, exactly once.

``api.two_factor._set_secret`` passes the plaintext secret to
``db_set_or_refuse``, which reads like a plaintext write. It is not one:
``api.db_store._encode_value`` encrypts every ``2fa:secret:*`` value at the
storage boundary, and ``_decode_value`` refuses a row that is not ciphertext.
If ``_set_secret`` passed the already-encrypted value instead, the row would be
encrypted twice, ``_get_secret`` would return ciphertext, and every TOTP check
would fail.

This test pins both halves by reading the row as it is stored in the
database: it must not contain the plaintext, it must decrypt to the secret, and
it must read back through ``_get_secret``.
"""

from __future__ import annotations

import json

import pytest

SECRET = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"  # pragma: allowlist secret -- RFC 4648 test vector


@pytest.fixture()
def store(monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    import database.connection as dbc
    from database.models import Configuration

    monkeypatch.setenv("CONFIG_ENCRYPTION_KEY", "t" * 40)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Configuration.__table__.create(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(dbc, "SessionLocal", factory)
    yield factory
    engine.dispose()


def _raw_row(factory, user_id):
    from database.models import Configuration

    with factory() as s:
        return s.query(Configuration).filter_by(config_key=f"2fa:secret:{user_id}").one().config_value


def test_the_stored_row_is_ciphertext_not_the_secret(store):
    from api.two_factor import _set_secret

    _set_secret("u-at-rest", SECRET)
    raw = _raw_row(store, "u-at-rest")
    assert SECRET not in raw


def test_the_stored_row_decrypts_once_to_the_secret(store):
    from api.two_factor import _set_secret
    from core.totp_secret_codec import decrypt_totp_secret

    _set_secret("u-once", SECRET)
    raw = _raw_row(store, "u-once")
    assert json.loads(decrypt_totp_secret(json.loads(raw))) == SECRET


def test_the_secret_reads_back_through_the_router(store):
    from api import two_factor

    two_factor._set_secret("u-read", SECRET)
    two_factor._secrets_mem.pop("u-read", None)  # force the database path
    assert two_factor._get_secret("u-read") == SECRET
