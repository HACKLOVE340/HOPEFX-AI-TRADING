"""``ai.authority.ladder``: every refusal branch of the AuthorityGate.

Pure unit tests (no network, no app). Time is injected through ``now`` so
nothing sleeps.
"""

from __future__ import annotations

import pytest

from ai.authority.ladder import (
    ApprovalToken,
    AuthorityError,
    AuthorityGate,
    AuthorityLevel,
    issue_approval,
)

pytestmark = pytest.mark.unit

L = AuthorityLevel


def gate(level=L.OBSERVE, operator="op", twofa=False):
    g = AuthorityGate(max_level=level, operator_id=operator, require_2fa=twofa)
    return g


def token_for(action, level, operator="op", ttl=300.0):
    return issue_approval(action, level, operator, ttl_seconds=ttl)


class TestToken:
    def test_issue_sets_expiry_and_unique_secret(self):
        a = issue_approval("a", L.RESTRICTED, "op", ttl_seconds=10)
        b = issue_approval("a", L.RESTRICTED, "op", ttl_seconds=10)
        assert a.token != b.token
        assert a.expires_at - a.created_at == pytest.approx(10)
        assert len(a.token) >= 32

    def test_validity_is_bound_to_action_and_time(self):
        t = ApprovalToken("tok", "deploy", L.EXECUTE_APPROVED, "op", created_at=100.0, expires_at=200.0)
        assert t.is_valid("deploy", now=150.0) is True
        assert t.is_valid("deploy", now=200.0) is True  # boundary is inclusive
        assert t.is_valid("deploy", now=200.1) is False
        assert t.is_valid("other", now=150.0) is False

    def test_default_now_uses_wall_clock(self):
        assert token_for("x", L.RESTRICTED, ttl=60).is_valid("x") is True
        assert token_for("x", L.RESTRICTED, ttl=-1).is_valid("x") is False


class TestContextLevels:
    def test_set_level_and_operator(self):
        g = AuthorityGate()
        g.set_level(L.PREPARE)
        g.set_operator("alice", require_2fa=True)
        assert (g.max_level, g.operator_id, g.require_2fa) == (L.PREPARE, "alice", True)

    @pytest.mark.parametrize(
        ("granted", "required", "allowed"),
        [
            (L.OBSERVE, L.OBSERVE, True),
            (L.OBSERVE, L.ANALYSE, False),
            (L.ANALYSE, L.OBSERVE, True),
            (L.PREPARE, L.PREPARE, True),
            (L.PREPARE, L.EXECUTE_SANDBOX, False),
            (L.EXECUTE_SANDBOX, L.PREPARE, True),
        ],
    )
    def test_lower_levels_follow_the_ladder(self, granted, required, allowed):
        g = gate(granted)
        if allowed:
            assert g.check(required, "act") is True
            assert g.can(required) is True
        else:
            with pytest.raises(AuthorityError, match="requires .* authority, but context only grants"):
                g.check(required, "act")
            assert g.can(required) is False

    @pytest.mark.parametrize("required", [L.EXECUTE_APPROVED, L.RESTRICTED])
    def test_can_is_never_true_for_token_levels_even_at_max(self, required):
        assert gate(L.RESTRICTED).can(required) is False

    def test_description_and_ladder_listing(self):
        g = gate(L.PREPARE)
        assert g.description(L.OBSERVE) == "Read information and inspect systems"
        rows = g.ladder()
        assert [r["level"] for r in rows] == [
            "observe",
            "analyse",
            "prepare",
            "execute_sandbox",
            "execute_approved",
            "restricted",
        ]
        assert [r["granted"] for r in rows] == [True, True, True, False, False, False]
        assert [r["rank"] for r in rows] == [0, 1, 2, 3, 4, 5]


class TestGrantApproval:
    def test_token_for_other_operator_is_refused_at_grant(self):
        g = gate(operator="alice")
        with pytest.raises(AuthorityError, match="issued for operator 'bob'"):
            g.grant_approval(token_for("a", L.RESTRICTED, operator="bob"))
        assert g._tokens == {}

    def test_matching_token_is_stored(self):
        g = gate()
        t = token_for("a", L.RESTRICTED)
        g.grant_approval(t)
        assert g._tokens == {t.token: t}


@pytest.mark.parametrize("level", [L.EXECUTE_APPROVED, L.RESTRICTED])
class TestTokenGatedLevels:
    def test_context_level_alone_is_never_enough(self, level):
        g = gate(L.RESTRICTED)
        with pytest.raises(AuthorityError, match="approval token"):
            g.check(level, "act")

    def test_unknown_token_refused(self, level):
        with pytest.raises(AuthorityError, match="No approval token found"):
            gate(L.RESTRICTED).check(level, "act", approval_token="nope")

    def test_expired_token_refused_and_not_consumed(self, level):
        g = gate()
        t = token_for("act", level, ttl=10)
        g.grant_approval(t)
        with pytest.raises(AuthorityError, match="expired or invalid"):
            g.check(level, "act", approval_token=t.token, now=t.expires_at + 1)
        assert t.token in g._tokens

    def test_token_for_a_different_action_refused(self, level):
        g = gate()
        t = token_for("act-1", level)
        g.grant_approval(t)
        with pytest.raises(AuthorityError, match="expired or invalid"):
            g.check(level, "act-2", approval_token=t.token)

    def test_operator_changed_after_grant_refused(self, level):
        g = gate(operator="alice")
        t = token_for("act", level, operator="alice")
        g.grant_approval(t)
        g.set_operator("mallory")
        with pytest.raises(AuthorityError, match="does not match context operator"):
            g.check(level, "act", approval_token=t.token)

    def test_token_for_wrong_level_refused(self, level):
        other = L.EXECUTE_APPROVED if level is L.RESTRICTED else L.RESTRICTED
        g = gate()
        t = token_for("act", other)
        g.grant_approval(t)
        with pytest.raises(AuthorityError, match="not "):
            g.check(level, "act", approval_token=t.token)
        assert t.token in g._tokens

    def test_valid_token_passes_exactly_once(self, level):
        g = gate()
        t = token_for("act", level)
        g.grant_approval(t)
        assert g.check(level, "act", approval_token=t.token) is True
        assert t.token not in g._tokens
        with pytest.raises(AuthorityError, match="No approval token found"):
            g.check(level, "act", approval_token=t.token)

    def test_two_factor_required_when_flagged(self, level):
        g = gate(twofa=True)
        t = token_for("act", level)
        g.grant_approval(t)
        with pytest.raises(AuthorityError, match="two-factor"):
            g.check(level, "act", approval_token=t.token)
        assert t.token in g._tokens  # refused before the token was touched
        assert g.check(level, "act", approval_token=t.token, _2fa_verified=True) is True


def test_two_factor_does_not_apply_to_lower_levels():
    assert gate(L.ANALYSE, twofa=True).check(L.OBSERVE, "act") is True
