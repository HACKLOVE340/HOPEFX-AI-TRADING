# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A lockout must not count its own refusals, and the recovery path must unlock.

## The defect, found live 2026-10-14

`AuthService.login` derives the brute-force lockout from recent failed rows in
`login_attempts`, and **a refusal made while the account is already locked is written as
another failed row** (`_record(False, "account_locked")`). Those rows are then counted by
the same query, so:

* a locked-out user who retries **extends their own lockout** — it never expires while
  they keep trying (observed: cleared both stores, one request re-set the lock);
* anyone who knows an email can keep that account locked out **indefinitely** with one
  request per window — a trivial denial of service against a named user, including the
  superadmin whose recovery the operator is trying to perform;
* the Redis lockout key is re-mirrored on each such request, so both stores stay fresh.

The refused rows are the audit trail and should stay. They are just not evidence of a
wrong password.

## And the recovery path left the account locked

`scripts/create_superadmin.py --reset` is the documented way to recover the account. It
reset the password and left the lockout in place, so the operator got a fresh password
that the login route refused — twice, with "Account locked. Try again in 15 minutes." —
before the lockout window happened to pass.
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from auth.service import MAX_LOGIN_ATTEMPTS, AuthService, hash_password
from database.models import Base
from database.user_models import LoginAttempt, User, UserRole, UserStatus

pytestmark = pytest.mark.unit

PASSWORD = "Correct-Horse-Battery-9!"
EMAIL = "locked.out@hopefx.io"


@pytest.fixture
def service_and_session_factory(monkeypatch: pytest.MonkeyPatch):
    """A real AuthService over a real in-memory database, with no Redis configured.

    No Redis is the DB-fallback path — the one that was self-perpetuating.
    """
    monkeypatch.delenv("REDIS_URL", raising=False)
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        session.add(
            User(
                id="22222222-2222-2222-2222-222222222222",
                email=EMAIL,
                username="lockedout",
                hashed_password=hash_password(PASSWORD),
                role=UserRole.TRADER.value,
                status=UserStatus.ACTIVE.value,
                is_email_verified=True,
            )
        )
        session.commit()
    service = AuthService(session_factory=factory)
    return service, factory


def _failures(factory) -> list[LoginAttempt]:
    with factory() as session:
        return session.query(LoginAttempt).all()


def _attempt_times(factory) -> list[tuple[str, object]]:
    with factory() as session:
        return [(a.failure_reason, a.attempted_at) for a in session.query(LoginAttempt).all()]


class TestTheLockoutDoesNotCountItsOwnRefusals:
    def test_a_refusal_while_locked_is_recorded_but_is_not_a_credential_failure(
        self, service_and_session_factory
    ) -> None:
        service, factory = service_and_session_factory

        for _ in range(MAX_LOGIN_ATTEMPTS):
            service.login(EMAIL, "wrong-password")

        # The victim keeps trying (or an attacker keeps the lock warm): every one of these
        # is refused, and each refusal used to be written as another failure. More refusals
        # than the threshold is the case that made the lockout permanent.
        for _ in range(MAX_LOGIN_ATTEMPTS + 2):
            locked, message, _ = service.login(EMAIL, PASSWORD)
            assert locked is False and "locked" in message.lower()

        # The audit trail keeps the refusals …
        refusals = [reason for reason, _ in _attempt_times(factory) if reason == "account_locked"]
        assert len(refusals) >= MAX_LOGIN_ATTEMPTS + 2, f"refusals not logged: {refusals}"

        # … but the lockout window is measured from the *credential* failures only.
        with factory() as session:
            rows = session.query(LoginAttempt).all()
            for row in rows:
                if row.failure_reason == "account_locked":
                    continue
                # Age the genuine failures past the window without touching the refusals.
                row.attempted_at = row.attempted_at - timedelta(hours=2)
            session.commit()

        ok, message, token = service.login(EMAIL, PASSWORD)
        assert ok is True, (
            f"the account stayed locked after the credential failures aged out ({message!r}) — "
            "the refusal rows are counting as failures, so retrying extends the lock"
        )
        assert token and token.get("access_token")

    def test_the_window_is_measured_from_the_last_credential_failure(self, service_and_session_factory) -> None:
        """The other direction: a genuinely failing account stays locked."""
        service, _ = service_and_session_factory
        for _ in range(MAX_LOGIN_ATTEMPTS):
            service.login(EMAIL, "wrong-password")
        ok, message, _ = service.login(EMAIL, PASSWORD)
        assert ok is False and "locked" in message.lower()


class TestTheRecoveryPathUnlocksTheAccount:
    def test_reset_clears_the_recorded_failures(self, service_and_session_factory) -> None:
        """`--reset` must leave the operator able to log in, not waiting out a window."""
        import importlib.util
        import sys
        from pathlib import Path

        repo = Path(__file__).resolve().parents[2]
        spec = importlib.util.spec_from_file_location(
            "_create_superadmin_probe", repo / "scripts" / "create_superadmin.py"
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules["_create_superadmin_probe"] = module
        try:
            spec.loader.exec_module(module)
        finally:
            sys.modules.pop("_create_superadmin_probe", None)

        service, factory = service_and_session_factory
        for _ in range(MAX_LOGIN_ATTEMPTS):
            service.login(EMAIL, "wrong-password")

        # Drive the helper directly: it is what `--reset` calls, against the same session.
        with factory() as session:
            user = session.query(User).filter_by(email=EMAIL).one()
            removed = module._clear_login_lockout(session, user)
            session.commit()

        assert removed >= MAX_LOGIN_ATTEMPTS, f"expected the failed rows to be removed, got {removed}"
        remaining = [r for r in _failures(factory) if r.success is False]
        assert remaining == [], f"failed attempts still on file: {remaining}"
