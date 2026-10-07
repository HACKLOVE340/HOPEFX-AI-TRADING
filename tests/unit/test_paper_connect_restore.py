"""Paper broker startup must not advertise a partially restored account."""

import asyncio
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from brokers.paper_trading import PaperTradingBroker

pytestmark = pytest.mark.unit


class _BrokenStore:
    def account_lock(self):
        return nullcontext()

    def load_balance(self):
        raise OSError("read unavailable")

    def load_state_on_boot(self):
        return {"orders": [], "positions": []}


def test_connect_refuses_partial_redis_restore():
    broker = PaperTradingBroker(namespace="startup-read-error")
    broker._redis_state = _BrokenStore()

    assert asyncio.run(broker.connect()) is False
    assert broker.connected is False
    assert broker._account_restore_failed is True


def test_connect_still_works_without_redis():
    broker = PaperTradingBroker(namespace="startup-no-redis")
    broker._redis_state = None

    assert asyncio.run(broker.connect()) is True
    assert broker.connected is True


def test_multiworker_connect_refuses_without_shared_redis(monkeypatch):
    monkeypatch.setenv("API_WORKERS", "2")
    broker = PaperTradingBroker(namespace="startup-multiworker-no-redis")
    broker._redis_state = None

    assert asyncio.run(broker.connect()) is False
    assert broker.connected is False


def test_connect_refuses_unavailable_account_lock():
    broker = PaperTradingBroker(namespace="startup-lock-error")
    store = _BrokenStore()

    def unavailable():
        raise TimeoutError("paper account busy")

    store.account_lock = unavailable
    broker._redis_state = store

    assert asyncio.run(broker.connect()) is False
    assert broker.connected is False


@pytest.mark.asyncio
async def test_registry_does_not_cache_a_refused_paper_account(monkeypatch):
    from core.account_registry import AccountRegistry

    async def refused(self):
        return False

    monkeypatch.setattr(PaperTradingBroker, "connect", refused)
    registry = AccountRegistry()
    resolution = await registry.resolve("startup-user")
    assert resolution.broker is None
    assert resolution.isolated is False
    assert registry.peek("startup-user") is None


@pytest.mark.asyncio
async def test_startup_refuses_disconnected_paper_broker(monkeypatch):
    from core.startup_factories import _connect_paper_broker

    async def refused(self):
        return False

    monkeypatch.setattr(PaperTradingBroker, "connect", refused)
    with pytest.raises(RuntimeError, match="paper broker.*connect"):
        await _connect_paper_broker(
            SimpleNamespace(db_session_factory=None), "paper", "", "", lambda _: None
        )


@pytest.mark.asyncio
async def test_paper_context_manager_refuses_failed_connect(monkeypatch):
    async def refused(self):
        return False

    monkeypatch.setattr(PaperTradingBroker, "connect", refused)
    broker = PaperTradingBroker(namespace="context-refusal")
    with pytest.raises(ConnectionError, match="paper broker.*connect"):
        async with broker:
            pytest.fail("unconnected broker yielded")


def test_partial_restore_does_not_publish_model_outcomes():
    broker = PaperTradingBroker(namespace="partial-model-publication")
    broker._redis_state = _BrokenStore()
    published = []
    broker._sync_model_outcomes = lambda: published.append(True)
    broker._restore_state_from_redis()
    assert broker._account_restore_failed
    assert published == []
