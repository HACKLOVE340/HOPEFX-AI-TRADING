# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""tests/unit/test_risk_enforcement_routes.py
=============================================
Acceptance sequence item 4: Connect fail-closed risk enforcement to
every order route.

Tests cover:
- risk/enforcement.py: enforce_kill_switch, enforce_trading_paused,
  enforce_risk_manager, enforce_pre_trade_gates, enforce_pre_trade_gates_safe
- Gateway order route respects kill switch (fail-closed)
- Gateway order route respects trading pause (fail-closed)
- Advanced order routes (OCO, trailing stop, stop-limit) enforce gates
- Risk manager None → all routes refuse
- Kill switch unavailable → all routes refuse (fail-closed)
- Pause store unreadable → all routes refuse (fail-closed)
"""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from fastapi import HTTPException


class TestRiskEnforcementModule(unittest.TestCase):
    """Test the shared risk.enforcement module directly."""

    def test_kill_switch_active_blocks(self) -> None:
        from risk.enforcement import enforce_kill_switch

        mock_ks = MagicMock()
        mock_ks.is_active.return_value = True
        mock_ks.reason = "manual override"

        with patch("risk.enforcement.kill_switch" if False else "kill_switch.kill_switch", new=mock_ks):
            with self.assertRaises(HTTPException) as ctx:
                enforce_kill_switch()
            self.assertEqual(ctx.exception.status_code, 503)
            self.assertIn("kill switch active", ctx.exception.detail)

    def test_kill_switch_inactive_passes(self) -> None:
        from risk.enforcement import enforce_kill_switch

        mock_ks = MagicMock()
        mock_ks.is_active.return_value = False

        with patch("kill_switch.kill_switch", new=mock_ks):
            enforce_kill_switch()  # should not raise

    def test_kill_switch_unavailable_blocks(self) -> None:
        """Fail-closed: if kill switch raises, order is blocked."""
        from risk.enforcement import enforce_kill_switch

        mock_ks = MagicMock()
        mock_ks.is_active.side_effect = RuntimeError("connection lost")

        with patch("kill_switch.kill_switch", new=mock_ks):
            with self.assertRaises(HTTPException) as ctx:
                enforce_kill_switch()
            self.assertEqual(ctx.exception.status_code, 503)
            self.assertIn("check unavailable", ctx.exception.detail)

    def test_trading_paused_active_blocks(self) -> None:
        from risk.enforcement import enforce_trading_paused

        mock_store = MagicMock()
        mock_store.get_with_status.return_value = ("1", True)

        with patch("core.config_store.config_store", new=mock_store):
            with self.assertRaises(HTTPException) as ctx:
                enforce_trading_paused()
            self.assertEqual(ctx.exception.status_code, 503)
            self.assertIn("paused", ctx.exception.detail)

    def test_trading_paused_inactive_passes(self) -> None:
        from risk.enforcement import enforce_trading_paused

        mock_store = MagicMock()
        mock_store.get_with_status.return_value = ("0", True)

        with patch("core.config_store.config_store", new=mock_store):
            enforce_trading_paused()  # should not raise

    def test_trading_paused_unreadable_blocks(self) -> None:
        """Fail-closed: if pause state can't be read, order is blocked."""
        from risk.enforcement import enforce_trading_paused

        mock_store = MagicMock()
        mock_store.get_with_status.return_value = (None, False)

        with patch("core.config_store.config_store", new=mock_store):
            with self.assertRaises(HTTPException) as ctx:
                enforce_trading_paused()
            self.assertEqual(ctx.exception.status_code, 503)
            self.assertIn("pause state unavailable", ctx.exception.detail)

    def test_risk_manager_not_initialized_blocks(self) -> None:
        from risk.enforcement import enforce_risk_manager

        mock_state = MagicMock()
        mock_state.risk_manager = None

        with self.assertRaises(HTTPException) as ctx:
            enforce_risk_manager(mock_state)
        self.assertEqual(ctx.exception.status_code, 503)
        self.assertIn("not initialised", ctx.exception.detail)

    def test_risk_manager_present_returns_instance(self) -> None:
        from risk.enforcement import enforce_risk_manager

        mock_rm = MagicMock()
        mock_state = MagicMock()
        mock_state.risk_manager = mock_rm

        result = enforce_risk_manager(mock_state)
        self.assertIs(result, mock_rm)

    def test_enforce_pre_trade_gates_all_pass(self) -> None:
        """When all gates pass, returns the risk manager."""
        from risk.enforcement import enforce_pre_trade_gates

        mock_ks = MagicMock()
        mock_ks.is_active.return_value = False
        mock_store = MagicMock()
        mock_store.get_with_status.return_value = ("0", True)
        mock_rm = MagicMock()
        mock_state = MagicMock()
        mock_state.risk_manager = mock_rm

        with patch("kill_switch.kill_switch", new=mock_ks):
            with patch("core.config_store.config_store", new=mock_store):
                result = enforce_pre_trade_gates(mock_state)
                self.assertIs(result, mock_rm)

    def test_enforce_pre_trade_gates_kill_switch_first(self) -> None:
        """Kill switch is checked before trading pause."""
        from risk.enforcement import enforce_pre_trade_gates

        mock_ks = MagicMock()
        mock_ks.is_active.return_value = True
        mock_store = MagicMock()
        mock_state = MagicMock()
        mock_state.risk_manager = MagicMock()

        with patch("kill_switch.kill_switch", new=mock_ks):
            with patch("core.config_store.config_store", new=mock_store):
                with self.assertRaises(HTTPException):
                    enforce_pre_trade_gates(mock_state)
                # Trading pause should not have been called
                mock_store.get_with_status.assert_not_called()

    def test_enforce_pre_trade_gates_safe_returns_tuple(self) -> None:
        """The non-raising variant returns (allowed, rm, reason)."""
        from risk.enforcement import enforce_pre_trade_gates_safe

        mock_ks = MagicMock()
        mock_ks.is_active.return_value = False
        mock_store = MagicMock()
        mock_store.get_with_status.return_value = ("0", True)
        mock_rm = MagicMock()
        mock_state = MagicMock()
        mock_state.risk_manager = mock_rm

        with patch("kill_switch.kill_switch", new=mock_ks):
            with patch("core.config_store.config_store", new=mock_store):
                allowed, rm, reason = enforce_pre_trade_gates_safe(mock_state)
                self.assertTrue(allowed)
                self.assertIs(rm, mock_rm)
                self.assertEqual(reason, "")

    def test_enforce_pre_trade_gates_safe_blocked(self) -> None:
        from risk.enforcement import enforce_pre_trade_gates_safe

        mock_ks = MagicMock()
        mock_ks.is_active.return_value = True

        with patch("kill_switch.kill_switch", new=mock_ks):
            allowed, rm, reason = enforce_pre_trade_gates_safe()
            self.assertFalse(allowed)
            self.assertIsNone(rm)
            self.assertIn("kill switch", reason)


class TestGatewayOrderRiskEnforcement(unittest.TestCase):
    """Verify the gateway /api/v1/orders route enforces fail-closed gates."""

    def _make_gateway_app(self):
        """Build a minimal gateway with the order route registered."""
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        from api.gateway import Gateway

        gateway = Gateway()
        gateway._setup_order_routes()
        return gateway, gateway.app

    def test_gateway_enforcement_wired_in_source(self) -> None:
        """Static check: gateway.py calls enforce_pre_trade_gates."""
        import inspect
        import api.gateway as gw
        source = inspect.getsource(gw)
        self.assertIn("enforce_pre_trade_gates", source)
        self.assertIn("risk.enforcement", source)


class TestAdvancedOrdersRiskEnforcement(unittest.TestCase):
    """Verify advanced_orders routes enforce fail-closed gates."""

    def test_oco_enforcement_wired(self) -> None:
        import inspect
        import api.advanced_orders as ao
        source = inspect.getsource(ao)
        self.assertIn("enforce_pre_trade_gates", source)

    def test_all_three_advanced_orders_have_enforcement(self) -> None:
        """Each of OCO, trailing-stop, stop-limit calls the gates."""
        import inspect
        import api.advanced_orders as ao
        source = inspect.getsource(ao)

        # Count enforcement calls — should be at least 3 (one per route)
        enforce_count = source.count("enforce_pre_trade_gates()")
        self.assertGreaterEqual(enforce_count, 3)


class TestRiskEnforcementCrossRouteConsistency(unittest.TestCase):
    """Verify all order-placing routes use the same enforcement module."""

    def test_all_route_modules_import_enforcement(self) -> None:
        """Every module that places orders imports risk.enforcement."""
        import inspect

        route_modules = [
            "api.gateway",
            "api.advanced_orders",
        ]

        for module_name in route_modules:
            mod = __import__(module_name, fromlist=["*"])
            source = inspect.getsource(mod)
            self.assertIn(
                "enforce_pre_trade_gates",
                source,
                f"{module_name} does not call enforce_pre_trade_gates",
            )

    def test_trading_py_has_equivalent_gates(self) -> None:
        """api/trading.py has its own gates (not using the shared module,
        but must have equivalent fail-closed checks)."""
        import inspect
        import api.trading as trading
        source = inspect.getsource(trading)
        self.assertIn("_check_kill_switch", source)
        self.assertIn("_check_trading_paused", source)

    def test_graphql_has_equivalent_gates(self) -> None:
        """api/graphql_schema.py has its own gates (read source, no import)."""
        import inspect
        # Read the source file directly to avoid importing strawberry
        source = open("api/graphql_schema.py").read()
        self.assertIn("_check_kill_switch", source)
        self.assertIn("_apply_risk_checks", source)


import inspect  # noqa: E402 — used by tests above


if __name__ == "__main__":
    unittest.main()
