# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""tests/unit/test_action_dispatcher.py
=====================================
Acceptance sequence item 1: Verify the action dispatcher and
emergency-stop behavior.

Tests cover:
- Handler registration and lookup
- Dispatch of registered actions with audit trail
- Fail-closed behavior when no handler is registered
- Emergency-stop halts trading via risk manager
- Kill switch activate/deactivate
- Audit trail records all attempts (success, rejection, failure)
"""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch


class TestActionDispatcher(unittest.TestCase):
    """Verify ActionDispatcher registration, dispatch, and fail-closed behavior."""

    def setUp(self) -> None:
        from api.action_dispatcher import ActionDispatcher

        self.dispatcher = ActionDispatcher()

    def test_register_and_list_actions(self) -> None:
        """Registered actions appear in list_actions()."""
        self.dispatcher.register("test_action", lambda args, operator_id, context: {"ok": True})
        actions = self.dispatcher.list_actions()
        self.assertIn("test_action", actions)

    def test_has_handler(self) -> None:
        """has_handler returns True for registered, False for unregistered."""
        self.dispatcher.register("test_action", lambda args, operator_id, context: {})
        self.assertTrue(self.dispatcher.has_handler("test_action"))
        self.assertFalse(self.dispatcher.has_handler("unregistered"))

    def test_dispatch_registered_action(self) -> None:
        """A registered action dispatches successfully with audit record."""

        def handler(args, operator_id, context):
            return {"executed": True, "value": args.get("value", 42)}

        self.dispatcher.register("test_action", handler)
        result = self.dispatcher.dispatch(
            "test_action",
            operator_id="op-1",
            action_args={"value": 99},
        )

        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["operator_id"], "op-1")
        self.assertEqual(result["result"]["value"], 99)
        self.assertIsNotNone(result["dispatch_id"])

    def test_dispatch_records_audit(self) -> None:
        """Every dispatch attempt is recorded in the audit trail."""
        self.dispatcher.register("test_action", lambda args, operator_id, context: {"ok": True})
        self.dispatcher.dispatch("test_action", operator_id="op-1")

        audit = self.dispatcher.get_audit()
        self.assertEqual(len(audit), 1)
        self.assertEqual(audit[0]["action"], "test_action")
        self.assertEqual(audit[0]["status"], "completed")
        self.assertEqual(audit[0]["operator_id"], "op-1")

    def test_dispatch_unregistered_fails_closed(self) -> None:
        """Dispatching an unregistered action is refused (fail-closed)."""
        from api.action_dispatcher import ActionDispatchError

        with self.assertRaises(ActionDispatchError) as ctx:
            self.dispatcher.dispatch("nonexistent", operator_id="op-1")

        self.assertIn("No handler registered", str(ctx.exception))

        # The refusal is also recorded in the audit trail
        audit = self.dispatcher.get_audit()
        self.assertEqual(len(audit), 1)
        self.assertEqual(audit[0]["status"], "rejected")

    def test_dispatch_handler_failure_recorded(self) -> None:
        """A handler that raises is recorded as 'failed' in the audit."""
        from api.action_dispatcher import ActionDispatchError

        def failing_handler(args, operator_id, context):
            raise RuntimeError("handler exploded")

        self.dispatcher.register("bad_action", failing_handler)

        with self.assertRaises(ActionDispatchError):
            self.dispatcher.dispatch("bad_action", operator_id="op-1")

        audit = self.dispatcher.get_audit()
        self.assertEqual(len(audit), 1)
        self.assertEqual(audit[0]["status"], "failed")
        self.assertIn("handler exploded", audit[0]["error"])

    def test_unregister_removes_handler(self) -> None:
        """unregister removes a handler so dispatch fails-closed."""
        from api.action_dispatcher import ActionDispatchError

        self.dispatcher.register("test_action", lambda args, o, c: {})
        self.assertTrue(self.dispatcher.has_handler("test_action"))

        self.dispatcher.unregister("test_action")
        self.assertFalse(self.dispatcher.has_handler("test_action"))

        with self.assertRaises(ActionDispatchError):
            self.dispatcher.dispatch("test_action", operator_id="op-1")


class TestEmergencyStopAndKillSwitch(unittest.TestCase):
    """Verify emergency-stop and kill switch behavior through the dispatcher."""

    def setUp(self) -> None:
        from api.action_dispatcher import ActionDispatcher

        # Build a fresh dispatcher with default handlers registered
        self.dispatcher = ActionDispatcher()
        from api.action_dispatcher import (
            _handler_kill_switch,
            _handler_deactivate_kill_switch,
            _handler_emergency_stop,
        )

        self.dispatcher.register("kill_switch", _handler_kill_switch)
        self.dispatcher.register("deactivate_kill_switch", _handler_deactivate_kill_switch)
        self.dispatcher.register("emergency_stop", _handler_emergency_stop)

    def test_kill_switch_activates_halt(self) -> None:
        """The kill_switch action activates the risk manager's halt."""
        mock_rm = MagicMock()
        mock_rm.activate_kill_switch = MagicMock()

        with patch("risk.manager.get_risk_manager", return_value=mock_rm):
            result = self.dispatcher.dispatch(
                "kill_switch",
                operator_id="op-1",
                action_args={"reason": "manual test"},
            )

        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["result"]["action"], "kill_switch")
        mock_rm.activate_kill_switch.assert_called_once_with(reason="manual test")

    def test_emergency_stop_halts_trading(self) -> None:
        """Emergency stop activates kill switch and reports trading_halted."""
        mock_rm = MagicMock()
        mock_rm.activate_kill_switch = MagicMock()

        with patch("risk.manager.get_risk_manager", return_value=mock_rm):
            result = self.dispatcher.dispatch(
                "emergency_stop",
                operator_id="op-1",
                action_args={"reason": "critical incident"},
            )

        self.assertEqual(result["status"], "completed")
        self.assertTrue(result["result"]["trading_halted"])
        mock_rm.activate_kill_switch.assert_called_once_with(reason="critical incident")

    def test_deactivate_kill_switch_resets_halt(self) -> None:
        """Deactivating the kill switch resets the halt state (with the operator-held token)."""
        mock_rm = MagicMock()
        mock_rm.deactivate_kill_switch = MagicMock()

        with (
            patch("risk.manager.get_risk_manager", return_value=mock_rm),
            patch.dict("os.environ", {"HOPEFX_KILL_SWITCH_TOKEN": "tok"}),  # pragma: allowlist secret
        ):
            result = self.dispatcher.dispatch(
                "deactivate_kill_switch",
                operator_id="op-1",
                action_args={"reason": "safe to resume", "deactivation_token": "tok"},
            )

        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["result"]["action"], "deactivate_kill_switch")
        mock_rm.deactivate_kill_switch.assert_called_once_with(reason="safe to resume")

    def test_kill_switch_fails_gracefully_without_risk_manager(self) -> None:
        """If no risk manager is available, the kill switch still reports executed."""
        with patch("risk.manager.get_risk_manager", return_value=None):
            result = self.dispatcher.dispatch(
                "kill_switch",
                operator_id="op-1",
                action_args={"reason": "test"},
            )

        self.assertEqual(result["status"], "completed")
        self.assertTrue(result["result"]["executed"])

    def test_emergency_stop_audit_recorded(self) -> None:
        """Emergency stop dispatch is recorded in the audit trail."""
        mock_rm = MagicMock()

        with patch("risk.manager.get_risk_manager", return_value=mock_rm):
            self.dispatcher.dispatch(
                "emergency_stop",
                operator_id="op-superadmin",
                action_args={"reason": "test audit"},
            )

        audit = self.dispatcher.get_audit()
        self.assertEqual(len(audit), 1)
        self.assertEqual(audit[0]["action"], "emergency_stop")
        self.assertEqual(audit[0]["operator_id"], "op-superadmin")
        self.assertEqual(audit[0]["status"], "completed")


if __name__ == "__main__":
    unittest.main()
