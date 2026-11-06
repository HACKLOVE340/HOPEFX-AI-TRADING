# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A boot-time seed may create an account. It may not overrule one.

## The defect

`core/startup_factories._ensure_bootstrap_users` documented itself as *"existing rows
are left untouched"* and did the opposite: on every startup, for each of the three
seeded accounts, if the stored hash did not match `BOOTSTRAP_*_PASSWORD` it

    existing.hashed_password = hash_password(password)
    existing.status = UserStatus.ACTIVE.value
    existing.is_email_verified = True

The live sequence that found it (2026-10-14, this sandbox):

1. `scripts/create_superadmin.py --reset` — the platform's own documented recovery
   path — printed a new password. `POST /api/auth/login` with it returned a token.
2. The server was restarted to pick up an unrelated fix.
3. The `users` row's `updated_at` moved **4 seconds after boot** (16:16:37) and the
   reset password returned **401**. The `.env` value owned the account again.

So a password rotation was reverted by a reboot, `BOOTSTRAP_SUPERADMIN_PASSWORD` was a
standing root credential no rotation could revoke, a suspended account was resurrected
on every boot (`status` forced back to ACTIVE), and a deliberately demoted role was
silently re-elevated to superadmin.

## The contract these tests hold

* an existing account keeps the password it has — **rotations survive restarts**;
* an existing account keeps its role and its status: the mismatch is *reported*, not
  corrected;
* a missing account is created from the env (the seeding job still works);
* adopting the env password over an existing account is explicit
  (`BOOTSTRAP_RESYNC_EXISTING=true`), logged loudly, and **refused in production**,
  which is the only environment where the environment file must not outrank the
  account it is seeding.
"""

from __future__ import annotations

import logging

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from auth.service import hash_password, verify_password
from core.startup_factories import _ensure_bootstrap_users
from database.models import Base
from database.user_models import User, UserRole, UserStatus

pytestmark = pytest.mark.unit

SUPERADMIN_EMAIL = "superadmin@hopefx.io"
SEED_PASSWORD = "Seeded-Password-123!"
ROTATED_PASSWORD = "Rotated-Password-456!"


@pytest.fixture
def factory():
    """A real session factory over a real (in-memory) users table."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


def _seed(monkeypatch: pytest.MonkeyPatch, *, app_env: str = "development", resync: bool = False) -> None:
    monkeypatch.setenv("BOOTSTRAP_SUPERADMIN_PASSWORD", SEED_PASSWORD)
    monkeypatch.setenv("APP_ENV", app_env)
    if resync:
        monkeypatch.setenv("BOOTSTRAP_RESYNC_EXISTING", "true")
    else:
        monkeypatch.delenv("BOOTSTRAP_RESYNC_EXISTING", raising=False)
    # The other two seeds would create their own rows; keep the fixture to one account.
    monkeypatch.delenv("BOOTSTRAP_ADMIN_PASSWORD", raising=False)
    monkeypatch.delenv("BOOTSTRAP_TRADER_PASSWORD", raising=False)


def _add_user(factory, *, password: str, role: str = UserRole.SUPERADMIN.value, status: str = UserStatus.ACTIVE.value):
    with factory() as session:
        session.add(
            User(
                id="11111111-1111-1111-1111-111111111111",
                email=SUPERADMIN_EMAIL,
                username="superadmin",
                hashed_password=hash_password(password),
                role=role,
                status=status,
                is_email_verified=True,
            )
        )
        session.commit()


def _stored(factory) -> User:
    with factory() as session:
        return session.query(User).filter_by(email=SUPERADMIN_EMAIL).one()


class TestARotationSurvivesTheNextStart:
    def test_the_rotated_password_still_works_after_the_seed_runs(self, factory, monkeypatch):
        """The defect, exactly: reset the password, restart, log in."""
        _seed(monkeypatch)
        _add_user(factory, password=ROTATED_PASSWORD)

        _ensure_bootstrap_users(factory)

        row = _stored(factory)
        assert verify_password(ROTATED_PASSWORD, row.hashed_password), (
            "the boot seed re-applied BOOTSTRAP_SUPERADMIN_PASSWORD over a rotated one"
        )
        assert not verify_password(SEED_PASSWORD, row.hashed_password), (
            "the .env password must not become a standing credential that outlives a rotation"
        )

    def test_the_refusal_is_logged_rather_than_silent(self, factory, monkeypatch, caplog):
        _seed(monkeypatch)
        _add_user(factory, password=ROTATED_PASSWORD)

        with caplog.at_level(logging.WARNING, logger="core.startup_factories"):
            _ensure_bootstrap_users(factory)

        assert any("stored password" in r.message and "survive a restart" in r.message for r in caplog.records), (
            "a seed that notices a mismatch and does nothing must say so"
        )


class TestAnExistingAccountKeepsItsOperatorDecisions:
    def test_a_demoted_role_is_not_re_elevated(self, factory, monkeypatch):
        _seed(monkeypatch)
        _add_user(factory, password=SEED_PASSWORD, role=UserRole.ADMIN.value)

        _ensure_bootstrap_users(factory)

        assert _stored(factory).role == UserRole.ADMIN.value, (
            "a boot-time seed silently re-elevated an account to superadmin"
        )

    def test_a_suspended_account_is_not_resurrected(self, factory, monkeypatch):
        _seed(monkeypatch)
        _add_user(factory, password=ROTATED_PASSWORD, status=UserStatus.SUSPENDED.value)

        _ensure_bootstrap_users(factory)

        assert _stored(factory).status == UserStatus.SUSPENDED.value, (
            "a suspended account was forced back to ACTIVE at startup"
        )


class TestTheSeedingJobStillWorks:
    def test_a_missing_account_is_created_from_the_environment(self, factory, monkeypatch):
        """The positive control: without it, "never touch anything" would also pass."""
        _seed(monkeypatch)

        _ensure_bootstrap_users(factory)

        row = _stored(factory)
        assert row.role == UserRole.SUPERADMIN.value
        assert verify_password(SEED_PASSWORD, row.hashed_password)


class TestAdoptingTheEnvPasswordIsExplicitAndRefusedInProduction:
    def test_the_force_flag_adopts_it_outside_production(self, factory, monkeypatch):
        _seed(monkeypatch, resync=True)
        _add_user(factory, password=ROTATED_PASSWORD)

        _ensure_bootstrap_users(factory)

        assert verify_password(SEED_PASSWORD, _stored(factory).hashed_password)

    def test_production_refuses_the_flag(self, factory, monkeypatch, caplog):
        _seed(monkeypatch, app_env="production", resync=True)
        _add_user(factory, password=ROTATED_PASSWORD)

        with caplog.at_level(logging.ERROR, logger="core.startup_factories"):
            _ensure_bootstrap_users(factory)

        assert verify_password(ROTATED_PASSWORD, _stored(factory).hashed_password)
        assert any("BOOTSTRAP_RESYNC_EXISTING is set but APP_ENV=production" in r.message for r in caplog.records)
