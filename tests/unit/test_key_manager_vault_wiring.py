"""security/key_manager.py wired to the HSM vault and to application startup.

Before this change, KeyManager and SecureConfigManager had no production
callers and no tests. The production guard read HOPEFX_ENV, which deployments
never set, so the "refuse to start without a key" check could not trigger.
These tests execute the real startup path (build_component_registry and the
registry's start_all), not a helper that imitates it.

What is asserted is what would hurt if it broke silently:
- production with no key, or a weak one, refuses to start (through APP_ENV),
- development with no key starts, and does not log the temporary key,
- an encrypted value round-trips, survives a restart with the same root key,
  and is rejected when tampered with,
- a legacy Fernet token still decrypts, so existing data is not orphaned,
- rotate() re-wraps every token and is all-or-nothing,
- the credential store can be re-wrapped under a new master key.
"""

from __future__ import annotations

import base64
import json
import logging
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI

from core.component_registry import ComponentRegistry
from core.startup_factories import build_component_registry
from security.key_manager import KeyManager, SecureConfigManager, SecurityError, is_production_environment
from security.vault import APICredentialManager, HSMVault

# A valid root key: 32 random bytes, urlsafe base64.  # pragma: allowlist secret
ROOT_KEY = Fernet.generate_key().decode()
OTHER_ROOT_KEY = Fernet.generate_key().decode()  # pragma: allowlist secret


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for name in ("APP_ENV", "HOPEFX_ENV", "HOPEFX_MASTER_KEY", "HOPEFX_KEY_ROTATION_DATE"):
        monkeypatch.delenv(name, raising=False)


def _manager(tmp_path, key: str | None = ROOT_KEY) -> KeyManager:
    import os

    if key is None:
        os.environ.pop("HOPEFX_MASTER_KEY", None)
    else:
        os.environ["HOPEFX_MASTER_KEY"] = key
    km = KeyManager(key_store_path=str(tmp_path / "keys"))
    km.initialize(require_production_key=False)
    return km


# ── Environment detection and the production guard ─────────────────────────


def test_production_is_detected_from_app_env(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    assert is_production_environment() is True


def test_production_is_also_detected_from_hopefx_env(monkeypatch):
    monkeypatch.setenv("HOPEFX_ENV", "production")
    assert is_production_environment() is True


def test_development_is_not_production(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    assert is_production_environment() is False


def test_production_without_key_refuses_to_start(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("HOPEFX_MASTER_KEY", raising=False)
    with pytest.raises(SecurityError, match="HOPEFX_MASTER_KEY is not set"):
        KeyManager(key_store_path=str(tmp_path / "keys")).initialize()


def test_production_with_weak_key_refuses_to_start(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("HOPEFX_MASTER_KEY", base64.urlsafe_b64encode(b"x" * 16).decode())
    with pytest.raises(SecurityError, match="at least 32 bytes"):
        KeyManager(key_store_path=str(tmp_path / "keys")).initialize()


def test_development_without_key_uses_temporary_key_and_does_not_log_it(tmp_path, monkeypatch, caplog):
    monkeypatch.delenv("HOPEFX_MASTER_KEY", raising=False)
    with caplog.at_level(logging.WARNING):
        km = KeyManager(key_store_path=str(tmp_path / "keys"))
        km.initialize(require_production_key=False)
    token = km.encrypt("temp-secret")
    assert km.decrypt(token) == "temp-secret"
    assert "DEVELOPMENT MODE" in caplog.text
    # The temporary key was previously printed to the log. It must not be.
    assert "Key: " not in caplog.text


# ── Startup path: the registry component executes the production guard ────


def _key_manager_component():
    registry = build_component_registry(FastAPI(), {})
    comp = registry._components["key_manager"]
    return registry, comp


def test_key_manager_is_a_required_component_after_config():
    registry, comp = _key_manager_component()
    assert comp.required is True
    assert comp.deps == ["config"]
    # Compare by name: other tests reload core.startup_factories, so identity is not stable.
    assert comp.factory.__name__ == "init_key_manager"


@pytest.mark.asyncio
async def test_startup_registry_refuses_production_without_key(monkeypatch):
    """Run the registered component through ComponentRegistry.start_all."""
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("HOPEFX_MASTER_KEY", raising=False)
    _, comp = _key_manager_component()

    startup = ComponentRegistry()
    startup.register("key_manager", comp.factory, required=comp.required, deps=comp.deps)
    state = SimpleNamespace()
    with pytest.raises(RuntimeError):
        await startup.start_all(state)
    assert state.key_manager is None  # registry default for a failed component; never a usable manager


@pytest.mark.asyncio
async def test_startup_registry_attaches_key_manager_when_key_is_present(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("HOPEFX_MASTER_KEY", ROOT_KEY)
    monkeypatch.setenv("HOPEFX_KEY_STORE_PATH", str(tmp_path / "keys"))
    _, comp = _key_manager_component()

    startup = ComponentRegistry()
    startup.register("key_manager", comp.factory, required=comp.required, deps=comp.deps)
    state = SimpleNamespace()
    await startup.start_all(state)

    assert isinstance(state.key_manager, KeyManager)
    token = state.key_manager.encrypt("broker-password")
    assert state.key_manager.decrypt(token) == "broker-password"


def test_secure_config_manager_uses_the_environment_guard(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("HOPEFX_MASTER_KEY", raising=False)
    with pytest.raises(SecurityError):
        SecureConfigManager(key_store_path=str(tmp_path / "keys"))


# ── Encryption, persistence, tamper detection ──────────────────────────────


def test_encrypt_writes_v2_token_that_is_not_plaintext(tmp_path, monkeypatch):
    km = _manager(tmp_path)
    token = km.encrypt("api-secret-value")
    assert token.startswith("v2:")
    assert "api-secret-value" not in token
    payload = json.loads(base64.urlsafe_b64decode(token[3:]))
    assert payload["alg"] == "AES-256-GCM"


def test_round_trip(tmp_path):
    km = _manager(tmp_path)
    assert km.decrypt(km.encrypt("hello")) == "hello"


def test_a_fresh_manager_with_the_same_root_key_reads_old_tokens(tmp_path):
    """A restart is a new KeyManager. It must decrypt what the last run wrote."""
    token = _manager(tmp_path).encrypt("survives-restart")
    assert _manager(tmp_path).decrypt(token) == "survives-restart"


def test_a_different_root_key_cannot_read_the_token(tmp_path):
    token = _manager(tmp_path).encrypt("secret")
    other = _manager(tmp_path / "other", key=OTHER_ROOT_KEY)
    with pytest.raises(SecurityError):
        other.decrypt(token)


def test_tampered_token_is_rejected(tmp_path):
    km = _manager(tmp_path)
    token = km.encrypt("secret")
    payload = json.loads(base64.urlsafe_b64decode(token[3:]))
    ct = bytearray(base64.urlsafe_b64decode(payload["ct"]))
    ct[-5] ^= 0x01
    payload["ct"] = base64.urlsafe_b64encode(bytes(ct)).decode()
    forged = "v2:" + base64.urlsafe_b64encode(json.dumps(payload).encode()).decode()
    with pytest.raises(SecurityError):
        km.decrypt(forged)


def test_malformed_token_is_a_security_error_not_a_crash(tmp_path):
    km = _manager(tmp_path)
    with pytest.raises(SecurityError):
        km.decrypt("v2:not-base64-json!!")


def test_legacy_fernet_token_still_decrypts(tmp_path):
    """Data written before this change must stay readable."""
    km = _manager(tmp_path)
    legacy = km.get_fernet().encrypt(b"old-value").decode()
    assert not legacy.startswith("v2:")
    assert km.decrypt(legacy) == "old-value"


# ── Rotation ───────────────────────────────────────────────────────────────


def test_rotate_rewraps_every_token_under_the_new_key(tmp_path):
    km = _manager(tmp_path)
    old_tokens = [km.encrypt(v) for v in ("alpha", "beta")]
    legacy = km.get_fernet().encrypt(b"gamma").decode()

    new_tokens = km.rotate(OTHER_ROOT_KEY, [*old_tokens, legacy])

    assert [km.decrypt(t) for t in new_tokens] == ["alpha", "beta", "gamma"]
    # The old key can no longer read the re-wrapped tokens.
    old_only = _manager(tmp_path / "old", key=ROOT_KEY)
    with pytest.raises(SecurityError):
        old_only.decrypt(new_tokens[0])
    # A restart with the new root key reads them.
    assert _manager(tmp_path / "new", key=OTHER_ROOT_KEY).decrypt(new_tokens[0]) == "alpha"


def test_rotate_is_all_or_nothing(tmp_path):
    """If one token is bad, the manager keeps the old key and the old tokens work."""
    km = _manager(tmp_path)
    good = km.encrypt("keep-me")
    with pytest.raises(SecurityError):
        km.rotate(OTHER_ROOT_KEY, [good, "v2:corrupt"])
    assert km.decrypt(good) == "keep-me"


def test_rotate_rejects_a_weak_new_key(tmp_path):
    km = _manager(tmp_path)
    with pytest.raises(SecurityError):
        km.rotate(base64.urlsafe_b64encode(b"short").decode(), [])


# ── Credential store re-wrap (owner decision 4) ────────────────────────────


def test_api_credential_manager_rewrap_under_new_master(tmp_path):
    old_vault = HSMVault("software", key_store_path=str(tmp_path / "old"))
    old_vault.initialize_with_master_key(b"\x01" * 32)
    creds = APICredentialManager(old_vault)
    creds.add_credential("broker", "KEY-123", "SECRET-456")

    new_vault = HSMVault("software", key_store_path=str(tmp_path / "new"))
    new_vault.initialize_with_master_key(b"\x02" * 32)
    assert creds.rewrap_all(new_vault) == 1

    recovered = creds.get_credential("broker")
    assert recovered["api_key"] == "KEY-123"  # pragma: allowlist secret
    assert recovered["api_secret"] == "SECRET-456"  # pragma: allowlist secret
    # The old master can no longer open the re-wrapped secret.
    with pytest.raises(Exception):  # noqa: B017 - Fernet / AES-GCM tag failure
        old_vault.decrypt(creds.credentials["broker"])


def test_rewrap_failure_leaves_the_store_untouched(tmp_path):
    old_vault = HSMVault("software", key_store_path=str(tmp_path / "old"))
    old_vault.initialize_with_master_key(b"\x03" * 32)
    creds = APICredentialManager(old_vault)
    creds.add_credential("broker", "K", "S")
    before = creds.credentials["broker"]

    uninitialised = HSMVault("software", key_store_path=str(tmp_path / "new"))
    with pytest.raises(RuntimeError):
        creds.rewrap_all(uninitialised)
    assert creds.credentials["broker"] is before
    assert creds.vault is old_vault


def test_initialize_with_master_key_rejects_short_keys(tmp_path):
    vault = HSMVault("software", key_store_path=str(tmp_path / "keys"))
    with pytest.raises(ValueError):
        vault.initialize_with_master_key(b"short")
