"""Paid vendor dispatch must reserve once across workers and settle every attempt."""

from __future__ import annotations

import threading
from types import SimpleNamespace

import pytest

from ai.gateway import budget
from ai.gateway.client import BudgetExceeded, GatewayClient, ModelRequest, ProviderError

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def clean_budget(monkeypatch):
    budget.reset_for_testing()
    monkeypatch.setenv("APP_ENV", "production")
    yield
    budget.reset_for_testing()


@pytest.fixture
def shared_store():
    fakeredis = pytest.importorskip("fakeredis")
    from ai.gateway.budget_store import RedisBudgetStore

    store = RedisBudgetStore(fakeredis.FakeStrictRedis())
    budget.set_store(store)
    budget.set_limits(per_operator_usd=1, global_usd=1)
    return store


def test_deployed_paid_call_refuses_before_vendor_without_shared_store(monkeypatch):
    from ai.gateway import chain

    monkeypatch.setattr("ai.gateway.client.resolve_chain", lambda role: (chain.ChainLeg("openai", "gpt-5.5"),))
    called = []
    provider = SimpleNamespace(complete=lambda **kw: called.append(kw))
    with pytest.raises(BudgetExceeded, match="shared AI budget store"):
        GatewayClient({"openai": provider}).call_sync(ModelRequest(prompt="Gold outlook"), operator="owner")
    assert called == []


def test_atomic_reservations_admit_only_one_worker(shared_store, monkeypatch):
    budget.set_limits(per_operator_usd=0.3, global_usd=0.3)
    monkeypatch.setattr(budget, "velocity_limits", lambda: (0.3, 0.3))
    barrier = threading.Barrier(2)
    outcomes = []

    def worker():
        barrier.wait()
        try:
            outcomes.append(budget.reserve("owner", 0.2))
        except ValueError:
            outcomes.append(None)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sum(bool(token) for token in outcomes) == 1


def test_settlement_is_idempotent_and_restores_unused_headroom(shared_store):
    budget.set_limits(per_operator_usd=1, global_usd=1)
    reservation = budget.reserve("owner", 0.2)
    assert reservation is not None
    with pytest.raises(ValueError, match="velocity"):
        budget.reserve("owner", 0.1)
    budget.settle(reservation, "owner", 0.01)
    budget.settle(reservation, "owner", 0.01)
    assert budget.spent("owner") == pytest.approx(0.01)
    assert budget.recent_calls("owner") == 1


def test_paid_fallback_accounts_for_unknown_first_vendor_bill(shared_store, monkeypatch):
    from ai.gateway import chain

    monkeypatch.setattr(
        "ai.gateway.client.resolve_chain",
        lambda role: (chain.ChainLeg("openai", "gpt-5.5"), chain.ChainLeg("google", "gemini-3.5-flash")),
    )

    def broken(**kwargs):
        raise ProviderError("timeout", provider="openai")

    winner = SimpleNamespace(complete=lambda **kwargs: SimpleNamespace(text="Ready", cost_usd=0.01))
    response = GatewayClient({"openai": SimpleNamespace(complete=broken), "google": winner}).call_sync(
        ModelRequest(prompt="Gold outlook", estimated_usd=0.02), operator="owner"
    )
    assert response.text == "Ready"
    assert budget.spent("owner") >= 0.03
    assert budget.recent_calls("owner") == 2


def test_redis_outage_denies_before_dispatch(shared_store, monkeypatch):
    monkeypatch.setattr(shared_store, "reserve", lambda *args: (_ for _ in ()).throw(ConnectionError("gone")))
    with pytest.raises(RuntimeError, match="shared AI budget store"):
        budget.reserve("owner", 0.1)


def test_paid_stream_cancellation_settles_the_hold(shared_store, monkeypatch):
    from ai.gateway import chain

    monkeypatch.setattr("ai.gateway.client.resolve_chain", lambda role: (chain.ChainLeg("openai", "gpt-5.5"),))
    provider = SimpleNamespace(
        supports_streaming=True,
        stream=lambda **kw: iter((SimpleNamespace(text="Gold is rising.", tokens_in=0, tokens_out=0),)),
    )
    stream = GatewayClient({"openai": provider}).stream_sync(
        ModelRequest(prompt="Gold outlook", estimated_usd=0.02), operator="owner"
    )
    assert next(stream)
    stream.close()
    assert budget.spent("owner") >= 0.02
    assert budget.recent_calls("owner") == 1


def test_paid_embedding_reserves_before_vendor_call(shared_store, monkeypatch):
    from ai.gateway import chain

    monkeypatch.setattr(
        "ai.gateway.client.resolve_chain", lambda role: (chain.ChainLeg("openai", "text-embedding-3-large"),)
    )
    calls = []

    def embed(**kw):
        calls.append(kw)
        return SimpleNamespace(vectors=[[1.0]], cost_usd=0.01, tokens_in=50)

    result = GatewayClient({"openai": SimpleNamespace(embed=embed)}).embed_sync(["Market context"], operator="owner")
    assert result.vectors == [[1.0]]
    assert len(calls) == 1
    assert budget.spent("owner") == pytest.approx(0.01)


def test_reservation_settles_into_the_month_that_admitted_it(shared_store, monkeypatch):
    monkeypatch.setattr(budget, "_current_period", lambda: "2026-09")
    reservation = budget.reserve("owner", 0.1)
    assert reservation is not None
    monkeypatch.setattr(budget, "_current_period", lambda: "2026-10")
    budget.settle(reservation, "owner", 0.03)
    assert shared_store.get_spend("2026-09")["owner"] == pytest.approx(0.03)
    assert shared_store.get_spend("2026-10") == {}
