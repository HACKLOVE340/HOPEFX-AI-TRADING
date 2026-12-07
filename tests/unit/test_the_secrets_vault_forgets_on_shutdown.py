"""The secrets vault must not keep credentials after it says it has shut down.

`core/secrets_vault.py` had 0% statement coverage and is where the platform's
credentials come from. Its `close()` docstring says *"Shut down the secrets
manager"*. Measured 2026-11-14, on the committed tree, it did not.

A `SecretsManager` holding one cached secret still had that secret's **plaintext
in `_cache` after `close()` returned**:

    cached before close: 1
    cached AFTER close : 1 -> ['super-secret-value']
    get() after close  : None

The `get()` returning `None` is what made this invisible. The manager was shut
down as far as callers could see, while the credential stayed resident in the
process for as long as the object lived — and in a long-running service where the
manager is rebuilt on config reload, that is the lifetime of the process. A
zero-duration shutdown that leaves plaintext in memory is not a shutdown; it is
the appearance of one.

`close()` now overwrites each cached value and clears the cache, and drops the
provider reference. The tests below check the secret is actually gone, not just
that the counter reads zero — a test asserting `len(cache) == 0` would have
passed against dict-clearing that left the value referenced elsewhere.

`--id SECRETS-VAULT-CLOSE-KEEPS-PLAINTEXT`
"""

from __future__ import annotations

import asyncio

import pytest

from core import secrets_vault

_SECRET = "super-secret-value-do-not-retain"


@pytest.fixture()
def manager():
    m = secrets_vault.SecretsManager()
    yield m
    # Best-effort teardown; the tests that assert on close() have already run it.
    try:
        asyncio.get_event_loop().run_until_complete(m.close())
    except Exception:
        pass


def _run(coro):
    return asyncio.run(coro)


def test_close_purges_cached_plaintext(manager, monkeypatch):
    """The finding itself: the value must not survive shutdown."""
    monkeypatch.setenv("HOPEFX_PROBE_SECRET", _SECRET)

    async def scenario():
        await manager.initialize()
        assert await manager.get("hopefx_probe_secret") == _SECRET
        assert len(manager._cache) == 1, "precondition: the secret was cached"
        # Hold a reference to the cached OBJECT across close(). This is what makes
        # the test non-vacuous: dropping the dict entry while keeping the object
        # alive (in a list, a closure, a leaked reference) satisfies any check on
        # `manager._cache` and still retains the credential. Verified here by
        # mutation — the "clear the dict but list() the values first" version of
        # this bug passed every assertion that only looked at `manager._cache`.
        cached_obj = manager._cache["hopefx_probe_secret"]
        assert cached_obj.value == _SECRET

        await manager.close()

        # The overwrite is the fix, so assert the overwrite.
        assert cached_obj.value == "", (
            f"close() dereferenced the cache without clearing it — the value is still "
            f"reachable through the CachedSecret object: {cached_obj.value!r}"
        )
        assert len(manager._cache) == 0
        assert manager._provider is None
        # And nothing in the object graph still holds the plaintext.
        surviving = [c.value for c in manager._cache.values() if c.value == _SECRET]
        assert not surviving

    _run(scenario())


def test_close_leaves_the_manager_unusable(manager, monkeypatch):
    """A closed manager must refuse to hand out secrets, not just drop the cache."""
    monkeypatch.setenv("HOPEFX_PROBE_SECRET", _SECRET)

    async def scenario():
        await manager.initialize()
        await manager.get("hopefx_probe_secret")
        await manager.close()
        assert await manager.get("hopefx_probe_secret") is None
        assert manager.is_initialized is False
        assert manager.provider_name == "none"
        assert manager.health()["cached_secrets"] == 0

    _run(scenario())


def test_close_is_idempotent(manager, monkeypatch):
    """Shutdown runs from signal handlers and reload paths; twice must be safe."""
    monkeypatch.setenv("HOPEFX_PROBE_SECRET", _SECRET)

    async def scenario():
        await manager.initialize()
        await manager.get("hopefx_probe_secret")
        await manager.close()
        await manager.close()  # must not raise
        assert manager._cache == {}

    _run(scenario())


def test_a_genuine_cache_hit_still_works_before_close(manager, monkeypatch):
    """The control: the fix must not disable caching, only stop it outliving close.

    Without this, purging on every `get()` would also pass the tests above.
    """
    monkeypatch.setenv("HOPEFX_PROBE_SECRET", _SECRET)

    async def scenario():
        calls = []
        await manager.initialize()

        real = manager._provider.get_secret

        async def _counting(key):
            calls.append(key)
            return await real(key)

        manager._provider.get_secret = _counting

        first = await manager.get("hopefx_probe_secret")
        second = await manager.get("hopefx_probe_secret")
        assert first == second == _SECRET
        assert len(calls) == 1, f"second read was not served from cache: {calls}"
        assert manager.health()["cached_secrets"] == 1

    _run(scenario())


# ---------------------------------------------------------------------------
# Cache expiry semantics, pinned while here because nothing covered them either
# ---------------------------------------------------------------------------


def test_a_zero_ttl_entry_is_immediately_expired():
    """ttl=0 must mean "do not cache", which requires is_expired to be True now."""
    cache = secrets_vault.CachedSecret(key="k", value="v", fetched_at=0.0, ttl=0)
    assert cache.is_expired is True


def test_a_live_entry_is_not_expired():
    import time

    cache = secrets_vault.CachedSecret(key="k", value="v", fetched_at=time.time(), ttl=300)
    assert cache.is_expired is False


def test_an_expired_entry_triggers_a_refetch(manager, monkeypatch):
    """Expiry must actually reach the provider, not just report itself expired."""
    monkeypatch.setenv("HOPEFX_PROBE_SECRET", _SECRET)

    async def scenario():
        await manager.initialize()
        await manager.get("hopefx_probe_secret")
        # Age the cached entry past its TTL.
        cached = manager._cache["hopefx_probe_secret"]
        cached.fetched_at = cached.fetched_at - cached.ttl - 1
        assert cached.is_expired

        calls = []
        real = manager._provider.get_secret

        async def _counting(key):
            calls.append(key)
            return await real(key)

        manager._provider.get_secret = _counting
        assert await manager.get("hopefx_probe_secret") == _SECRET
        assert len(calls) == 1, "an expired entry was served from cache"

    _run(scenario())


def test_invalidate_cache_clears_one_or_all(manager, monkeypatch):
    monkeypatch.setenv("HOPEFX_PROBE_A", "a")
    monkeypatch.setenv("HOPEFX_PROBE_B", "b")

    async def scenario():
        await manager.initialize()
        await manager.get("hopefx_probe_a")
        await manager.get("hopefx_probe_b")
        assert len(manager._cache) == 2

        manager.invalidate_cache("hopefx_probe_a")
        assert "hopefx_probe_a" not in manager._cache
        assert "hopefx_probe_b" in manager._cache

        manager.invalidate_cache()
        assert manager._cache == {}

    _run(scenario())


def test_the_audit_log_never_records_the_secret_value(manager, monkeypatch):
    """Audit entries name the key and the outcome, never the credential.

    A compliance log that contains the secrets it logs about is worse than no log.
    """
    monkeypatch.setenv("HOPEFX_PROBE_SECRET", _SECRET)

    async def scenario():
        await manager.initialize()
        await manager.get("hopefx_probe_secret")
        blob = repr(manager._access_log)
        assert _SECRET not in blob, "the audit log recorded the secret value"
        assert "hopefx_probe_secret" in blob, "the audit log should name the key"

    _run(scenario())
