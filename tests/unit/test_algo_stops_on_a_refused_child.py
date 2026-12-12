"""A refused child stops TWAP, VWAP and Iceberg, and the stop is reported as such.

Measured on the pre-fix tree:

* A refused child returned and the loop carried on.
* TWAP and VWAP sent ``remaining_quantity`` on the last slice, so they resent
  the refused quantity.
* Iceberg's ``while remaining`` retried a refused slice forever.
* The final status was ``COMPLETED``.
* An algo with no ``broker_submit_fn`` "sent" nothing and kept going.
* ``_run_order`` caught only Timeout/Runtime/ValueError and stored no report
  on failure.

Now a refusal (an explicit broker ``rejected``, or no submit function) stops
the algo. Its status is ``partial`` when something filled and ``refused``
when nothing did, and the refused quantity is never sent again.
"""

from __future__ import annotations

import asyncio

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _fast_sleep(monkeypatch):
    real_sleep = asyncio.sleep

    async def no_wait(_delay, *a, **k):
        await real_sleep(0)

    monkeypatch.setattr("execution.algo_orders.asyncio.sleep", no_wait)


class _Submit:
    """Fills the first *fills* children, then refuses every one after."""

    def __init__(self, fills: int, refusal=None) -> None:
        self.fills = fills
        self.refusal = refusal or {"status": "rejected", "reason": "risk:refused"}
        self.calls: list[dict] = []

    async def __call__(self, **kwargs):
        self.calls.append(kwargs)
        if len(self.calls) <= self.fills:
            return {"status": "filled", "order_id": "x", "fill_price": 2000.0, "quantity": kwargs["quantity"]}
        return self.refusal


def _twap(submit, total=10.0, slices=10):
    from execution.algo_orders import TWAPOrder

    return TWAPOrder("XAUUSD", "BUY", total, duration_seconds=1.0, num_slices=slices, broker_submit_fn=submit)


def _vwap(submit, total=10.0, slices=4):
    from execution.algo_orders import VWAPOrder

    return VWAPOrder("XAUUSD", "BUY", total, duration_seconds=3600.0, num_slices=slices, broker_submit_fn=submit)


def _iceberg(submit, total=10.0, peak=2.0):
    from execution.algo_orders import IcebergOrder

    return IcebergOrder("XAUUSD", "BUY", total, peak_size=peak, refill_delay_seconds=0.0, broker_submit_fn=submit)


@pytest.mark.parametrize("build", [_twap, _vwap, _iceberg], ids=["twap", "vwap", "iceberg"])
def test_a_refusal_after_fills_stops_the_algo_partial(build):
    from execution.algo_orders import AlgoStatus

    submit = _Submit(fills=2)
    order = build(submit)

    report = asyncio.run(asyncio.wait_for(order.run(), timeout=5))

    assert len(submit.calls) == 3, "a refused child did not stop the algo"
    assert report.status is AlgoStatus.PARTIAL
    assert report.child_orders[-1].status == "rejected"
    assert report.stop_reason == "risk:refused"


@pytest.mark.parametrize("build", [_twap, _vwap, _iceberg], ids=["twap", "vwap", "iceberg"])
def test_a_first_child_refusal_is_reported_refused(build):
    from execution.algo_orders import AlgoStatus

    submit = _Submit(fills=0)
    order = build(submit)

    report = asyncio.run(asyncio.wait_for(order.run(), timeout=5))

    assert len(submit.calls) == 1
    assert report.status is AlgoStatus.REFUSED
    assert report.filled_quantity == 0.0


@pytest.mark.parametrize("build", [_twap, _vwap], ids=["twap", "vwap"])
def test_the_last_slice_never_resends_a_refused_quantity(build):
    """The last slice sent ``remaining_quantity``, refused quantity included."""
    submit = _Submit(fills=1)
    order = build(submit)

    report = asyncio.run(order.run())

    slice_qty = order.total_quantity / order.num_slices
    assert max(c["quantity"] for c in submit.calls) == pytest.approx(slice_qty)
    assert sum(c["quantity"] for c in submit.calls) <= 2 * slice_qty + 1e-9
    assert report.filled_quantity == pytest.approx(sum(child.filled_quantity for child in report.child_orders))


@pytest.mark.parametrize("build", [_twap, _vwap, _iceberg], ids=["twap", "vwap", "iceberg"])
def test_an_algo_with_no_submit_function_stops_refused(build):
    from execution.algo_orders import AlgoStatus

    order = build(None)

    report = asyncio.run(asyncio.wait_for(order.run(), timeout=5))

    assert report.status is AlgoStatus.REFUSED
    assert len(report.child_orders) == 1


def test_an_unexpected_exception_from_the_submit_fn_is_outcome_unknown():
    from execution.algo_orders import AlgoStatus

    async def boom(**kwargs):
        raise KeyError("unexpected")

    order = _iceberg(boom)

    report = asyncio.run(asyncio.wait_for(order.run(), timeout=5))

    assert report.status is AlgoStatus.ERROR
    assert len(report.child_orders) == 1
    assert report.child_orders[0].status == "error"


def test_the_manager_keeps_a_report_however_the_algo_ends(monkeypatch):
    from execution.algo_orders import AlgoOrderManager, AlgoStatus

    async def scenario():
        manager = AlgoOrderManager(broker_submit_fn=_Submit(fills=1))
        algo_id = await manager.submit_iceberg("XAUUSD", "BUY", 10.0, peak_size=2.0, refill_delay_seconds=0.0)
        await asyncio.wait_for(manager._tasks[algo_id], timeout=5)
        return manager, algo_id

    manager, algo_id = asyncio.run(scenario())

    status = manager.get_status(algo_id)
    assert status is not None
    assert status["status"] == AlgoStatus.PARTIAL.value
    assert status["filled"] == pytest.approx(2.0)


def test_the_manager_records_a_report_when_run_raises(monkeypatch):
    from execution.algo_orders import AlgoOrderManager, AlgoStatus, TWAPOrder

    async def explode(self):
        raise KeyError("bug in run")

    monkeypatch.setattr(TWAPOrder, "run", explode)

    async def scenario():
        manager = AlgoOrderManager(broker_submit_fn=_Submit(fills=1))
        algo_id = await manager.submit_twap("XAUUSD", "BUY", 10.0, duration_seconds=1.0)
        await asyncio.wait_for(manager._tasks[algo_id], timeout=5)
        return manager, algo_id

    manager, algo_id = asyncio.run(scenario())

    status = manager.get_status(algo_id)
    assert status is not None
    assert status["status"] == AlgoStatus.ERROR.value
