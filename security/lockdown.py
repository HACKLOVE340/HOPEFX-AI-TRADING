# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
security/lockdown.py
====================
Platform lockdown manager.

Provides a high-level interface to trigger and query system-wide lockdowns.
Delegates to HOPEFXBrain when available; maintains independent state otherwise.
"""

from __future__ import annotations

import logging
from core.task_handles import spawn
import threading
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)

UTC = timezone.utc


class LockdownManager:
    """Manages platform-wide security lockdowns.

    When a lockdown is active all new trading orders are rejected and
    suspicious IPs are blocked.  The lockdown can be manually lifted by a
    superadmin via :meth:`lift`.
    """

    def __init__(self) -> None:
        self._active: bool = False
        self._reason: str = ""
        self._triggered_at: datetime | None = None
        self._triggered_by: str = "system"

    @property
    def is_active(self) -> bool:
        """``True`` when a lockdown is currently in effect."""
        return self._active

    async def trigger(self, reason: str = "manual", triggered_by: str = "superadmin") -> dict[str, Any]:
        """Activate the platform lockdown.

        Args:
            reason:       Human-readable reason for the lockdown.
            triggered_by: Identifier of the actor who triggered it.

        Returns:
            Status dict with ``active``, ``reason``, and ``triggered_at``.
        """
        self._active = True
        self._reason = reason
        self._triggered_at = datetime.now(UTC)
        self._triggered_by = triggered_by
        logger.warning("PLATFORM LOCKDOWN ACTIVATED — reason=%s by=%s", reason, triggered_by)

        # Notify via HOPEFXBrain when available
        try:
            from security.global_fortress import _brain_instance

            if _brain_instance is not None:
                # `spawn`, not `ensure_future`: this is the delegation that makes the
                # lockdown reach the trading brain at all. `self._active` is already
                # True and this function returns `status()` saying "locked" — so a task
                # collected before it runs leaves the flag set and the book still
                # trading, with the whole difference visible only in a traceback nobody
                # reads.
                spawn(
                    _brain_instance.trigger_full_lockdown(f"manual:{reason}"),
                    name=f"lockdown_{reason}",
                )
        except Exception as exc:
            logger.debug("HOPEFXBrain lockdown delegation error: %s", exc)

        return self.status()

    async def lift(self, lifted_by: str = "superadmin") -> dict[str, Any]:
        """Deactivate the platform lockdown.

        Args:
            lifted_by: Identifier of the actor lifting the lockdown.

        Returns:
            Status dict with ``active`` set to ``False``.
        """
        self._active = False
        logger.warning("PLATFORM LOCKDOWN LIFTED by=%s", lifted_by)
        await self._clear_redis_lockdown()
        return self.status()

    async def _clear_redis_lockdown(self) -> None:
        """Delete the ``lockdown:active`` key that ``trigger`` leaves in Redis.

        ``core/health.py`` reads that key to fail the pod's readiness probe, so
        without this a lifted lockdown keeps the pod out of the load balancer
        until the 3600-second TTL expires (MASTER_OUTSTANDING §A16). A Redis
        failure is logged at error level; the in-process state is already lifted.
        """
        try:
            from security.global_fortress import _get_redis

            redis = await _get_redis()
            if redis is None:
                logger.error("Lockdown lifted in-process but Redis is unavailable; lockdown:active not cleared")
                return
            await redis.delete("lockdown:active")
        except Exception as exc:
            logger.error("Lockdown lifted in-process but clearing lockdown:active failed: %s", exc)

    def status(self) -> dict[str, Any]:
        """Return current lockdown state.

        Returns:
            Dict with ``active``, ``reason``, ``triggered_at``, and ``triggered_by``.
        """
        return {
            "active": self._active,
            "reason": self._reason,
            "triggered_at": self._triggered_at.isoformat() if self._triggered_at else None,
            "triggered_by": self._triggered_by,
        }


# Singleton — lock guards against race conditions on multi-threaded startup
_lockdown_instance: LockdownManager | None = None
_lockdown_lock = threading.Lock()


def get_lockdown_manager() -> LockdownManager:
    """Return the singleton :class:`LockdownManager` instance (thread-safe).

    Returns:
        Shared LockdownManager (created on first call).
    """
    global _lockdown_instance  # pylint: disable=global-statement
    if _lockdown_instance is None:
        with _lockdown_lock:
            if _lockdown_instance is None:
                _lockdown_instance = LockdownManager()
    return _lockdown_instance
