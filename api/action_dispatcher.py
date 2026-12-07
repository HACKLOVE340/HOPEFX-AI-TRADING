# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""api/action_dispatcher.py
==========================
Authoritative action dispatch for the AuthorityGate execution boundary.

The ``/authority/execute`` endpoint validates an approval token and then
must actually dispatch the requested action through a registered handler.
Without this dispatch, the endpoint only reports authorization without
performing the action — the name and claimed behavior overstate what it
does.

This module provides:

* :class:`ActionDispatcher` — registers action handlers by name and
  dispatches them with the operator identity and action context.
* A default handler registry covering the platform's known actions.
* Audit-trailing of every dispatch attempt, whether successful or failed.

Every dispatched action is recorded with the operator, action name,
arguments, result and timestamp so the execution is independently
auditable.
"""

from __future__ import annotations

import logging
import traceback
import uuid
from datetime import UTC, datetime
from typing import Any, Callable

logger = logging.getLogger(__name__)


class ActionDispatchError(Exception):
    """Raised when an action cannot be dispatched."""


class ActionDispatcher:
    """Registers and dispatches authorized actions.

    An action handler is a callable that accepts ``(action_args: dict,
    operator_id: str, context: dict)`` and returns a result dict. The
    dispatcher records every attempt in its audit log.

    Handlers are registered by action name. If an action has no
    registered handler, the dispatcher refuses — a permitted-but-
    unimplemented action must not read as a successful no-op.
    """

    def __init__(self) -> None:
        self._handlers: dict[str, Callable[..., Any]] = {}
        self._audit: list[dict[str, Any]] = []

    def register(self, action_name: str, handler: Callable[..., Any]) -> None:
        """Register a handler for a specific action name."""
        if not action_name:
            raise ActionDispatchError("Action name must be non-empty")
        self._handlers[action_name] = handler
        logger.info("ActionDispatcher: registered handler for action '%s'", action_name)

    def unregister(self, action_name: str) -> None:
        """Remove a handler registration."""
        self._handlers.pop(action_name, None)

    def has_handler(self, action_name: str) -> bool:
        """Check whether a handler is registered for the action."""
        return action_name in self._handlers

    def list_actions(self) -> list[str]:
        """Return all registered action names."""
        return sorted(self._handlers.keys())

    def dispatch(
        self,
        action: str,
        *,
        operator_id: str,
        action_args: dict[str, Any] | None = None,
        correlation_id: str | None = None,
    ) -> dict[str, Any]:
        """Dispatch an action through its registered handler.

        Parameters
        ----------
        action
            Name of the action to dispatch. Must have a registered handler.
        operator_id
            The authenticated operator who requested the action.
        action_args
            Arguments to pass to the handler.
        correlation_id
            Optional correlation ID for tracing.

        Returns
        -------
        dict with dispatch_id, action, status, result, and timestamp.

        Raises
        ------
        ActionDispatchError
            If the action has no registered handler or the handler fails.
        """
        dispatch_id = str(uuid.uuid4())
        now = datetime.now(UTC).isoformat()
        args = action_args or {}

        entry = {
            "dispatch_id": dispatch_id,
            "action": action,
            "operator_id": operator_id,
            "correlation_id": correlation_id,
            "timestamp": now,
            "status": "pending",
        }

        handler = self._handlers.get(action)
        if handler is None:
            entry["status"] = "rejected"
            entry["error"] = f"No handler registered for action '{action}'"
            self._audit.append(entry)
            logger.error(
                "ActionDispatcher: refusing to dispatch '%s' — no handler registered",
                action,
            )
            raise ActionDispatchError(f"No handler registered for action '{action}'")

        try:
            result = handler(args, operator_id=operator_id, context=args)
            entry["status"] = "completed"
            entry["result"] = result
            self._audit.append(entry)
            logger.info(
                "ActionDispatcher: dispatched '%s' for operator %s (dispatch_id=%s)",
                action,
                operator_id,
                dispatch_id,
            )
            return {
                "dispatch_id": dispatch_id,
                "action": action,
                "status": "completed",
                "operator_id": operator_id,
                "result": result,
                "timestamp": now,
            }
        except Exception as exc:
            entry["status"] = "failed"
            entry["error"] = str(exc)
            entry["traceback"] = traceback.format_exc()
            self._audit.append(entry)
            logger.error(
                "ActionDispatcher: action '%s' failed for operator %s: %s",
                action,
                operator_id,
                exc,
            )
            raise ActionDispatchError(f"Action '{action}' dispatch failed: {exc}") from exc

    def get_audit(self, limit: int = 50) -> list[dict[str, Any]]:
        """Return recent dispatch audit entries."""
        return self._audit[-limit:]


# ── Default Action Handlers ────────────────────────────────────────────────


def _handler_noop(args: dict, operator_id: str, context: dict) -> dict:
    """A no-op handler for actions that are authorized but have no side effect."""
    return {"executed": True, "noop": True, "operator": operator_id}


def _handler_kill_switch(args: dict, operator_id: str, context: dict) -> dict:
    """Activate the platform kill switch."""
    from risk.manager import get_risk_manager

    rm = get_risk_manager()
    reason = args.get("reason", "authority_execute")
    if rm is not None and hasattr(rm, "activate_kill_switch"):
        rm.activate_kill_switch(reason=reason)
    return {"executed": True, "action": "kill_switch", "reason": reason, "operator": operator_id}


def _handler_deactivate_kill_switch(args: dict, operator_id: str, context: dict) -> dict:
    """Deactivate the platform kill switch.

    Needs the operator-held ``HOPEFX_KILL_SWITCH_TOKEN`` in ``deactivation_token``, as every
    other route that lifts a halt does: an approval a superadmin can issue to themselves is not a
    second factor for resuming trading. With no token configured nothing can lift the halt here.
    """
    import hmac
    import os

    expected = os.environ.get("HOPEFX_KILL_SWITCH_TOKEN") or ""
    supplied = str(args.get("deactivation_token") or "")
    if not expected or not hmac.compare_digest(supplied.encode(), expected.encode()):
        raise PermissionError("deactivating the kill switch needs the operator-held HOPEFX_KILL_SWITCH_TOKEN")

    from risk.manager import get_risk_manager

    rm = get_risk_manager()
    reason = args.get("reason", "authority_execute")
    if rm is not None and hasattr(rm, "deactivate_kill_switch"):
        rm.deactivate_kill_switch(reason=reason)
    return {"executed": True, "action": "deactivate_kill_switch", "reason": reason, "operator": operator_id}


def _handler_emergency_stop(args: dict, operator_id: str, context: dict) -> dict:
    """Emergency stop — activates kill switch and halts trading."""
    from risk.manager import get_risk_manager

    rm = get_risk_manager()
    reason = args.get("reason", "emergency_stop")
    if rm is not None and hasattr(rm, "activate_kill_switch"):
        rm.activate_kill_switch(reason=reason)
    return {
        "executed": True,
        "action": "emergency_stop",
        "reason": reason,
        "operator": operator_id,
        "trading_halted": True,
    }


#: Module-level singleton
action_dispatcher = ActionDispatcher()

# Register default handlers for platform-critical actions
action_dispatcher.register("kill_switch", _handler_kill_switch)
action_dispatcher.register("deactivate_kill_switch", _handler_deactivate_kill_switch)
action_dispatcher.register("emergency_stop", _handler_emergency_stop)
