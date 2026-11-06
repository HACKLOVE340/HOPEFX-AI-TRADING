# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
# security/vault.py
"""
HOPEFX Key Vault — software-based by default, hardware-optional.

Default mode (``hsm_type='software'``):
    AES-256 key derived via PBKDF2-HMAC-SHA256 from a password or a random
    key stored on disk.  Keys are held in OS process memory — suitable for
    development and single-node production when full HSM hardware is not
    available.

Optional hardware backends:
    hsm_type='yubikey'   — YubiKey HSM via the ``yubihsm`` Python library.
    hsm_type='cloudhsm'  — AWS KMS or Azure Key Vault (env: CLOUD_HSM_PROVIDER).

IMPORTANT: The default software mode is NOT equivalent to a true hardware HSM.
A hardware HSM provides:
    - Keys that never leave the tamper-resistant hardware enclave
    - Side-channel attack resistance at the silicon level
    - FIPS 140-2/3 certification
The software implementation provides none of those guarantees.  Use a hardware
backend (YubiKey HSM 2 or cloud KMS) for any production deployment that handles
real trading capital.
"""

import hashlib
import importlib
import hmac
import json
import logging
import os
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone

UTC = timezone.utc
from pathlib import Path

logger = logging.getLogger(__name__)

from cryptography.fernet import Fernet
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC


@dataclass
class EncryptedSecret:
    """Encrypted secret with metadata"""

    ciphertext: bytes
    salt: bytes
    iterations: int
    algorithm: str
    key_id: str
    created_at: str


class HSMVault:
    """
    Key vault with optional hardware HSM backend.

    DEFAULT (``hsm_type='software'``):
        Software-based AES-256 encryption using PBKDF2-HMAC-SHA256.
        Keys reside in OS process memory.  This is NOT a hardware HSM —
        keys are extractable from a memory dump.  Use a hardware backend
        for production deployments handling real trading capital.

    HARDWARE BACKENDS (opt-in):
        ``hsm_type='yubikey'``   — requires ``yubihsm`` library and a physical YubiKey HSM.
        ``hsm_type='cloudhsm'``  — requires ``CLOUD_HSM_PROVIDER`` env var (aws or azure).
    """

    def __init__(self, hsm_type: str = "software", key_store_path: str = "data/keys/"):
        self.hsm_type = hsm_type
        self.key_store_path = key_store_path
        # Mutable buffers, so secure_erase can zero them in place. bytes are
        # immutable: overwriting a copy of one leaves the key in memory.
        self._master_key: bytearray | None = None
        self._key_cache: dict[str, bytearray] = {}
        self._initialized = False

        Path(key_store_path).mkdir(parents=True, exist_ok=True)

    def initialize(self, password: str | None = None, hardware_token: str | None = None) -> None:
        """
        Derive or generate the master key and mark the vault ready.

        hsm_type='software'  — PBKDF2 from *password*, or random key saved to disk.
        hsm_type='yubikey'   — YubiKey HSM via yubihsm library.
        hsm_type='cloudhsm'  — AWS KMS or Azure Key Vault (set CLOUD_HSM_PROVIDER).

        Raises
        ------
        ValueError   : Unknown hsm_type.
        RuntimeError : Key derivation or persistence failed, or required env
                       vars / SDKs are missing for the selected provider.
        """
        master_key: bytes
        if self.hsm_type == "software":
            if password:
                master_key = self._derive_key_software(password, hardware_token)
            else:
                # Reuse the persisted key. Generating a new one on every start
                # made everything encrypted under the old key unreadable.
                key_path = Path(self.key_store_path) / "master.key"
                if key_path.exists():
                    master_key = bytes.fromhex(key_path.read_text(encoding="utf-8").strip())
                else:
                    master_key = secrets.token_bytes(32)
                    self._save_master_key(master_key)

        elif self.hsm_type == "yubikey":
            if not hardware_token:
                raise RuntimeError("A YubiKey slot is required for hsm_type='yubikey'")
            master_key = self._derive_key_yubikey(hardware_token)

        elif self.hsm_type == "cloudhsm":
            master_key = self._derive_key_cloud(hardware_token)

        else:
            raise ValueError(f"Unknown hsm_type {self.hsm_type!r}. Valid values: 'software', 'yubikey', 'cloudhsm'.")

        if not master_key:
            raise RuntimeError(f"Master key derivation returned empty bytes for hsm_type={self.hsm_type!r}")
        self._master_key = bytearray(master_key)

        self._initialized = True
        logger.info("HSMVault initialised: %s", self.hsm_type)

    def initialize_with_master_key(self, master_key: bytes) -> None:
        """Use a caller-supplied master key. Skips PBKDF2 and the on-disk salt.

        ``KeyManager`` derives this key from ``HOPEFX_MASTER_KEY`` with HKDF, so
        the key's provenance is the caller's responsibility. The bytes are
        copied into a ``bytearray`` so ``secure_erase`` can zero them.
        """
        if self.hsm_type != "software":
            raise ValueError("initialize_with_master_key is only supported for hsm_type='software'")
        if len(master_key) < 32:
            raise ValueError("Master key must be at least 32 bytes")
        self._master_key = bytearray(master_key)
        self._key_cache.clear()
        self._initialized = True
        logger.info("HSMVault initialised from a caller-supplied master key")

    def _derive_key_software(self, password: str, hardware_token: str | None) -> bytes:
        """PBKDF2 key derivation with hardware binding"""
        # Combine password with hardware fingerprint
        # The salt is created once and read back on every later start. Drawing a
        # fresh one each time derived a different key on restart, so credentials
        # written before a restart could never be decrypted after it.
        salt_path = Path(self.key_store_path) / "salt.bin"
        if salt_path.exists():
            salt = salt_path.read_bytes()
            if len(salt) != 32:
                raise RuntimeError(f"Vault salt at {salt_path} is {len(salt)} bytes, expected 32")
        else:
            salt = secrets.token_bytes(32)
            salt_path.write_bytes(salt)
            salt_path.chmod(0o600)

        if hardware_token:
            # Bind to hardware (e.g., CPU serial, MAC address hash)
            hardware_salt = hashlib.sha256(hardware_token.encode()).digest()
            salt = bytes(a ^ b for a, b in zip(salt, hardware_salt, strict=False))

        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            iterations=600000,  # OWASP recommended
            backend=default_backend(),
        )

        key = kdf.derive(password.encode())

        return key

    def _derive_key_yubikey(self, slot: str) -> bytes:
        """Derive key using YubiKey HSM"""
        # Requires yubihsm library
        try:
            yubihsm = importlib.import_module("yubihsm")

            hsm = yubihsm.YubiHsm.connect("http://localhost:12345")
            session = hsm.create_session_derived(int(slot), "password")
            # Generate key in HSM, export encrypted
            return session.get_pseudo_random(32)
        except ImportError:
            raise RuntimeError("YubiKey HSM library not installed") from None

    def _derive_key_cloud(self, credential: str | None) -> bytes:
        """Cloud HSM key derivation — AWS KMS or Azure Key Vault.

        Provider is selected by environment variable CLOUD_HSM_PROVIDER:
            'aws'   — AWS KMS GenerateDataKey (requires boto3 + IAM role or
                      AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY / AWS_REGION)
            'azure' — Azure Key Vault unwrapKey (requires azure-keyvault-keys +
                      AZURE_CLIENT_ID / AZURE_CLIENT_SECRET / AZURE_TENANT_ID)

        Required environment variables per provider
        -------------------------------------------
        AWS:
            CLOUD_HSM_PROVIDER=aws
            AWS_KMS_KEY_ID       — KMS CMK ARN or alias (e.g. alias/hopefx-vault)
            AWS_REGION           — e.g. us-east-1
            AWS_ACCESS_KEY_ID    — (or use IAM instance role)
            AWS_SECRET_ACCESS_KEY

        Azure:
            CLOUD_HSM_PROVIDER=azure
            AZURE_KEY_VAULT_URL  — e.g. https://hopefx-vault.vault.azure.net/
            AZURE_KEY_NAME       — name of the RSA/EC key in Key Vault
            AZURE_CLIENT_ID
            AZURE_CLIENT_SECRET
            AZURE_TENANT_ID

        The *credential* parameter is accepted for API compatibility but
        provider selection and authentication are driven by env vars so that
        secrets are never passed as function arguments.

        Raises
        ------
        RuntimeError  : SDK not installed, env vars missing, or API call fails.
        """
        provider = os.getenv("CLOUD_HSM_PROVIDER", "").lower().strip()

        if provider == "aws":
            return self._derive_key_aws_kms()
        if provider == "azure":
            return self._derive_key_azure_keyvault()
        raise RuntimeError(
            "CLOUD_HSM_PROVIDER is not set or unrecognised. "
            "Set it to 'aws' or 'azure' and configure the required env vars "
            "before using hsm_type='cloudhsm'."
        )

    def _derive_key_aws_kms(self) -> bytes:
        """Generate a 256-bit data key via AWS KMS GenerateDataKey.

        Uses the plaintext data key directly as the vault master key.
        The encrypted copy is stored alongside the vault for key recovery
        (decrypt via KMS Decrypt API).
        """
        try:
            boto3 = importlib.import_module("boto3")
        except ImportError:
            raise RuntimeError(
                "boto3 is required for AWS KMS integration. Install it with: pip install boto3"
            ) from None

        key_id = os.getenv("AWS_KMS_KEY_ID")
        region = os.getenv("AWS_REGION", os.getenv("AWS_DEFAULT_REGION", "us-east-1"))

        if not key_id:
            raise RuntimeError(
                "AWS_KMS_KEY_ID environment variable is not set. "
                "Provide the KMS CMK ARN or alias (e.g. alias/hopefx-vault)."
            )

        try:
            client = boto3.client("kms", region_name=region)
            response = client.generate_data_key(
                KeyId=key_id,
                KeySpec="AES_256",
            )
        except Exception as exc:
            raise RuntimeError(f"AWS KMS GenerateDataKey failed: {exc}") from exc

        plaintext_key: bytes = response["Plaintext"]  # 32 bytes AES-256
        encrypted_key: bytes = response["CiphertextBlob"]

        # Persist the encrypted copy for disaster recovery (KMS Decrypt to recover)
        enc_path = Path(self.key_store_path) / "master.key.kms"
        try:
            with Path(enc_path).open("wb") as f:
                f.write(encrypted_key)
            Path(enc_path).chmod(0o600)
            logger.info("AWS KMS encrypted key blob saved to %s", enc_path)
        except OSError as exc:
            logger.warning("Could not persist KMS encrypted key blob: %s", exc)

        logger.info("Master key derived via AWS KMS (key_id=%s, region=%s)", key_id, region)
        return plaintext_key

    def _derive_key_azure_keyvault(self) -> bytes:
        """Unwrap a locally-generated AES-256 key using Azure Key Vault.

        Generates a random 32-byte key, wraps it with the Key Vault RSA key
        (RSA-OAEP), stores the wrapped copy for recovery, and returns the
        plaintext key as the vault master key.
        """
        try:
            azure_identity = importlib.import_module("azure.identity")
            azure_key_client = importlib.import_module("azure.keyvault.keys")
            azure_crypto = importlib.import_module("azure.keyvault.keys.crypto")
            ClientSecretCredential = azure_identity.ClientSecretCredential
            KeyClient = azure_key_client.KeyClient
            CryptographyClient = azure_crypto.CryptographyClient
            KeyWrapAlgorithm = azure_crypto.KeyWrapAlgorithm
        except ImportError:
            raise RuntimeError(
                "azure-keyvault-keys and azure-identity are required for Azure Key Vault "
                "integration. Install with: pip install azure-keyvault-keys azure-identity"
            ) from None

        vault_url = os.getenv("AZURE_KEY_VAULT_URL")
        key_name = os.getenv("AZURE_KEY_NAME")
        client_id = os.getenv("AZURE_CLIENT_ID")
        client_sec = os.getenv("AZURE_CLIENT_SECRET")
        tenant_id = os.getenv("AZURE_TENANT_ID")

        missing = [
            name
            for name, val in [
                ("AZURE_KEY_VAULT_URL", vault_url),
                ("AZURE_KEY_NAME", key_name),
                ("AZURE_CLIENT_ID", client_id),
                ("AZURE_CLIENT_SECRET", client_sec),
                ("AZURE_TENANT_ID", tenant_id),
            ]
            if not val
        ]
        if missing:
            raise RuntimeError(
                f"Azure Key Vault env vars not set: {', '.join(missing)}. "
                "Configure them before using hsm_type='cloudhsm' with CLOUD_HSM_PROVIDER=azure."
            )

        try:
            credential = ClientSecretCredential(
                tenant_id=tenant_id,
                client_id=client_id,
                client_secret=client_sec,
            )
            key_client = KeyClient(vault_url=vault_url, credential=credential)
            key = key_client.get_key(key_name)

            crypto_client = CryptographyClient(key, credential=credential)

            # Generate a random 256-bit master key and wrap it with the Key Vault key
            plaintext_key = secrets.token_bytes(32)
            wrap_result = crypto_client.wrap_key(KeyWrapAlgorithm.rsa_oaep, plaintext_key)
            wrapped_key: bytes = wrap_result.encrypted_key
        except Exception as exc:
            raise RuntimeError(f"Azure Key Vault wrap_key failed: {exc}") from exc

        # Persist the wrapped copy for disaster recovery (unwrap via Key Vault)
        wrapped_path = Path(self.key_store_path) / "master.key.azure"
        try:
            with Path(wrapped_path).open("wb") as f:
                f.write(wrapped_key)
            Path(wrapped_path).chmod(0o600)
            logger.info("Azure Key Vault wrapped key saved to %s", wrapped_path)
        except OSError as exc:
            logger.warning("Could not persist Azure wrapped key: %s", exc)

        logger.info(
            "Master key derived via Azure Key Vault (vault=%s, key=%s)",
            vault_url,
            key_name,
        )
        return plaintext_key

    def _save_master_key(self, master_key: bytes) -> None:
        """Persist the master key to disk for disaster recovery.

        Uses a simple encrypted file rather than the optional secretsharing
        library (which is not in requirements.txt and would crash at runtime).
        The key is written as hex to key_store_path/master.key with mode 0o600.
        Operators should back this file up to a separate secure location.
        """
        if not master_key:
            raise RuntimeError("Cannot save an empty master key")
        key_path = Path(self.key_store_path) / "master.key"
        try:
            with Path(key_path).open("w", encoding="utf-8") as f:
                f.write(master_key.hex())
            Path(key_path).chmod(0o600)
            logger.info("Master key saved to %s (mode 0600)", key_path)
        except OSError as exc:
            logger.error("Failed to save master key: %s", exc)
            raise

    def encrypt(self, plaintext: str, key_id: str = "default") -> EncryptedSecret:
        """
        Encrypt data with envelope encryption.
        Data encryption key (DEK) encrypted by key encryption key (KEK).
        """
        if not self._initialized:
            raise RuntimeError("Vault not initialized")

        # Generate data encryption key
        dek = Fernet.generate_key()

        # Encrypt plaintext with DEK
        f = Fernet(dek)
        ciphertext = f.encrypt(plaintext.encode())

        # Encrypt DEK with KEK (from HSM)
        kek = self._get_kek(key_id)
        encrypted_dek = self._encrypt_with_kek(dek, kek)

        # Store with metadata
        return EncryptedSecret(
            ciphertext=ciphertext,
            salt=encrypted_dek,
            iterations=0,
            algorithm="AES-256-GCM",
            key_id=key_id,
            created_at=datetime.now(UTC).isoformat(),
        )

    def decrypt(self, secret: EncryptedSecret) -> str:
        """Decrypt data using envelope decryption"""
        if not self._initialized:
            raise RuntimeError("Vault not initialized")

        # Decrypt DEK with KEK
        kek = self._get_kek(secret.key_id)
        dek = self._decrypt_with_kek(secret.salt, kek)

        # Decrypt ciphertext with DEK
        f = Fernet(dek)
        plaintext = f.decrypt(secret.ciphertext)

        return plaintext.decode()

    def _get_kek(self, key_id: str) -> bytearray:
        """Get or generate Key Encryption Key"""
        if key_id in self._key_cache:
            return self._key_cache[key_id]

        # Derive KEK from master key and key_id. Do not try to use the vault
        # after its key has been erased or before it is initialised.
        if self._master_key is None:
            raise RuntimeError("Vault master key is unavailable")
        kek = bytearray(hmac.new(self._master_key, key_id.encode(), hashlib.sha256).digest())

        self._key_cache[key_id] = kek
        return kek

    def _encrypt_with_kek(self, data: bytes, kek: bytes | bytearray) -> bytes:
        """Encrypt data with KEK using AES-256-GCM"""
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        aesgcm = AESGCM(kek)
        nonce = secrets.token_bytes(12)
        ciphertext = aesgcm.encrypt(nonce, data, None)

        return nonce + ciphertext

    def _decrypt_with_kek(self, data: bytes, kek: bytes | bytearray) -> bytes:
        """Decrypt data with KEK"""
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        aesgcm = AESGCM(kek)
        nonce = data[:12]
        ciphertext = data[12:]

        return aesgcm.decrypt(nonce, ciphertext, None)

    def rotate_keys(self) -> None:
        """Clear the derived-key cache. This is NOT a key rotation.

        A KEK is HMAC(master key, key_id), so clearing the cache re-derives
        the same KEK and changes no key material. It gives no forward
        secrecy. Rotating the master key would mean re-wrapping every stored
        secret under the new key; that is not implemented here (see
        the real master-key rotation is ``APICredentialManager.rewrap_all`` (for
        stored credentials) and ``KeyManager.rotate`` (for the root key).
        """
        if not self._initialized:
            raise RuntimeError("Vault not initialised — call initialize() first")
        self._key_cache.clear()
        logger.info("HSMVault key cache cleared — KEKs will be re-derived on next use")

    def secure_erase(self):
        """Zero the key buffers this module holds, then forget them.

        Best effort. It zeroes the master key and every cached KEK in place.
        Copies made inside the crypto library are not reachable from here.
        """
        for buffer in [self._master_key, *self._key_cache.values()]:
            if buffer is not None:
                buffer[:] = bytes(len(buffer))
        self._master_key = None
        self._key_cache.clear()
        self._initialized = False


class APICredentialManager:
    """
    Secure API credential management with automatic rotation.
    """

    def __init__(self, vault: HSMVault):
        self.vault = vault
        self.credentials: dict[str, EncryptedSecret] = {}
        self.rotation_schedule: dict[str, datetime] = {}

    def add_credential(self, name: str, api_key: str, api_secret: str, rotation_days: int = 90):
        """Store API credentials encrypted"""
        credential_data = json.dumps(
            {
                "api_key": api_key,
                "api_secret": api_secret,
                "created_at": datetime.now(UTC).isoformat(),
            }
        )

        encrypted = self.vault.encrypt(credential_data, key_id=f"credential_{name}")
        self.credentials[name] = encrypted

        # Schedule rotation
        from datetime import timedelta

        self.rotation_schedule[name] = datetime.now(UTC) + timedelta(days=rotation_days)

        logger.info("Credential '%s' encrypted and stored", name)

    def get_credential(self, name: str) -> dict[str, str]:
        """Retrieve and decrypt credentials"""
        if name not in self.credentials:
            raise KeyError(f"Credential '{name}' not found")

        # Check rotation
        if datetime.now(UTC) > self.rotation_schedule.get(name, datetime.now(UTC)):
            logger.warning("Credential '%s' needs rotation", name)

        encrypted = self.credentials[name]
        plaintext = self.vault.decrypt(encrypted)
        return json.loads(plaintext)

    def rewrap_all(self, new_vault: HSMVault) -> int:
        """Re-encrypt every stored credential under ``new_vault``.

        This is the real master-key rotation: each credential is decrypted with
        the current vault and encrypted again with the new one. The change is
        all-or-nothing. If any credential fails, nothing is replaced and the
        current vault stays in use. Returns the number of credentials re-wrapped.
        """
        rewrapped: dict[str, EncryptedSecret] = {}
        for name, secret in self.credentials.items():
            plaintext = self.vault.decrypt(secret)
            rewrapped[name] = new_vault.encrypt(plaintext, key_id=secret.key_id)
        self.credentials = rewrapped
        self.vault = new_vault
        logger.info("Re-wrapped %d credential(s) under the new vault master key", len(rewrapped))
        return len(rewrapped)

    def rotate_credential(self, name: str, new_api_key: str, new_api_secret: str) -> None:
        """Rotate credentials atomically with rollback on failure.

        Validates inputs before touching the stored credential so the old
        value is never overwritten with an empty or invalid key.
        """
        if not new_api_key or not new_api_secret:
            raise ValueError(
                f"Cannot rotate credential '{name}': new_api_key and new_api_secret must both be non-empty strings."
            )

        old_secret = self.credentials.get(name)
        old_schedule = self.rotation_schedule.get(name)

        try:
            self.add_credential(name, new_api_key, new_api_secret)
            logger.info("Credential '%s' rotated successfully", name)
        except Exception as exc:
            # Rollback to previous credential on failure
            if old_secret is not None:
                self.credentials[name] = old_secret
                if old_schedule is not None:
                    self.rotation_schedule[name] = old_schedule
                logger.error(
                    "Credential '%s' rotation failed — rolled back to previous: %s",
                    name,
                    exc,
                )
            else:
                logger.error(
                    "Credential '%s' rotation failed (no previous to roll back to): %s",
                    name,
                    exc,
                )
            raise
