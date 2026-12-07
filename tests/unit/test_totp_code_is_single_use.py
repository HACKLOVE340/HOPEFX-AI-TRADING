"""A TOTP code may be accepted only once per user and time step (TRB-10).

Before this fix, ``auth.service.verify_totp`` called ``pyotp.TOTP.verify`` with
``valid_window=1``, and ``api.two_factor._verify_totp`` checked the same ±1-step
window. Neither recorded which step it had accepted, so a code that was
shoulder-surfed or relayed by a phishing page could be presented again within
about 90 seconds and pass. That matters for the step-up the superadmin terminal
design relies on (docs/security/TERMINAL_RED_BLUE_2026-11-30.md, R10).
"""

from __future__ import annotations

import pyotp
import pytest

from api import two_factor
from auth import service
from auth.totp_replay import reset_for_tests


@pytest.fixture(autouse=True)
def _fresh_ledger(monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    import database.connection as conn
    from database.user_models import TotpUsedStep

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    TotpUsedStep.__table__.create(engine)
    monkeypatch.setattr(conn, "SessionLocal", sessionmaker(bind=engine))
    reset_for_tests()
    yield
    reset_for_tests()


SECRET = pyotp.random_base32()


def test_service_refuses_the_same_code_twice_for_one_user():
    code = pyotp.TOTP(SECRET).now()
    assert service.verify_totp(SECRET, code, user_id="u1") is True
    assert service.verify_totp(SECRET, code, user_id="u1") is False


def test_the_ledger_is_scoped_per_user():
    code = pyotp.TOTP(SECRET).now()
    assert service.verify_totp(SECRET, code, user_id="u1") is True
    assert service.verify_totp(SECRET, code, user_id="u2") is True


def test_a_wrong_code_does_not_consume_the_step():
    totp = pyotp.TOTP(SECRET)
    wrong = "000000" if totp.now() != "000000" else "111111"
    assert service.verify_totp(SECRET, wrong, user_id="u1") is False
    assert service.verify_totp(SECRET, totp.now(), user_id="u1") is True


def test_two_factor_router_refuses_the_same_code_twice():
    code = two_factor._totp(SECRET, int(__import__("time").time()) // 30)
    assert two_factor._verify_totp(SECRET, code, user_id="u1") is True
    assert two_factor._verify_totp(SECRET, code, user_id="u1") is False


def test_a_code_used_at_login_cannot_be_replayed_at_the_router():
    code = pyotp.TOTP(SECRET).now()
    assert service.verify_totp(SECRET, code, user_id="u1") is True
    assert two_factor._verify_totp(SECRET, code, user_id="u1") is False


def test_every_service_call_site_passes_the_user():
    import inspect

    src = inspect.getsource(service.AuthService)
    calls = [line for line in src.splitlines() if "verify_totp(" in line]
    assert calls, "expected verify_totp call sites in AuthService"
    assert all("user_id=" in line for line in calls), calls
