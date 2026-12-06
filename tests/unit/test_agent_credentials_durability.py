"""A revocation that cannot be made durable is never reported as done, and the
signing key never leaves the process.

Found by the code analyzer's swallowed-exception rule (2026-12-06):

* ``CredentialAuthority.revoke`` wrapped ``config_store.set`` in
  ``except Exception: pass`` and ignored its ``False`` return, so a revocation
  whose durable write failed returned normally -- and after a restart the
  revoked credential verified again.
* ``_record`` serialised audit entries through attributes that do not exist
  (``e.timestamp``, ``e.agent``), so every audit write raised and was swallowed:
  the durable audit trail was never written.
* ``__init__`` and ``rotate`` copied the HMAC signing key, base64 in plaintext,
  into ``config_store`` (DB and Redis), and nothing read it back.
"""

from __future__ import annotations

import base64
import logging

import pytest

import ai.agent.credentials as C
from ai.agent.registry import AgentRegistry, AgentSpec
from core.ai_tool_permissions import ToolRisk

KEY = "k" * 40
NEW_KEY = "n" * 40
TOOLS = {"t": ToolRisk.READ_ONLY}


class FakeStore:
    """Mimics ``core.config_store.ConfigStore``: ``set`` returns False when the DB write fails."""

    def __init__(self, mode: str = "ok") -> None:
        self.d: dict = {}
        self.mode = mode  # ok | false | raise

    def get(self, key, default=None):
        return self.d.get(key, default)

    def set(self, key, value, changed_by="system"):
        if self.mode == "false":
            return False
        if self.mode == "raise":
            raise RuntimeError("db down")
        self.d[key] = value
        return True


def _registry() -> AgentRegistry:
    reg = AgentRegistry(TOOLS)
    reg.register(
        AgentSpec(
            agent_id="a",
            purpose="p",
            owner="o",
            model_route="local",
            allowed_tools=frozenset({"t"}),
            tier=ToolRisk.READ_ONLY,
            max_budget=5,
            timeout_seconds=10,
            memory_policy="none",
            stop_condition="done",
            version="1",
        )
    )
    reg.approve("a", "approver")
    return reg


@pytest.fixture
def store(monkeypatch):
    s = FakeStore()
    monkeypatch.setattr(C, "config_store", s, raising=False)
    monkeypatch.setattr(C, "_CONFIG_STORE_AVAILABLE", True)
    monkeypatch.delenv(C.SIGNING_KEY_ENV, raising=False)
    return s


@pytest.mark.parametrize("mode", ["false", "raise"])
def test_revoke_that_cannot_be_persisted_is_not_reported_as_done(store, mode, caplog):
    reg = _registry()
    auth = C.CredentialAuthority(reg, key=KEY)
    tok = auth.issue("a", actor="op")
    cid = auth.verify(tok, presenter="a").credential_id

    store.mode = mode
    with caplog.at_level(logging.ERROR, logger=C.__name__), pytest.raises(C.RevocationNotPersisted):
        auth.revoke(cid, actor="op", reason="compromised")

    # Revoking is never weaker: the in-memory revocation still took effect.
    assert auth.is_revoked(cid)
    with pytest.raises(C.CredentialInvalid) as exc:
        auth.verify(tok, presenter="a")
    assert exc.value.reason == "revoked"
    assert any(r.levelno >= logging.ERROR for r in caplog.records)
    # The audit says the revocation was not made durable.
    revokes = [e for e in auth.audit() if e.action == "revoke"]
    assert revokes and revokes[-1].detail.get("durable") is False


def test_a_persisted_revocation_survives_a_restart(store):
    reg = _registry()
    auth = C.CredentialAuthority(reg, key=KEY)
    tok = auth.issue("a", actor="op")
    cid = auth.verify(tok, presenter="a").credential_id
    auth.revoke(cid, actor="op")

    restarted = C.CredentialAuthority(reg, key=KEY)
    with pytest.raises(C.CredentialInvalid) as exc:
        restarted.verify(tok, presenter="a")
    assert exc.value.reason == "revoked"


def test_audit_trail_is_actually_persisted_and_reloads(store):
    reg = _registry()
    auth = C.CredentialAuthority(reg, key=KEY)
    tok = auth.issue("a", actor="op")
    auth.revoke(auth.verify(tok, presenter="a").credential_id, actor="op")

    persisted = store.d.get(C._KEY_AUDIT)
    assert isinstance(persisted, list) and [e["action"] for e in persisted] == ["issue", "revoke"]

    restarted = C.CredentialAuthority(reg, key=KEY)
    assert [e.action for e in restarted.audit()] == ["issue", "revoke"]
    assert restarted.audit()[0].agent_id == "a"


@pytest.mark.parametrize("mode", ["false", "raise"])
def test_audit_persistence_failure_is_logged_at_error(store, mode, caplog):
    reg = _registry()
    auth = C.CredentialAuthority(reg, key=KEY)
    store.mode = mode
    with caplog.at_level(logging.ERROR, logger=C.__name__):
        auth.issue("a", actor="op")  # issuing still works; the lost audit write is visible
    assert any(r.levelno >= logging.ERROR and C._KEY_AUDIT in r.getMessage() for r in caplog.records)


def _key_forms(raw: str) -> list[str]:
    b = raw.encode()
    return [
        raw,
        base64.b64encode(b).decode(),
        base64.urlsafe_b64encode(b).decode().rstrip("="),
        b.hex(),
    ]


def test_signing_key_never_reaches_the_config_store(store, monkeypatch):
    reg = _registry()
    auth = C.CredentialAuthority(reg, key=KEY)
    auth.rotate(NEW_KEY, actor="op")
    monkeypatch.setenv(C.SIGNING_KEY_ENV, "e" * 40)
    C.CredentialAuthority(reg)  # key from the environment

    dumped = repr(store.d)
    for raw in (KEY, NEW_KEY, "e" * 40):
        for form in _key_forms(raw):
            assert form not in dumped, f"signing key reached config_store as {form[:8]}..."
    assert "agent_credentials:signing_keys" not in store.d
