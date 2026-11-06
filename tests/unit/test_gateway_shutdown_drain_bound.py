"""Shutdown must not hang on an abandoned provider stream.

``close_http_clients`` waits for in-flight leases before closing the shared
transports. An unfinished stream holds its lease, so without a bound the
process could never finish shutting down. These tests inject exactly that
condition and assert the drain gives up, closes, and reports it.
"""

from __future__ import annotations

import threading

import pytest

from ai.gateway import adapters


@pytest.fixture
def fresh_pool():
    adapters._reset_http_clients_for_testing()
    yield adapters._HTTP_CLIENT_POOL
    adapters._reset_http_clients_for_testing()


def _held_lease_generator():
    with adapters._borrow_http_client(trust_environment=False):
        yield 1
        yield 2


def test_shutdown_with_abandoned_stream_returns_within_bound(fresh_pool, monkeypatch, caplog):
    monkeypatch.setattr(adapters, "_SHUTDOWN_DRAIN_TIMEOUT_S", 0.2)
    gen = _held_lease_generator()
    assert next(gen) == 1  # lease is now held by an unfinished stream

    worker = threading.Thread(target=adapters.close_http_clients, daemon=True)
    worker.start()
    worker.join(timeout=3.0)

    try:
        assert not worker.is_alive(), "shutdown blocked on an abandoned stream"
        assert "still open after" in caplog.text
        # Once shut down, new provider requests are refused, not silently served.
        with pytest.raises(RuntimeError, match="shutting down"):
            with adapters._borrow_http_client(trust_environment=False):
                pass
    finally:
        gen.close()  # releases the lease so the pool can be reset


def test_stream_close_releases_lease(fresh_pool):
    gen = _held_lease_generator()
    next(gen)
    assert fresh_pool._active_borrows == 1
    gen.close()
    assert fresh_pool._active_borrows == 0


def test_normal_shutdown_still_closes_clients(fresh_pool):
    with adapters._borrow_http_client(trust_environment=False) as client:
        assert not client.is_closed
    adapters.close_http_clients()
    assert fresh_pool._closed is True
