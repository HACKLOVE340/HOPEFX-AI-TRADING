"""A credential revocation, key or audit write that fails to persist must be logged, not swallowed.

`ai/agent/credentials.py` wrapped every durable write in `except Exception: pass`.
If persisting the revoked set failed, the revocation held only in memory and a
restart restored the credential -- with no trace anywhere.
"""

from __future__ import annotations

import logging

import pytest

import ai.agent.credentials as cred
from ai.agent.registry import AgentRegistry
from tests.unit.test_agent_credentials import KEY, TOOLS, Clock, _spec

pytestmark = pytest.mark.unit


class _BrokenStore:
    def get(self, *_a, **_k):
        return None

    def set(self, *_a, **_k):
        raise OSError("disk full")


def test_a_revocation_that_cannot_be_persisted_is_logged(monkeypatch, caplog):
    monkeypatch.setattr(cred, "_CONFIG_STORE_AVAILABLE", True)
    monkeypatch.setattr(cred, "config_store", _BrokenStore(), raising=False)
    reg = AgentRegistry(TOOLS)
    reg.register(_spec("a"))
    reg.approve("a", "approver")
    auth = cred.CredentialAuthority(reg, key=KEY, clock=Clock())
    caplog.clear()
    with caplog.at_level(logging.ERROR, logger="ai.agent.credentials"):
        auth.revoke("cid-1", actor="ops")
    assert auth.is_revoked("cid-1")
    assert any("revoked" in r.getMessage() and "persist" in r.getMessage() for r in caplog.records), caplog.text
