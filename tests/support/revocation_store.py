"""In-process stand-in for the token-revocation Redis store.

The token blacklist makes two Redis calls (``setex`` and ``exists``). CI for
flow tests has no Redis, so without a store the blacklist fails closed and
every authenticated call returns 503. That is the correct production
behaviour, but it means flow tests exercise the outage path instead of login,
logout and rotation.

This double stands in for the shared store only. The fail-closed behaviour is
covered by ``tests/unit/test_token_revocation_survives_redis.py``.
"""

from __future__ import annotations

import time
from contextlib import contextmanager


class InMemoryRevocationStore:
    """Two Redis calls the token blacklist makes, honouring TTL, in process."""

    def __init__(self) -> None:
        self._expiry: dict[str, float] = {}

    def setex(self, key, ttl_seconds, _value):
        self._expiry[key] = time.monotonic() + float(ttl_seconds)

    def exists(self, key):
        expires = self._expiry.get(key)
        if expires is None:
            return 0
        if time.monotonic() >= expires:
            del self._expiry[key]
            return 0
        return 1


def install_in_memory_revocation(blacklist) -> InMemoryRevocationStore:
    """Attach a fresh in-process store to a token blacklist and return it.

    Pins ``_try_connect`` to a no-op so the blacklist never dials a real Redis.
    """
    store = InMemoryRevocationStore()
    blacklist._redis = store
    blacklist._try_connect = lambda: None
    return store


@contextmanager
def revocation_store_installed(blacklist):
    """Install an in-process store for a block, then put the blacklist back.

    Use this in fixtures whose lifetime is wider than one test, so the store
    does not leak into later tests that expect the real (fail-closed) store.
    """
    missing = object()
    saved = {name: blacklist.__dict__.get(name, missing) for name in ("_redis", "_try_connect")}
    store = install_in_memory_revocation(blacklist)
    try:
        yield store
    finally:
        for name, value in saved.items():
            if value is missing:
                blacklist.__dict__.pop(name, None)
            else:
                setattr(blacklist, name, value)
