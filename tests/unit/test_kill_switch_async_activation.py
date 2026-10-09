"""Async kill-switch activation must await broker cancellation without blocking the loop."""

import asyncio
from unittest.mock import Mock, patch

import pytest

from kill_switch import KillSwitch

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_async_activation_halts_immediately_and_awaits_broker(tmp_path):
    started = asyncio.Event()
    release = asyncio.Event()

    class Broker:
        name = "AsyncBroker"
        cancelled = 0

        async def cancel_all_orders(self):
            started.set()
            await release.wait()
            self.cancelled += 1
            return True

    broker = Broker()
    ks = KillSwitch(flag_file=tmp_path / "ks.flag", deactivation_token="tok")
    with (
        patch.object(ks, "_resolve_active_broker", return_value=broker),
        patch.object(ks, "_write_redis_latch"),
    ):
        task = asyncio.create_task(ks.activate_async("drawdown"))
        await asyncio.wait_for(started.wait(), timeout=1)
        assert ks.is_active()
        assert not task.done()
        assert broker.cancelled == 0
        release.set()
        assert await asyncio.wait_for(task, timeout=1) is True

    assert broker.cancelled == 1


@pytest.mark.asyncio
async def test_async_activation_reports_broker_cancel_failure_but_remains_halted(tmp_path):
    class Broker:
        name = "FailingBroker"

        async def cancel_all_orders(self):
            raise RuntimeError("venue unavailable")

    ks = KillSwitch(flag_file=tmp_path / "ks.flag", deactivation_token="tok")
    with (
        patch.object(ks, "_resolve_active_broker", return_value=Broker()),
        patch.object(ks, "_write_redis_latch"),
    ):
        assert await asyncio.wait_for(ks.activate_async("drawdown"), timeout=1) is False

    assert ks.is_active()


@pytest.mark.asyncio
async def test_async_activation_confirms_synchronous_broker_cancel(tmp_path):
    broker = Mock()
    broker.name = "SyncBroker"
    broker.cancel_all_orders.return_value = True
    ks = KillSwitch(flag_file=tmp_path / "ks.flag", deactivation_token="tok")
    with (
        patch.object(ks, "_resolve_active_broker", return_value=broker),
        patch.object(ks, "_write_redis_latch"),
    ):
        assert await asyncio.wait_for(ks.activate_async("drawdown"), timeout=1) is True

    broker.cancel_all_orders.assert_called_once_with()


@pytest.mark.asyncio
async def test_legacy_sync_activation_on_loop_logs_unconfirmed_until_cancel(tmp_path, caplog):
    cancelled = asyncio.Event()

    class Broker:
        name = "AsyncBroker"

        async def cancel_all_orders(self):
            cancelled.set()
            return True

    ks = KillSwitch(flag_file=tmp_path / "ks.flag", deactivation_token="tok")
    with (
        patch.object(ks, "_resolve_active_broker", return_value=Broker()),
        patch.object(ks, "_write_redis_latch"),
        caplog.at_level("ERROR", logger="kill_switch"),
    ):
        ks.activate("drawdown")
        assert ks.is_active() and not cancelled.is_set()
        assert "broker cancellation pending" in caplog.text
        await asyncio.wait_for(cancelled.wait(), timeout=1)
