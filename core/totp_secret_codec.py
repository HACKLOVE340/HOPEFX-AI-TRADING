"""
core/totp_secret_codec.py
=============================

The single codec for TOTP secrets at rest. ``auth/service.py``, ``api/two_factor.py``
and ``api/db_store.py`` all call this module; none of them carries its own cipher.

Stored formats
--------------
``legacy``
    Fernet token keyed by ``SHA-256(CONFIG_ENCRYPTION_KEY)``. Read-only once the
    migration in ``scripts/migrate_totp_secrets_to_vault.py`` has been applied.
``v2``
    ``KeyManager`` vault envelope (``v2:`` prefix), keyed from ``HOPEFX_MASTER_KEY``.

Rules
-----
* Writes use ``v2`` only when the root key is persistent (``HOPEFX_MASTER_KEY``
  set). With the development temporary key, a ``v2`` token would be unreadable
  after a restart, so writes fall back to ``legacy`` exactly as before.
* Reads accept both formats. Plaintext is never written and never accepted.
* A missing key raises ``RuntimeError`` (refuse, do not fall back to plaintext).
  Invalid ciphertext raises ``ValueError``.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import os
from typing import Protocol

from cryptography.fernet import Fernet

logger = logging.getLogger(__name__)

V2_PREFIX = "v2:"


class _KeyManager(Protocol):
    """Narrow interface required by the TOTP secret codec."""

    is_temporary_key: bool

    def encrypt(self, data: str) -> str: ...

    def decrypt(self, token: str) -> str: ...


_active_key_manager: _KeyManager | None = None


def register_key_manager(key_manager: _KeyManager | None) -> None:
    """Attach the process ``KeyManager`` (called from ``init_key_manager``)."""
    global _active_key_manager
    _active_key_manager = key_manager


def _persistent_key_manager() -> _KeyManager | None:
    km = _active_key_manager
    if km is None or getattr(km, "is_temporary_key", True):
        return None
    return km


def legacy_fernet() -> Fernet | None:
    """Return the legacy Fernet instance, or ``None`` when the key is not configured."""
    raw = os.getenv("CONFIG_ENCRYPTION_KEY", "")
    if not raw:
        return None
    try:
        return Fernet(base64.urlsafe_b64encode(hashlib.sha256(raw.encode()).digest()))
    except Exception:
        logger.debug("totp codec: legacy key derivation failed", exc_info=True)
        return None


def is_v2(stored: str) -> bool:
    return stored.startswith(V2_PREFIX)


def encrypt_totp_secret(plain: str) -> str:
    """Encrypt a TOTP secret for storage. Refuses plaintext."""
    if not plain:
        raise ValueError("TOTP secret must not be empty")
    km = _persistent_key_manager()
    if km is not None:
        return km.encrypt(plain)
    fernet = legacy_fernet()
    if fernet is None:
        raise RuntimeError("CONFIG_ENCRYPTION_KEY is required before storing a TOTP secret; refusing plaintext storage")
    return fernet.encrypt(plain.encode()).decode()


def decrypt_totp_secret(stored: str) -> str:
    """Decrypt a stored TOTP secret in either format. Refuses plaintext."""
    if is_v2(stored):
        km = _active_key_manager
        if km is None:
            raise RuntimeError("A KeyManager is required before reading a v2 TOTP secret")
        try:
            return km.decrypt(stored)
        except Exception as exc:
            raise ValueError("Stored TOTP secret is not valid encrypted data") from exc
    fernet = legacy_fernet()
    if fernet is None:
        raise RuntimeError(
            "CONFIG_ENCRYPTION_KEY is required before reading a TOTP secret; refusing unverified plaintext"
        )
    try:
        return fernet.decrypt(stored.encode()).decode()
    except Exception as exc:
        raise ValueError("Stored TOTP secret is not valid encrypted data") from exc


__all__ = [
    "V2_PREFIX",
    "decrypt_totp_secret",
    "encrypt_totp_secret",
    "is_v2",
    "legacy_fernet",
    "register_key_manager",
]
