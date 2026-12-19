"""LIVE_MODE_CONFIRMED cannot be bypassed by broker names or flags."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from brokers.paper_trading import PaperTradingBroker
from execution.engine import ExecutionEngine, ExecutionRequest

pytestmark = pytest.mark.unit


class FakeLiveBroker:
    paper_trading = True


class PaperNamedLiveBroker:
    paper_trading = False


class UnreadableBrokerManager:
    @property
    def current_broker(self):
        raise RuntimeError("broker state unavailable")


def engine(broker):
    instance = ExecutionEngine(
        broker_manager=broker, risk_manager=None, kill_switch=SimpleNamespace(is_active=lambda: False)
    )
    instance._running = True
    instance._live_mode_confirmed = False
    return instance


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "broker",
    [FakeLiveBroker(), PaperNamedLiveBroker(), None, SimpleNamespace(current_broker=None), UnreadableBrokerManager()],
)
async def test_unknown_or_disguised_broker_requires_live_confirmation(broker):
    execution = engine(broker)
    result = await execution._check_pre_submission_guards(
        ExecutionRequest(symbol="XAUUSD", side="BUY", quantity=1.0), 0.0
    )
    assert result is not None
    assert "LIVE_MODE_NOT_CONFIRMED" in result.message


@pytest.mark.asyncio
async def test_actual_paper_broker_remains_allowed_without_live_confirmation(monkeypatch):
    broker = PaperTradingBroker.__new__(PaperTradingBroker)
    execution = engine(broker)

    async def no_spike(*_args):
        return None

    monkeypatch.setattr(execution, "_check_spread_spike", no_spike)
    result = await execution._check_pre_submission_guards(
        ExecutionRequest(symbol="XAUUSD", side="BUY", quantity=1.0), 0.0
    )
    assert result is None


@pytest.mark.asyncio
async def test_disguised_broker_is_blocked_before_submission(monkeypatch):
    from unittest.mock import AsyncMock

    broker = FakeLiveBroker()
    broker.place_order = AsyncMock()
    execution = engine(broker)

    async def pass_enrichment(request, _t0):
        return request

    monkeypatch.setattr(execution, "_enrich_price_from_data_layer", pass_enrichment)
    request = ExecutionRequest(symbol="XAUUSD", side="BUY", quantity=1.0)
    report = await execution.execute(request)
    assert "LIVE_MODE_NOT_CONFIRMED" in report.message
    broker.place_order.assert_not_awaited()


@pytest.mark.asyncio
async def test_explicit_live_confirmation_passes_mode_guard(monkeypatch):
    execution = engine(FakeLiveBroker())
    execution._live_mode_confirmed = True

    async def no_spike(*_args):
        return None

    monkeypatch.setattr(execution, "_check_spread_spike", no_spike)
    request = ExecutionRequest(symbol="XAUUSD", side="BUY", quantity=1.0)
    assert await execution._check_pre_submission_guards(request, 0.0) is None


@pytest.mark.asyncio
async def test_wrapper_claiming_paper_cannot_prove_where_its_place_order_goes():
    from unittest.mock import AsyncMock

    paper = PaperTradingBroker.__new__(PaperTradingBroker)
    live_submit = AsyncMock()
    wrapper = SimpleNamespace(current_broker=paper, place_order=live_submit)
    execution = engine(wrapper)
    result = await execution._check_pre_submission_guards(
        ExecutionRequest(symbol="XAUUSD", side="BUY", quantity=1.0), 0.0
    )
    assert result is not None and "LIVE_MODE_NOT_CONFIRMED" in result.message
    live_submit.assert_not_awaited()


def test_paper_subclass_cannot_get_paper_exemption_by_inheritance():
    from core.live_order_gate import is_paper_broker

    class LiveCapableSubclass(PaperTradingBroker):
        def place_order(self, *args, **kwargs):
            raise AssertionError("this override could send to a live venue")

    assert is_paper_broker(LiveCapableSubclass.__new__(LiveCapableSubclass)) is False


def test_paper_instance_with_replaced_submit_is_not_proven_paper():
    from core.live_order_gate import is_paper_broker

    paper = PaperTradingBroker.__new__(PaperTradingBroker)
    paper.place_order = lambda **kwargs: {"status": "sent_to_an_unverified_venue"}
    assert is_paper_broker(paper) is False


@pytest.mark.asyncio
async def test_live_broker_swap_after_early_guard_is_blocked_before_send(monkeypatch):
    import time
    from unittest.mock import AsyncMock

    paper = PaperTradingBroker.__new__(PaperTradingBroker)
    execution = engine(paper)
    live = FakeLiveBroker()
    live.place_order = AsyncMock()
    execution._broker = live
    report = await execution._submit_to_broker(
        ExecutionRequest(symbol="XAUUSD", side="BUY", quantity=1.0), time.monotonic()
    )
    assert report.status.value == "blocked"
    assert "LIVE_MODE_NOT_CONFIRMED" in report.message
    live.place_order.assert_not_awaited()


@pytest.mark.asyncio
async def test_checked_paper_target_stays_bound_across_breaker_await(monkeypatch):
    import time
    from unittest.mock import AsyncMock

    import resilience.service_circuit_breakers as breakers
    from brokers.base import OrderStatus

    sent = []

    async def paper_submit(self, **kwargs):
        sent.append(kwargs)
        return SimpleNamespace(status=OrderStatus.PENDING, id="paper-order", filled_quantity=0, average_price=None)

    monkeypatch.setattr(PaperTradingBroker, "place_order", paper_submit)
    paper = PaperTradingBroker({})
    execution = engine(paper)
    live = FakeLiveBroker()
    live.place_order = AsyncMock()

    async def rebind_then_call(fn):
        execution._broker = live
        return await fn()

    monkeypatch.setattr(breakers.broker_breaker, "call", rebind_then_call)
    report = await execution._submit_to_broker(
        ExecutionRequest(symbol="XAUUSD", side="BUY", quantity=1.0), time.monotonic()
    )
    assert report.status.value == "submitted"
    assert len(sent) == 1
    live.place_order.assert_not_awaited()


@pytest.mark.asyncio
async def test_paper_method_replacement_after_check_does_not_redirect_send(monkeypatch):
    import time
    from unittest.mock import AsyncMock

    import resilience.service_circuit_breakers as breakers
    from brokers.base import OrderStatus

    sent = []

    def paper_submit(self, **kwargs):
        sent.append(kwargs)
        return SimpleNamespace(status=OrderStatus.PENDING, id="paper-order", filled_quantity=0, average_price=None)

    monkeypatch.setattr(PaperTradingBroker, "place_order", paper_submit)
    paper = PaperTradingBroker({})
    execution = engine(paper)
    live_submit = AsyncMock()

    async def replace_then_call(fn):
        paper.place_order = live_submit
        return await fn()

    monkeypatch.setattr(breakers.broker_breaker, "call", replace_then_call)
    report = await execution._submit_to_broker(
        ExecutionRequest(symbol="XAUUSD", side="BUY", quantity=1.0), time.monotonic()
    )
    assert report.status.value == "submitted"
    assert len(sent) == 1
    live_submit.assert_not_awaited()


@pytest.mark.asyncio
async def test_pre_send_refusal_is_journaled_not_an_unknown_broker_outcome(monkeypatch):
    import time
    from unittest.mock import AsyncMock, Mock

    paper = PaperTradingBroker.__new__(PaperTradingBroker)
    execution = engine(paper)
    live = FakeLiveBroker()
    live.place_order = AsyncMock()
    execution._broker = live
    journal = SimpleNamespace(mark_intent=Mock())
    monkeypatch.setattr(execution, "_journal", lambda: journal)
    monkeypatch.setattr(execution, "_write_ahead_intent", AsyncMock(return_value=None))
    failure = AsyncMock()
    execution._circuit_breaker.record_failure = failure
    request = ExecutionRequest(symbol="XAUUSD", side="BUY", quantity=1.0)
    report = await execution._submit_and_process(request, time.monotonic())
    assert report.status.value == "blocked"
    journal.mark_intent.assert_called_once_with(request.request_id, "blocked")
    live.place_order.assert_not_awaited()
    failure.assert_not_awaited()
    assert getattr(execution, "_submission_unknown", None) is None
