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
from typing import Any

logger = logging.getLogger(__name__)

_REDIS_KEY_PREFIX = "hopefx:config:"
_REDIS_PUBSUB_CHANNEL = "hopefx:config:changed"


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

    def _redis(self) -> Any | None:
        """
        Return a synchronous Redis client, or None if unavailable.

        Injects REDIS_PASSWORD when it is not already embedded in REDIS_URL,
        matching the same logic used by EventBus and MarketDataCache so all
        components authenticate consistently.
        """
        try:
            import redis as _redis

            from cache.redis_client import redis_url_for_clients

            # F-33: one source for the URL. With none configured there is no cache to
            # build, and this store is explicitly allowed to fall back to the DB.
            url = redis_url_for_clients()
            if not url:
                logger.debug("ConfigStore: REDIS_URL is not configured — using the DB path")
                return None
            password = os.getenv("REDIS_PASSWORD", "") or None

            # Inject password into URL when not already embedded.
            # Shared helper: the inline version raised ValueError on an empty or
            # schemeless REDIS_URL instead of degrading.
            from cache.redis_client import inject_redis_password

            return _redis.from_url(  # type: ignore[attr-defined]
                inject_redis_password(url, password),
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

    def _db_session(self) -> Any | None:
        """Return a SQLAlchemy session, or None if DB unavailable."""
        try:
            from core.app_state import app_state

            if app_state and app_state.db_session_factory:
                return app_state.db_session_factory()  # pylint: disable=not-callable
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

    @staticmethod
    def _getdel_statement(dialect: str, model: Any, key: str) -> Any:
        """Build the one-statement read-and-remove for the session's dialect.

        Two shapes, because the dialects differ, and picking wrong silently
        downgrades the guarantee:

        * PostgreSQL and MySQL get ``SELECT ... FOR UPDATE`` — a row lock held
          until the transaction commits, so the second taker blocks, then reads
          nothing.
        * SQLite gets ``DELETE ... RETURNING`` (SQLite 3.35+), which is a single
          statement and therefore needs no lock mode — SQLite's own writer
          serialization is what keeps two takers apart, and returning the deleted
          value is the only way to read and remove at once there.

        Anything else returns None, and the caller degrades visibly instead of
        pretending a get-then-delete is atomic.
        """
        from sqlalchemy import delete as sa_delete
        from sqlalchemy import select as sa_select

        if dialect in {"postgresql", "mysql", "mariadb", "oracle"}:
            return sa_select(model).where(model.key == key).with_for_update()
        if dialect == "sqlite":
            return sa_delete(model).where(model.key == key).returning(model.value_json)
        return None

    def _db_getdel(self, key: str) -> tuple[bool, Any]:
        """Atomically read and remove a row: ``(handled, value)``.

        ``handled`` is True only when the database itself made the read and the
        removal one transaction. That distinction is the whole point: a caller
        spending a single-use approval token has to know whether the answer came
        from a row lock or from two statements, because on the two-statement path
        the guarantee is only as good as there being one process — which is
        exactly what ``api/nucleus.py`` asserted while running ``get()`` and
        ``delete()`` back to back.
        """
        session = self._db_session()
        if session is None:
            return False, None
        try:
            from database.models import ConfigStore as ConfigStoreModel

            bind = session.get_bind()
            dialect = bind.dialect.name if bind is not None else ""
            stmt = self._getdel_statement(dialect, ConfigStoreModel, key)
            if stmt is None:
                return False, None
            if dialect == "sqlite":
                row = session.execute(stmt).first()
                session.commit()
                return True, (json.loads(row[0]) if row is not None else None)
            record = session.execute(stmt).scalars().first()
            if record is None:
                session.commit()
                return True, None
            value = json.loads(record.value_json)
            session.delete(record)
            session.commit()
            return True, value
        except Exception as exc:
            session.rollback()
            logger.debug("ConfigStore._db_getdel(%s) failed: %s", key, exc)
            return False, None
        finally:
            session.close()

    def getdel(self, key: str) -> tuple[bool, Any]:
        """Read a key and remove it, reporting whether that was actually atomic.

        Returns ``(True, value)`` when Redis served a ``GETDEL`` — one command,
        so no second caller anywhere can observe the key as still present. That
        is the property a single-use approval token needs: two workers
        consuming the same token cannot both succeed.

        Returns ``(False, value)`` when Redis is unavailable, in which case the
        key is **left in place** and ``value`` is what ``get()`` would have
        returned. Refusing to fake it here is the point: a ``get()`` followed by
        a ``delete()`` is two statements, and a caller that receives it from a
        method named ``getdel`` will assume it was one. Callers that must still
        work on a DB-only deployment have to bring their own serialization and
        say so — which is exactly the mistake `api/nucleus.py` made while
        claiming cross-process single-use.

        The DB row is removed alongside the Redis key on the atomic path, so a
        later ``get()`` cannot warm Redis from a stale row and hand back a token
        that was already spent.
        """
        r = self._redis()
        if r is not None:
            try:
                raw = r.getdel(self._redis_key(key))
                value = json.loads(raw) if raw is not None else None
                if value is not None:
                    self._db_delete(key)
                    try:
                        r.publish(
                            _REDIS_PUBSUB_CHANNEL,
                            json.dumps({"key": key, "deleted": True}),
                        )
                    except Exception as exc:  # a cache invalidation is not worth failing the read
                        logger.debug("ConfigStore.getdel publish failed: %s", exc)
                return True, value
            except Exception as exc:
                logger.debug("ConfigStore.getdel Redis failed: %s", exc)
        # No Redis: ask the database for a row-locked read-and-remove. Only if the
        # dialect cannot do it in one statement do we fall back to a plain read,
        # and the caller is told — `False` here means "serialize yourself".
        handled, db_value = self._db_getdel(key)
        if handled:
            return True, db_value
        return False, self.get(key)


# Module-level singleton
config_store = ConfigStore()
