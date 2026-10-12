"""F-18: the direct Redis URL must carry REDIS_PASSWORD, and an unreachable Redis
must not silently become per-process state when REDIS_REQUIRED is set."""

import logging

import pytest

import cache.redis_client as rc


@pytest.fixture(autouse=True)
def _fresh_module_state(monkeypatch):
    monkeypatch.setattr(rc, "_redis_instance", None)
    monkeypatch.setattr(rc, "_sentinel_instance", None)
    monkeypatch.setattr(rc, "_connection_mode", "none")
    monkeypatch.setattr(rc, "_no_config_warned", False)
    monkeypatch.setattr(rc, "_connect_failed_warned", False)
    monkeypatch.delenv("REDIS_CLUSTER_HOSTS", raising=False)
    monkeypatch.delenv("REDIS_SENTINEL_HOSTS", raising=False)
    monkeypatch.delenv("REDIS_REQUIRED", raising=False)
    yield


def test_direct_url_receives_password(monkeypatch):
    seen = {}

    async def _try_direct(url, decode_responses, db):
        seen["url"] = url
        return object()  # a connected client

    monkeypatch.setattr(rc, "_try_direct", _try_direct)
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setenv("REDIS_PASSWORD", "s3cret-pw")

    import asyncio

    asyncio.run(rc.get_redis())
    assert "s3cret-pw" in seen["url"]
    assert seen["url"].startswith("redis://")


def test_direct_url_keeps_existing_credentials(monkeypatch):
    seen = {}

    async def _try_direct(url, decode_responses, db):
        seen["url"] = url
        return object()

    monkeypatch.setattr(rc, "_try_direct", _try_direct)
    monkeypatch.setenv("REDIS_URL", "redis://:embedded@localhost:6379/0")
    monkeypatch.setenv("REDIS_PASSWORD", "other")

    import asyncio

    asyncio.run(rc.get_redis())
    assert "embedded" in seen["url"]
    assert "other" not in seen["url"]


def _unreachable(monkeypatch):
    async def _try_direct(url, decode_responses, db):
        return None

    monkeypatch.setattr(rc, "_try_direct", _try_direct)
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")


def test_unreachable_redis_falls_back_by_default_with_critical_log(monkeypatch, caplog):
    _unreachable(monkeypatch)
    caplog.set_level(logging.CRITICAL, logger="cache.redis_client")
    import asyncio

    asyncio.run(rc.get_redis())
    assert rc._connection_mode == "fakeredis"
    assert any(r.levelno == logging.CRITICAL and "PER-PROCESS" in r.getMessage() for r in caplog.records)


def test_unreachable_redis_fails_closed_when_required(monkeypatch):
    _unreachable(monkeypatch)
    monkeypatch.setenv("REDIS_REQUIRED", "true")
    import asyncio

    with pytest.raises(RuntimeError, match="REDIS_REQUIRED"):
        asyncio.run(rc.get_redis())
