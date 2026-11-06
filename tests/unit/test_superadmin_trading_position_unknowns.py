from types import SimpleNamespace

from api.superadmin.trading_oversight import _position_to_dict


def test_unknown_position_metrics_remain_null_not_zero() -> None:
    position = SimpleNamespace(
        id="position-1",
        symbol="XAUUSD",
        side="long",
        quantity=None,
        entry_price=None,
        current_price=None,
        unrealized_pnl=None,
        opened_at=None,
        created_at=None,
    )

    result = _position_to_dict(position)

    assert result["quantity"] is None
    assert result["entry_price"] is None
    assert result["current_price"] is None
    assert result["unrealized_pnl"] is None
    assert result["opened_at"] is None


def test_known_position_metrics_are_preserved() -> None:
    position = SimpleNamespace(
        id="position-2",
        symbol="XAUUSD",
        side="long",
        quantity=0.5,
        entry_price=2000,
        current_price=2010,
        unrealized_pnl=5,
        opened_at=None,
        created_at="2026-10-31T12:00:00+00:00",
    )

    result = _position_to_dict(position)

    assert result["quantity"] == 0.5
    assert result["entry_price"] == 2000.0
    assert result["current_price"] == 2010.0
    assert result["unrealized_pnl"] == 5.0
    assert result["opened_at"] == "2026-10-31T12:00:00+00:00"
