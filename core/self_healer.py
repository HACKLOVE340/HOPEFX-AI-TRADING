# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
Compatibility shim: core.self_healer → security.self_healer.

The canonical SelfHealer implementation lives in security/self_healer.py.
This shim re-exports it under the core.self_healer namespace so that
existing callers (celery_app.py, etc.) don't need to be changed.

Also provides:
  get_self_healer()  — alias for security.self_healer.get_healer()
  SelfHealer         — re-export of the class
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from security.self_healer import SelfHealer, get_healer

logger = logging.getLogger(__name__)


async def _scan_wrapper(healer: SelfHealer) -> dict[str, Any]:
    """
    Thin wrapper that calls _scan_integrity() and returns a standardised
    actions_taken dict expected by celery_app.self_healer_scan.
    """
    try:
        await healer._scan_integrity()
        drift_events = list(healer._drift_events)[-10:]
        return {
            "actions_taken": [
                {"type": "drift_alert", "path": e.get("path"), "drift_type": e.get("type")}
                for e in drift_events
                if e.get("ts", "") > getattr(healer, "_last_celery_scan_ts", "")
            ],
            "scan_failed": False,
        }
    except Exception as exc:
        # Report the failure. The previous version returned the same empty
        # actions_taken as a healthy scan that found nothing, so a broken healer
        # was indistinguishable from a quiet one at every layer above this.
        logger.warning("self-healer scan failed: %s", exc)
        return {"actions_taken": [], "scan_failed": True, "error": str(exc)}


class _SelfHealerProxy:
    """
    Proxy that wraps a SelfHealer instance and exposes the scan() method
    expected by celery_app.self_healer_scan.
    """

    def __init__(self, healer: SelfHealer) -> None:
        self._healer = healer

    async def scan(self) -> dict[str, Any]:
        result = await _scan_wrapper(self._healer)
        # Advance the watermark ONLY when the scan actually completed. Measured
        # 2026-11-14: `_scan_wrapper` swallows every exception and returns
        # {"actions_taken": []}, and the watermark advanced unconditionally — so a
        # scan that failed because the integrity store was unreachable reported
        # "nothing to do" AND moved the cutoff past the outage window. Drift that
        # occurred while the healer was blind was then filtered out of every
        # later scan as older than the watermark, permanently and silently.
        # A failed scan must leave the cutoff where it was so the next successful
        # one still sees the window it missed.
        if not result.get("scan_failed"):
            object.__setattr__(self._healer, "_last_celery_scan_ts", datetime.now(timezone.utc).isoformat())
        return result

    def __getattr__(self, name: str) -> Any:
        return getattr(self._healer, name)


def get_self_healer() -> _SelfHealerProxy:
    """
    Return the SelfHealer singleton wrapped in a proxy that exposes scan().

    Drop-in replacement for the (non-existent) core.self_healer.get_self_healer()
    call in celery_app.py.
    """
    return _SelfHealerProxy(get_healer())


__all__ = ["SelfHealer", "get_healer", "get_self_healer"]
