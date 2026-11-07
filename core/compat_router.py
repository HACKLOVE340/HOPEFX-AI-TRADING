# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
core/compat_router.py
=====================
Convenience alias endpoints that preserve backwards-compatible URL paths for
external clients, mobile apps, and integration dashboards.

Every endpoint here delegates to the canonical API layer via HTTP redirect
(307 Temporary Redirect) or direct function call — **no hard-coded /
synthetic data is returned from this module**.

Routes exposed (all require ****** unless noted):
    GET  /api/dashboard/stats         → /api/performance/metrics  (307)
    GET  /api/trades                  → /api/trading/trades        (307)
    GET  /api/market-data/live        → /api/trading/prices        (307)
    GET  /api/ai/signals              → /api/trading/signals       (307)
    GET  /api/system/health           → /api/health/live           (307, public)
    GET  /api/risk/metrics            → /api/trading/risk          (307)
    GET  /api/calendar/events         → /api/calendar/upcoming     (307)
    GET  /api/marketplace/items       → /api/monetization/marketplace/featured (307)
    GET  /api/prop-firm/status        → /api/risk/prop-firm-status (307)
    GET  /api/copy-trading/status     → /api/social/copy/active    (307)

Two of these targets were wrong for as long as the module had existed, and the
unit test could not see it: it compared the redirect URL against the same
hand-copied string the docstring carried, so it proved the code matched its own
comment rather than that the destination existed. `/api/market-data/live`
pointed at `/api/trading/price/XAUUSD` and `/api/calendar/events` at
`/api/calendar`; neither path has ever been mounted, so both aliases answered
307 followed immediately by

    {"detail": "No route for GET /api/trading/price/XAUUSD"}

Measured on a running dev server before the fix, and pinned now by
`tests/unit/test_core_compat_router.py::TestEveryTargetIsAReachableRoute`,
which resolves each target against the route table the production app builds
instead of against a string.

Four aliases were removed in the same change, because they could not run:
`/api/nuclear/status`, `/api/performance/metrics`, `/api/admin/users` and
`/api/superadmin/overview` each have a canonical route at *the same path*, and
Starlette matches the first registration. They answered from the canonical
handler, so the alias was unreachable — a route that can never execute, listed
in the schema and reviewed as if it could. `/api/admin/users` made that
dangerous rather than merely untidy: its target `/api/admin/all-users` does not
exist (the admin list is `/api/admin/users` itself), so the day the canonical
route was renamed or gated differently, the alias would have woken up and
answered 404. Measured with an admin token: `GET /api/admin/users` returned
200 JSON, not a 307, and `GET /api/admin/all-users` returned
`{"detail": "No route for GET /api/admin/all-users"}`.
"""

import logging

from fastapi import APIRouter, Depends
from starlette.responses import RedirectResponse

from api.auth import TokenPayload
from api.auth import get_current_user as _get_current_user

logger = logging.getLogger(__name__)

compat_router = APIRouter(prefix="/api", tags=["Convenience Aliases"])


@compat_router.get("/dashboard/stats", summary="Trading dashboard summary stats")
async def dashboard_stats(user: TokenPayload = Depends(_get_current_user)) -> RedirectResponse:
    """Aggregate stats for the main trading dashboard — delegates to /api/performance/metrics."""
    return RedirectResponse(url="/api/performance/metrics", status_code=307)


@compat_router.get("/trades", summary="Recent trade history (alias for /trading/trades)")
async def trades_alias(limit: int = 50, user: TokenPayload = Depends(_get_current_user)) -> RedirectResponse:
    """Return recent closed trades — delegates to /api/trading/trades."""
    # Clamp limit to a safe integer range before embedding in the redirect URL
    # (CodeQL: avoid untrusted input flowing unsanitised into the redirect URL).
    _safe_limit = max(1, min(int(limit), 1000))
    return RedirectResponse(url=f"/api/trading/trades?limit={_safe_limit}", status_code=307)


@compat_router.get("/market-data/live", summary="Live XAU/USD market data")
async def market_data_live(user: TokenPayload = Depends(_get_current_user)) -> RedirectResponse:
    """Live or last-known quotes for the tracked symbols — delegates to /api/trading/prices.

    The previous target, ``/api/trading/price/XAUUSD``, was never a route; the
    canonical quote surface is ``/api/trading/prices``, which returns the same
    ``PriceQuote`` shape per symbol (XAUUSD included) rather than one symbol's
    worth of it. Kept as a redirect rather than reimplemented here so there is
    one source of quotes, and no second place for synthetic data to appear.
    """
    return RedirectResponse(url="/api/trading/prices", status_code=307)


@compat_router.get("/ai/signals", summary="AI trading signals (alias for /trading/signals)")
async def ai_signals_alias(user: TokenPayload = Depends(_get_current_user)) -> RedirectResponse:
    """Return active AI trading signals — delegates to /api/trading/signals."""
    return RedirectResponse(url="/api/trading/signals", status_code=307)


@compat_router.get("/system/health", summary="System health overview (alias for /api/health/live)")
async def system_health_alias() -> RedirectResponse:
    """Return system health status — delegates to /api/health/live (public endpoint)."""
    return RedirectResponse(url="/api/health/live", status_code=307)


@compat_router.get("/risk/metrics", summary="Risk metrics snapshot (alias for /trading/risk)")
async def risk_metrics_alias(user: TokenPayload = Depends(_get_current_user)) -> RedirectResponse:
    """Return current risk metrics — delegates to /api/trading/risk."""
    return RedirectResponse(url="/api/trading/risk", status_code=307)


@compat_router.get("/calendar/events", summary="Economic calendar events (alias for /calendar/upcoming)")
async def calendar_events_alias(user: TokenPayload = Depends(_get_current_user)) -> RedirectResponse:
    """Upcoming economic calendar events — delegates to /api/calendar/upcoming.

    ``/api/calendar`` was never a route; the calendar router is mounted at
    ``/api/calendar`` as a prefix and only serves sub-paths. ``/upcoming`` is
    the sub-path that carries this alias's documented meaning ("upcoming
    economic calendar events"), and it needs no query parameters.
    """
    return RedirectResponse(url="/api/calendar/upcoming", status_code=307)


@compat_router.get("/marketplace/items", summary="Marketplace strategies and items")
async def marketplace_items(user: TokenPayload = Depends(_get_current_user)) -> RedirectResponse:
    """Return featured marketplace items — delegates to /api/monetization/marketplace/featured."""
    return RedirectResponse(url="/api/monetization/marketplace/featured", status_code=307)


@compat_router.get("/prop-firm/status", summary="Prop firm challenge status")
async def prop_firm_status(user: TokenPayload = Depends(_get_current_user)) -> RedirectResponse:
    """Return active prop firm challenge status — delegates to /api/risk/prop-firm-status."""
    return RedirectResponse(url="/api/risk/prop-firm-status", status_code=307)


@compat_router.get("/copy-trading/status", summary="Copy trading status")
async def copy_trading_status(user: TokenPayload = Depends(_get_current_user)) -> RedirectResponse:
    """Return copy trading relationships — delegates to /api/social/copy/active."""
    return RedirectResponse(url="/api/social/copy/active", status_code=307)
