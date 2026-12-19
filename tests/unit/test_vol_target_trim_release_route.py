# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Releasing a stopped vol-target trimmer (ADR 0072 D3; design s.9a).

Fails on the pre-change tree: there was no route, only the release script.
Needs FastAPI, so it is skipped where FastAPI is not installed and runs in CI.
"""

from __future__ import annotations

import asyncio
import json

import pytest

pytest.importorskip("fastapi")

from fastapi import HTTPException
from pydantic import ValidationError

from api.auth import TokenPayload

pytestmark = pytest.mark.unit


def _user():
    return TokenPayload(sub="owner-1", role="superadmin", two_factor_verified=True)


@pytest.fixture
def mod(monkeypatch, tmp_path):
    from api.superadmin import vol_target_trim as m
    from risk.vol_target_trim import TrimState

    path = tmp_path / "trim_state.json"
    monkeypatch.setattr(m, "_state", lambda: TrimState(path))
    audits = []

    def audit(user, action, detail=""):
        audits.append((user.sub, action, detail, TrimState(path).suspended(detail["account"])))

    monkeypatch.setattr(m, "require_superadmin_audit", audit)
    m._path, m._audits = path, audits
    return m


def _suspend(m, account="acct-1"):
    m._state().suspend(account, "unknown_outcome", "EURUSD-1", "trim:acct-1:EURUSD-1:1")


def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


class TestList:
    def test_lists_the_suspended_accounts(self, mod):
        _suspend(mod)
        out = _run(mod.list_suspended_trimmers(user=_user()))
        assert list(out["suspended"]) == ["acct-1"]
        assert out["suspended"]["acct-1"]["reason"] == "unknown_outcome"

    def test_an_unreadable_state_file_is_503_never_an_empty_list(self, mod):
        mod._path.write_text("{not json")
        with pytest.raises(HTTPException) as exc:
            _run(mod.list_suspended_trimmers(user=_user()))
        assert exc.value.status_code == 503


class TestRelease:
    def test_release_audits_first_then_releases_as_the_principal(self, mod):
        _suspend(mod)
        out = _run(mod.release_suspended_trimmer(mod.ReleaseBody(account="acct-1"), user=_user()))
        assert out["released"] is True
        (who, action, detail, still_suspended_at_audit) = mod._audits[0]
        assert (who, action, detail["account"]) == ("owner-1", "vol_target_trim_release", "acct-1")
        assert still_suspended_at_audit  # the audit row came before the release
        saved = json.loads(mod._path.read_text())["accounts"]["acct-1"]
        assert "suspended" not in saved and saved["released"]["by"] == "owner-1"

    def test_an_account_that_is_not_suspended_is_404(self, mod):
        with pytest.raises(HTTPException) as exc:
            _run(mod.release_suspended_trimmer(mod.ReleaseBody(account="acct-9"), user=_user()))
        assert exc.value.status_code == 404
        assert mod._audits == []

    def test_no_audit_row_means_nothing_is_released(self, mod, monkeypatch):
        from api.superadmin._shared import AuditUnavailable

        def refuse(*a, **k):
            raise AuditUnavailable("chain down")

        monkeypatch.setattr(mod, "require_superadmin_audit", refuse)
        _suspend(mod)
        with pytest.raises(HTTPException) as exc:
            _run(mod.release_suspended_trimmer(mod.ReleaseBody(account="acct-1"), user=_user()))
        assert exc.value.status_code == 503
        assert mod._state().suspended("acct-1")

    def test_new_suspension_during_audit_is_not_released(self, mod, monkeypatch):
        _suspend(mod)
        original = mod._state().suspended("acct-1")

        def replace_during_audit(user, action, detail):
            assert detail["suspension"] == original
            mod._state().suspend("acct-1", "unknown_outcome", "EURUSD-2", "new-key")

        monkeypatch.setattr(mod, "require_superadmin_audit", replace_during_audit)
        with pytest.raises(HTTPException) as exc:
            _run(mod.release_suspended_trimmer(mod.ReleaseBody(account="acct-1"), user=_user()))
        assert exc.value.status_code == 409
        replacement = mod._state().suspended("acct-1")
        assert replacement["key"] == "new-key"
        assert replacement["suspension_id"] != original["suspension_id"]

    def test_the_actor_cannot_be_supplied_in_the_body(self, mod):
        with pytest.raises(ValidationError):
            mod.ReleaseBody(account="acct-1", actor="someone-else")


class TestMounted:
    @pytest.mark.parametrize(
        ("method", "path"),
        [("GET", "/risk/vol-target/trim/suspended"), ("POST", "/risk/vol-target/trim/release")],
    )
    def test_both_routes_are_mounted_behind_superadmin_2fa(self, method, path):
        from api.superadmin import router
        from api.superadmin._shared import require_superadmin_2fa
        from core.router_registry import iter_api_routes

        # The installed FastAPI keeps each included router as a wrapper on
        # ``router.routes``; iter_api_routes walks into them (CI found 0 routes
        # by reading ``router.routes`` flat).
        routes = list(iter_api_routes(router.routes))
        matches = [r for r in routes if r.path.endswith(path) and method in r.methods]
        assert len(matches) == 1
        deps = [d.call for d in matches[0].dependant.dependencies]
        assert require_superadmin_2fa in deps
