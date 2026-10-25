"""security/vault.py — the software HSM path, which had no tests.

`HSMVault` holds the master key every stored broker credential is encrypted
under. It had zero covered statements, which is the largest untested security
module in the tree. These tests cover the software path only: the yubikey and
cloud paths need hardware or cloud SDKs and are not reachable in CI.

What is asserted is what would hurt if it broke silently:
- a secret round-trips (so a stored credential can be read back),
- a wrong password does not decrypt it (so the password is actually the key),
- a tampered ciphertext is rejected rather than returned (integrity),
- an uninitialised vault refuses to encrypt (no plaintext fallback),
- an unknown HSM type is refused rather than silently falling back to software.
"""

from __future__ import annotations

import pytest
from cryptography.exceptions import InvalidTag
from cryptography.fernet import InvalidToken

from security.vault import APICredentialManager, HSMVault

# What a rejected ciphertext or a wrong key raises: Fernet's authentication
# failure, or AES-GCM's tag check on the wrapped data key.
REJECTED = (InvalidToken, InvalidTag)


def _vault(tmp_path, password: str = "correct horse battery staple") -> HSMVault:
    vault = HSMVault(hsm_type="software", key_store_path=str(tmp_path / "keys"))
    vault.initialize(password=password)
    return vault


def test_secret_round_trips_through_the_software_vault(tmp_path):
    vault = _vault(tmp_path)
    secret = vault.encrypt("broker-api-secret-123")
    assert secret.ciphertext != b"broker-api-secret-123"
    assert vault.decrypt(secret) == "broker-api-secret-123"


def test_a_different_password_does_not_decrypt(tmp_path):
    secret = _vault(tmp_path, "password-one").encrypt("sensitive")
    other = _vault(tmp_path / "other", "password-two")
    with pytest.raises(REJECTED):
        other.decrypt(secret)


def test_tampered_ciphertext_is_rejected_not_returned(tmp_path):
    vault = _vault(tmp_path)
    secret = vault.encrypt("do-not-alter")
    tampered = bytearray(secret.ciphertext)
    tampered[-5] ^= 0x01
    secret.ciphertext = bytes(tampered)
    with pytest.raises(REJECTED):
        vault.decrypt(secret)


def test_an_uninitialised_vault_refuses_to_encrypt(tmp_path):
    vault = HSMVault(hsm_type="software", key_store_path=str(tmp_path / "keys"))
    with pytest.raises(RuntimeError, match="not initialized"):
        vault.encrypt("anything")


def test_an_unknown_hsm_type_is_refused(tmp_path):
    vault = HSMVault(hsm_type="imaginary", key_store_path=str(tmp_path / "keys"))
    with pytest.raises(ValueError, match="Unknown hsm_type"):
        vault.initialize(password="x")


def test_without_a_password_a_random_master_key_is_saved(tmp_path):
    vault = HSMVault(hsm_type="software", key_store_path=str(tmp_path / "keys"))
    vault.initialize()
    assert vault._initialized
    assert any((tmp_path / "keys").iterdir()), "the generated master key must be persisted"


def test_api_credentials_round_trip_through_the_manager(tmp_path):
    manager = APICredentialManager(_vault(tmp_path))
    manager.add_credential("oanda", "key-abc", "secret-xyz", rotation_days=30)  # pragma: allowlist secret
    creds = manager.get_credential("oanda")
    assert creds["api_key"] == "key-abc"  # pragma: allowlist secret
    assert creds["api_secret"] == "secret-xyz"  # pragma: allowlist secret
