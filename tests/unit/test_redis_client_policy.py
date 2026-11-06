"""cache/redis_client.py: the Redis connection policy and its health telemetry.

cache/redis_client.py had 43% of its statements covered. The uncovered parts
include the rules that decide whether credentials may cross the network:

- _enforce_tls: production refuses plaintext redis:// to a routable host, but
  allows it to a loopback or private destination (the shipped compose file
  depends on this); the force-TLS switches upgrade the scheme.
- is_private_redis_host: decides which destinations count as private.
- inject_redis_password: must not overwrite an embedded credential.

Each test states a rule from the code's own docstrings, so a change that
weakens the rule fails here.
"""

from __future__ import annotations

import pytest
from fakeredis import aioredis as fake_aioredis

import cache.redis_client as rc


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for name in ("APP_ENV", "IS_FORCE_TLS", "REDIS_FORCE_TLS", "REDIS_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(rc, "_tls_warning_emitted", False)
    monkeypatch.setattr(rc, "_tls_private_note_emitted", False)


# ── inject_redis_password ─────────────────────────────────────────────────


def test_password_is_injected_into_a_url_without_credentials():
    assert rc.inject_redis_password("redis://cache:6379/0", "s3cret") == "redis://:s3cret@cache:6379/0"


def test_an_embedded_credential_is_never_overwritten():
    url = "redis://user:old@cache:6379/0"  # pragma: allowlist secret
    assert rc.inject_redis_password(url, "new") == url


def test_no_password_or_no_scheme_returns_the_url_unchanged():
    assert rc.inject_redis_password("redis://cache:6379/0", None) == "redis://cache:6379/0"
    assert rc.inject_redis_password("localhost:6379", "x") == "localhost:6379"
    assert rc.inject_redis_password("", "x") == ""


# ── _parse_hosts ──────────────────────────────────────────────────────────


def test_parse_hosts_applies_the_default_port_and_trims_whitespace():
    assert rc._parse_hosts(" a:26379 , b , ,c:7000 ") == [("a", 26379), ("b", 6379), ("c", 7000)]


def test_parse_hosts_refuses_a_non_numeric_port():
    with pytest.raises(ValueError):
        rc._parse_hosts("a:notaport")


# ── is_private_redis_host ─────────────────────────────────────────────────


@pytest.mark.parametrize(
    "url",
    [
        "redis://localhost:6379/0",
        "redis://127.0.0.1:6379",
        "redis://10.0.0.5:6379",
        "redis://192.168.1.10:6379",
        "redis://redis:6379/0",  # compose service name: single label, no public DNS meaning
    ],
)
def test_loopback_private_and_service_names_are_private(url):
    assert rc.is_private_redis_host(url) is True


@pytest.mark.parametrize(
    "url",
    [
        "redis://cache.example.com:6379",
        "redis://8.8.8.8:6379",
        "redis://",
    ],
)
def test_routable_hosts_are_not_private(url):
    assert rc.is_private_redis_host(url) is False


# ── _enforce_tls ──────────────────────────────────────────────────────────


def test_production_refuses_plaintext_to_a_routable_host(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(RuntimeError, match="TLS required in production"):
        rc._enforce_tls("redis://cache.example.com:6379/0")


def test_production_allows_plaintext_to_a_private_destination(monkeypatch):
    """The shipped docker-compose stack is exactly this case."""
    monkeypatch.setenv("APP_ENV", "production")
    assert rc._enforce_tls("redis://redis:6379/0") == "redis://redis:6379/0"
    assert rc._enforce_tls("redis://10.1.2.3:6379/0") == "redis://10.1.2.3:6379/0"


def test_production_accepts_rediss_for_a_routable_host(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    assert rc._enforce_tls("rediss://cache.example.com:6380/0") == "rediss://cache.example.com:6380/0"


def test_force_tls_upgrades_the_scheme_before_the_production_check(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("REDIS_FORCE_TLS", "true")
    assert rc._enforce_tls("redis://cache.example.com:6379/0") == "rediss://cache.example.com:6379/0"


def test_is_force_tls_takes_effect_even_when_the_legacy_switch_is_off(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("IS_FORCE_TLS", "true")
    monkeypatch.setenv("REDIS_FORCE_TLS", "false")
    assert rc._enforce_tls("redis://cache.example.com:6379/0").startswith("rediss://")


def test_development_allows_plaintext_with_a_warning_not_an_error(monkeypatch, caplog):
    monkeypatch.setenv("APP_ENV", "development")
    with caplog.at_level("WARNING"):
        assert rc._enforce_tls("redis://cache.example.com:6379/0") == "redis://cache.example.com:6379/0"
    assert "plaintext" in caplog.text


# ── RedisHealthTelemetry ──────────────────────────────────────────────────


def test_an_empty_telemetry_snapshot_is_all_zero():
    snap = rc.RedisHealthTelemetry().snapshot()
    assert snap["ping_p50_ms"] == 0.0
    assert snap["error_count"] == 0
    assert snap["reconnect_count"] == 0
    assert snap["last_error"] == ""


def test_telemetry_counts_errors_reconnects_and_truncates_the_message():
    t = rc.RedisHealthTelemetry()
    t.record_error(ConnectionError("x" * 500))
    t.record_error(ConnectionError("second"))
    t.record_reconnect()
    snap = t.snapshot()
    assert snap["error_count"] == 2
    assert snap["reconnect_count"] == 1
    assert snap["last_error"] == "second"
    t.record_error(ConnectionError("x" * 500))
    assert len(t.snapshot()["last_error"]) == 200


def test_ping_window_keeps_only_the_most_recent_samples():
    t = rc.RedisHealthTelemetry(window=3)
    for ms in (100.0, 1.0, 2.0, 3.0):
        t.record_ping(ms)
    # The 100 ms sample has left the window, so p99 reflects the last three only.
    assert t.snapshot()["ping_p99_ms"] == 3.0


def test_percentile_handles_the_edges():
    t = rc.RedisHealthTelemetry()
    assert t._percentile([], 50) == 0.0
    assert t._percentile([5.0], 99) == 5.0
    assert t._percentile([1.0, 2.0, 3.0, 4.0], 50) == 3.0


def test_reset_clears_counts_but_not_the_connection_clock():
    t = rc.RedisHealthTelemetry()
    t.record_ping(1.0)
    t.record_error(ConnectionError("boom"))
    t.reset()
    snap = t.snapshot()
    assert snap["error_count"] == 0
    assert snap["ping_p50_ms"] == 0.0


# ── get_health ────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_get_health_reports_no_client_rather_than_raising(monkeypatch):
    async def _none(**_kwargs):
        return None

    monkeypatch.setattr(rc, "get_redis", _none)
    health = await rc.get_health()
    assert health["connected"] is False
    assert health["error"] == "no client"


@pytest.mark.asyncio
async def test_get_health_reports_a_live_client(monkeypatch):
    client = fake_aioredis.FakeRedis(decode_responses=True)

    async def _client(**_kwargs):
        return client

    monkeypatch.setattr(rc, "get_redis", _client)
    health = await rc.get_health()
    assert health["connected"] is True
    assert health["latency_ms"] >= 0
    await client.aclose()
