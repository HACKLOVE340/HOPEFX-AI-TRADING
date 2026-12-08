"""Order handlers registered by the API layer for packages that may not import it.

``mobile`` may not import ``api`` (package_register.toml), so the mobile v2
order route reads its handler here. ``api.trading`` sets
``mobile_order_handler`` to ``place_mobile_order`` when it is imported. This
module imports nothing, so registering a handler never builds the mobile app
(D1 follow-up: importing ``mobile.api_v2`` from ``api.trading`` built it before
the JWT secret was loaded, leaving a placeholder app with no auth routes).
"""

from __future__ import annotations

from typing import Any

#: ``async (order: dict, claims: dict, idempotency_key: str | None) -> dict``,
#: or None -- the mobile order route then refuses every order (503).
mobile_order_handler: Any = None

#: ``async (trade_id: str, claims: dict) -> dict`` -- the REST close for the
#: caller (``api.trading.close_mobile_trade``), or None -- the mobile trade-close
#: route then refuses every close (503) rather than calling a shared broker.
mobile_close_handler: Any = None
