# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""
tests/unit/test_an_unreachable_redis_is_not_replaced_outside_development.py
==========================================================================

F-50's root remedy: the in-process substitute is a development convenience, and
outside development it is refused.

`cache/redis_client.get_sync_redis()` falls back to a **fakeredis** instance when
no real server answers. The substitute works, is empty, and dies with the
process, and a caller cannot tell it from a real store — so any reader that asks
it for a count, a latch, a flag or an absence gets a confident wrong answer.
Measured with `REDIS_URL` at a closed port: `GET /api/superadmin/alerting/fired`
answered `availability: "measured"`, `total: 0` — *no alert has ever fired* — and
a per-incident request answered `404 unknown_incident`, out of a store that had
never answered.

The remedy is not to remove the fallback (18 test files pin it) but to bound it:
`_may_substitute_redis()` is true only for `development` / `dev` / `test`. Every
other value — `production`, `staging`, or a typo — gets `None`, which is what
`get_sync_redis()`'s own docstring promises ("falls back gracefully to None when
Redis is unavailable") and what callers' `if r is None` branches were written
for. Failing closed turns a silent wrong answer into a visible failure.

`TestTheRefusalIsLoadBearing` pins the pre-remedy behaviour, and also shows the
second layer: even if the environment check regressed, the alert-history reader
still refuses to report a count out of a substitute.

These tests use a **dead port** (`127.0.0.1:6399`), not a mock: `redis.Redis`
connects lazily and the connection is refused immediately, so the failure path is
the real one and the test does not wait on a timeout.
"""

from __future__ import annotations

import types

import pytest
from fastapi import HTTPException

import cache.redis_client as redis_client
from api.superadmin import alerting
from cache.redis_client import is_redis_substitute

pytestmark = pytest.mark.unit

DEAD_REDIS = "redis://127.0.0.1:6399/0"


def _user() -> types.SimpleNamespace:
    return types.SimpleNamespace(sub="test-superadmin")


@pytest.fixture(autouse=True)
def _isolate(monkeypatch):
    """Restore the substitute caches so one test cannot leak into the next."""
    monkeypatch.setattr(redis_client, "_fakeredis_instance", None, raising=False)
    yield


def _reader_reason() -> str | None:
    """Why the alert-history reader could not read, over the current env."""
    _entries, unavailable = alerting._read_alert_history()
    return unavailable


# ── development keeps the convenience ────────────────────────────────────────


class TestDevelopmentKeepsTheSubstitute:
    @pytest.mark.parametrize("env", ["development", "dev", "test"])
    def test_a_development_environment_still_gets_the_substitute(
        self, monkeypatch, env
    ):
        monkeypatch.setenv("APP_ENV", env)
        monkeypatch.setenv("REDIS_URL", DEAD_REDIS)
        client = redis_client.get_sync_redis()
        assert client is not None
        assert is_redis_substitute(client) is True

    def test_the_default_environment_is_development(self, monkeypatch):
        # Unset APP_ENV must behave exactly as before this change: the platform's
        # own default is development (config/startup_validator.py).
        monkeypatch.delenv("APP_ENV", raising=False)
        monkeypatch.setenv("REDIS_URL", DEAD_REDIS)
        assert redis_client._may_substitute_redis() is True

    def test_a_substituted_store_in_development_is_still_named_as_such(
        self, monkeypatch
    ):
        # The inner guard from WP-12 is unchanged: in development the reader still
        # reports *why* rather than a count, it just says "substitute" not
        # "unreachable" because in development there really is a working store.
        monkeypatch.setenv("APP_ENV", "development")
        monkeypatch.setenv("REDIS_URL", DEAD_REDIS)
        assert _reader_reason() == "redis_substitute_not_connected"


# ── everywhere else fails closed ─────────────────────────────────────────────


class TestEverywhereElseRefusesIt:
    @pytest.mark.parametrize("env", ["production", "staging", "prod", "productionn"])
    def test_a_non_development_environment_gets_no_client(self, monkeypatch, env):
        monkeypatch.setenv("APP_ENV", env)
        monkeypatch.setenv("REDIS_URL", DEAD_REDIS)
        assert redis_client.get_sync_redis() is None

    def test_the_refusal_is_stated_as_a_dependency_failure(self, monkeypatch):
        monkeypatch.setenv("APP_ENV", "production")
        monkeypatch.setenv("REDIS_URL", DEAD_REDIS)
        redis_client.get_sync_redis()
        code, explanation = redis_client.redis_unavailable_reason()
        assert code == "connect_failed"
        assert "substitute is refused" in explanation

    def test_the_reader_reports_unreachable_rather_than_empty(self, monkeypatch):
        monkeypatch.setenv("APP_ENV", "production")
        monkeypatch.setenv("REDIS_URL", DEAD_REDIS)
        assert _reader_reason() == "redis_unreachable"

    def test_the_reason_separates_unconfigured_from_unreachable(self, monkeypatch):
        # Both are "no client", and they mean different things to an operator.
        monkeypatch.setenv("APP_ENV", "production")
        monkeypatch.setenv("REDIS_URL", "")
        assert _reader_reason() == "redis_not_configured"

    async def test_the_list_says_unavailable_and_measures_nothing(self, monkeypatch):
        monkeypatch.setenv("APP_ENV", "production")
        monkeypatch.setenv("REDIS_URL", DEAD_REDIS)
        payload = await alerting.get_alert_history(
            severity=None, rule_id=None, limit=100, user=_user()
        )
        assert payload["availability"] == "unavailable"
        assert payload["measurement_status"] == "unmeasured"
        assert payload["unavailable_reason"] == "redis_unreachable"
        assert payload["total_unfiltered"] is None

    async def test_an_incident_is_503_not_404(self, monkeypatch):
        monkeypatch.setenv("APP_ENV", "production")
        monkeypatch.setenv("REDIS_URL", DEAD_REDIS)
        with pytest.raises(HTTPException) as caught:
            await alerting.get_fired_incident(
                event_id="anything",
                severity=None,
                rule_id=None,
                limit=100,
                user=_user(),
            )
        assert caught.value.status_code == 503
        assert caught.value.detail["reason"] == "redis_unreachable"


class TestTheRefusalIsLoadBearing:
    """With the environment check removed, production reads an empty store.

    This is the pre-remedy behaviour on a production-configured process: the
    substitute is handed out, the reader would have had a *working* store to
    read, and the only thing standing between the operator and "0 alerts" is —
    at this point — WP-12's inner guard. Both layers are shown here, so a
    regression in either one is visible instead of silent.
    """

    def test_without_the_check_production_gets_a_substitute(self, monkeypatch):
        monkeypatch.setenv("APP_ENV", "production")
        monkeypatch.setenv("REDIS_URL", DEAD_REDIS)
        monkeypatch.setattr(redis_client, "_may_substitute_redis", lambda: True)

        client = redis_client.get_sync_redis()
        assert client is not None
        assert is_redis_substitute(client) is True

    def test_and_the_reader_still_refuses_to_take_a_count_from_it(
        self, monkeypatch
    ):
        monkeypatch.setenv("APP_ENV", "production")
        monkeypatch.setenv("REDIS_URL", DEAD_REDIS)
        monkeypatch.setattr(redis_client, "_may_substitute_redis", lambda: True)

        # Layer two holds: the substitute is named as a substitute, so the answer
        # is "unavailable", not "0".
        assert _reader_reason() == "redis_substitute_not_connected"
