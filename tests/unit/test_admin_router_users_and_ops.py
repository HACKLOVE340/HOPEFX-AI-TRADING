# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""User, KYC, audit, backup, maintenance and messaging endpoints of ``api.admin``.

Endpoint functions are called directly with a stub caller and fake sessions,
so no database, Redis, SMTP server or network is touched. The rules pinned
here: a caller can only manage users strictly below their own role, a ban
changes the SQL row that login reads, a refused or failed write is never
reported as success, and a password reset never returns its token.
"""

from __future__ import annotations

import asyncio
import copy
import importlib
import json
import sys
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import HTTPException

from api import admin

pytestmark = pytest.mark.unit


def _run(coro: Any) -> Any:
    return asyncio.run(coro)


ADMIN = SimpleNamespace(sub="admin-1", role="admin")
SUPER = SimpleNamespace(sub="root-1", role="superadmin")


@pytest.fixture(autouse=True)
def _isolate_module_state(monkeypatch):
    monkeypatch.setattr(admin, "app_state", None)
    monkeypatch.setattr(admin, "activity_log", [])
    monkeypatch.setattr(admin, "_maintenance_state", {"maintenance_mode": False, "maintenance_message": ""})


# ── fakes ─────────────────────────────────────────────────────────────────────


class FakeQuery:
    def __init__(self, rows: list, *, total: int | None = None):
        self.rows = rows
        self.total = total
        self.calls: list[tuple[str, tuple, dict]] = []

    def _note(self, name: str, *a: Any, **k: Any) -> FakeQuery:
        self.calls.append((name, a, k))
        return self

    def filter(self, *a: Any, **k: Any) -> FakeQuery:
        return self._note("filter", *a, **k)

    def filter_by(self, **k: Any) -> FakeQuery:
        self.calls.append(("filter_by", (), k))
        rows = [r for r in self.rows if all(getattr(r, key, None) == val for key, val in k.items())]
        clone = FakeQuery(rows, total=self.total)
        clone.calls = self.calls
        return clone

    def order_by(self, *a: Any) -> FakeQuery:
        return self._note("order_by", *a)

    def offset(self, n: int) -> FakeQuery:
        return self._note("offset", n)

    def limit(self, n: int) -> FakeQuery:
        return self._note("limit", n)

    def count(self) -> int:
        return len(self.rows) if self.total is None else self.total

    def all(self) -> list:
        return list(self.rows)

    def first(self) -> Any:
        return self.rows[0] if self.rows else None

    def called(self, name: str) -> list[tuple]:
        return [c for c in self.calls if c[0] == name]


class FakeDB:
    def __init__(self, rows: list | None = None, *, commit_error: Exception | None = None):
        self.rows = rows if rows is not None else []
        self.commit_error = commit_error
        self.queries: list[FakeQuery] = []
        self.commits = 0
        self.rollbacks = 0
        self.closed = 0

    def query(self, *_a: Any) -> FakeQuery:
        q = FakeQuery(self.rows)
        self.queries.append(q)
        return q

    def commit(self) -> None:
        if self.commit_error:
            raise self.commit_error
        self.commits += 1

    def rollback(self) -> None:
        self.rollbacks += 1

    def close(self) -> None:
        self.closed += 1

    def __enter__(self) -> FakeDB:
        return self

    def __exit__(self, *_a: Any) -> None:
        self.close()


def _user(uid: str = "u1", role: str = "user", **kw: Any) -> SimpleNamespace:
    base = {
        "id": uid,
        "email": f"{uid}@example.test",
        "username": f"name-{uid}",
        "role": role,
        "status": "active",
        "plan": "free",
        "kyc_status": "pending",
        "is_email_verified": True,
        "created_at": datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc),
        "last_login_at": None,
    }
    base.update(kw)
    return SimpleNamespace(**base)


def _app_state_module() -> types.ModuleType:
    # ``core.app_state`` the attribute is the AppState instance (it shadows the submodule),
    # so the module itself has to be fetched from sys.modules.
    return importlib.import_module("core.app_state")


def _app_state(monkeypatch, db: FakeDB | None) -> None:
    state = SimpleNamespace(db_session_factory=(lambda: db) if db is not None else None)
    monkeypatch.setattr(_app_state_module(), "app_state", state)


def _user_store(monkeypatch, db: FakeDB) -> None:
    monkeypatch.setattr(admin, "_user_session", lambda: db)


class FakeConfigStore:
    def __init__(self, data: dict | None = None, *, accept: bool = True, raises: bool = False):
        self.data = copy.deepcopy(data or {})
        self.accept = accept
        self.raises = raises

    def get(self, key: str, default: Any = None) -> Any:
        if self.raises:
            raise RuntimeError("store down")
        return copy.deepcopy(self.data.get(key, default))

    def set(self, key: str, value: Any, changed_by: str | None = None) -> bool:
        if self.raises:
            raise RuntimeError("store down")
        if self.accept:
            self.data[key] = copy.deepcopy(value)
        return self.accept


@pytest.fixture
def store(monkeypatch) -> FakeConfigStore:
    from core import config_store as cs_module

    fake = FakeConfigStore()
    monkeypatch.setattr(cs_module, "config_store", fake)
    return fake


class FakeRedis:
    instances: list[FakeRedis] = []

    def __init__(self) -> None:
        self.sets: dict[str, str] = {}
        self.lists: dict[str, list[str]] = {}
        self.published: list[tuple[str, str]] = []
        self.trims: list[tuple[str, int, int]] = []

    def set(self, key: str, value: str) -> None:
        self.sets[key] = value

    def lpush(self, key: str, value: str) -> None:
        self.lists.setdefault(key, []).insert(0, value)

    def ltrim(self, key: str, start: int, end: int) -> None:
        self.trims.append((key, start, end))

    def publish(self, channel: str, value: str) -> None:
        self.published.append((channel, value))


def _install_redis(monkeypatch, *, fail: bool = False) -> FakeRedis:
    client = FakeRedis()

    class Redis:
        @staticmethod
        def from_url(url: str, **kwargs: Any) -> FakeRedis:
            if fail:
                raise ConnectionError("redis unreachable")
            return client

    monkeypatch.setitem(sys.modules, "redis", types.SimpleNamespace(Redis=Redis))
    return client


# ── KYC ───────────────────────────────────────────────────────────────────────


class TestKycPending:
    def test_503_when_there_is_no_database(self, monkeypatch):
        _app_state(monkeypatch, None)
        with pytest.raises(HTTPException) as exc:
            _run(admin.list_pending_kyc(user=ADMIN))
        assert exc.value.status_code == 503

    def test_lists_pending_users(self, monkeypatch):
        db = FakeDB([_user("a", kyc_status="pending"), _user("b", kyc_status="under_review")])
        _app_state(monkeypatch, db)
        out = _run(admin.list_pending_kyc(user=ADMIN))
        assert out["count"] == 2
        assert [u["user_id"] for u in out["users"]] == ["a", "b"]
        assert out["users"][0]["kyc_status"] == "pending"
        assert out["users"][0]["email"] == "a@example.test"

    def test_a_query_failure_is_a_generic_500(self, monkeypatch):
        class Broken(FakeDB):
            def query(self, *_a):
                raise RuntimeError("secret sql detail")

        _app_state(monkeypatch, Broken())
        with pytest.raises(HTTPException) as exc:
            _run(admin.list_pending_kyc(user=ADMIN))
        assert exc.value.status_code == 500
        assert "secret" not in exc.value.detail


class TestKycDecide:
    @pytest.fixture
    def sent(self, monkeypatch) -> list[dict]:
        from core import email_service

        calls: list[dict] = []
        monkeypatch.setattr(email_service, "_send", lambda **kw: calls.append(kw) or True)
        return calls

    def test_unknown_action_is_a_400(self):
        with pytest.raises(HTTPException) as exc:
            _run(admin.decide_kyc(admin.KYCDecision(user_id="u1", action="maybe"), user=ADMIN))
        assert exc.value.status_code == 400

    def test_503_without_a_database(self, monkeypatch):
        _app_state(monkeypatch, None)
        with pytest.raises(HTTPException) as exc:
            _run(admin.decide_kyc(admin.KYCDecision(user_id="u1", action="approve"), user=ADMIN))
        assert exc.value.status_code == 503

    def test_unknown_user_is_a_404_and_nothing_is_sent(self, monkeypatch, sent):
        db = FakeDB([])
        _app_state(monkeypatch, db)
        with pytest.raises(HTTPException) as exc:
            _run(admin.decide_kyc(admin.KYCDecision(user_id="ghost", action="approve"), user=ADMIN))
        assert exc.value.status_code == 404
        assert db.commits == 0
        assert sent == []

    @pytest.mark.parametrize(
        ("action", "expected"),
        [("approve", "approved"), ("reject", "rejected"), ("request_more_info", "more_info_required")],
    )
    def test_each_action_sets_its_status_and_notifies_the_user(self, monkeypatch, sent, action, expected):
        target = _user("u1")
        db = FakeDB([target])
        _app_state(monkeypatch, db)
        out = _run(admin.decide_kyc(admin.KYCDecision(user_id="u1", action=action, notes="see docs"), user=ADMIN))
        assert out == {"status": "success", "user_id": "u1", "kyc_status": expected}
        assert target.kyc_status == expected
        assert db.commits == 1
        assert len(sent) == 1
        assert sent[0]["to"] == "u1@example.test"
        if action != "approve":
            assert "see docs" in sent[0]["text"]
        assert "KYC " + action in admin.activity_log[0]["message"]
        assert "see docs" in admin.activity_log[0]["message"]

    def test_a_failing_notification_does_not_undo_the_decision(self, monkeypatch):
        from core import email_service

        def boom(**_kw):
            raise RuntimeError("smtp down")

        monkeypatch.setattr(email_service, "_send", boom)
        target = _user("u1")
        _app_state(monkeypatch, FakeDB([target]))
        out = _run(admin.decide_kyc(admin.KYCDecision(user_id="u1", action="approve"), user=ADMIN))
        assert out["kyc_status"] == "approved"
        assert target.kyc_status == "approved"

    def test_a_commit_failure_is_a_generic_500(self, monkeypatch, sent):
        db = FakeDB([_user("u1")], commit_error=RuntimeError("deadlock detail"))
        _app_state(monkeypatch, db)
        with pytest.raises(HTTPException) as exc:
            _run(admin.decide_kyc(admin.KYCDecision(user_id="u1", action="approve"), user=ADMIN))
        assert exc.value.status_code == 500
        assert "deadlock" not in exc.value.detail
        assert sent == []


class TestKycStatus:
    def test_returns_the_users_kyc_fields(self, monkeypatch):
        _app_state(monkeypatch, FakeDB([_user("u1", kyc_status="approved", role="trader")]))
        out = _run(admin.get_kyc_status("u1", user=ADMIN))
        assert out == {
            "user_id": "u1",
            "email": "u1@example.test",
            "kyc_status": "approved",
            "is_email_verified": True,
            "role": "trader",
            "status": "active",
        }

    def test_404_503_and_500(self, monkeypatch):
        _app_state(monkeypatch, FakeDB([]))
        with pytest.raises(HTTPException) as exc:
            _run(admin.get_kyc_status("ghost", user=ADMIN))
        assert exc.value.status_code == 404

        _app_state(monkeypatch, None)
        with pytest.raises(HTTPException) as exc:
            _run(admin.get_kyc_status("u1", user=ADMIN))
        assert exc.value.status_code == 503

        class Broken(FakeDB):
            def query(self, *_a):
                raise RuntimeError("secret")

        _app_state(monkeypatch, Broken())
        with pytest.raises(HTTPException) as exc:
            _run(admin.get_kyc_status("u1", user=ADMIN))
        assert exc.value.status_code == 500


# ── role rules ────────────────────────────────────────────────────────────────


class TestRoleRules:
    @pytest.mark.parametrize(
        ("role", "rank"), [("user", 0), ("trader", 0), ("admin", 1), ("superadmin", 2), ("mystery", 0), (None, 0)]
    )
    def test_rank(self, role, rank):
        assert admin._user_rank(role) == rank

    @pytest.mark.parametrize(
        ("caller", "target"),
        [
            ("admin", "user"),
            ("admin", "trader"),
            ("admin", None),
            ("superadmin", "admin"),
            ("superadmin", "superadmin"),
        ],
    )
    def test_allowed(self, caller, target):
        assert admin._assert_can_manage(caller, target) is None
        # the rule it applies: a superadmin manages anyone, everyone else only strictly lower ranks
        assert caller == "superadmin" or admin._user_rank(target) < admin._user_rank(caller)

    @pytest.mark.parametrize(
        ("caller", "target", "fragment"),
        [
            ("admin", "superadmin", "Only a superadmin"),
            ("admin", "admin", "at or above your own"),
            ("user", "user", "at or above your own"),
        ],
    )
    def test_refused(self, caller, target, fragment):
        with pytest.raises(HTTPException) as exc:
            admin._assert_can_manage(caller, target)
        assert exc.value.status_code == 403
        assert fragment in exc.value.detail

    def test_user_summary(self):
        u = _user("u1", last_login_at=datetime(2026, 2, 3, tzinfo=timezone.utc))
        out = admin._user_summary(u)
        assert out["user_id"] == "u1"
        assert out["created_at"] == "2026-01-02T03:04:05+00:00"
        assert out["last_login"] == "2026-02-03T00:00:00+00:00"
        assert admin._user_summary(_user("u2", created_at=None))["created_at"] is None
        assert admin._user_summary(_user("u2"))["last_login"] is None


# ── user listing and editing ──────────────────────────────────────────────────


class TestListAndGetUsers:
    def test_lists_with_clamped_paging_and_all_filters(self, monkeypatch):
        db = FakeDB([_user("a"), _user("b")])
        _user_store(monkeypatch, db)
        out = _run(admin.list_users(page=0, limit=9999, search="Bob", role="admin", status="banned", user=ADMIN))
        assert out["page"] == 1
        assert out["limit"] == 500
        assert out["total"] == 2
        assert [u["user_id"] for u in out["users"]] == ["a", "b"]
        q = db.queries[0]
        assert len(q.called("filter")) == 3  # search, role, status
        assert q.called("offset")[0][1] == (0,)
        assert q.called("limit")[0][1] == (500,)
        assert db.closed == 1

    def test_default_listing_applies_no_filters_and_offsets_by_page(self, monkeypatch):
        db = FakeDB([_user("a")])
        _user_store(monkeypatch, db)
        _run(admin.list_users(page=3, limit=10, user=ADMIN))
        q = db.queries[0]
        assert q.called("filter") == []
        assert q.called("offset")[0][1] == (20,)

    def test_503_when_the_user_store_is_unavailable(self, monkeypatch):
        def boom():
            raise RuntimeError("no db")

        monkeypatch.setattr(admin, "_user_session", boom)
        for call in (
            lambda: _run(admin.list_users(user=ADMIN)),
            lambda: _run(admin.get_user("u1", user=ADMIN)),
        ):
            with pytest.raises(HTTPException) as exc:
                call()
            assert exc.value.status_code == 503

    def test_get_user(self, monkeypatch):
        db = FakeDB([_user("u1")])
        _user_store(monkeypatch, db)
        assert _run(admin.get_user("u1", user=ADMIN))["email"] == "u1@example.test"
        with pytest.raises(HTTPException) as exc:
            _run(admin.get_user("ghost", user=ADMIN))
        assert exc.value.status_code == 404
        assert db.closed == 2  # closed on both the hit and the miss


class TestUpdateUser:
    @pytest.mark.parametrize(
        ("payload", "fragment"),
        [
            ({"role": "emperor"}, "Invalid role"),
            ({"status": "dormant"}, "Invalid status"),
            ({"email": "not-an-address"}, "valid address"),
            ({"email": 12}, "valid address"),
        ],
    )
    def test_invalid_fields_are_a_400_before_any_database_access(self, monkeypatch, payload, fragment):
        def boom():  # would fail the test if reached
            raise AssertionError("the store must not be opened")

        monkeypatch.setattr(admin, "_user_session", boom)
        with pytest.raises(HTTPException) as exc:
            _run(admin.update_user("u1", payload, user=ADMIN))
        assert exc.value.status_code == 400
        assert fragment in exc.value.detail

    def test_404_and_503(self, monkeypatch):
        _user_store(monkeypatch, FakeDB([]))
        with pytest.raises(HTTPException) as exc:
            _run(admin.update_user("ghost", {"plan": "pro"}, user=ADMIN))
        assert exc.value.status_code == 404

        def boom():
            raise RuntimeError("no db")

        monkeypatch.setattr(admin, "_user_session", boom)
        with pytest.raises(HTTPException) as exc:
            _run(admin.update_user("u1", {"plan": "pro"}, user=ADMIN))
        assert exc.value.status_code == 503

    def test_an_admin_cannot_edit_an_admin_or_a_superadmin(self, monkeypatch):
        for role in ("admin", "superadmin"):
            target = _user("t", role=role)
            db = FakeDB([target])
            _user_store(monkeypatch, db)
            with pytest.raises(HTTPException) as exc:
                _run(admin.update_user("t", {"plan": "pro"}, user=ADMIN))
            assert exc.value.status_code == 403
            assert target.plan == "free"
            assert db.commits == 0
            assert db.rollbacks == 1

    def test_a_role_above_the_callers_own_cannot_be_assigned(self, monkeypatch):
        target = _user("t", role="user")
        db = FakeDB([target])
        _user_store(monkeypatch, db)
        with pytest.raises(HTTPException) as exc:
            _run(admin.update_user("t", {"role": "superadmin"}, user=ADMIN))
        assert exc.value.status_code == 403
        assert "exceeds your own role" in exc.value.detail
        assert target.role == "user"

    def test_known_fields_are_applied_and_unknown_ones_ignored(self, monkeypatch):
        target = _user("t", role="user")
        db = FakeDB([target])
        _user_store(monkeypatch, db)
        out = _run(
            admin.update_user(
                "t",
                {"role": "admin", "status": "suspended", "plan": "pro", "email": "new@example.test", "evil": "x"},
                user=SUPER,
            )
        )
        assert out == {
            "ok": True,
            "user_id": "t",
            "updated": {"role": "admin", "status": "suspended", "plan": "pro", "email": "new@example.test"},
        }
        assert (target.role, target.status, target.plan, target.email) == (
            "admin",
            "suspended",
            "pro",
            "new@example.test",
        )
        assert not hasattr(target, "evil")
        assert db.commits == 1
        assert db.closed == 1
        assert "updated by root-1" in admin.activity_log[0]["message"]

    def test_a_commit_failure_rolls_back_and_hides_the_detail(self, monkeypatch):
        db = FakeDB([_user("t")], commit_error=RuntimeError("constraint secret"))
        _user_store(monkeypatch, db)
        with pytest.raises(HTTPException) as exc:
            _run(admin.update_user("t", {"plan": "pro"}, user=ADMIN))
        assert exc.value.status_code == 500
        assert "secret" not in exc.value.detail
        assert db.rollbacks == 1


class TestBanUnban:
    def test_ban_sets_the_status_login_reads_and_logs_the_reason(self, monkeypatch):
        target = _user("t")
        db = FakeDB([target])
        _user_store(monkeypatch, db)
        out = _run(admin.ban_user("t", {"reason": "fraud"}, user=ADMIN))
        assert out == {"ok": True, "user_id": "t", "status": "banned"}
        assert target.status == "banned"
        assert db.commits == 1
        assert "set to banned by admin-1 — fraud" in admin.activity_log[0]["message"]

    def test_ban_without_a_payload_has_no_reason_suffix(self, monkeypatch):
        _user_store(monkeypatch, FakeDB([_user("t")]))
        _run(admin.ban_user("t", None, user=ADMIN))
        assert admin.activity_log[0]["message"] == "User t set to banned by admin-1"

    def test_unban_restores_active(self, monkeypatch):
        target = _user("t", status="banned")
        _user_store(monkeypatch, FakeDB([target]))
        assert _run(admin.unban_user("t", user=ADMIN))["status"] == "active"
        assert target.status == "active"

    def test_nobody_can_ban_their_own_account(self, monkeypatch):
        db = FakeDB([_user("admin-1")])
        _user_store(monkeypatch, db)
        with pytest.raises(HTTPException) as exc:
            _run(admin.ban_user("admin-1", {}, user=ADMIN))
        assert exc.value.status_code == 400
        assert db.commits == 0

    def test_a_superadmin_cannot_ban_another_superadmin(self, monkeypatch):
        target = _user("t", role="superadmin")
        db = FakeDB([target])
        _user_store(monkeypatch, db)
        with pytest.raises(HTTPException) as exc:
            _run(admin.ban_user("t", {}, user=SUPER))
        assert exc.value.status_code == 403
        assert "another superadmin" in exc.value.detail
        assert target.status == "active"
        assert db.rollbacks == 1

    def test_an_admin_cannot_ban_a_peer(self, monkeypatch):
        target = _user("t", role="admin")
        _user_store(monkeypatch, FakeDB([target]))
        with pytest.raises(HTTPException) as exc:
            _run(admin.ban_user("t", {}, user=ADMIN))
        assert exc.value.status_code == 403
        assert target.status == "active"

    def test_404_503_and_500(self, monkeypatch):
        _user_store(monkeypatch, FakeDB([]))
        with pytest.raises(HTTPException) as exc:
            _run(admin.ban_user("ghost", {}, user=ADMIN))
        assert exc.value.status_code == 404

        db = FakeDB([_user("t")], commit_error=RuntimeError("secret"))
        _user_store(monkeypatch, db)
        with pytest.raises(HTTPException) as exc:
            _run(admin.ban_user("t", {}, user=ADMIN))
        assert exc.value.status_code == 500
        assert "secret" not in exc.value.detail

        def boom():
            raise RuntimeError("no db")

        monkeypatch.setattr(admin, "_user_session", boom)
        with pytest.raises(HTTPException) as exc:
            _run(admin.unban_user("t", user=ADMIN))
        assert exc.value.status_code == 503


# ── password reset ────────────────────────────────────────────────────────────


class TestLookupUserEmail:
    def test_no_database_means_no_email(self, monkeypatch):
        _app_state(monkeypatch, None)
        assert admin._lookup_user_email("u1") is None

    def test_email_is_read_from_the_sql_row_and_stripped(self, monkeypatch):
        _app_state(monkeypatch, FakeDB([_user("u1", email="  a@b.test ")]))
        assert admin._lookup_user_email("u1") == "a@b.test"

    @pytest.mark.parametrize("rows", [[], [_user("u1", email="   ")], [_user("u1", email=None)]])
    def test_missing_or_blank_email_is_none(self, monkeypatch, rows):
        _app_state(monkeypatch, FakeDB(list(rows)))
        assert admin._lookup_user_email("u1") is None

    def test_a_store_error_is_none_not_an_exception(self, monkeypatch):
        class Broken(FakeDB):
            def query(self, *_a):
                raise RuntimeError("down")

        _app_state(monkeypatch, Broken())
        assert admin._lookup_user_email("u1") is None


class TestResetPassword:
    def _reset_module(self, monkeypatch, fn):
        mod = types.ModuleType("auth.password_reset")
        mod.send_password_reset_for_email = fn
        monkeypatch.setitem(sys.modules, "auth.password_reset", mod)

    def test_unknown_user_is_reported_not_succeeded(self, monkeypatch):
        monkeypatch.setattr(admin, "_lookup_user_email", lambda uid: None)
        out = _run(admin.reset_user_password("ghost", user=ADMIN))
        assert out["ok"] is False
        assert "no email" in out["error"]

    def test_success_runs_the_standard_flow_and_returns_no_token(self, monkeypatch):
        sent: list[str] = []
        monkeypatch.setattr(admin, "_lookup_user_email", lambda uid: "u1@example.test")
        self._reset_module(monkeypatch, lambda email: sent.append(email) or True)
        out = _run(admin.reset_user_password("u1", user=ADMIN))
        assert sent == ["u1@example.test"]
        assert out["ok"] is True
        assert set(out) == {"ok", "user_id", "message"}  # no token, no link
        assert "Password reset triggered for user u1 by admin admin-1" in admin.activity_log[0]["message"]

    def test_an_unregistered_address_is_a_failure(self, monkeypatch):
        monkeypatch.setattr(admin, "_lookup_user_email", lambda uid: "u1@example.test")
        self._reset_module(monkeypatch, lambda email: False)
        out = _run(admin.reset_user_password("u1", user=ADMIN))
        assert out["ok"] is False
        assert admin.activity_log == []

    def test_a_sender_exception_is_a_failure_with_a_safe_message(self, monkeypatch):
        monkeypatch.setattr(admin, "_lookup_user_email", lambda uid: "u1@example.test")

        def boom(email):
            raise RuntimeError("smtp password hunter2 rejected")  # pragma: allowlist secret

        self._reset_module(monkeypatch, boom)
        out = _run(admin.reset_user_password("u1", user=ADMIN))
        assert out["ok"] is False
        assert "hunter2" not in json.dumps(out)  # pragma: allowlist secret


# ── audit log ─────────────────────────────────────────────────────────────────


def _audit_row(i: int = 1, **kw: Any) -> SimpleNamespace:
    base = {
        "id": i,
        "timestamp": datetime(2026, 3, 4, 5, 6, 7, tzinfo=timezone.utc),
        "user_id": "u1",
        "event_type": "login",
        "detail": "ok",
        "ip_address": "10.0.0.1",
        "level": "info",
        "category": "auth",
    }
    base.update(kw)
    return SimpleNamespace(**base)


def _audit_db(monkeypatch, rows: list, *, total: int | None = None) -> FakeDB:
    from database import connection

    db = FakeDB(rows)
    if total is not None:
        db_query = db.query

        def query(*a: Any) -> FakeQuery:
            q = db_query(*a)
            q.total = total
            return q

        db.query = query  # type: ignore[method-assign]
    monkeypatch.setattr(connection, "SessionLocal", lambda: db)
    return db


class TestNormalisation:
    def test_row_prefers_timestamp_then_created_at_and_legacy_names(self):
        a = admin._normalise_audit_row(_audit_row(7))
        assert a["id"] == "7"
        assert a["timestamp"] == "2026-03-04T05:06:07+00:00"
        legacy = SimpleNamespace(id=None, created_at="yesterday", actor="bob", action="ban", data_json="{}")
        b = admin._normalise_audit_row(legacy)
        assert b["id"] == ""
        assert b["timestamp"] == "yesterday"
        assert b["user_id"] == "bob"
        assert b["event_type"] == "ban"
        assert b["detail"] == "{}"
        empty = admin._normalise_audit_row(SimpleNamespace())
        assert empty["timestamp"] is None
        assert empty["user_id"] is None

    def test_dict_maps_the_activity_log_shape(self):
        out = admin._normalise_audit_dict({"time": 1_700_000_000.0, "message": "hello"})
        assert out["timestamp"].startswith("2023-11-14T22:13:20")
        assert out["event_type"] == "system"
        assert out["detail"] == "hello"

    def test_dict_keeps_explicit_fields(self):
        out = admin._normalise_audit_dict(
            {"id": 5, "timestamp": "t", "actor": "bob", "action": "ban", "ip": "1.2.3.4", "level": "warn"}
        )
        assert out["id"] == "5"
        assert out["timestamp"] == "t"
        assert out["user_id"] == "bob"
        assert out["event_type"] == "ban"
        assert out["ip_address"] == "1.2.3.4"
        assert out["level"] == "warn"
        assert admin._normalise_audit_dict({})["event_type"] is None


class TestAuditLog:
    def test_reads_the_real_table_first(self, monkeypatch):
        db = _audit_db(monkeypatch, [_audit_row(1), _audit_row(2)], total=40)
        out = _run(admin.get_audit_log(page=2, limit=2, user_id="u1", event_type="login", user=ADMIN))
        assert out["total"] == 40
        assert out["page"] == 2
        assert [e["id"] for e in out["events"]] == ["1", "2"]
        q = db.queries[0]
        assert len(q.called("filter")) == 2
        assert q.called("offset")[0][1] == (2,)
        assert db.closed == 1

    def test_falls_through_to_db_store_keys_with_filters(self, monkeypatch):
        from api import db_store

        _audit_db(monkeypatch, [])
        records = {
            "audit_event:3": {"user_id": "u1", "event_type": "login", "message": "m3"},
            "audit_event:2": {"user_id": "u2", "event_type": "login", "message": "m2"},
            "audit_event:1": {"user_id": "u1", "event_type": "logout", "message": "m1"},
            "audit_event:0": "not-a-dict",
        }
        monkeypatch.setattr(db_store, "db_keys_prefix", lambda prefix: list(records))
        monkeypatch.setattr(db_store, "db_get", lambda key: records.get(key))
        out = _run(admin.get_audit_log(user_id="u1", event_type="login", user=ADMIN))
        assert [e["detail"] for e in out["events"]] == ["m3"]
        assert out["total"] == 1

    def test_falls_back_to_the_activity_log_and_filters_and_pages_it(self, monkeypatch):
        from api import db_store

        def boom(*_a):
            raise RuntimeError("no store")

        from database import connection

        monkeypatch.setattr(connection, "SessionLocal", boom)
        monkeypatch.setattr(db_store, "db_keys_prefix", boom)
        for i in range(5):
            admin.log_activity(f"m{i}")
        out = _run(admin.get_audit_log(page=2, limit=2, user=ADMIN))
        assert out["total"] == 5
        assert [e["detail"] for e in out["events"]] == ["m2", "m1"]  # newest first, second page

        assert _run(admin.get_audit_log(user_id="nobody", user=ADMIN))["events"] == []
        assert _run(admin.get_audit_log(event_type="system", limit=1, user=ADMIN))["total"] == 5
        assert _run(admin.get_audit_log(event_type="login", user=ADMIN))["events"] == []


class TestAuditExport:
    def _body(self, resp) -> str:
        async def collect() -> str:
            chunks = [c async for c in resp.body_iterator]
            return "".join(c.decode() if isinstance(c, bytes) else c for c in chunks)

        return _run(collect())

    def test_exports_the_table_as_csv(self, monkeypatch):
        db = _audit_db(monkeypatch, [_audit_row(1, detail="a,b"), _audit_row(2)])
        resp = admin.export_audit_log(limit=2, user=ADMIN)
        assert resp.media_type == "text/csv"
        assert "audit_log.csv" in resp.headers["content-disposition"]
        lines = self._body(resp).splitlines()
        assert lines[0] == "event_id,user_id,event_type,detail,ip_address,created_at"
        assert lines[1].startswith('1,u1,login,"a,b",10.0.0.1,2026-03-04T05:06:07')
        assert len(lines) == 3
        assert db.closed == 1

    @pytest.mark.parametrize(("asked", "applied"), [(0, 1), (-5, 1), (50, 50), (10**6, 10000)])
    def test_limit_is_clamped(self, monkeypatch, asked, applied):
        db = _audit_db(monkeypatch, [])
        admin.export_audit_log(limit=asked, user=ADMIN)
        assert db.queries[0].called("limit")[0][1] == (applied,)


# ── backup ────────────────────────────────────────────────────────────────────


class TestBackup:
    def _sandbox(self, monkeypatch, tmp_path: Path) -> Path:
        """Point the module's __file__ at a temp tree so nothing is written to the repository."""
        (tmp_path / "api").mkdir()
        (tmp_path / "config").mkdir()
        (tmp_path / "config" / "a.json").write_text('{"a": 1}', encoding="utf-8")
        (tmp_path / "config" / "skip.txt").write_text("no", encoding="utf-8")
        monkeypatch.setattr(admin, "__file__", str(tmp_path / "api" / "admin.py"))
        return tmp_path

    def test_backs_up_config_files_and_the_store_snapshot(self, monkeypatch, tmp_path):
        from api import db_store

        root = self._sandbox(monkeypatch, tmp_path)
        monkeypatch.setattr(db_store, "db_keys_prefix", lambda prefix: ["k1", "k2"])
        monkeypatch.setattr(db_store, "db_get", lambda key: {"v": key})
        out = _run(admin.trigger_backup(user=ADMIN))
        assert out["ok"] is True
        assert out["backed_up"] == ["config", "db_store"]
        dest = root / "backups" / out["backup_id"]
        assert (dest / "config" / "a.json").read_text(encoding="utf-8") == '{"a": 1}'
        assert not (dest / "config" / "skip.txt").exists()
        assert json.loads((dest / "db_snapshot.json").read_text(encoding="utf-8")) == {
            "k1": {"v": "k1"},
            "k2": {"v": "k2"},
        }

    def test_a_failing_store_still_backs_up_the_config(self, monkeypatch, tmp_path):
        from api import db_store

        self._sandbox(monkeypatch, tmp_path)

        def boom(prefix):
            raise RuntimeError("store down")

        monkeypatch.setattr(db_store, "db_keys_prefix", boom)
        out = _run(admin.trigger_backup(user=ADMIN))
        assert out["backed_up"] == ["config"]

    # Regression: trigger_backup returned ok=True even when backed_up was empty, i.e. when
    # neither the config copy nor the store snapshot was written.
    def test_nothing_backed_up_is_not_reported_as_ok(self, monkeypatch, tmp_path):
        self._sandbox(monkeypatch, tmp_path)
        (tmp_path / "backups").write_text("a file where the backup directory should be", encoding="utf-8")
        out = _run(admin.trigger_backup(user=ADMIN))
        assert out["backed_up"] == []
        assert out["ok"] is False
        assert out["error"]


# ── system settings, maintenance, broadcast, smtp ─────────────────────────────


class TestSystemSettings:
    def test_defaults_when_the_store_is_empty_or_down(self, store):
        assert admin._load_system_settings() == admin._SYSTEM_SETTINGS_DEFAULTS
        assert admin._load_system_settings() is not admin._SYSTEM_SETTINGS_DEFAULTS
        store.raises = True
        assert admin._load_system_settings() == admin._SYSTEM_SETTINGS_DEFAULTS

    def test_stored_values_override_defaults(self, store):
        store.data[admin._SYSTEM_SETTINGS_KEY] = {"log_level": "DEBUG"}
        got = admin.get_system_settings(user=ADMIN)
        assert got["log_level"] == "DEBUG"
        assert got["backup_enabled"] is True

    def test_save_reports_the_stores_answer(self, store):
        assert admin._save_system_settings({"a": 1}) is True
        store.accept = False
        assert admin._save_system_settings({"a": 1}) is False
        store.raises = True
        assert admin._save_system_settings({"a": 1}) is False

    def test_update_accepts_only_known_keys(self, store):
        out = admin.update_system_settings({"log_level": "WARNING", "rm_rf": True}, user=ADMIN)
        assert out == {"ok": True, "persisted": True, "updated": {"log_level": "WARNING"}}
        assert store.data[admin._SYSTEM_SETTINGS_KEY]["log_level"] == "WARNING"
        assert "rm_rf" not in store.data[admin._SYSTEM_SETTINGS_KEY]

    def test_a_refused_write_is_not_ok(self, store):
        store.accept = False
        out = admin.update_system_settings({"log_level": "WARNING"}, user=ADMIN)
        assert out["ok"] is False
        assert out["persisted"] is False


class TestMaintenance:
    def test_get_prefers_the_shared_store_then_the_local_state(self, store):
        assert admin.get_maintenance(user=ADMIN) == {"maintenance_mode": False, "maintenance_message": ""}
        store.data["admin:maintenance"] = {"maintenance_mode": True, "maintenance_message": "back soon"}
        assert admin.get_maintenance(user=ADMIN)["maintenance_message"] == "back soon"
        store.raises = True
        assert admin.get_maintenance(user=ADMIN)["maintenance_mode"] is False

    def test_enable_persists_and_publishes_to_other_pods(self, store, monkeypatch):
        client = _install_redis(monkeypatch)
        out = admin.set_maintenance({"enabled": True, "message": "upgrade"}, user=ADMIN)
        assert out == {
            "ok": True,
            "persisted": True,
            "propagated": True,
            "maintenance_mode": True,
            "maintenance_message": "upgrade",
        }
        assert json.loads(client.sets["platform:maintenance"]) == {
            "maintenance_mode": True,
            "maintenance_message": "upgrade",
        }
        assert store.data["admin:maintenance"]["maintenance_mode"] is True
        assert admin._maintenance_state["maintenance_mode"] is True
        assert "Maintenance mode enabled by admin-1" in admin.activity_log[0]["message"]

    def test_ok_when_only_one_channel_took_the_change(self, store, monkeypatch):
        _install_redis(monkeypatch, fail=True)
        out = admin.set_maintenance({"enabled": False}, user=ADMIN)
        assert (out["ok"], out["persisted"], out["propagated"]) == (True, True, False)
        assert "disabled" in admin.activity_log[0]["message"]

    def test_not_ok_when_no_channel_took_it(self, store, monkeypatch):
        store.accept = False
        _install_redis(monkeypatch, fail=True)
        out = admin.set_maintenance({"enabled": True}, user=ADMIN)
        assert (out["ok"], out["persisted"], out["propagated"]) == (False, False, False)

    def test_a_dead_store_does_not_raise(self, store, monkeypatch):
        store.raises = True
        _install_redis(monkeypatch)
        out = admin.set_maintenance({"enabled": True}, user=ADMIN)
        assert (out["persisted"], out["propagated"]) == (False, True)


class TestBroadcast:
    def test_a_title_is_required(self):
        with pytest.raises(HTTPException) as exc:
            admin.broadcast_message({"body": "x"}, user=ADMIN)
        assert exc.value.status_code == 400

    def test_delivery_pushes_trims_and_publishes_the_same_message(self, monkeypatch):
        client = _install_redis(monkeypatch)
        out = admin.broadcast_message({"title": "Hi", "body": "there", "type": "warning"}, user=ADMIN)
        assert out["ok"] is True
        assert out["delivered"] is True
        pushed = json.loads(client.lists["platform:broadcasts"][0])
        assert pushed["id"] == out["message_id"]
        assert pushed["created_by"] == "admin-1"
        assert pushed["type"] == "warning"
        assert client.trims == [("platform:broadcasts", 0, 49)]
        assert client.published == [("platform:broadcast", client.lists["platform:broadcasts"][0])]
        assert "[warning] Hi" in admin.activity_log[0]["message"]

    def test_unreachable_redis_is_reported_as_not_delivered(self, monkeypatch):
        _install_redis(monkeypatch, fail=True)
        out = admin.broadcast_message({"title": "Hi"}, user=ADMIN)
        assert out["ok"] is False
        assert out["delivered"] is False
        assert out["message_id"]


class TestSmtpTest:
    @pytest.fixture
    def mail(self, monkeypatch) -> SimpleNamespace:
        from core import email_service

        state = SimpleNamespace(transport="smtp", result=True, sent=[], error=None)

        def fake_send(*args: Any) -> bool:
            if state.error:
                raise state.error
            state.sent.append(args)
            return state.result

        monkeypatch.setattr(email_service, "active_transport", lambda: state.transport)
        monkeypatch.setattr(email_service, "_send", fake_send)
        return state

    def test_sends_to_the_requested_address(self, mail):
        out = _run(admin.test_smtp({"email": "me@example.test"}, user=ADMIN))
        assert out == {"ok": True, "sent_to": "me@example.test", "transport": "smtp"}
        assert mail.sent[0][0] == "me@example.test"
        assert mail.sent[0][1] == "HOPEFX SMTP Test"

    def test_defaults_to_the_callers_own_address(self, mail):
        out = _run(admin.test_smtp({}, user=SimpleNamespace(sub="admin@example.test", role="admin")))
        assert out["sent_to"] == "admin@example.test"

    def test_no_recipient_is_refused(self, mail):
        out = _run(admin.test_smtp({}, user=SimpleNamespace(sub="", role="admin")))
        assert out == {"ok": False, "error": "No recipient address"}
        assert mail.sent == []

    def test_no_transport_is_an_error_not_a_silent_success(self, mail):
        mail.transport = None
        out = _run(admin.test_smtp({"email": "me@example.test"}, user=ADMIN))
        assert out["ok"] is False
        assert "No mail transport" in out["error"]
        assert mail.sent == []

    def test_a_refused_delivery_is_a_failure(self, mail):
        mail.result = False
        out = _run(admin.test_smtp({"email": "me@example.test"}, user=ADMIN))
        assert out["ok"] is False
        assert out["transport"] == "smtp"

    def test_a_sender_exception_is_a_failure(self, mail):
        mail.error = RuntimeError("connection refused")
        out = _run(admin.test_smtp({"email": "me@example.test"}, user=ADMIN))
        assert out["ok"] is False
        assert "error" in out


# ── overview and alerts ───────────────────────────────────────────────────────


def _fake_module(monkeypatch, dotted: str, **attrs: Any) -> None:
    mod = types.ModuleType(dotted)
    for key, value in attrs.items():
        setattr(mod, key, value)
    monkeypatch.setitem(sys.modules, dotted, mod)


class _CountQuery:
    def __init__(self, total: int, filtered: int):
        self.total = total
        self.filtered = filtered

    def count(self) -> int:
        return self.total

    def filter(self, *_a: Any) -> _CountQuery:
        return _CountQuery(self.filtered, self.filtered)


class _CountDB:
    def __init__(self, total: int, filtered: int):
        self.q = _CountQuery(total, filtered)
        self.closed = 0

    def query(self, *_a: Any) -> _CountQuery:
        return self.q

    def close(self) -> None:
        self.closed += 1


class TestOverview:
    def test_aggregates_every_source(self, monkeypatch):
        app_state_module = _app_state_module()
        from database import connection

        db = _CountDB(total=12, filtered=4)
        monkeypatch.setattr(connection, "SessionLocal", lambda: db)
        _fake_module(
            monkeypatch,
            "monetization.subscription",
            subscription_manager=SimpleNamespace(
                get_all_subscriptions=lambda: [
                    SimpleNamespace(status="active"),
                    SimpleNamespace(status="trialing"),
                    SimpleNamespace(status="canceled"),
                ]
            ),
        )
        now = datetime.now(timezone.utc)
        engine = SimpleNamespace(
            _fill_history=[
                SimpleNamespace(filled_at=now),
                SimpleNamespace(filled_at=now),
                SimpleNamespace(filled_at=now - timedelta(days=3)),
                SimpleNamespace(filled_at=None),
            ],
            _open_positions={"a": 1, "b": 2},
        )
        monkeypatch.setattr(app_state_module, "app_state", SimpleNamespace(hopefx_engine=engine))
        _fake_module(
            monkeypatch,
            "monetization.analytics",
            revenue_analytics=SimpleNamespace(
                get_revenue_by_period=lambda start, end: {"stripe": 10.005, "other": 5.0}
            ),
        )
        _fake_module(
            monkeypatch,
            "ml.signal_filter",
            SignalFilter=lambda: SimpleNamespace(get_stats=lambda: {"accuracy": 0.61234}),
        )

        out = admin.get_admin_overview(user=ADMIN)
        assert out["total_users"] == 12
        assert out["active_users_24h"] == 4
        assert out["active_subscriptions"] == 2
        assert out["total_trades_today"] == 2
        assert out["open_positions"] == 2
        assert out["revenue_today_usd"] == pytest.approx(15.0, abs=0.01)
        assert out["revenue_mtd_usd"] == pytest.approx(15.0, abs=0.01)
        assert out["ml_model_accuracy"] == 0.6123
        assert out["platform_uptime_pct"] is None  # no availability probe exists: reported as unknown
        assert out["unmeasured"] == sorted(
            ["pending_withdrawals", "flagged_accounts", "ws_connections", "platform_uptime_pct"]
        )
        assert db.closed == 1

    def test_every_source_failing_yields_none_not_zeros_and_not_an_error(self, monkeypatch):
        app_state_module = _app_state_module()
        from database import connection

        def boom(*_a, **_k):
            raise RuntimeError("down")

        monkeypatch.setattr(connection, "SessionLocal", boom)
        monkeypatch.setattr(app_state_module, "app_state", None)
        _fake_module(monkeypatch, "monetization.subscription", subscription_manager=SimpleNamespace())
        _fake_module(
            monkeypatch, "monetization.analytics", revenue_analytics=SimpleNamespace(get_revenue_by_period=boom)
        )
        _fake_module(monkeypatch, "ml.signal_filter", SignalFilter=boom)
        out = admin.get_admin_overview(user=ADMIN)
        # 2026-12-07: a failed source is "not measured" (None, with a reason),
        # never a zero that reads like a real count.
        assert out["total_users"] is None
        assert out["active_subscriptions"] is None
        assert out["revenue_today_usd"] is None
        assert out["ml_model_accuracy"] is None
        assert out["open_positions"] is None
        assert {"total_users", "active_subscriptions", "revenue_today_usd", "ml_model_accuracy"} <= set(
            out["unmeasured_reasons"]
        )

    def test_a_scalar_revenue_answer_is_accepted(self, monkeypatch):
        from database import connection

        monkeypatch.setattr(connection, "SessionLocal", lambda: _CountDB(0, 0))
        _fake_module(
            monkeypatch,
            "monetization.analytics",
            revenue_analytics=SimpleNamespace(get_revenue_by_period=lambda s, e: 7.5),
        )
        assert admin.get_admin_overview(user=ADMIN)["revenue_today_usd"] == 7.5


class TestAlerts:
    def _healthy(self, monkeypatch, *, kill_active: bool, engine: Any, db_ok: bool) -> None:
        import kill_switch
        from api import db_store

        app_state_module = _app_state_module()

        monkeypatch.setattr(kill_switch, "get_kill_switch", lambda: SimpleNamespace(is_active=lambda: kill_active))
        monkeypatch.setattr(app_state_module, "app_state", SimpleNamespace(hopefx_engine=engine))

        def db_get(key):
            if not db_ok:
                raise RuntimeError("db down")

        monkeypatch.setattr(db_store, "db_get", db_get)

    def test_no_alerts_when_everything_is_up(self, monkeypatch):
        self._healthy(monkeypatch, kill_active=False, engine=object(), db_ok=True)
        assert admin.get_admin_alerts(user=ADMIN) == {"alerts": [], "total": 0}

    def test_each_failure_raises_its_own_alert(self, monkeypatch):
        self._healthy(monkeypatch, kill_active=True, engine=None, db_ok=False)
        out = admin.get_admin_alerts(user=ADMIN)
        by_id = {a["id"]: a for a in out["alerts"]}
        assert set(by_id) == {"kill-switch-active", "engine-offline", "db-unavailable"}
        assert by_id["kill-switch-active"]["severity"] == "critical"
        assert by_id["engine-offline"]["severity"] == "warning"
        assert out["total"] == 3
        assert all(a["resolved"] is False for a in out["alerts"])

    def test_a_broken_kill_switch_probe_does_not_hide_the_other_alerts(self, monkeypatch):
        import kill_switch

        self._healthy(monkeypatch, kill_active=False, engine=None, db_ok=True)

        def boom():
            raise RuntimeError("cannot read")

        monkeypatch.setattr(kill_switch, "get_kill_switch", boom)
        ids = [a["id"] for a in admin.get_admin_alerts(user=ADMIN)["alerts"]]
        assert ids == ["engine-offline"]
