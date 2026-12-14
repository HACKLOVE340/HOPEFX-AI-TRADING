# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The portfolio vol target on the user order route and the two superadmin write routes.

ADR 0072, design T13, T15, T17, T18. Fails on the pre-change tree:
``_check_portfolio_vol_target`` did not exist, both write routes saved any value
for the two keys without validation, and nothing recorded old -> new values.
"""

from __future__ import annotations

import json
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi import HTTPException, Response

from api.auth import TokenPayload
from risk import vol_target as vt
from tests.unit.test_portfolio_vol_target import _bars

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    from core import idempotency

    monkeypatch.setenv(vt.FLAG, "true")
    monkeypatch.setenv("TRADING_MODE", "paper")
    vt.reset_for_testing()
    idempotency.reset_for_testing()
    yield
    vt.reset_for_testing()
    idempotency.reset_for_testing()


class _Store:
    def __init__(self, saved=None):
        self.saved = saved
        self.writes: list[str] = []

    def read_with_status(self, key):
        return self.saved, True

    def set(self, key, value):
        self.writes.append(value)
        self.saved = value
        return True


def _pos(symbol, side, qty, price):
    return SimpleNamespace(symbol=symbol, side=side, quantity=qty, current_price=price, id=f"{symbol}-1")


@pytest.fixture
def route(monkeypatch):
    from api import trading

    store = _Store(None)
    monkeypatch.setattr(vt, "_default_store", lambda: store)
    bar_calls = []

    async def bars(symbol):
        bar_calls.append(symbol)
        return _bars(0.40)

    monkeypatch.setattr(trading, "_vol_target_daily_bars", bars)

    async def check(qty, side="buy", positions=()):
        gates: list = []
        order = trading.OrderRequest(symbol="XAUUSD", side=side, quantity=qty)
        await trading._check_portfolio_vol_target(order, {"equity": 10_000.0}, list(positions), 100.0, gates)
        return gates

    return SimpleNamespace(check=check, bar_calls=bar_calls, store=store, trading=trading)


class TestOrderRoute:
    @pytest.mark.asyncio
    async def test_an_oversize_order_is_409_with_the_largest_allowed_quantity(self, route):
        # weight 0.025 x 0.40 = budget 0.01 -> 2.5 units of 100 on 10,000 equity.
        with pytest.raises(HTTPException) as exc:
            await route.check(20.0)
        assert exc.value.status_code == 409
        detail = exc.value.detail
        assert detail["code"] == "vol_target_exceeded"
        assert detail["max_allowed_quantity"] == "2.5000"
        assert Decimal(detail["max_allowed_quantity"]) == Decimal("2.5")
        assert detail["requested_quantity"] == "20.0"
        assert detail["binding"] == "position_budget"
        assert "2.5000" in detail["message"]

    @pytest.mark.asyncio
    async def test_an_order_inside_the_limit_passes_unchanged(self, route):
        gates = await route.check(2.0)
        assert gates[-1] == {
            "gate": "portfolio_vol_target",
            "decision": "permit",
            "reason": "within the portfolio vol target",
        }

    @pytest.mark.asyncio
    async def test_a_reducing_order_passes(self, route):
        gates = await route.check(15.0, side="sell", positions=[_pos("XAUUSD", "BUY", 20.0, 100.0)])
        assert gates[-1]["reason"] == "reducing order"

    @pytest.mark.asyncio
    async def test_unmeasured_vol_is_409_with_zero_and_the_reason(self, route, monkeypatch):
        async def stale(symbol):
            return _bars(0.4, end=1_000_000.0)

        monkeypatch.setattr(route.trading, "_vol_target_daily_bars", stale)
        with pytest.raises(HTTPException) as exc:
            await route.check(1.0)
        assert exc.value.detail["max_allowed_quantity"] == "0"
        assert exc.value.detail["reason"] == "vol_target:stale:XAUUSD"

    @pytest.mark.asyncio
    async def test_flag_off_reads_nothing(self, route, monkeypatch):
        monkeypatch.delenv(vt.FLAG)
        # 50 is larger than the 20 the layer refuses with the flag on, and under the
        # route's own MAX_ORDER_QUANTITY (100), which rejected the old 500 first.
        assert await route.check(50.0) == []
        assert route.bar_calls == []


class TestT18ThroughTheLifecycle:
    @pytest.mark.asyncio
    async def test_broker_not_called_quantity_not_altered_key_released(self, monkeypatch, route):
        from core import idempotency

        trading = route.trading
        broker_calls = []

        async def _broker(*a, **k):
            broker_calls.append(a)
            raise AssertionError("the broker must not be asked")

        async def _risk(order, user_id, gates=None):
            await trading._check_portfolio_vol_target(order, {"equity": 10_000.0}, [], 100.0, gates or [])

        async def _no_gate(gates, gate, call):
            return None

        monkeypatch.setattr(trading, "_run_gate", lambda gates, gate, fn: None)
        monkeypatch.setattr(trading, "_run_gate_async", _no_gate)
        monkeypatch.setattr(trading, "_apply_risk_checks", _risk)
        monkeypatch.setattr(trading, "_record_refusal", lambda *a, **k: "dec-refused")
        monkeypatch.setattr(trading, "_user_broker_call", _broker)
        order = trading.OrderRequest(symbol="XAUUSD", side="buy", quantity=20.0)
        user = TokenPayload(sub="vt-trader", role="trader")
        with pytest.raises(HTTPException) as exc:
            await trading.place_order(
                order=order, response=Response(), user=user, _role=user, _rl=None, idempotency_key="vt-key-1"
            )
        assert exc.value.status_code == 409
        assert broker_calls == []
        assert order.quantity == 20.0
        # released: the same key and body can be claimed again
        body = order.model_dump()
        assert idempotency.begin("vt-trader", "vt-key-1", body) is None


class TestSuperadminWriteRoutes:
    @pytest.fixture
    def platform(self, monkeypatch):
        from ai.ledger import decisions
        from api.superadmin import platform

        decisions.reset_for_testing()
        store = _Store(json.dumps({"llm_local_only": True}))
        monkeypatch.setattr(platform, "_get_config_store", lambda: store)
        monkeypatch.setattr(platform, "_log_superadmin_action", lambda *a, **k: True)
        return SimpleNamespace(module=platform, store=store, decisions=decisions)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("key", [vt.PORTFOLIO_KEY, vt.POSITION_KEY])
    @pytest.mark.parametrize("bad", [float("nan"), float("inf"), 0.0, -0.01, 0.2])
    async def test_patch_refuses_and_saves_nothing(self, platform, key, bad):
        body = platform.module.PlatformConfigBody(**{key: bad})
        with pytest.raises(HTTPException) as exc:
            await platform.module.update_platform_config(body, user="owner")
        assert exc.value.status_code == 422
        assert key in exc.value.detail["problems"]
        assert platform.store.writes == []

    @pytest.mark.asyncio
    @pytest.mark.parametrize("key", [vt.PORTFOLIO_KEY, vt.POSITION_KEY])
    @pytest.mark.parametrize("bad", [float("nan"), "0.05", True, None, 0, 0.5])
    async def test_full_save_refuses_and_saves_nothing(self, platform, key, bad):
        class Request:
            async def json(self):
                return {key: bad, "platform_name": "x"}

        with pytest.raises(HTTPException) as exc:
            await platform.module.save_full_platform_config(Request(), user="owner")
        assert exc.value.status_code == 422
        assert platform.store.writes == []

    @pytest.mark.asyncio
    async def test_t13_t17_a_valid_change_is_saved_audited_and_read_by_sizing(self, platform):
        body = platform.module.PlatformConfigBody(**{vt.PORTFOLIO_KEY: 0.05})
        await platform.module.update_platform_config(body, user="owner")
        saved = json.loads(platform.store.writes[-1])
        assert saved[vt.PORTFOLIO_KEY] == 0.05
        entry = next(e for e in platform.decisions.entries() if e.context == "vol_target_config_changed")
        assert entry.actor == "superadmin:owner"
        assert entry.evidence["changes"] == {vt.PORTFOLIO_KEY: {"old": 0.10, "new": 0.05}}
        assert entry.evidence["route"] == "PATCH /platform/config"
        # the sizing layer now reads 0.05 through read_with_status
        assert vt.read_vol_target_config(platform.store).portfolio_target == 0.05
