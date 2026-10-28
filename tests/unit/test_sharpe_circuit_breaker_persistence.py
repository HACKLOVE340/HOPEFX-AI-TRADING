# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Persistence of the Sharpe circuit breaker across restarts (ml/sharpe_circuit_breaker.py).

A tripped breaker must stay tripped after a restart. The open time is stored
as wall-clock time, because a monotonic reading means nothing in another
process or after a reboot. An older record that holds a bare monotonic value
is treated as freshly opened, so it stays open for the full cooldown instead of
resetting early. The Redis client is an in-memory fake.
"""

from __future__ import annotations

import fnmatch
import json
import time

import pytest

import ml.sharpe_circuit_breaker as scb
from ml.sharpe_circuit_breaker import CircuitState, SharpeCircuitBreaker

pytestmark = pytest.mark.unit

_PREFIX = SharpeCircuitBreaker._REDIS_KEY_PREFIX


class _FakeRedis:
    def __init__(self):
        self.store: dict[str, str] = {}
        self.fail_setex = False
        self.fail_keys = False

    def setex(self, key, ttl, payload):
        if self.fail_setex:
            raise ConnectionError("redis down")
        self.store[key] = payload

    def get(self, key):
        return self.store.get(key)

    def keys(self, pattern):
        if self.fail_keys:
            raise ConnectionError("redis down")
        return [k for k in self.store if fnmatch.fnmatch(k, pattern)]


@pytest.fixture
def redis_fake():
    return _FakeRedis()


@pytest.fixture(autouse=True)
def _restore_on(monkeypatch):
    monkeypatch.setenv("SHARPE_CB_RESTORE", "1")


def _open_state(model: str, opened_seconds_ago: float) -> CircuitState:
    state = CircuitState(model_version=model)
    state.is_open = True
    state.opened_at = time.monotonic() - opened_seconds_ago
    state.trip_reason = "sharpe below floor"
    state.consecutive_bad_windows = 3
    return state


def _restarted(redis_fake) -> SharpeCircuitBreaker:
    """A new breaker process: same Redis, empty memory."""
    return SharpeCircuitBreaker(redis_client=redis_fake)


# ── a trip survives a restart ────────────────────────────────────────────────


def test_an_open_circuit_stays_open_after_a_restart(redis_fake):
    first = SharpeCircuitBreaker(redis_client=redis_fake)
    first._states["m1"] = _open_state("m1", opened_seconds_ago=0.0)
    first._persist_state(first._states["m1"])

    restarted = _restarted(redis_fake)
    assert restarted.is_open("m1") is True
    assert restarted._states["m1"].trip_reason == "sharpe below floor"
    assert restarted._states["m1"].consecutive_bad_windows == 3


def test_the_elapsed_time_of_an_open_circuit_is_kept_across_a_restart(redis_fake, monkeypatch):
    monkeypatch.setattr(scb, "RESET_AFTER_S", 600.0)
    first = SharpeCircuitBreaker(redis_client=redis_fake)
    first._states["m1"] = _open_state("m1", opened_seconds_ago=100.0)
    first._persist_state(first._states["m1"])

    restarted = _restarted(redis_fake)
    elapsed = time.monotonic() - restarted._states["m1"].opened_at
    assert elapsed == pytest.approx(100.0, abs=2.0)
    assert restarted.is_open("m1") is True  # 100 s is inside the 600 s cooldown


def test_a_circuit_open_past_its_cooldown_auto_resets_after_a_restart(redis_fake, monkeypatch):
    monkeypatch.setattr(scb, "RESET_AFTER_S", 600.0)
    first = SharpeCircuitBreaker(redis_client=redis_fake)
    first._states["m1"] = _open_state("m1", opened_seconds_ago=1000.0)
    first._persist_state(first._states["m1"])

    restarted = _restarted(redis_fake)
    assert restarted.is_open("m1") is False
    stored = json.loads(redis_fake.store[_PREFIX + "m1"])
    assert stored["is_open"] is False


def test_a_legacy_record_with_a_bare_monotonic_open_time_fails_closed(redis_fake, monkeypatch):
    # The old code stored opened_at as a monotonic reading. Read as elapsed time it
    # could look hours old and reset the breaker early. It must stay open for a
    # full cooldown instead.
    monkeypatch.setattr(scb, "RESET_AFTER_S", 600.0)
    redis_fake.store[_PREFIX + "legacy"] = json.dumps(
        {
            "is_open": True,
            "opened_at": 12.0,
            "consecutive_bad_windows": 2,
            "trip_reason": "legacy trip",
            "total_trades": 40,
            "last_sharpe": -0.4,
            "pnl_window": [],
        }
    )
    restarted = _restarted(redis_fake)
    assert restarted.is_open("legacy") is True
    assert time.monotonic() - restarted._states["legacy"].opened_at < 5.0


def test_the_persisted_open_time_is_wall_clock_not_monotonic(redis_fake):
    breaker = SharpeCircuitBreaker(redis_client=redis_fake)
    breaker._states["m1"] = _open_state("m1", opened_seconds_ago=30.0)
    before = time.time()
    breaker._persist_state(breaker._states["m1"])
    stored = json.loads(redis_fake.store[_PREFIX + "m1"])
    assert "opened_at_wall" in stored
    assert stored["opened_at_wall"] == pytest.approx(before - 30.0, abs=2.0)


def test_status_reports_the_open_time_as_a_real_utc_timestamp(redis_fake):
    breaker = SharpeCircuitBreaker(redis_client=redis_fake)
    breaker._states["m1"] = _open_state("m1", opened_seconds_ago=5.0)
    opened = breaker.get_status()["m1"]["opened_at"]
    assert opened is not None
    assert opened.startswith(time.strftime("%Y-", time.gmtime()))  # not a 1970 epoch artefact


def test_a_closed_circuit_has_no_open_time_in_the_status(redis_fake):
    breaker = SharpeCircuitBreaker(redis_client=redis_fake)
    breaker._states["m1"] = CircuitState(model_version="m1")
    assert breaker.get_status()["m1"]["opened_at"] is None


def test_a_reset_is_persisted_so_the_restart_comes_back_closed(redis_fake):
    breaker = SharpeCircuitBreaker(redis_client=redis_fake)
    breaker._states["m1"] = _open_state("m1", opened_seconds_ago=1.0)
    breaker._persist_state(breaker._states["m1"])
    breaker.reset("m1")

    restarted = _restarted(redis_fake)
    assert restarted.is_open("m1") is False
    assert restarted._states["m1"].opened_at is None


# ── what is restored ─────────────────────────────────────────────────────────


def test_the_restored_pnl_window_is_bounded_to_the_window_size(redis_fake):
    redis_fake.store[_PREFIX + "m1"] = json.dumps(
        {"is_open": False, "pnl_window": [float(i) for i in range(scb.WINDOW_TRADES + 25)]}
    )
    restored = _restarted(redis_fake)._states["m1"]
    assert len(restored.pnl_window) == scb.WINDOW_TRADES
    assert restored.pnl_window[-1] == float(scb.WINDOW_TRADES + 24)


def test_one_corrupt_record_is_skipped_and_the_others_still_restore(redis_fake):
    redis_fake.store[_PREFIX + "bad"] = "{not json"
    redis_fake.store[_PREFIX + "good"] = json.dumps({"is_open": False, "total_trades": 7})
    restored = _restarted(redis_fake)
    assert "bad" not in restored._states
    assert restored._states["good"].total_trades == 7


def test_a_redis_outage_on_restore_is_logged_and_the_breaker_still_starts(redis_fake, caplog):
    redis_fake.fail_keys = True
    breaker = _restarted(redis_fake)
    assert breaker._states == {}
    assert "failed to restore state" in caplog.text


def test_a_redis_outage_on_persist_does_not_raise(redis_fake, caplog):
    breaker = SharpeCircuitBreaker(redis_client=redis_fake)
    breaker._states["m1"] = _open_state("m1", opened_seconds_ago=0.0)
    redis_fake.fail_setex = True
    breaker._persist_state(breaker._states["m1"])  # must not raise
    assert "failed to persist state" in caplog.text


def test_no_redis_means_nothing_is_persisted_or_restored():
    breaker = SharpeCircuitBreaker(redis_client=None)
    breaker._redis = None  # no client available: persistence is off
    breaker._states.clear()  # the constructor may have restored a live Redis
    breaker._states["m1"] = _open_state("m1", opened_seconds_ago=0.0)
    breaker._persist_state(breaker._states["m1"])  # no client: a no-op
    breaker._restore_all()  # no client: a no-op
    assert breaker._states.keys() == {"m1"}
