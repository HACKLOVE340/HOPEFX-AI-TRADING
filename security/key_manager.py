# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
# security/key_manager.py
"""
Root-key management for application secrets.

``HOPEFX_MASTER_KEY`` is the root key. It is never used directly to encrypt.
It is stretched with HKDF-SHA256 into the vault master key, which
``security/vault.py`` (``HSMVault``) uses for AES-256-GCM envelope encryption.

Token formats
    ``v2:<urlsafe-base64 JSON envelope>``  written by ``KeyManager.encrypt``
    ``<Fernet token>``                      legacy, read-only: ``decrypt`` still accepts it
                                            so existing data can be re-wrapped with ``rotate``

Startup
    The ``key_manager`` component in ``core/startup_factories.py`` builds this
    at boot and is registered as required. When ``APP_ENV=production`` (or
    ``HOPEFX_ENV=production``) a missing or weak root key raises
    ``SecurityError`` and startup stops. Elsewhere a temporary key is used and
    a CRITICAL line is logged. Data encrypted with a temporary key cannot be
    read after a restart.

Software key store, not a hardware HSM. The root key lives in process memory.
See ``security/vault.py`` for the optional hardware backends.
"""

import base64
import hashlib
import json
import logging
import os
from collections.abc import Iterable

from cryptography.exceptions import InvalidTag
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from security.vault import EncryptedSecret, HSMVault

logger = logging.getLogger(__name__)

_TOKEN_PREFIX = "v2:"  # noqa: S105 - a format tag that marks the token version, not a credential
_HKDF_INFO = b"hopefx-key-manager/vault-master/v1"
_KEK_LABEL = "hopefx.key_manager.v2"


class SecurityError(Exception):
    """Security-related errors"""


def is_production_environment() -> bool:
    """True when ``APP_ENV`` or ``HOPEFX_ENV`` is ``production``.

    ``APP_ENV`` is what the deployment sets (``.env.production.example``, the
    Dockerfile, docker-compose), and ``init_env`` uses the same variable.
    ``HOPEFX_ENV`` is also checked, so it can only add strictness. Reading
    ``HOPEFX_ENV`` alone, as this module used to, meant the production check
    never ran in a real deployment.
    """
    return any(os.getenv(name, "").strip().lower() == "production" for name in ("APP_ENV", "HOPEFX_ENV"))


class KeyManager:
    """
    Root-key management backed by ``HOPEFX_MASTER_KEY``.

    - No hardcoded keys
    - Environment-only key loading
    - ``rotate`` re-wraps every supplied token under the new root key
    """

    def __init__(self, key_store_path: str | None = None):
        self._master_key: bytes | None = None
        self._vault: HSMVault | None = None
        self._key_id: str | None = None
        self._rotation_date: str | None = None
        self._key_store_path = key_store_path or os.getenv("HOPEFX_KEY_STORE_PATH") or "data/keys/"
        # True when initialize() fell back to a per-process key (development only).
        self.is_temporary_key: bool = False

    def initialize(self, require_production_key: bool | None = None) -> None:
        """Load the root key and attach the vault.

        ``require_production_key=None`` means "required when production". Passing
        ``False`` explicitly is only for tests and tooling.
        """
        if require_production_key is None:
            require_production_key = is_production_environment()

        key = os.getenv("HOPEFX_MASTER_KEY", "").strip()
        if not key:
            if require_production_key:
                raise SecurityError(
                    "HOPEFX_MASTER_KEY is not set and the environment is production. "
                    "The system will not start without an encryption root key."
                )
            logger.critical(
                "DEVELOPMENT MODE: HOPEFX_MASTER_KEY is not set. Using a temporary key. "
                "Anything encrypted now becomes unreadable after a restart."
            )
            self.is_temporary_key = True
            key = self._generate_temporary_key()

        self._adopt_root_key(key)
        self._rotation_date = os.getenv("HOPEFX_KEY_ROTATION_DATE")
        logger.info("KeyManager initialized with key_id: %s", self._key_id)

    def _adopt_root_key(self, key: str) -> None:
        """Validate ``key``, derive the vault master from it, and attach a vault."""
        self._validate_key_strength(key)
        root = base64.urlsafe_b64decode(key)
        master = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=_HKDF_INFO).derive(root)
        vault = HSMVault("software", key_store_path=self._key_store_path)
        vault.initialize_with_master_key(master)
        self._master_key = root
        self._vault = vault
        self._key_id = hashlib.sha256(root).hexdigest()[:16]

    def _validate_key_strength(self, key: str) -> None:
        """Ensure the root key meets the minimum size"""
        try:
            decoded = base64.urlsafe_b64decode(key)
        except Exception as e:
            raise SecurityError(f"Invalid key format: {e}") from e
        if len(decoded) < 32:
            raise SecurityError("Key must be at least 32 bytes")

    def _generate_temporary_key(self) -> str:
        """Generate a temporary key for development. The key itself is not logged."""
        key = Fernet.generate_key()
        logger.warning("TEMPORARY KEY GENERATED - NOT FOR PRODUCTION")
        logger.warning("Set HOPEFX_MASTER_KEY to a persistent value to keep data across restarts.")
        return key.decode()

    def _require_vault(self) -> HSMVault:
        if self._vault is None or self._master_key is None:
            raise SecurityError("KeyManager not initialized")
        return self._vault

    def get_fernet(self) -> Fernet:
        """Legacy Fernet instance. Used only to read pre-v2 tokens."""
        if not self._master_key:
            raise SecurityError("KeyManager not initialized")
        return Fernet(base64.urlsafe_b64encode(self._master_key))

    def encrypt(self, data: str) -> str:
        """Encrypt ``data`` with the vault envelope and return a ``v2:`` token."""
        secret = self._require_vault().encrypt(data, key_id=_KEK_LABEL)
        payload = {
            "alg": secret.algorithm,
            "kid": secret.key_id,
            "ct": base64.urlsafe_b64encode(secret.ciphertext).decode(),
            "dek": base64.urlsafe_b64encode(secret.salt).decode(),
            "iter": secret.iterations,
            "created_at": secret.created_at,
        }
        blob = base64.urlsafe_b64encode(json.dumps(payload, sort_keys=True).encode()).decode()
        return _TOKEN_PREFIX + blob

    def decrypt(self, token: str) -> str:
        """Decrypt a ``v2:`` token, or a legacy Fernet token.

        Raises ``SecurityError`` on tampering, a wrong key, or a malformed token.
        The cause is kept on ``__cause__``.
        """
        if token.startswith(_TOKEN_PREFIX):
            vault = self._require_vault()
            try:
                payload = json.loads(base64.urlsafe_b64decode(token[len(_TOKEN_PREFIX) :]))
                secret = EncryptedSecret(
                    ciphertext=base64.urlsafe_b64decode(payload["ct"]),
                    salt=base64.urlsafe_b64decode(payload["dek"]),
                    iterations=int(payload["iter"]),
                    algorithm=str(payload["alg"]),
                    key_id=str(payload["kid"]),
                    created_at=str(payload["created_at"]),
                )
                return vault.decrypt(secret)
            except (ValueError, KeyError, TypeError, InvalidToken, InvalidTag) as exc:
                raise SecurityError("Encrypted value failed authentication or is malformed") from exc

        try:
            return self.get_fernet().decrypt(token.encode()).decode()
        except InvalidToken as exc:
            raise SecurityError("Legacy encrypted value failed authentication") from exc

    def rotate(self, new_root_key: str, tokens: Iterable[str]) -> list[str]:
        """Re-wrap ``tokens`` under ``new_root_key`` and switch this manager to it.

        This is the real rotation. Every token is decrypted with the current key
        (``v2`` or legacy) and encrypted under the new one. This manager changes
        state only after all tokens succeed. A failure leaves the old key and the
        old tokens in use.

        The caller must pass every token that must survive. Any token left out
        cannot be decrypted once the old key is gone. The caller must also store
        the returned list and discard the old tokens.
        """
        staged = KeyManager(key_store_path=self._key_store_path)
        staged._adopt_root_key(new_root_key)
        rewrapped = [staged.encrypt(self.decrypt(token)) for token in tokens]

        self._master_key = staged._master_key
        self._vault = staged._vault
        self._key_id = staged._key_id
        logger.info("Root key rotated to key_id %s; re-wrapped %d token(s)", self._key_id, len(rewrapped))
        return rewrapped


class SecureConfigManager:
    """Builds the KeyManager the application uses. The startup component ``key_manager`` calls this."""

    def __init__(self, key_store_path: str | None = None):
        self.key_manager = KeyManager(key_store_path=key_store_path)
        self.key_manager.initialize()
