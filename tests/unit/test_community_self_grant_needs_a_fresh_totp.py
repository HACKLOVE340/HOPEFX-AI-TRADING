# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Owner decision 2026-12-07 (directive 109): a superadmin may grant ITSELF the
Community moderator or support right, but only with a fresh TOTP step-up at that
moment (ADR 0060: superadmin role + fresh TOTP at approval).

* Without a code, the self-grant is refused, as before: that is the default path.
* The session's ``two_factor_verified`` claim alone is stale (it survives token
  refresh) and is refused. So is a code whose time step was already spent, and a
  code from minutes ago.
* A fresh code, verified by the SAME verifier the login and step-up paths use
  (``core.step_up._default_second_factor`` -> ``AuthService.verify_totp_for_user``,
  single-use per time step), succeeds; the grant row and its audit row both carry
  ``self_approved = true``, and ``GET /moderation/grants`` lists it as such.
* A non-superadmin can never self-grant, fresh code or not.
* Granting someone else is unchanged: no code, ``self_approved = false``.

The verifier is the real one over a SQLite user table holding an encrypted TOTP
secret, not a stub, so "fresh" and "single-use" are the production rules.
"""

from __future__ import annotations

import time

import pyotp
import pytest

from tests.unit import _community as K
from tests.unit._community import ADMIN, MOD, SUPER, SUPER2, h

pytestmark = pytest.mark.unit

SECRETS = {SUPER: pyotp.random_base32(), SUPER2: pyotp.random_base32(), ADMIN: pyotp.random_base32()}


@pytest.fixture
def env(monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    import auth.router as auth_router
    import database.connection as conn
    from auth.service import AuthService, encrypt_totp_secret
    from auth.totp_replay import reset_for_tests
    from database.user_models import TotpUsedStep, User

    store, directory, sent = K.install(monkeypatch)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    User.__table__.create(engine)
    TotpUsedStep.__table__.create(engine)
    factory = sessionmaker(bind=engine)
    with factory() as s:
        for sub, secret in SECRETS.items():
            name, role = K.DIRECTORY[sub]
            s.add(
                User(
                    id=sub,
                    email=f"{name}@example.test",
                    username=name,
                    hashed_password="x",
                    role=role,
                    totp_enabled=True,
                    totp_secret=encrypt_totp_secret(secret),
                )
            )
        s.commit()
    monkeypatch.setattr(conn, "SessionLocal", factory)
    monkeypatch.setattr(auth_router, "_auth_service", AuthService(factory))
    reset_for_tests()
    yield {"store": store, "client": K.client()}
    reset_for_tests()


def _self_grant(c, who=SUPER, kind="moderator", code=None, two_factor=True, role=None):
    path = "moderators" if kind == "moderator" else "support-staff"
    body = {"reason": "owner moderates"}
    if code is not None:
        body["totp_code"] = code
    return c.post(f"/api/chat/moderation/{path}/{who}", json=body, headers=h(who, role, two_factor=two_factor))


def _rows(store):
    from database.community_models import CommunityModerationAction, CommunityModerator

    with store._session_factory() as s:
        grants = [(r.user_sub, r.kind, r.granted_by, r.self_approved) for r in s.query(CommunityModerator).all()]
        audit = [
            (r.actor_sub, r.action, r.target_sub, r.self_approved) for r in s.query(CommunityModerationAction).all()
        ]
    return grants, audit


class TestRefusedWithoutAFreshTotp:
    @pytest.mark.parametrize("kind", ["moderator", "support"])
    def test_no_code_is_refused(self, env, kind):
        r = _self_grant(env["client"], kind=kind)
        assert r.status_code == 403, r.text
        assert _rows(env["store"]) == ([], [])

    def test_the_session_2fa_claim_alone_is_stale(self, env):
        r = _self_grant(env["client"], code=None, two_factor=True)
        assert r.status_code == 403
        assert "fresh" in r.text.lower()

    def test_a_spent_code_is_refused(self, env):
        from auth.router import get_auth_service

        code = pyotp.TOTP(SECRETS[SUPER]).now()
        assert get_auth_service().verify_totp_for_user(SUPER, code)[0], "the code was valid once (at login)"
        r = _self_grant(env["client"], code=code)
        assert r.status_code == 403, r.text
        assert _rows(env["store"])[0] == []

    def test_an_old_code_is_refused(self, env):
        old = pyotp.TOTP(SECRETS[SUPER]).at(time.time() - 300)
        assert _self_grant(env["client"], code=old).status_code == 403

    def test_a_fresh_code_without_the_session_2fa_claim_is_refused(self, env):
        code = pyotp.TOTP(SECRETS[SUPER]).now()
        assert _self_grant(env["client"], code=code, two_factor=False).status_code == 403

    def test_a_non_superadmin_can_never_self_grant(self, env):
        code = pyotp.TOTP(SECRETS[ADMIN]).now()
        assert _self_grant(env["client"], who=ADMIN, code=code).status_code == 403
        assert _rows(env["store"])[0] == []

    def test_the_store_refuses_a_self_grant_it_was_not_told_was_stepped_up(self, env):
        from api.community_store import Caller, Refused

        with pytest.raises(Refused) as exc:
            env["store"].set_grant(Caller(SUPER, "superadmin", "boss"), SUPER, "moderator", True, "myself")
        assert exc.value.status == 403


class TestAFreshTotpSelfGrant:
    @pytest.mark.parametrize("kind", ["moderator", "support"])
    def test_succeeds_is_marked_and_audited(self, env, kind):
        c, store = env["client"], env["store"]
        r = _self_grant(c, kind=kind, code=pyotp.TOTP(SECRETS[SUPER]).now())
        assert r.status_code == 200, r.text
        assert r.json()["self_approved"] is True
        grants, audit = _rows(store)
        assert grants == [(SUPER, kind, SUPER, True)]
        assert audit == [(SUPER, f"grant_{kind}", SUPER, True)]

    def test_the_same_code_cannot_be_used_twice(self, env):
        c = env["client"]
        code = pyotp.TOTP(SECRETS[SUPER]).now()
        assert _self_grant(c, kind="moderator", code=code).status_code == 200
        assert _self_grant(c, kind="support", code=code).status_code == 403

    def test_a_bad_reason_does_not_spend_the_code(self, env):
        """Second independent review of PR #438: the code was consumed before the
        reason was validated, so a too-short reason burned a valid code (failed on 30e0989dc)."""
        c = env["client"]
        code = pyotp.TOTP(SECRETS[SUPER]).now()
        r = c.post(
            f"/api/chat/moderation/moderators/{SUPER}",
            json={"reason": "x", "totp_code": code},
            headers=h(SUPER, two_factor=True),
        )
        assert r.status_code == 422
        assert _self_grant(c, code=code).status_code == 200

    def test_self_approved_grants_are_listable(self, env):
        c = env["client"]
        assert _self_grant(c, code=pyotp.TOTP(SECRETS[SUPER]).now()).status_code == 200
        K.grant(c, MOD)
        every = c.get("/api/chat/moderation/grants", headers=h(SUPER2)).json()["grants"]
        assert {(g["user_id"], g["self_approved"]) for g in every} == {(SUPER, True), (MOD, False)}
        only = c.get("/api/chat/moderation/grants?self_approved=true", headers=h(SUPER2)).json()["grants"]
        assert [(g["user_id"], g["granted_by"]) for g in only] == [(SUPER, SUPER)]
        log = c.get("/api/chat/moderation/actions", headers=h(SUPER)).json()["actions"]
        assert {(a["target_id"], a["self_approved"]) for a in log} == {(SUPER, True), (MOD, False)}

    def test_the_self_granted_moderator_can_moderate(self, env):
        c = env["client"]
        assert _self_grant(c, code=pyotp.TOTP(SECRETS[SUPER]).now()).status_code == 200
        assert c.get("/api/chat/moderation/me", headers=h(SUPER)).json() == {"moderator": True}


class TestGrantingOthersIsUnchanged:
    def test_no_code_needed_and_not_self_approved(self, env):
        c, store = env["client"], env["store"]
        K.grant(c, MOD)
        grants, audit = _rows(store)
        assert grants == [(MOD, "moderator", SUPER, False)]
        assert audit == [(SUPER, "grant_moderator", MOD, False)]
