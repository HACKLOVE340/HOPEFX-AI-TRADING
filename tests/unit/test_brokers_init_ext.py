# HOPEFX-AI-TRADING
# Tests for brokers/__init__.py
"""
Tests for the Order, Position and enum types defined in brokers/__init__.py.

The in-package PaperTradingBroker was deleted on 2026-10-24 (MASTER_OUTSTANDING
§A6): the one paper engine is brokers.paper_trading, and its tests live in
test_paper_trading_broker.py. create_broker is covered by
test_broker_factory_selection.py. We load __init__.py in isolation with a stub
for brokers.paper_trading so the package-level import succeeds.
"""

from __future__ import annotations

import importlib.util
import pathlib
import sys
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest


# ---------------------------------------------------------------------------
# Load brokers/__init__.py in isolation so the paper_trading override is a
# no-op and we test the class actually defined in __init__.py.
# ---------------------------------------------------------------------------


def _load_init_module() -> ModuleType:
    fake_pt = ModuleType("brokers.paper_trading")
    fake_pt.PaperTradingBroker = object  # type: ignore[attr-defined]
    fake_factory = ModuleType("brokers.factory")
    fake_factory.BrokerFactory = object  # type: ignore[attr-defined]
    fake_base = ModuleType("brokers.base")
    fake_base.AccountInfo = object  # type: ignore[attr-defined]
    fake_base.BrokerConnector = object  # type: ignore[attr-defined]

    saved = {k: sys.modules.get(k) for k in ("brokers.paper_trading", "brokers.factory", "brokers.base")}
    sys.modules["brokers.paper_trading"] = fake_pt
    sys.modules["brokers.factory"] = fake_factory
    sys.modules["brokers.base"] = fake_base
    try:
        spec = importlib.util.spec_from_file_location(
            "_brokers_init_isolated",
            pathlib.Path(__file__).resolve().parents[2] / "brokers" / "__init__.py",
        )
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v


_mod = _load_init_module()

Order = _mod.Order
Position = _mod.Position
OrderType = _mod.OrderType
OrderSide = _mod.OrderSide
OrderStatus = _mod.OrderStatus
BaseBroker = _mod.BaseBroker


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


class _StaticFeed:
    """Real price feed stub — returns a fixed tick for any symbol.

    Uses SimpleNamespace (not MagicMock) so attribute access is explicit
    and deterministic.  The broker only reads .ask, .bid, and .mid.
    """

    def __init__(self, price: float = 2000.0) -> None:
        self._price = price

    def get_last_price(self, symbol: str) -> SimpleNamespace:
        p = self._price
        return SimpleNamespace(ask=p * 1.0001, bid=p * 0.9999, mid=p)


def _make_price_feed(symbol: str = "XAUUSD", price: float = 2000.0) -> _StaticFeed:
    return _StaticFeed(price)


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------


class TestEnums:
    def test_order_type_values(self):
        assert OrderType.MARKET.value == "market"
        assert OrderType.LIMIT.value == "limit"
        assert OrderType.STOP.value == "stop"
        assert OrderType.STOP_LIMIT.value == "stop_limit"

    def test_order_side_values(self):
        assert OrderSide.BUY.value == "buy"
        assert OrderSide.SELL.value == "sell"

    def test_order_status_values(self):
        assert OrderStatus.PENDING.value == "pending"
        assert OrderStatus.FILLED.value == "filled"
        assert OrderStatus.PARTIAL.value == "partial"
        assert OrderStatus.CANCELLED.value == "cancelled"
        assert OrderStatus.REJECTED.value == "rejected"


# ---------------------------------------------------------------------------
# Order dataclass
# ---------------------------------------------------------------------------


class TestOrder:
    def _make(self, qty: float = 1.0, filled: float = 0.0, status: Any = OrderStatus.PENDING) -> Any:
        return Order(
            id="o1",
            symbol="XAUUSD",
            side=OrderSide.BUY,
            type=OrderType.MARKET,
            quantity=qty,
            filled_quantity=filled,
            status=status,
        )

    def test_remaining_quantity(self):
        o = self._make(qty=2.0, filled=0.5)
        assert o.remaining_quantity == pytest.approx(1.5)

    def test_is_complete_filled(self):
        assert self._make(status=OrderStatus.FILLED).is_complete is True

    def test_is_complete_cancelled(self):
        assert self._make(status=OrderStatus.CANCELLED).is_complete is True

    def test_is_complete_rejected(self):
        assert self._make(status=OrderStatus.REJECTED).is_complete is True

    def test_is_complete_pending(self):
        assert self._make(status=OrderStatus.PENDING).is_complete is False

    def test_to_dict_keys(self):
        d = self._make().to_dict()
        for key in ("id", "symbol", "side", "type", "quantity", "status"):
            assert key in d


# ---------------------------------------------------------------------------
# Position dataclass
# ---------------------------------------------------------------------------


class TestPosition:
    def _make(self, qty: float = 1.0, entry: float = 1900.0, current: float = 1910.0) -> Any:
        return Position(
            id="p1",
            symbol="XAUUSD",
            side=OrderSide.BUY,
            quantity=qty,
            entry_price=entry,
            current_price=current,
        )

    def test_market_value(self):
        p = self._make(qty=2.0, current=1910.0)
        assert p.market_value == pytest.approx(3820.0)

    def test_unrealized_pnl_buy(self):
        p = self._make(qty=1.0, entry=1900.0, current=1910.0)
        p.update_price(1910.0)
        assert p.unrealized_pnl == pytest.approx(10.0)

    def test_unrealized_pnl_sell(self):
        p = Position(
            id="p2",
            symbol="XAUUSD",
            side=OrderSide.SELL,
            quantity=1.0,
            entry_price=1900.0,
            current_price=1900.0,
        )
        p.update_price(1890.0)
        assert p.unrealized_pnl == pytest.approx(10.0)

    def test_total_pnl(self):
        p = self._make()
        p.unrealized_pnl = 5.0
        p.realized_pnl = 3.0
        assert p.total_pnl == pytest.approx(8.0)

    def test_to_dict_keys(self):
        d = self._make().to_dict()
        for key in ("id", "symbol", "side", "quantity", "entry_price", "current_price", "unrealized_pnl"):
            assert key in d


# ---------------------------------------------------------------------------
