"""Invalid measurements must not create exposure or fabricate a closed outcome."""

import pytest

from execution.position_manager import PositionManager


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["stop_loss", "take_profit"])
@pytest.mark.parametrize("value", [float("nan"), float("inf"), True, 0.0])
async def test_open_refuses_invalid_protection_before_mutation(field, value):
    manager = PositionManager()
    with pytest.raises(ValueError):
        await manager.open_position(
            "XAUUSD", "BUY", quantity=2.0, entry_price=2000.0, **{field: value}
        )
    assert manager.get_all_positions() == {}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "entry,quantity,exit_price,want",
    [
        (1e-200, 1e-200, 2e-200, []),
        (1e200, 1e200, 1e200, []),
        (2000.0, 2.0, 2010.0, [0.005]),
    ],
)
async def test_close_clock_needs_measured_entry_notional(
    monkeypatch, tmp_path, entry, quantity, exit_price, want
):
    from brokers.oanda_paper_clock import OandaPaperClock
    from ml.train_advanced import SharpeProgressTracker

    tracker = SharpeProgressTracker()
    monkeypatch.setattr(OandaPaperClock, "_init_sharpe_tracker", lambda self: tracker)
    clock = OandaPaperClock(tmp_path / "stamp.json")
    monkeypatch.setattr("brokers.oanda_paper_clock.get_clock", lambda: clock)
    manager = PositionManager()
    await manager.open_position("XAUUSD", "BUY", quantity=quantity, entry_price=entry)
    await manager.close_position("XAUUSD", exit_price)
    assert manager.get_position("XAUUSD") is None
    assert tracker._returns == want


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "field,value",
    [
        ("quantity", float("nan")),
        ("quantity", float("inf")),
        ("quantity", True),
        ("entry_price", float("nan")),
        ("entry_price", float("inf")),
        ("entry_price", True),
    ],
)
async def test_open_refuses_invalid_measurement_before_account_mutation(field, value):
    manager = PositionManager()
    args = {"quantity": 2.0, "entry_price": 2000.0}
    args[field] = value
    with pytest.raises(ValueError):
        await manager.open_position("XAUUSD", "BUY", **args)
    assert manager._positions == {}
    assert list(manager._history) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["last_price", "stop_loss", "take_profit"])
@pytest.mark.parametrize("value", [float("nan"), float("inf"), True, 0.0])
async def test_invalid_mark_or_bracket_leaves_position_unchanged(field, value):
    manager = PositionManager()
    position = await manager.open_position(
        "XAUUSD", "BUY", quantity=2.0, entry_price=2000.0, stop_loss=1900.0, take_profit=2100.0
    )
    before = position.to_dict()
    with pytest.raises(ValueError):
        await manager.update_position("XAUUSD", **{field: value})
    assert position.to_dict() == before


@pytest.mark.asyncio
@pytest.mark.parametrize("price", [float("nan"), float("inf"), True])
async def test_invalid_close_preserves_position_and_outcome_history(price):
    manager = PositionManager()
    position = await manager.open_position("XAUUSD", "BUY", quantity=2.0, entry_price=2000.0)
    with pytest.raises(ValueError):
        await manager.close_position("XAUUSD", price)
    assert manager._positions["XAUUSD"] is position
    assert list(manager._history) == []


@pytest.mark.asyncio
async def test_overflowing_closed_pnl_does_not_erase_exposure():
    manager = PositionManager()
    position = await manager.open_position("XAUUSD", "BUY", quantity=1e308, entry_price=1.0)
    with pytest.raises(ValueError):
        await manager.close_position("XAUUSD", 1e308)
    assert manager._positions["XAUUSD"] is position
    assert list(manager._history) == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "entry,quantity", [(0.0, 2.0), (float("nan"), 2.0), (2000.0, float("inf"))]
)
async def test_invalid_restored_entry_requires_reconciliation_before_close(entry, quantity):
    manager = PositionManager()
    position = await manager.open_position("XAUUSD", "BUY", quantity=2.0, entry_price=2000.0)
    # Simulate corrupt restored/publicly mutable state without inventing a broker close.
    position.entry_price, position.quantity = entry, quantity
    with pytest.raises(ValueError):
        await manager.close_position("XAUUSD", 2010.0)
    assert manager._positions["XAUUSD"] is position
    assert list(manager._history) == []
