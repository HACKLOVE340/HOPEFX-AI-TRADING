"""The revocation store must be the Redis the deployment actually configured.

`_TokenBlacklist` built its client from `REDIS_HOST` / `REDIS_PORT` /
`REDIS_PASSWORD` and ignored `REDIS_URL` — the variable 53 modules in this
repository read, and the only place a password is ever injected
(`cache.redis_client.inject_redis_password`). On a deployment that sets
`REDIS_URL` and not `REDIS_HOST` — a managed instance, a `rediss://` endpoint, a
non-default database — the **authentication** path connected to
`localhost:6379`: a different Redis from the one every other component used, or
none at all, while the blacklist logged that it was connected.

The half that matters more than the plumbing: a URL that is set but unusable must
**fail closed**, never fall back to another address. Two pods that disagree about
which store holds revocations are two pods where a revoked token still works in
one of them.

These controls assert what the client was told to dial — the exact evidence that
was wrong before — plus the address redis-py itself parses out of it, so
"connected" cannot mean "connected somewhere else".
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit

service = pytest.importorskip("auth.service")


@pytest.fixture()
def clean_redis_env(monkeypatch):
    """No Redis configuration inherited from the ambient environment."""
    for name in ("REDIS_URL", "REDIS_HOST", "REDIS_PORT", "REDIS_PASSWORD"):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def _install_fake_redis(monkeypatch, *, url_error: Exception | None = None) -> dict:
    """Replace `redis.Redis` with a recorder. Returns what it was asked to build."""
    import redis as redis_lib

    record: dict = {"constructor_kwargs": [], "pings": 0}

    class FakeClient:
        def __init__(self, **kwargs):
            record["constructor_kwargs"].append(kwargs)

        @classmethod
        def from_url(cls, url, **kwargs):
            record["url"] = url
            record["from_url_kwargs"] = kwargs
            if url_error is not None:
                raise url_error
            # `__new__`, not `cls()`: connecting through a URL must not also
            # register as a host/port construction, or the control that the
            # host/port client is never built would read its own fake.
            return cls.__new__(cls)

        def ping(self):
            record["pings"] += 1
            return True

        def exists(self, _key):
            return 0

        def setex(self, *_args):
            return True

    monkeypatch.setattr(redis_lib, "Redis", FakeClient)
    return record


def _fresh():
    """A blacklist that has never attempted a connection."""
    instance = service._TokenBlacklist()
    instance._last_attempt = 0.0
    return instance


# ── Which address is dialled ─────────────────────────────────────────────────


def test_a_configured_redis_url_is_what_the_blacklist_opens(clean_redis_env, monkeypatch):
    """The defect, as a control: REDIS_URL set, REDIS_HOST deliberately not."""
    clean_redis_env.setenv("REDIS_URL", "redis://127.0.0.1:6399/3")
    record = _install_fake_redis(monkeypatch)

    instance = _fresh()
    instance._try_connect()

    assert record.get("url") == "redis://127.0.0.1:6399/3", (
        "the authentication path must open the deployment's REDIS_URL, not a host/port guess"
    )
    assert instance._redis is not None
    # And the address inside that URL is the one redis-py resolves — the port and
    # the database included, which the old host/port construction could not express.
    from redis.connection import parse_url

    parsed = parse_url(record["url"])
    assert (parsed["host"], parsed["port"], parsed["db"]) == ("127.0.0.1", 6399, 3)


def test_the_url_not_the_ambient_host_decides(clean_redis_env, monkeypatch):
    """A stale REDIS_HOST in the environment must not override REDIS_URL."""
    clean_redis_env.setenv("REDIS_URL", "redis://127.0.0.1:6399/3")
    clean_redis_env.setenv("REDIS_HOST", "wrong-host.example")
    clean_redis_env.setenv("REDIS_PORT", "1234")
    record = _install_fake_redis(monkeypatch)

    _fresh()._try_connect()

    assert record.get("url") == "redis://127.0.0.1:6399/3"
    assert "wrong-host.example" not in record.get("url", "")
    assert record["constructor_kwargs"] == [], "the host/port client must not be built at all"


def test_without_a_url_the_host_and_port_path_still_works(clean_redis_env, monkeypatch):
    """The fallback is not removed — a deployment that sets only host/port keeps working."""
    clean_redis_env.setenv("REDIS_HOST", "10.0.0.5")
    clean_redis_env.setenv("REDIS_PORT", "6390")
    record = _install_fake_redis(monkeypatch)

    instance = _fresh()
    instance._try_connect()

    assert record["constructor_kwargs"] and record["constructor_kwargs"][0]["host"] == "10.0.0.5"
    assert record["constructor_kwargs"][0]["port"] == 6390
    assert "url" not in record, "no URL may be invented when REDIS_URL is unset"
    assert instance._redis is not None


def test_an_empty_url_is_not_a_url(clean_redis_env, monkeypatch):
    """`REDIS_URL=""` (common in .env templates) means "not configured", not "configure me"."""
    clean_redis_env.setenv("REDIS_URL", "   ")
    clean_redis_env.setenv("REDIS_HOST", "10.0.0.7")

    kind, url = service._TokenBlacklist._connection_target()

    assert (kind, url) == ("host", None), "an empty value must fall through to the host/port path"


# ── The password ─────────────────────────────────────────────────────────────


def test_the_password_is_injected_into_a_url_that_lacks_one(clean_redis_env, monkeypatch):
    clean_redis_env.setenv("REDIS_URL", "redis://127.0.0.1:6379/0")
    clean_redis_env.setenv("REDIS_PASSWORD", "sup3rs3cret")
    record = _install_fake_redis(monkeypatch)

    _fresh()._try_connect()

    assert "sup3rs3cret" in record.get("url", ""), (
        "the one implementation (cache.redis_client.inject_redis_password) must be what adds the credential"
    )
    assert service._TokenBlacklist._connection_target()[1].startswith("redis://:"), (
        "the credential belongs in the URL, so no second place adds one"
    )


def test_a_url_that_already_carries_a_credential_is_not_rewritten(clean_redis_env, monkeypatch):
    clean_redis_env.setenv("REDIS_URL", "redis://:already@127.0.0.1:6379/0")
    clean_redis_env.setenv("REDIS_PASSWORD", "ignored")
    record = _install_fake_redis(monkeypatch)

    _fresh()._try_connect()

    assert record.get("url") == "redis://:already@127.0.0.1:6379/0"


def test_a_password_never_reaches_a_log_line(clean_redis_env):
    """`_redacted` is what the connect log and the failure log pass through."""
    clean_redis_env.setenv("REDIS_PASSWORD", "sup3rs3cret")

    assert "sup3rs3cret" not in service._TokenBlacklist._redacted("redis://:sup3rs3cret@host:6379/0")
    assert "sup3rs3cret" not in service._TokenBlacklist._redacted("redis://user:sup3rs3cret@host:6379/0")
    assert "host:6379" in service._TokenBlacklist._redacted("redis://:sup3rs3cret@host:6379/0")


# ── Fail closed ──────────────────────────────────────────────────────────────


def test_an_unusable_url_fails_closed_and_does_not_try_another_server(clean_redis_env, monkeypatch):
    """The security half: a broken REDIS_URL must not become a silent second store."""
    clean_redis_env.setenv("REDIS_URL", "http://not-a-redis.example:6379/0")
    clean_redis_env.setenv("REDIS_HOST", "localhost")  # would "connect" if we fell back
    record = _install_fake_redis(monkeypatch, url_error=ValueError("scheme http:// is not a Redis scheme"))

    instance = _fresh()
    instance._try_connect()

    assert record.get("url") == "http://not-a-redis.example:6379/0", "one attempt, at the configured address"
    assert record["constructor_kwargs"] == [], (
        "a set-but-unusable REDIS_URL must not fall back to REDIS_HOST/REDIS_PORT — that is how two pods end up "
        "with two different revocation stores"
    )
    assert instance._redis is None, "no connection may be held when the configured store is unusable"

    ready, why = instance.status()
    assert ready is False, "readiness must report the store as unusable"
    assert "unreachable" in why
