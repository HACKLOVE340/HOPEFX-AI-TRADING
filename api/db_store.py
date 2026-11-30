# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
api/db_store.py
===============
Lightweight key-value persistence layer backed by the `configurations` table.

Used by journal, watchlist, and social feed to replace in-memory dicts with
DB-backed storage that survives restarts.

All operations degrade gracefully to in-memory fallback when the DB is
unavailable (dev mode, missing DB, etc.).

Session management
------------------
Each public function opens its own short-lived session via SessionLocal(),
performs the operation, and closes the session in a finally block.
The previous implementation called ctx.__enter__() on the context-manager
returned by mgr.session() but never called __exit__(), leaking a DB
connection on every call.
"""

from __future__ import annotations

import json
import logging
from contextlib import contextmanager
from typing import Any, Generator

logger = logging.getLogger(__name__)

_TOTP_SECRET_PREFIX = "2fa:secret:"  # noqa: S105 - persistence key namespace, not a credential


def _is_totp_secret_key(key: str) -> bool:
    return key.startswith(_TOTP_SECRET_PREFIX)


def _encode_value(key: str, value: Any) -> str:
    serialized = json.dumps(value)
    if not _is_totp_secret_key(key):
        return serialized
    from core.totp_secret_codec import encrypt_totp_secret

    return json.dumps(encrypt_totp_secret(serialized))


def _decode_value(key: str, serialized: str) -> Any:
    if not _is_totp_secret_key(key):
        return json.loads(serialized)
    from core.totp_secret_codec import decrypt_totp_secret

    ciphertext = json.loads(serialized)
    if not isinstance(ciphertext, str):
        raise ValueError("Stored TOTP secret is not encrypted ciphertext")
    return json.loads(decrypt_totp_secret(ciphertext))


@contextmanager
def _session_ctx() -> Generator:
    """Yield a SQLAlchemy Session and guarantee it is closed on exit.

    Yields None when the DB is unavailable so callers can guard with::

        with _session_ctx() as session:
            if session is None:
                return default_value
            ...
    """
    session = None
    try:
        from database.connection import SessionLocal

        session = SessionLocal()
        yield session
    except Exception as exc:  # pylint: disable=broad-exception-caught
        logger.debug("db_store: could not obtain DB session: %s", exc)
        yield None
    finally:
        if session is not None:
            import contextlib

            with contextlib.suppress(Exception):
                session.close()


def db_get(key: str) -> Any | None:
    """Retrieve a JSON-decoded value from the configurations table.

    Returns None on miss or error.
    """
    try:
        from database.models import Configuration

        with _session_ctx() as session:
            if session is None:
                return None
            record = session.query(Configuration).filter_by(config_key=key).first()
            if record and record.config_value:
                return _decode_value(key, record.config_value)
    except Exception as exc:  # pylint: disable=broad-exception-caught
        if _is_totp_secret_key(key):
            # A legacy plaintext row, or ciphertext under a lost key, made the
            # account look as if it had no second factor, and only DEBUG said
            # why (owner decision 2026-11-30). Neither the key, which names the
            # user, nor the value is logged.
            logger.warning(
                "db_get: a stored 2FA secret could not be decoded (%s); it is treated as absent. "
                "See scripts/migrate_totp_secrets_to_vault.py",
                type(exc).__name__,
            )
        else:
            logger.debug("db_get failed: %s", type(exc).__name__)
    return None


def db_set(key: str, value: Any, changed_by: str = "system") -> bool:
    """Persist a JSON-serialisable value to the configurations table.

    Returns True on success, False on failure.
    """
    try:
        from database.models import Configuration

        with _session_ctx() as session:
            if session is None:
                return False

            serialised = _encode_value(key, value)
            existing = session.query(Configuration).filter_by(config_key=key).first()
            if existing:
                existing.config_value = serialised
                existing.changed_by = changed_by
            else:
                record = Configuration(
                    environment="production",
                    config_key=key,
                    config_value=serialised,
                    changed_by=changed_by,
                    change_reason="api_db_store",
                )
                session.add(record)
            session.commit()
            return True
    except Exception as exc:  # pylint: disable=broad-exception-caught
        logger.debug("db_set failed: %s", type(exc).__name__)
        return False


def db_set_or_refuse(key: str, value, *, what: str, changed_by: str = "system") -> None:
    """Write a money- or security-bearing record, or refuse to claim it happened.

    `db_set` cannot raise — it catches everything and reports failure by returning
    `False`. A caller that ignores that return value is not "best effort", it is
    reporting success on a write that never landed, and for these keys the record *is*
    the entitlement: a subscription row, a KYC submission, a copy-trading allocation.

    Two rules keep the helper honest:

    * Callers whose write genuinely is best effort — the leaderboard snapshot, a feed
      opt-in flag, a denormalised index — must keep calling `db_set` and ignoring `False`.
      Turning those into 503s trades a working page for a stale number nobody acts on.
    * A refusal says the write could not be recorded, not that nothing happened, because
      some callers have already written a file or issued an address by this point. The
      wording below carries that distinction; a caller that has *not* touched an external
      side effect can say more, and the crypto-order cancel route does.

    The `HTTPException` is raised rather than returned so the handler's own
    `except Exception` cannot swallow it into a success body.
    """
    # Imported here rather than at module scope so the store stays importable from
    # scripts and `core/` without pulling in FastAPI; it is only needed on the refusal
    # path, which is by definition not a hot path.
    from fastapi import HTTPException

    if db_set(key, value, changed_by=changed_by):
        return
    logger.warning("db: refusing a %s update because %s could not be persisted", changed_by, key)
    raise HTTPException(
        status_code=503,
        detail=f"{what} could not be recorded, so it is not in effect. Try again shortly.",
    )


def db_delete(key: str) -> bool:
    """Delete a key from the configurations table."""
    try:
        from database.models import Configuration

        with _session_ctx() as session:
            if session is None:
                return False
            session.query(Configuration).filter_by(config_key=key).delete()
            session.commit()
            return True
    except Exception as exc:  # pylint: disable=broad-exception-caught
        logger.debug("db_delete failed: %s", type(exc).__name__)
        return False


def db_keys_prefix(prefix: str) -> list[str]:
    """Return all keys that start with the given prefix."""
    try:
        from database.models import Configuration

        with _session_ctx() as session:
            if session is None:
                return []
            records = session.query(Configuration.config_key).filter(Configuration.config_key.like(f"{prefix}%")).all()
            return [r[0] for r in records]
    except Exception as exc:  # pylint: disable=broad-exception-caught
        logger.debug("db_keys_prefix(%s) failed: %s", prefix, exc)
        return []
