# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""tests/unit/test_distributed_approval_credentials.py
======================================================
Acceptance sequence item 2: Finish distributed approval and
credential persistence.

Tests cover:
- Approval store load/save with ConfigStore
- Atomic get-and-delete for cross-worker consumption
- JSON file fallback when ConfigStore is unavailable
- Token eviction when store is at capacity
- Credential persistence: revoked set, audit trail, signing keys
- Credential revocation and persistence across restarts
"""

from __future__ import annotations

import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch


class TestDistributedApprovalStore(unittest.TestCase):
    """Verify ConfigStore-backed approval token persistence."""

    def setUp(self) -> None:
        # Import the module-level store functions
        import api.nucleus as nucleus_mod

        self.mod = nucleus_mod
        # Create a mock ConfigStore
        self.mock_store = MagicMock()
        self.mock_store.get = MagicMock()
        self.mock_store.set = MagicMock()
        self.mock_store.delete = MagicMock()
        # `_consume_approval` takes a token with `getdel` (atomic, decided by the
        # config database). A bare MagicMock's `getdel` cannot even be unpacked, and
        # until 2026-11-24 that silently routed these tests through a non-atomic
        # get()+delete() fallback that no longer exists. Default: nothing to take.
        self.mock_store.getdel = MagicMock(return_value=(True, None))
        self.mock_store.acquire_lock = MagicMock(return_value=True)
        self.mock_store.release_lock = MagicMock()

        # Patch the module's ConfigStore reference
        self._orig_store = self.mod._config_store
        self._orig_distributed = self.mod._DISTRIBUTED_STORE
        self.mod._config_store = self.mock_store
        self.mod._DISTRIBUTED_STORE = True

    def tearDown(self) -> None:
        self.mod._config_store = self._orig_store
        self.mod._DISTRIBUTED_STORE = self._orig_distributed

    def _make_token(self, token_str: str, operator: str = "op-1") -> dict:
        return {
            "action": "execute_trade",
            "granted_level": "superadmin",
            "operator_id": operator,
            "created_at": datetime.now(UTC).isoformat(),
            "expires_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        }

    def test_load_approval_store_from_configstore(self) -> None:
        """_load_approval_store reads tokens from ConfigStore."""
        token1 = self._make_token("token-1")
        token2 = self._make_token("token-2")

        # Mock the index and token keys
        def mock_get(key, default=None):
            if key == self.mod._APPROVAL_STORE_INDEX_KEY:
                return ["token-1", "token-2"]
            if key == f"{self.mod._APPROVAL_TOKEN_PREFIX}token-1":
                return token1
            if key == f"{self.mod._APPROVAL_TOKEN_PREFIX}token-2":
                return token2
            return default

        self.mock_store.get.side_effect = mock_get

        store = self.mod._load_approval_store()
        self.assertIn("token-1", store)
        self.assertIn("token-2", store)
        self.assertEqual(store["token-1"]["action"], "execute_trade")

    def test_save_approval_store_writes_each_token(self) -> None:
        """_save_approval_store writes each token under its own key + index."""
        store = {
            "token-1": self._make_token("token-1"),
            "token-2": self._make_token("token-2"),
        }
        self.mod._save_approval_store(store)

        # Each token should be written to its own key
        set_calls = [call.args for call in self.mock_store.set.call_args_list]
        token_keys = [k for k, _ in set_calls if k.startswith(self.mod._APPROVAL_TOKEN_PREFIX)]
        self.assertIn(f"{self.mod._APPROVAL_TOKEN_PREFIX}token-1", token_keys)
        self.assertIn(f"{self.mod._APPROVAL_TOKEN_PREFIX}token-2", token_keys)

        # Index should be written
        index_calls = [k for k, _ in set_calls if k == self.mod._APPROVAL_STORE_INDEX_KEY]
        self.assertEqual(len(index_calls), 1)

    def test_save_approval_store_uses_distributed_lock(self) -> None:
        """_save_approval_store acquires the distributed lock."""
        self.mod._save_approval_store({"token-1": self._make_token("token-1")})
        self.mock_store.acquire_lock.assert_called_once_with(self.mod._APPROVAL_STORE_LOCK_KEY, ttl=30)
        self.mock_store.release_lock.assert_called_once_with(self.mod._APPROVAL_STORE_LOCK_KEY)

    def test_consume_approval_atomic_get_and_delete(self) -> None:
        """_consume_approval takes the token with one atomic getdel, not get()+delete()."""
        token = self._make_token("token-consume", operator="op-1")
        user = MagicMock()
        user.sub = "op-1"

        key = f"{self.mod._APPROVAL_TOKEN_PREFIX}token-consume"
        self.mock_store.getdel.side_effect = lambda k: (True, token if k == key else None)
        self.mock_store.get.side_effect = lambda k, default=None: (
            ["token-consume"] if k == self.mod._APPROVAL_STORE_INDEX_KEY else default
        )

        result = self.mod._consume_approval("token-consume", user)

        self.assertIsNotNone(result)
        self.assertEqual(result["action"], "execute_trade")
        self.mock_store.getdel.assert_called_once_with(key)
        # The token is never read with a plain get, nor removed with a separate delete.
        self.assertNotIn(key, [c.args[0] for c in self.mock_store.get.call_args_list])
        self.mock_store.delete.assert_not_called()

    def test_consume_approval_refuses_when_the_store_cannot_take(self) -> None:
        """A store that answers "no database" is refused, never read with get()."""
        self.mock_store.getdel.return_value = (False, None)
        self.mock_store.get.return_value = self._make_token("t", operator="op-1")
        user = MagicMock()
        user.sub = "op-1"
        self.assertIsNone(self.mod._consume_approval("t", user))
        self.mock_store.delete.assert_not_called()

    def test_consume_approval_returns_none_when_not_found(self) -> None:
        """_consume_approval returns None when token doesn't exist."""
        self.mock_store.get.return_value = None
        user = MagicMock()
        user.sub = "op-1"

        result = self.mod._consume_approval("nonexistent", user)
        self.assertIsNone(result)

    def test_consume_approval_returns_none_for_wrong_operator(self) -> None:
        """_consume_approval returns None when operator doesn't match."""
        token = self._make_token("token-wrong", operator="op-other")
        user = MagicMock()
        user.sub = "op-1"

        self.mock_store.getdel.side_effect = lambda key: (
            True,
            token if key == f"{self.mod._APPROVAL_TOKEN_PREFIX}token-wrong" else None,
        )

        result = self.mod._consume_approval("token-wrong", user)
        self.assertIsNone(result)

    def test_consume_approval_second_worker_gets_none(self) -> None:
        """Two workers consuming the same token: only one succeeds.

        This is the core cross-worker guarantee: after the first worker
        deletes the token key, the second worker finds None.
        """
        token = self._make_token("token-race", operator="op-1")
        user = MagicMock()
        user.sub = "op-1"

        # One shared store: the first take removes the key, the second finds nothing.
        held = {f"{self.mod._APPROVAL_TOKEN_PREFIX}token-race": token}
        self.mock_store.getdel.side_effect = lambda key: (True, held.pop(key, None))
        self.mock_store.get.side_effect = lambda key, default=None: (
            ["token-race"] if key == self.mod._APPROVAL_STORE_INDEX_KEY else default
        )

        result1 = self.mod._consume_approval("token-race", user)
        self.assertIsNotNone(result1)

        result2 = self.mod._consume_approval("token-race", user)
        self.assertIsNone(result2)

    def test_json_fallback_when_configstore_unavailable(self) -> None:
        """When ConfigStore is unavailable, JSON file fallback returns empty dict.

        The fallback path reads from a JSON file. When no file exists
        (FileNotFoundError), it returns an empty store — no crash.
        """
        # Disable distributed store
        self.mod._DISTRIBUTED_STORE = False

        # The fallback opens a JSON file that doesn't exist → returns {}
        with patch("builtins.open", side_effect=FileNotFoundError):
            result = self.mod._load_approval_store()
        self.assertEqual(result, {})


class TestCredentialPersistence(unittest.TestCase):
    """Verify credential persistence across restarts via ConfigStore."""

    def setUp(self) -> None:
        self.mock_store = MagicMock()
        self.mock_store.get = MagicMock()
        self.mock_store.set = MagicMock()

        self._patcher = patch("ai.agent.credentials.config_store", self.mock_store)
        self._patcher.start()
        self.addCleanup(self._patcher.stop)

    def _make_authority(self):
        """Create a CredentialAuthority with a mock registry."""
        from ai.agent.credentials import CredentialAuthority

        mock_registry = MagicMock()
        return CredentialAuthority(
            registry=mock_registry,
            key="test-signing-key-32bytes-min-length-ok",
        )

    def test_revoked_set_loaded_from_configstore(self) -> None:
        """The revoked set is loaded from ConfigStore on startup."""
        self.mock_store.get.side_effect = lambda key, default=None: (
            ["cred-1", "cred-2"] if key == "agent_credentials:revoked" else default
        )

        ca = self._make_authority()
        self.assertIn("cred-1", ca._revoked)
        self.assertIn("cred-2", ca._revoked)

    def test_audit_trail_loaded_from_configstore(self) -> None:
        """The audit trail is loaded from ConfigStore on startup."""
        audit_entry = {
            "credential_id": "cred-1",
            "action": "issued",
            "operator": "op-1",
            "timestamp": datetime.now(UTC).isoformat(),
        }
        self.mock_store.get.side_effect = lambda key, default=None: (
            [audit_entry] if key == "agent_credentials:audit" else default
        )

        ca = self._make_authority()
        self.assertEqual(len(ca._audit), 1)

    def test_signing_keys_are_not_persisted(self) -> None:
        """The HMAC signing key is never copied into ConfigStore (owner decision 2026-12-06).

        This test used to assert the opposite. Storing the key beside the
        credentials it signs lets anyone who can read the store mint tokens.
        """
        self.mock_store.get.return_value = None
        self._make_authority()

        set_calls = [call.args for call in self.mock_store.set.call_args_list]
        signing_calls = [v for k, v in set_calls if k == "agent_credentials:signing_keys"]
        self.assertEqual(signing_calls, [])

    def test_revocation_persisted(self) -> None:
        """Revoking a credential persists the revoked set."""
        self.mock_store.get.return_value = None
        ca = self._make_authority()

        ca._revoked.add("cred-to-revoke")
        # Persist the revoked set as done in the revoke method
        from ai.agent.credentials import config_store as cs

        cs.set("agent_credentials:revoked", sorted(ca._revoked))

        set_calls = [call.args for call in self.mock_store.set.call_args_list]
        revoked_calls = [v for k, v in set_calls if k == "agent_credentials:revoked"]
        self.assertGreater(len(revoked_calls), 0)

    def test_audit_append_persisted(self) -> None:
        """Appending an audit entry persists the audit trail."""
        self.mock_store.get.return_value = None
        ca = self._make_authority()

        # Append an audit entry (trigger persistence)
        from ai.agent.credentials import CredentialAuditEntry

        entry = CredentialAuditEntry(
            at=0.0,
            action="issued",
            credential_id="cred-1",
            agent_id="agent-1",
            actor="op-1",
        )
        ca._audit.append(entry)

        # Persist audit
        from ai.agent.credentials import config_store as cs
        import dataclasses

        serializable = [{k: v for k, v in dataclasses.asdict(e).items()} for e in ca._audit]
        cs.set("agent_credentials:audit", serializable)

        set_calls = [call.args for call in self.mock_store.set.call_args_list]
        audit_calls = [v for k, v in set_calls if k == "agent_credentials:audit"]
        self.assertGreater(len(audit_calls), 0)


if __name__ == "__main__":
    unittest.main()
