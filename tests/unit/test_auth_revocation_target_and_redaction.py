# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Where the revocation store dials, and what it is allowed to say about it.

`_TokenBlacklist` decides two things that matter in opposite directions. It decides *which* Redis
holds revocations - and a revoked token one pod can see and another cannot is a token that still
works, so a set-but-unusable `REDIS_URL` must be an error rather than a cue to try `localhost`.
And it decides *what reaches the logs* about that target - and a log line is how a credential
escapes a repository that never stored it.

The redaction tests are not decoration: the helper used to know only the `:password@` and
`user:pass@` grammars, so `redis://host:6379?password=...` - a form redis-py accepts and a form
managed providers emit - reached `logger.debug` and the readiness payload verbatim. Every case
asserts two halves: the secret is gone, and the host is still there. An operator told only "***"
cannot tell which of two hosts failed.
"""

from __future__ import annotations

import logging
import sys
import types

import pytest

pytestmark = pytest.mark.unit

SECRET = "sup3r-s3cret-rev0cation-pw"
MODULE = "auth.service"


class _Recorder:
    """A `redis` module stand-in that counts connections and answers as told.

    `from_url` returns `cls.__new__(cls)` rather than `cls(...)` on purpose: calling `cls(...)`
    re-enters this class's own `__init__`, so one connection counts as two and a correct "do not
    reconnect inside the back-off window" assertion looks broken.
    """

    attempts: list[dict] = []
    fail_with: Exception | None = None
    last: list[str] = []

    def __init__(self, **kwargs) -> None:
        type(self).attempts.append(kwargs)
        type(self).last.append("instance")

    @classmethod
    def from_url(cls, url, **kwargs) -> _Recorder:
        cls.attempts.append({"url": url, **kwargs})
        cls.last.append("from_url")
        return cls.__new__(cls)

    def ping(self) -> bool:
        if type(self).fail_with is not None:
            raise type(self).fail_with
        return True

    def close(self) -> None:  # pragma: no cover - teardown courtesy
        return None


@pytest.fixture
def redis_module(monkeypatch):
    """Install `_Recorder` as the `redis` module the product code imports."""
    _Recorder.attempts = []
    _Recorder.fail_with = None
    _Recorder.last = []
    fake = types.ModuleType("redis")
    fake.Redis = _Recorder
    monkeypatch.setitem(sys.modules, "redis", fake)
    return _Recorder


@pytest.fixture
def env(monkeypatch):
    """A known environment: a URL and a password are the only two ways in."""

    def configure(url=None, host=None, port=None, password=SECRET):
        for name in ("REDIS_URL", "REDIS_HOST", "REDIS_PORT", "REDIS_PASSWORD"):
            monkeypatch.delenv(name, raising=False)
        if url is not None:
            monkeypatch.setenv("REDIS_URL", url)
        if host is not None:
            monkeypatch.setenv("REDIS_HOST", host)
        if port is not None:
            monkeypatch.setenv("REDIS_PORT", str(port))
        if password is not None:
            monkeypatch.setenv("REDIS_PASSWORD", password)

    configure(url=f"redis://:{SECRET}@cache:6379/0")
    return configure


@pytest.fixture
def blacklist():
    from auth.service import _TokenBlacklist

    bl = _TokenBlacklist()
    bl._last_attempt = 0.0
    return bl


def redact(target: str) -> str:
    from auth.service import _TokenBlacklist

    return _TokenBlacklist._redacted(target)


def test_a_password_only_url_is_masked_and_the_host_survives(env):
    env(url=f"redis://:{SECRET}@cache:6379/0")
    out = redact(f"redis://:{SECRET}@cache:6379/0")
    assert SECRET not in out, "the revocation store's password reached a log line"
    assert "cache:6379" in out, "the operator has to be told which host failed"


def test_an_acl_user_url_keeps_the_user_and_hides_the_secret(env):
    env(url=f"redis://alice:{SECRET}@cache:6379/0")
    out = redact(f"redis://alice:{SECRET}@cache:6379/0")
    assert SECRET not in out
    assert out.startswith("redis://alice:***@"), out


@pytest.mark.parametrize("key", ["password", "auth", "token", "secret"])
def test_a_query_string_credential_is_masked_whatever_it_is_called(env, key):
    """The gap this test exists for.

    redis-py accepts `?password=` and `?auth=` as alternatives to `user:pass@`. The old helper
    looked only at the `@` grammar, so these arrived at `logger.debug` whole.
    """
    target = f"redis://cache:6379/?{key}={SECRET}"
    env(url=target)
    out = redact(target)
    assert SECRET not in out, f"?{key}= carried the credential into the log verbatim"
    assert f"{key}=***" in out, out
    assert "cache:6379" in out


def test_every_value_of_the_configured_password_is_replaced_by_value(env):
    """A credential with no grammar to match is still the configured secret."""
    target = f"redis://cache:6379/?db=3&pw={SECRET}"
    env(url=target)
    out = redact(target)
    assert SECRET not in out, "the configured REDIS_PASSWORD appeared under an unrecognised key"
    assert "***" in out and "cache:6379" in out, out


def test_only_the_credential_param_is_masked_in_a_longer_query(env):
    target = f"redis://cache:6379?foo=1&password={SECRET}&bar=2"
    env(url=target)
    out = redact(target)
    assert SECRET not in out
    assert "foo=1" in out and "bar=2" in out, "masking swept the neighbouring parameters away"


def test_a_param_named_like_a_credential_but_is_not_one_survives(env):
    """`?password_policy=strict` is configuration, not a secret.

    Over-masking is its own bug: the readiness payload stops being readable and a later reader
    cannot tell whether anything was ever hidden.
    """
    target = "redis://cache:6379?password_policy=strict"
    env(url=target)
    assert redact(target) == target


def test_a_target_with_no_credential_passes_through(env):
    env(url=None, host="cache", port=6379, password=None)
    assert redact("cache:6379") == "cache:6379"


def test_no_url_means_the_host_form_is_used(env, blacklist):
    env(url=None, host="cache", port=6390)
    assert blacklist._connection_target() == ("host", None)


@pytest.mark.parametrize("blank", ["", "   ", "\t"])
def test_a_blank_url_is_no_url_rather_than_a_broken_one(env, blacklist, blank):
    """Whitespace-only is "not configured", and the difference is the retry path."""
    env(url=blank)
    assert blacklist._connection_target() == ("host", None)


def test_a_configured_url_wins_and_is_what_the_client_is_dialled_with(env, blacklist, redis_module):
    env(url="redis://cache:6379/0")
    kind, url = blacklist._connection_target()
    assert kind == "url" and url
    blacklist._try_connect()
    assert redis_module.last == ["from_url"], "a URL target must not be built as host/port"
    assert url in redis_module.attempts[0]["url"]
    # The credential is already in the URL by the time redis-py sees it; passing it twice is how a
    # deployment ends up with two sources of truth about which one wins.
    assert redis_module.attempts[0]["password"] is None


def test_a_connect_failure_logs_the_redacted_target_only(env, blacklist, redis_module, monkeypatch, caplog):
    env(url=f"redis://cache:6379/?password={SECRET}")
    redis_module.fail_with = ConnectionError("connection refused")
    monkeypatch.setattr(blacklist, "_RETRY_INTERVAL_S", 0.0)
    with caplog.at_level(logging.DEBUG, logger=MODULE):
        blacklist._try_connect()
    assert blacklist._redis is None, "a failed ping must not leave a half-live client behind"
    text = "\n".join(r.getMessage() for r in caplog.records)
    assert SECRET not in text, "the debug line carried the credential"
    assert "cache:6379" in text, f"the log does not say where it failed: {text!r}"


def test_a_failure_to_resolve_the_target_still_names_the_failure(env, blacklist, monkeypatch, caplog):
    """`where` is bound before the `try`, so this is a message and not an UnboundLocalError."""
    from auth import service

    def explode():
        raise RuntimeError("the url reader itself blew up")

    monkeypatch.setattr(service._TokenBlacklist, "_connection_target", staticmethod(explode))
    monkeypatch.setattr(blacklist, "_RETRY_INTERVAL_S", 0.0)
    with caplog.at_level(logging.DEBUG, logger=MODULE):
        blacklist._try_connect()
    messages = [r.getMessage() for r in caplog.records]
    assert any("<no target resolved>" in m for m in messages), messages
    assert not any("UnboundLocalError" in m for m in messages)


def test_the_back_off_window_is_honoured_and_force_has_its_own_floor(env, blacklist, redis_module, monkeypatch):
    env(url="redis://cache:6379")
    redis_module.fail_with = ConnectionError("down")
    monkeypatch.setattr(blacklist, "_RETRY_INTERVAL_S", 300.0)
    monkeypatch.setattr(blacklist, "_FORCE_MIN_INTERVAL_S", 300.0)
    blacklist._try_connect()
    assert len(redis_module.attempts) == 1
    blacklist._try_connect()  # inside the window: no second dial
    blacklist._try_connect(force=True)  # a probe may refresh, but not faster than its own floor
    assert len(redis_module.attempts) == 1, "the back-off was bypassed"
    blacklist._last_attempt -= 400.0
    blacklist._try_connect()
    assert len(redis_module.attempts) == 2, "the window never opened again"
