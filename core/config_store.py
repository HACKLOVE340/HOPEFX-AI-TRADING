# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
core/config_store.py
====================
Multi-pod-safe configuration store backed by Redis (primary) with DB fallback.

All pods read from the same Redis key on every request, so a change made on
Pod A is immediately visible to Pods B and C.  When Redis is unavailable the
store falls back to the ConfigStore DB table, which is also shared across pods.

Usage
-----
    from core.config_store import config_store

    # Read (always fresh — no in-process cache)
    settings = config_store.get("risk_settings", default={})

    # Write (publishes to Redis + persists to DB)
    config_store.set("risk_settings", {"max_risk_per_trade": 1.5}, changed_by="admin")

    # Delete
    config_store.delete("risk_settings")
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone

UTC = timezone.utc
from typing import Any, Protocol, cast

from redis_url import inject_redis_password, redis_url_with_password

logger = logging.getLogger(__name__)

_REDIS_KEY_PREFIX = "hopefx:config:"
_REDIS_PUBSUB_CHANNEL = "hopefx:config:changed"


class _RedisClient(Protocol):
    """Redis operations used by the configuration store."""

    def get(self, name: str) -> str | None: ...

    def set(self, name: str, value: str) -> bool | None: ...

    def publish(self, channel: str, message: str) -> int: ...

    def delete(self, *names: str) -> int: ...


class _RedisModule(Protocol):
    """Minimal Redis module surface needed to construct the optional client."""

    def from_url(
        self,
        url: str,
        *,
        decode_responses: bool,
        socket_timeout: int,
        socket_connect_timeout: int,
    ) -> _RedisClient: ...


class _DatabaseSession(Protocol):
    """Database session methods used by the config store."""

    def add(self, instance: object) -> None: ...

    def query(self, *entities: object) -> Any: ...

    def commit(self) -> None: ...

    def rollback(self) -> None: ...

    def close(self) -> None: ...


class ConfigStore:
    """
    Shared configuration store: Redis primary, DB fallback.

    - get()  reads from Redis; falls back to DB on Redis miss/error.
    - set()  writes to Redis AND DB atomically (best-effort Redis).
    - delete() removes from both.

    No in-process TTL cache — every read hits Redis so all pods see the
    same value immediately after a write.
    """

    # ── Redis helpers ─────────────────────────────────────────────────────────

    def _redis(self) -> _RedisClient | None:
        """
        Return a synchronous Redis client, or None if unavailable.

        Injects REDIS_PASSWORD when it is not already embedded in REDIS_URL,
        matching the same logic used by EventBus and MarketDataCache so all
        components authenticate consistently.
        """
        try:
            import redis as _redis

            redis_module = cast(_RedisModule, _redis)
            url = os.getenv("REDIS_URL", "redis://localhost:6379/0")
            password = os.getenv("REDIS_PASSWORD", "") or None

            # Inject password into URL when not already embedded.
            # Shared helper: the inline version raised ValueError on an empty or
            # schemeless REDIS_URL instead of degrading.
            url = inject_redis_password(url, password)

            return redis_module.from_url(
                redis_url_with_password(url),
                decode_responses=True,
                socket_timeout=2,
                socket_connect_timeout=2,
            )
        except Exception as exc:
            logger.debug("ConfigStore: Redis unavailable: %s", exc)
            return None

    def _redis_key(self, key: str) -> str:
        return f"{_REDIS_KEY_PREFIX}{key}"

    # ── DB helpers ────────────────────────────────────────────────────────────

    def _db_session(self) -> _DatabaseSession | None:
        """Return a SQLAlchemy session, or None if DB unavailable."""
        try:
            from core.app_state import app_state

            session_factory = app_state.db_session_factory
            if session_factory is not None:
                return cast(_DatabaseSession, session_factory())  # pylint: disable=not-callable
        except Exception as _exc:
            logger.debug("Suppressed exception: %s", _exc)
        return None

    def _db_get(self, key: str) -> Any | None:
        session = self._db_session()
        if session is None:
            return None
        try:
            from database.models import ConfigStore as ConfigStoreModel

            record = session.query(ConfigStoreModel).filter(ConfigStoreModel.key == key).first()
            if record:
                return json.loads(record.value_json)
            return None
        except Exception as exc:
            logger.debug("ConfigStore._db_get(%s) failed: %s", key, exc)
            return None
        finally:
            session.close()

    def _db_set(self, key: str, value: Any, changed_by: str = "system") -> bool:
        session = self._db_session()
        if session is None:
            return False
        try:
            from database.models import ConfigStore as ConfigStoreModel

            serialised = json.dumps(value)
            record = session.query(ConfigStoreModel).filter(ConfigStoreModel.key == key).first()
            if record:
                record.value_json = serialised
                record.changed_by = changed_by
                record.updated_at = datetime.now(UTC)
            else:
                record = ConfigStoreModel(
                    key=key,
                    value_json=serialised,
                    changed_by=changed_by,
                )
                session.add(record)
            session.commit()
            return True
        except Exception as exc:
            session.rollback()
            logger.warning("ConfigStore._db_set(%s) failed: %s", key, exc)
            return False
        finally:
            session.close()

    def _db_delete(self, key: str) -> bool:
        session = self._db_session()
        if session is None:
            return False
        try:
            from database.models import ConfigStore as ConfigStoreModel

            session.query(ConfigStoreModel).filter(ConfigStoreModel.key == key).delete()
            session.commit()
            return True
        except Exception as exc:
            session.rollback()
            logger.warning("ConfigStore._db_delete(%s) failed: %s", key, exc)
            return False
        finally:
            session.close()

    # ── Public API ────────────────────────────────────────────────────────────

    def get(self, key: str, default: Any | None = None) -> Any:
        """
        Read a config value.

        Tries Redis first (O(1), shared across pods).
        Falls back to DB on Redis miss or error.
        Returns *default* if neither source has the key.
        """
        # Try Redis
        r = self._redis()
        if r is not None:
            try:
                raw = r.get(self._redis_key(key))
                if raw is not None:
                    return json.loads(raw)
            except Exception as exc:
                logger.debug("ConfigStore.get Redis read failed: %s", exc)

        # Fall back to DB
        value = self._db_get(key)
        if value is not None:
            # Warm Redis cache from DB
            if r is not None:
                try:
                    r.set(self._redis_key(key), json.dumps(value))
                except Exception as _exc:
                    logger.debug("Suppressed exception: %s", _exc)
            return value

        return default

    def get_with_status(self, key: str) -> tuple[Any | None, bool]:
        """Read a key and say whether any store answered at all.

        `get()` returns its default for both "the store says there is no value"
        and "the store could not be read", which is fine for display and unsafe
        for a switch that must fail closed. DB first, because `set()` treats the
        DB as the source of truth; Redis second, for the case where the DB cannot
        be opened at all. `(None, False)` means nobody answered, which is not the
        same as an absent value.
        """
        session = self._db_session()
        if session is not None:
            try:
                from database.models import ConfigStore as ConfigStoreModel

                record = session.query(ConfigStoreModel).filter(ConfigStoreModel.key == key).first()
                return (None if record is None else json.loads(record.value_json)), True
            except Exception as exc:
                logger.warning("ConfigStore.get_with_status DB read failed: %s", exc)
            finally:
                session.close()

        r = self._redis()
        if r is not None:
            try:
                raw = r.get(self._redis_key(key))
                return (None if raw is None else json.loads(raw)), True
            except Exception as exc:
                logger.warning("ConfigStore.get_with_status Redis read failed: %s", exc)
        return None, False

    def read_with_status(self, key: str) -> tuple[Any | None, bool]:
        """Read an egress policy from the durable source with availability proof.

        Redis may still hold an older permission after a DB write succeeds but
        its cache update fails. Its value cannot authorize egress. The DB is
        authoritative for both a present policy and a proven missing policy;
        without it the caller must fail closed.
        """
        session = self._db_session()
        if session is None:
            return None, False
        try:
            from database.models import ConfigStore as ConfigStoreModel

            record = session.query(ConfigStoreModel).filter(ConfigStoreModel.key == key).first()
            if record is None:
                return None, True
            return json.loads(record.value_json), True
        except Exception as exc:
            logger.warning("ConfigStore.read_with_status DB read failed: %s", exc)
            return None, False
        finally:
            session.close()

    def set(self, key: str, value: Any, changed_by: str = "system") -> bool:
        """
        Write a config value to Redis and DB.

        Redis write is best-effort — DB write is the source of truth.
        Publishes a change notification to hopefx:config:changed so other
        pods can invalidate local caches if they maintain any.

        Returns True if at least the DB write succeeded.
        """
        # Write to DB first (source of truth)
        db_ok = self._db_set(key, value, changed_by=changed_by)
        if not db_ok:
            logger.error("ConfigStore.set: DB write failed for key=%s", key)
            return False

        # Write to Redis (best-effort)
        r = self._redis()
        if r is not None:
            try:
                r.set(self._redis_key(key), json.dumps(value))
                # Notify other pods
                r.publish(
                    _REDIS_PUBSUB_CHANNEL,
                    json.dumps({"key": key, "changed_by": changed_by}),
                )
            except Exception as exc:
                logger.warning("ConfigStore.set Redis write failed (DB write succeeded): %s", exc)

        logger.info("ConfigStore.set: key=%s changed_by=%s", key, changed_by)
        return True

    def delete(self, key: str) -> bool:
        """Remove a config value from Redis and DB."""
        r = self._redis()
        if r is not None:
            try:
                r.delete(self._redis_key(key))
                r.publish(
                    _REDIS_PUBSUB_CHANNEL,
                    json.dumps({"key": key, "deleted": True}),
                )
            except Exception as exc:
                logger.debug("ConfigStore.delete Redis failed: %s", exc)

        return self._db_delete(key)


# Module-level singleton
config_store = ConfigStore()
