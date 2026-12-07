"""Agent credentials: issue/verify/delegate/revoke/rotate and reputation (spec §4.5)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from ai.agent.credentials import (
    VERIFIED_OUTCOME_EVENT,
    CredentialAuthority,
    CredentialError,
    CredentialInvalid,
    DelegationRefused,
    SigningKeyMissing,
    reputation,
)
from ai.agent.registry import AgentRegistry, AgentSpec
from core.ai_tool_permissions import ToolRisk

KEY = "k" * 40
TOOLS = {"t_read": ToolRisk.READ_ONLY, "t_chart": ToolRisk.READ_ONLY, "t_bal": ToolRisk.READ_ONLY}


class _MemoryConfigStore:
    """A config store whose writes succeed, so a revocation here is durable.

    The process-wide ``core.config_store`` has no database under pytest, and
    ``CredentialAuthority.revoke`` refuses (``RevocationNotPersisted``) when the
    durable write fails. Isolating each test also stops revocations leaking
    between tests through a real store.
    """

    def __init__(self) -> None:
        self.d: dict = {}

    def get(self, key, default=None):
        return self.d.get(key, default)

    def set(self, key, value, changed_by="system"):
        self.d[key] = value
        return True


@pytest.fixture(autouse=True)
def _isolated_credential_store(monkeypatch):
    from ai.agent import credentials

    monkeypatch.setattr(credentials, "config_store", _MemoryConfigStore(), raising=False)
    monkeypatch.setattr(credentials, "_CONFIG_STORE_AVAILABLE", True)


class Clock:
    def __init__(self) -> None:
        self.now = 1_000.0

    def __call__(self) -> float:
        return self.now


def _spec(agent_id: str, tools=("t_read", "t_chart", "t_bal"), version="1") -> AgentSpec:
    return AgentSpec(
        agent_id=agent_id,
        purpose="p",
        owner="owner",
        model_route="local",
        allowed_tools=frozenset(tools),
        tier=ToolRisk.READ_ONLY,
        max_budget=5,
        timeout_seconds=10,
        memory_policy="none",
        stop_condition="done",
        version=version,
    )


@pytest.fixture
def env(monkeypatch):
    monkeypatch.delenv("AGENT_CREDENTIAL_SIGNING_KEY", raising=False)
    reg = AgentRegistry(TOOLS)
    for a in ("a", "b", "c", "d"):
        reg.register(_spec(a))
        reg.approve(a, "approver")
    clock = Clock()
    return reg, clock, CredentialAuthority(reg, key=KEY, clock=clock)


def test_no_key_refuses_to_issue(env, monkeypatch):
    reg, clock, _ = env
    auth = CredentialAuthority(reg, clock=clock)
    with pytest.raises(SigningKeyMissing):
        auth.issue("a", actor="ops")
    with pytest.raises(SigningKeyMissing):
        CredentialAuthority(reg, key="short")


def test_issue_and_verify(env):
    _, _, auth = env
    tok = auth.issue("a", actor="ops", tools=["t_read"])
    cred = auth.verify(tok, presenter="a", tool="t_read")
    assert cred.tools == {"t_read"} and cred.issuer and cred.nonce
    assert [e.action for e in auth.audit()] == ["issue"]


def test_unapproved_agent_cannot_be_issued(env):
    reg, _, auth = env
    reg.register(_spec("x"))
    with pytest.raises(CredentialError):
        auth.issue("x", actor="ops")
    with pytest.raises(CredentialError):
        auth.issue("a", actor="ops", tools=["not_in_spec"])


def _reason(auth, tok, **kw):
    with pytest.raises(CredentialInvalid) as ei:
        auth.verify(tok, **kw)
    return ei.value.reason


def test_forged_and_tampered_refused(env):
    reg, clock, auth = env
    tok = auth.issue("a", actor="ops", tools=["t_read"])
    body, mac = tok.split(".")
    tampered = body[:-2] + ("AA" if body[-2:] != "AA" else "BB") + "." + mac
    assert _reason(auth, tampered, presenter="a") in {"bad_signature", "malformed"}
    other = CredentialAuthority(reg, key="z" * 40, clock=clock).issue("a", actor="evil")
    assert _reason(auth, other, presenter="a") == "bad_signature"
    assert _reason(auth, "garbage", presenter="a") == "malformed"
    assert any(e.action == "verify_fail" for e in auth.audit())


def test_expired_revoked_unapproved_tool_refused(env):
    reg, clock, auth = env
    tok = auth.issue("a", actor="ops", tools=["t_read"], ttl=60)
    assert _reason(auth, tok, presenter="a", tool="t_chart") == "tool_not_in_credential"
    clock.now += 61
    assert _reason(auth, tok, presenter="a") == "expired"
    tok2 = auth.issue("a", actor="ops")
    auth.revoke(auth.verify(tok2, presenter="a").credential_id, actor="ops", reason="test")
    assert _reason(auth, tok2, presenter="a") == "revoked"
    tok3 = auth.issue("b", actor="ops")
    reg.suspend("b", "ops")
    assert _reason(auth, tok3, presenter="b") == "agent_not_approved"
    assert any(e.action == "revoke" for e in auth.audit())


def test_impersonation_refused(env):
    _, _, auth = env
    tok = auth.issue("a", actor="ops")
    assert _reason(auth, tok, presenter="b") == "impersonation"


def test_delegation_subset_depth_and_revocation(env):
    _, _, auth = env
    root = auth.issue("a", actor="ops", tools=["t_read", "t_chart"])
    with pytest.raises(DelegationRefused):
        auth.delegate(root, delegator="a", delegate_to="b", tools=["t_bal"])  # not held
    with pytest.raises(CredentialInvalid):
        auth.delegate(root, delegator="b", delegate_to="c", tools=["t_read"])  # impersonating delegator
    d1 = auth.delegate(root, delegator="a", delegate_to="b", tools=["t_read"])
    c1 = auth.verify(d1, presenter="b", tool="t_read")
    assert c1.delegated_by == "a" and len(c1.chain) == 1
    assert _reason(auth, d1, presenter="b", tool="t_chart") == "tool_not_in_credential"
    d2 = auth.delegate(d1, delegator="b", delegate_to="c", tools=["t_read"])
    assert len(auth.verify(d2, presenter="c").chain) == 2
    with pytest.raises(DelegationRefused, match="depth"):
        auth.delegate(d2, delegator="c", delegate_to="d", tools=["t_read"])
    # Revoking the root invalidates every descendant.
    auth.revoke(auth.verify(root, presenter="a").credential_id, actor="ops")
    assert _reason(auth, d2, presenter="c") == "revoked"


def test_delegation_bounded_by_parent_expiry(env):
    _, clock, auth = env
    root = auth.issue("a", actor="ops", ttl=30)
    d = auth.delegate(root, delegator="a", delegate_to="b", tools=["t_read"], ttl=600)
    assert auth.verify(d, presenter="b").expires_at <= clock.now + 30


def test_rotation_keeps_previous_then_retires(env):
    _, _, auth = env
    old = auth.issue("a", actor="ops")
    auth.rotate("n" * 40, actor="ops")
    auth.verify(old, presenter="a")
    new = auth.issue("a", actor="ops")
    auth.rotate("m" * 40, actor="ops", keep_previous=False)
    assert _reason(auth, old, presenter="a") == "bad_signature"
    assert _reason(auth, new, presenter="a") == "bad_signature"


def test_reputation_only_from_independent_verification():
    def ev(agent, ok, by):
        return SimpleNamespace(payload={"agent_id": agent, "success": ok, "verified_by": by})

    events = [ev("a", True, "auditor"), ev("a", False, "auditor"), ev("a", True, "a"), ev("b", True, "x")]

    class Reader:
        def list_events(self, *, event_type=None, limit=1000):
            assert event_type == VERIFIED_OUTCOME_EVENT
            return events

    rep = reputation("a", Reader())
    assert rep.verified_outcomes == 2 and rep.successes == 1 and rep.ignored_self_reported == 1
    assert rep.score == pytest.approx(0.5)
    assert reputation("z", Reader()).score is None
