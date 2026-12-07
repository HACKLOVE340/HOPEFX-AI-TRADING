# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A FIX adapter with no venue connection must not answer an order with a fill.

Owner decision (2026-11-12): `execution/fix_adapter.py` with the `simplefix`
backend, or with no FIX library at all, answered `send_order` with
`_simulate_fill` — a full FILL at the limit price or a hard-coded 1950.0,
indistinguishable from a venue's ExecutionReport. `simplefix` is a FIX message
codec (encode/parse); it opens no session and reaches no venue, yet its presence
in requirements.txt selected a backend that "filled" every order.

Required now:

* live intent or production (APP_ENV unset counts as production, as the
  adapter's own credential check already treats it) — `start()` refuses and
  `send_order` raises `FIXOrderNotSent`, naming the missing real backend;
* development/test — a simulated fill is allowed only labelled
  (`FIXFillReport.simulated=True`, `text` says SIMULATED, order id `SIM-`),
  and every caller that turns the report into a dict carries the label;
* an explicit `simulation_allowed=False` refuses everywhere;
* `/health` reports which FIX backend is active and whether it is real,
  simulated-capable or absent.
"""

from __future__ import annotations

import asyncio
import types
from unittest.mock import MagicMock

import pytest

import execution.fix_adapter as fa
from execution.fix_adapter import FIXAdapter, FIXOrder, FIXOrderNotSent, FIXOrdType, FIXSide

_LIVE_SIGNALS = [
    {"APP_ENV": "production"},
    {"APP_ENV": None},  # unset defaults to production
    {"APP_ENV": "development", "TRADING_MODE": "live"},
    {"APP_ENV": "development", "LIVE_TRADING_ENABLED": "true"},
    {"APP_ENV": "development", "FEATURE_LIVE_TRADING": "true"},
]


def _apply_env(monkeypatch: pytest.MonkeyPatch, env: dict[str, str | None]) -> None:
    for name in ("APP_ENV", "TRADING_MODE", "LIVE_TRADING_ENABLED", "FEATURE_LIVE_TRADING"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)


def _order(**kw) -> FIXOrder:
    return FIXOrder(symbol="XAUUSD", side=FIXSide.BUY, quantity=1.0, **kw)


@pytest.fixture(params=["none", "simplefix"])
def no_venue_backend(request, monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setattr(fa, "_FIX_BACKEND", request.param)
    monkeypatch.setattr(fa, "fix", None)
    monkeypatch.setattr(fa, "fix44", None)
    return request.param


class TestLiveOrProductionRefusesSyntheticFills:
    @pytest.mark.parametrize("env", _LIVE_SIGNALS)
    def test_send_order_raises_not_sent_instead_of_filling(self, monkeypatch, no_venue_backend, env) -> None:
        _apply_env(monkeypatch, env)
        adapter = FIXAdapter()
        with pytest.raises(FIXOrderNotSent, match="quickfix"):
            asyncio.run(adapter.send_order(_order()))
        assert adapter._pending == {}

    @pytest.mark.parametrize("env", _LIVE_SIGNALS)
    def test_a_limit_order_is_not_filled_at_its_own_price(self, monkeypatch, no_venue_backend, env) -> None:
        _apply_env(monkeypatch, env)
        adapter = FIXAdapter()
        with pytest.raises(FIXOrderNotSent):
            asyncio.run(adapter.send_order(_order(ord_type=FIXOrdType.LIMIT, price=1900.0)))

    @pytest.mark.parametrize("env", _LIVE_SIGNALS)
    def test_start_fails_closed_naming_the_missing_backend(self, monkeypatch, no_venue_backend, env) -> None:
        _apply_env(monkeypatch, env)
        adapter = FIXAdapter(sender_comp_id="HOPEFX-PROD", target_comp_id="IBFX", host="fix.broker.example")
        with pytest.raises(RuntimeError, match="no real FIX backend"):
            adapter.start()
        assert adapter._running is False
        assert adapter._hb_thread is None

    def test_explicit_refusal_holds_in_development(self, monkeypatch, no_venue_backend) -> None:
        _apply_env(monkeypatch, {"APP_ENV": "development"})
        adapter = FIXAdapter(simulation_allowed=False)
        with pytest.raises(FIXOrderNotSent):
            asyncio.run(adapter.send_order(_order()))
        with pytest.raises(RuntimeError, match="no real FIX backend"):
            adapter.start()

    def test_an_explicit_opt_in_cannot_override_live_intent(self, monkeypatch, no_venue_backend) -> None:
        _apply_env(monkeypatch, {"APP_ENV": "development", "TRADING_MODE": "live"})
        adapter = FIXAdapter(simulation_allowed=True)
        with pytest.raises(FIXOrderNotSent):
            asyncio.run(adapter.send_order(_order()))


class TestDevelopmentSimulationIsLabelled:
    def test_the_report_says_it_is_simulated(self, monkeypatch, no_venue_backend) -> None:
        _apply_env(monkeypatch, {"APP_ENV": "development"})
        report = asyncio.run(FIXAdapter().send_order(_order()))
        assert report.simulated is True
        assert "SIMULATED" in report.text
        assert report.order_id.startswith("SIM-")

    def test_route_hook_carries_the_label(self, monkeypatch, no_venue_backend) -> None:
        _apply_env(monkeypatch, {"APP_ENV": "test"})
        result = asyncio.run(FIXAdapter().route_hook()({"symbol": "XAUUSD", "side": "BUY", "quantity": 1.0}))
        assert result["simulated"] is True

    def test_a_venue_report_is_not_labelled(self) -> None:
        report = fa.FIXFillReport(
            cl_ord_id="c",
            order_id="o",
            exec_type=fa.FIXExecType.FILL,
            symbol="XAUUSD",
            side=FIXSide.BUY,
            filled_qty=1.0,
            avg_px=2000.0,
            leaves_qty=0.0,
            cum_qty=1.0,
        )
        assert report.simulated is False


class TestBackendStatusIsHonest:
    def test_simplefix_is_a_codec_not_a_venue_connection(self, monkeypatch) -> None:
        monkeypatch.setattr(fa, "_FIX_BACKEND", "simplefix")
        status = fa.fix_backend_status()
        assert status["backend"] == "simplefix"
        assert status["kind"] == "absent"
        assert status["venue_connection"] is False

    def test_no_library_is_absent(self, monkeypatch) -> None:
        monkeypatch.setattr(fa, "_FIX_BACKEND", "none")
        assert fa.fix_backend_status()["kind"] == "absent"

    @pytest.mark.parametrize("backend", ["quickfix", "pyfixmsg"])
    def test_session_libraries_are_real(self, monkeypatch, backend) -> None:
        monkeypatch.setattr(fa, "_FIX_BACKEND", backend)
        status = fa.fix_backend_status()
        assert status["kind"] == "real"
        assert status["venue_connection"] is True

    def test_adapter_status_says_simulated_only_where_simulation_is_permitted(self, monkeypatch) -> None:
        monkeypatch.setattr(fa, "_FIX_BACKEND", "simplefix")
        _apply_env(monkeypatch, {"APP_ENV": "development"})
        assert FIXAdapter().backend_status()["kind"] == "simulated"
        _apply_env(monkeypatch, {"APP_ENV": "production"})
        assert FIXAdapter().backend_status()["kind"] == "absent"


class TestCallersCarryTheLabel:
    def test_fix_router_fill_dict_is_labelled(self, monkeypatch, no_venue_backend) -> None:
        _apply_env(monkeypatch, {"APP_ENV": "development"})
        from execution.fix_router import FIXRouter

        router = FIXRouter.__new__(FIXRouter)
        router._adapter = FIXAdapter()
        router._log_fill = lambda *a, **k: None
        fill = asyncio.run(router._send_fix("XAU/USD", "BUY", 1.0, {}))
        assert fill["simulated"] is True
        assert fill["source"] == "fix_simulated"

    def test_ibkr_bridge_on_a_live_port_refuses_a_no_venue_backend(
        self, monkeypatch, no_venue_backend, tmp_path
    ) -> None:
        _apply_env(monkeypatch, {"APP_ENV": "development"})
        monkeypatch.setenv("IBKR_FIX_ALLOW_START", "true")
        from brokers.ibkr_fix_bridge import IBKRFIXBridge, IBKRFIXConfig

        cfg = IBKRFIXConfig(
            port=4001,
            sender_comp_id="HOPEFX-PROD",
            store_path=str(tmp_path / "store"),
            log_path=str(tmp_path / "logs"),
        )
        bridge = IBKRFIXBridge(config=cfg)
        with pytest.raises(RuntimeError, match="no real FIX backend"):
            bridge.start()
        assert bridge._started is False
        bridge.stop()


class TestHealthReportsTheFixBackend:
    def test_components_name_backend_and_kind(self, monkeypatch) -> None:
        monkeypatch.setattr(fa, "_FIX_BACKEND", "simplefix")
        from core.health import _probe_components

        state = types.SimpleNamespace(config=None, db_engine=None, cache=None)
        kill = MagicMock()
        kill.is_active.return_value = False
        components = _probe_components(state, kill)
        assert components["fix_backend"] == "simplefix:absent"
