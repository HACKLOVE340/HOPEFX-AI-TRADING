"""Superadmin user mutations use the actual User primary key and status field."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.models import Base
from database.user_models import User, UserStatus

pytestmark = pytest.mark.unit


@pytest.fixture

def user_session_factory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from database import connection

    engine = create_engine(f"sqlite:///{tmp_path / 'users.sqlite3'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        session.add(
            User(
                id="user-1",
                email="person@example.test",
                username="person",
                hashed_password="not-a-real-password-hash",
            )
        )
        session.commit()
    monkeypatch.setattr(connection, "SessionLocal", factory)
    return factory


@pytest.mark.asyncio
async def test_kyc_decisions_and_gdpr_erasure_find_user_by_primary_key(user_session_factory, monkeypatch):
    from api.superadmin import compliance, gdpr

    monkeypatch.setattr(compliance, "_log_superadmin_action", lambda *args: None)
    monkeypatch.setattr(gdpr, "_log_superadmin_action", lambda *args: None)
    admin = SimpleNamespace(sub="admin-1")

    assert await compliance.approve_kyc("user-1", user=admin) == {"ok": True}
    with user_session_factory() as session:
        user = session.get(User, "user-1")
        assert user is not None
        assert user.kyc_status == "approved"

    rejected = await compliance.reject_kyc("user-1", {"reason": "document mismatch"}, user=admin)
    assert rejected["ok"] is True
    with user_session_factory() as session:
        user = session.get(User, "user-1")
        assert user is not None
        assert user.kyc_status == "rejected"
        assert user.kyc_rejection_reason == "document mismatch"

    erased = await gdpr.erase_user_data("user-1", {}, user=admin)
    assert erased == {"ok": True, "erased": ["profile_pii"], "user_id": "user-1"}
    with user_session_factory() as session:
        user = session.get(User, "user-1")
        assert user is not None
        assert user.status == UserStatus.DELETED.value
        assert user.email == "erased_user-1@deleted.invalid"
