"""White-label API-key authentication: hashing, key store, rate limits, feature gates.

``whitelabel/api_auth.py`` is the door a tenant's API key walks through. A key
that authenticates to the wrong tenant or the wrong tier is a data and billing
fault, and a rate limit that does not hold is a cost fault. These tests pin the
key lifecycle, both rate-limit backends (Redis and in-process), and the feature
gate with its upgrade hint. Redis is replaced by a fake; nothing is contacted.
"""

from __future__ import annotations

import logging
from collections import defaultdict

import pytest
from fastapi import HTTPException

import whitelabel.api_auth as auth
from whitelabel.config import TIER_CONFIGS, TierName


@pytest.fixture(autouse=True)
def _clean_state(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(auth, "_key_store", {})
    monkeypatch.setattr(
        auth,
        "_mem_counters",
        defaultdict(lambda: {"min_count": 0, "min_reset": 0.0, "day_count": 0, "day_reset": 0.0}),
    )
    monkeypatch.setattr(auth, "_REDIS_AVAILABLE", False)
    monkeypatch.setattr(auth, "_redis_client", None)
    monkeypatch.setattr(auth, "_KEY_HASH_SECRET", b"unit-test-secret-" + b"x" * 16)
    yield


def _extra_feature() -> str:
    """A feature the enterprise tier has and the starter tier does not."""
    extra = TIER_CONFIGS[TierName.ENTERPRISE].allowed_features - TIER_CONFIGS[TierName.STARTER].allowed_features
    assert extra, "tier table no longer differentiates starter from enterprise"
    return sorted(extra)[0]


# ── secret loading ──────────────────────────────────────────────────────────


def test_hash_secret_prefers_the_dedicated_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WHITELABEL_KEY_HASH_SECRET", "dedicated")  # pragma: allowlist secret
    monkeypatch.setenv("CONFIG_ENCRYPTION_KEY", "shared")  # pragma: allowlist secret
    assert auth._load_key_hash_secret() == b"dedicated"  # pragma: allowlist secret


def test_hash_secret_falls_back_to_the_config_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("WHITELABEL_KEY_HASH_SECRET", raising=False)
    monkeypatch.setenv("CONFIG_ENCRYPTION_KEY", "shared")  # pragma: allowlist secret
    assert auth._load_key_hash_secret() == b"shared"  # pragma: allowlist secret


def test_hash_secret_warns_and_uses_a_dev_default_when_unset(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.delenv("WHITELABEL_KEY_HASH_SECRET", raising=False)
    monkeypatch.delenv("CONFIG_ENCRYPTION_KEY", raising=False)
    with caplog.at_level(logging.WARNING, logger="whitelabel.api_auth"):
        secret = auth._load_key_hash_secret()
    assert secret  # never empty: the module still starts in dev
    assert any("not set" in r.getMessage() for r in caplog.records)


def test_reload_picks_up_a_rotated_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WHITELABEL_KEY_HASH_SECRET", "rotated-value")  # pragma: allowlist secret
    auth._reload_key_hash_secret()
    assert auth._KEY_HASH_SECRET == b"rotated-value"  # pragma: allowlist secret


# ── key lifecycle ───────────────────────────────────────────────────────────


def test_a_key_is_stored_as_a_digest_never_in_plaintext() -> None:
    digest = auth.register_api_key("hfx_plain_key_123", "tenant-a", TierName.STARTER)
    assert "hfx_plain_key_123" not in digest
    assert len(digest) == 64  # HMAC-SHA256 hex
    assert auth._key_store[digest] == ("tenant-a", TierName.STARTER)


def test_the_digest_depends_on_the_secret() -> None:
    first = auth._hash_key("same-key")
    auth._KEY_HASH_SECRET = b"a-different-secret-entirely-here"
    assert auth._hash_key("same-key") != first


def test_revoke_reports_whether_the_key_existed() -> None:
    auth.register_api_key("hfx_k", "tenant-b", TierName.GROWTH)
    assert auth.revoke_api_key("hfx_k") is True
    assert auth.revoke_api_key("hfx_k") is False


# ── authentication ──────────────────────────────────────────────────────────


async def _verify(key):
    return await auth.verify_api_key(x_api_key=key)


def test_a_missing_key_is_refused_with_a_challenge() -> None:
    import asyncio

    with pytest.raises(HTTPException) as err:
        asyncio.run(_verify(None))
    assert err.value.status_code == 401
    assert err.value.headers == {"WWW-Authenticate": "ApiKey"}


def test_an_unknown_key_is_refused() -> None:
    import asyncio

    with pytest.raises(HTTPException) as err:
        asyncio.run(_verify("hfx_never_registered"))
    assert err.value.status_code == 401
    assert err.value.detail == "Invalid API key"


def test_a_known_key_resolves_to_its_tenant_and_tier() -> None:
    import asyncio

    auth.register_api_key("hfx_good", "tenant-c", TierName.GROWTH)
    ctx = asyncio.run(_verify("hfx_good"))
    assert ctx.tenant_id == "tenant-c"
    assert ctx.tier is TierName.GROWTH
    assert ctx.tier_config is TIER_CONFIGS[TierName.GROWTH]
    assert ctx.key_hash == auth._hash_key("hfx_good")


def test_the_per_minute_limit_refuses_the_request_that_exceeds_it() -> None:
    import asyncio

    auth.register_api_key("hfx_burst", "tenant-d", TierName.STARTER)
    limit = TIER_CONFIGS[TierName.STARTER].requests_per_minute
    for _ in range(limit):
        asyncio.run(_verify("hfx_burst"))
    with pytest.raises(HTTPException) as err:
        asyncio.run(_verify("hfx_burst"))
    assert err.value.status_code == 429
    assert err.value.detail["window"] == "minute"
    assert err.value.detail["limit"] == limit


def test_the_per_day_limit_applies_once_the_minute_window_resets(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    auth.register_api_key("hfx_daily", "tenant-e", TierName.STARTER)
    clock = {"t": 1000.0}
    monkeypatch.setattr(auth.time, "monotonic", lambda: clock["t"])
    day_limit = TIER_CONFIGS[TierName.STARTER].requests_per_day
    minute_limit = TIER_CONFIGS[TierName.STARTER].requests_per_minute
    used = 0
    while used < day_limit:
        for _ in range(min(minute_limit, day_limit - used)):
            asyncio.run(_verify("hfx_daily"))
            used += 1
        clock["t"] += 61.0  # a new minute, still the same day
    with pytest.raises(HTTPException) as err:
        asyncio.run(_verify("hfx_daily"))
    assert err.value.detail["window"] == "day"


def test_the_minute_window_resets_after_sixty_seconds(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = {"t": 0.0}
    monkeypatch.setattr(auth.time, "monotonic", lambda: clock["t"])
    cfg = TIER_CONFIGS[TierName.STARTER]
    for _ in range(cfg.requests_per_minute):
        auth._check_rate_limit_memory("k1", cfg)
    with pytest.raises(HTTPException):
        auth._check_rate_limit_memory("k1", cfg)
    clock["t"] += 60.0
    auth._check_rate_limit_memory("k1", cfg)  # admitted again


# ── Redis rate limiter, with a fake pipeline ───────────────────────────────


class _Pipe:
    """Queues commands in order and replies in order, like a real pipeline."""

    def __init__(self, counts: dict) -> None:
        self._counts = counts
        self._queue: list = []

    def incr(self, key):
        self._queue.append(("incr", key))

    def expire(self, key, seconds):
        self._queue.append(("expire", key))

    def execute(self):
        replies = []
        for op, key in self._queue:
            if op == "incr":
                self._counts[key] = self._counts.get(key, 0) + 1
                replies.append(self._counts[key])
            else:
                replies.append(True)
        return replies


class _FakeRedis:
    def __init__(self) -> None:
        self.counts: dict[str, int] = {}

    def pipeline(self):
        return _Pipe(self.counts)


def test_redis_limiter_admits_then_refuses_per_minute(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeRedis()
    monkeypatch.setattr(auth, "_redis_client", fake)
    monkeypatch.setattr(auth, "_REDIS_AVAILABLE", True)
    cfg = TIER_CONFIGS[TierName.STARTER]
    for _ in range(cfg.requests_per_minute):
        auth._check_rate_limit("hashR", cfg)
    with pytest.raises(HTTPException) as err:
        auth._check_rate_limit("hashR", cfg)
    assert err.value.detail["window"] == "minute"
    assert fake.counts["rl:min:hashR"] == cfg.requests_per_minute + 1


def test_redis_limiter_refuses_per_day_when_the_day_count_is_exceeded(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeRedis()
    cfg = TIER_CONFIGS[TierName.STARTER]
    fake.counts["rl:day:hashD"] = cfg.requests_per_day  # the day is already spent
    monkeypatch.setattr(auth, "_redis_client", fake)
    with pytest.raises(HTTPException) as err:
        auth._check_rate_limit_redis("hashD", cfg)
    assert err.value.detail["window"] == "day"


def test_redis_limiter_without_a_client_is_a_programming_error() -> None:
    with pytest.raises(RuntimeError):
        auth._check_rate_limit_redis("h", TIER_CONFIGS[TierName.STARTER])


def test_the_limiter_uses_memory_when_redis_is_not_available(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {"redis": 0, "memory": 0}
    monkeypatch.setattr(auth, "_check_rate_limit_redis", lambda *a: called.__setitem__("redis", 1))
    monkeypatch.setattr(auth, "_check_rate_limit_memory", lambda *a: called.__setitem__("memory", 1))
    auth._check_rate_limit("h", TIER_CONFIGS[TierName.STARTER])
    assert called == {"redis": 0, "memory": 1}


# ── feature gate ────────────────────────────────────────────────────────────


def test_a_tenant_without_the_feature_is_refused_with_an_upgrade_hint() -> None:
    import asyncio

    feature = _extra_feature()
    ctx = auth.TenantContext(
        tenant_id="tenant-f",
        tier=TierName.STARTER,
        tier_config=TIER_CONFIGS[TierName.STARTER],
        key_hash="h",
    )
    dep = auth.require_feature(feature)
    with pytest.raises(HTTPException) as err:
        asyncio.run(dep(tenant=ctx))
    assert err.value.status_code == 403
    assert err.value.detail["error"] == "feature_not_available"
    assert err.value.detail["feature"] == feature
    assert err.value.detail["upgrade_to"] in {"growth", "enterprise"}


def test_a_tenant_with_the_feature_passes_the_gate() -> None:
    import asyncio

    feature = _extra_feature()
    ctx = auth.TenantContext(
        tenant_id="tenant-g",
        tier=TierName.ENTERPRISE,
        tier_config=TIER_CONFIGS[TierName.ENTERPRISE],
        key_hash="h",
    )
    assert asyncio.run(auth.require_feature(feature)(tenant=ctx)) is ctx


def test_the_suggested_upgrade_is_the_cheapest_tier_that_has_the_feature() -> None:
    feature = _extra_feature()
    suggested = auth._suggest_upgrade(feature)
    assert feature in TIER_CONFIGS[TierName(suggested)].allowed_features
    if suggested == "growth":
        assert feature not in TIER_CONFIGS[TierName.STARTER].allowed_features


def test_a_feature_no_tier_has_points_at_enterprise() -> None:
    assert auth._suggest_upgrade("no_such_feature_anywhere") == TierName.ENTERPRISE.value


def test_has_feature_reads_the_tier_table() -> None:
    ctx = auth.TenantContext(
        tenant_id="t",
        tier=TierName.STARTER,
        tier_config=TIER_CONFIGS[TierName.STARTER],
        key_hash="h",
    )
    assert ctx.has_feature(next(iter(TIER_CONFIGS[TierName.STARTER].allowed_features)))
    assert not ctx.has_feature(_extra_feature())
