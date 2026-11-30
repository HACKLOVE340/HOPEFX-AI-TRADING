"""The /api/2fa routes: setup, verify, replay refusal, backup codes, status, disable.

The route handlers are called directly, as coroutines, against an isolated
configurations table. Each step also checks that a TOTP time step is accepted
only once (TRB-10).
"""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

import pytest
from fastapi import HTTPException


@pytest.fixture()
def tf(monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    import database.connection as dbc
    from api import two_factor
    from database.models import Configuration

    monkeypatch.setenv("CONFIG_ENCRYPTION_KEY", "t" * 40)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Configuration.__table__.create(engine)
    monkeypatch.setattr(dbc, "SessionLocal", sessionmaker(bind=engine, expire_on_commit=False))
    for mem in (two_factor._secrets_mem, two_factor._enabled_mem, two_factor._backup_codes_mem):
        mem.clear()
    yield two_factor
    engine.dispose()


USER = SimpleNamespace(sub="route-user")


def _run(coro):
    return asyncio.run(coro)


def _code(tf, secret, offset_steps=0):
    return tf._totp(secret, int(time.time()) // 30 + offset_steps)


def test_verify_before_setup_is_404(tf):
    with pytest.raises(HTTPException) as e:
        _run(tf.verify_2fa(tf.VerifyRequest(code="123456"), USER))
    assert e.value.status_code == 404


def test_the_full_lifecycle_and_replay_refusal(tf):
    setup = _run(tf.setup_2fa(USER))
    assert setup.secret and setup.otpauth_uri.startswith("otpauth://")
    status = _run(tf.get_2fa_status(USER))
    assert status.enabled is False

    code = _code(tf, setup.secret)
    assert _run(tf.verify_2fa(tf.VerifyRequest(code=code), USER)).success is True
    # The same step again is a replay and is refused.
    assert _run(tf.verify_2fa(tf.VerifyRequest(code=code), USER)).success is False
    assert _run(tf.get_2fa_status(USER)).enabled is True

    codes = _run(tf.get_backup_codes(USER)).codes
    assert len(codes) == 8
    assert _run(tf.verify_2fa(tf.VerifyRequest(code=codes[0]), USER)).success is True
    assert _run(tf.verify_2fa(tf.VerifyRequest(code=codes[0]), USER)).success is False
    regenerated = _run(tf.regenerate_backup_codes(USER)).codes
    assert set(regenerated).isdisjoint(codes)

    assert _run(tf.disable_2fa(tf.VerifyRequest(code="000000"), USER)).success is False
    nxt = _code(tf, setup.secret, offset_steps=1)
    assert _run(tf.disable_2fa(tf.VerifyRequest(code=nxt), USER)).success is True
    assert _run(tf.get_2fa_status(USER)).enabled is False


def test_disable_and_backup_codes_need_2fa_enabled(tf):
    with pytest.raises(HTTPException) as e:
        _run(tf.disable_2fa(tf.VerifyRequest(code="123456"), USER))
    assert e.value.status_code == 400
    with pytest.raises(HTTPException) as e:
        _run(tf.get_backup_codes(USER))
    assert e.value.status_code == 400
