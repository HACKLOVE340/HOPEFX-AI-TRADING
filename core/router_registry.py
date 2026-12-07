# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
core/router_registry.py
=======================
All FastAPI router registrations in one place.

Extracted from app.py to keep the application entry point under 300 lines.

Usage
-----
    from core.router_registry import register_routers
    register_routers(app, feature_flags, graphql_router, signals_router)
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Iterator
from typing import Any

from fastapi import FastAPI, WebSocket
from fastapi.routing import APIRoute

logger = logging.getLogger(__name__)

# ── Deduplication registry ────────────────────────────────────────────────────
# Tracks (method, path) pairs already registered so that compat/alias routers
# do not create duplicate routes that cause FastAPI to match the wrong handler.
_registered_routes: set[tuple[str, str]] = set()


def _scan_tick_rows(symbol: str, limit: int) -> list[dict[str, Any]]:
    """Return tick-store rows as mappings for the read-only anomaly detector."""
    from data_layer.tick_store import get_tick_store

    records = get_tick_store().query(symbol, limit=limit).to_dict(orient="records")
    return [{str(key): value for key, value in record.items()} for record in records]


def iter_api_routes(routes: Iterable[Any], _prefix: str = "") -> Iterator[APIRoute]:
    """
    Recursively yield every APIRoute reachable from *routes*, with `.path`
    corrected to the true, fully-dispatchable path.

    Starlette (as of the version this pins to) no longer flattens an included
    router's routes onto app.routes at include_router() time — each inclusion
    is instead recorded as an opaque ``_IncludedRouter`` wrapper holding the
    original router on ``.original_router``, only expanded internally at
    request-dispatch time. Any code that walks ``app.routes`` looking for
    ``APIRoute`` instances (dedup bookkeeping, auth-coverage checks, route-count
    tests, WHITELIST verification, …) must descend into that wrapper explicitly
    or it will silently see almost nothing.

    Worse, when a router is included into ANOTHER router that is itself later
    included into the app (two or more inclusion levels — e.g. api/superadmin's
    aggregate router including api/superadmin/nuclear_controls's router), each
    ``APIRoute.path`` only reflects the prefix baked in by its OWN immediate
    router — prefixes contributed by ancestor inclusions are tracked
    separately, on each ``_IncludedRouter.include_context.prefix``, and are
    NEVER applied to the leaf route's `.path` itself. Reading `.path` naively
    on a multi-level-nested route therefore returns a path that is missing its
    ancestors' prefixes entirely (e.g. "/nuclear/halt" instead of the real
    "/api/superadmin/nuclear/halt") — confirmed by testing the real endpoint:
    the short path 404s/405s while the fully-prefixed one correctly dispatches.
    This function accumulates the prefix through the recursion and returns a
    shallow copy of each route with `.path` corrected, so callers see the same
    path FastAPI actually dispatches on. The original route objects (used for
    real request routing) are never mutated.
    """
    import copy

    for r in routes:
        if isinstance(r, APIRoute):
            full_path = _prefix.rstrip("/") + "/" + r.path.lstrip("/") if _prefix else r.path
            if full_path == r.path:
                yield r
            else:
                r2 = copy.copy(r)
                r2.path = full_path
                yield r2
        else:
            original = getattr(r, "original_router", None)
            if original is not None and hasattr(original, "routes"):
                ctx = getattr(r, "include_context", None)
                sub_prefix = (getattr(ctx, "prefix", "") or "") if ctx is not None else ""
                if _prefix and sub_prefix:
                    combined = _prefix.rstrip("/") + "/" + sub_prefix.lstrip("/")
                else:
                    combined = _prefix or sub_prefix
                yield from iter_api_routes(original.routes, combined)


def _require_on_every_route(router: Any, dependency: Any) -> None:
    """Attach ``Depends(dependency)`` to every API route already on *router*.

    Done the way ``APIRoute.__init__`` attaches a router's own dependencies: the
    dependency is added to ``route.dependencies`` (which ``include_router`` and the
    /api/v1 alias copy) and to the route's dependant (which runs it), so the
    requirement is on the leaf route where the authorization matrix measures it.
    """
    from fastapi import Depends
    from fastapi.dependencies.utils import get_parameterless_sub_dependant

    for route in router.routes:
        if not isinstance(route, APIRoute):
            continue
        if any(getattr(d, "dependency", None) is dependency for d in route.dependencies):
            continue  # already attached (the registry can run more than once per process)
        dep = Depends(dependency)
        route.dependencies.append(dep)
        route.dependant.dependencies.insert(0, get_parameterless_sub_dependant(depends=dep, path=route.path_format))


def _ws_access_token(websocket: Any) -> str:
    """The access token a WebSocket handshake carries: Authorization header or ``?token=``."""
    header = str(websocket.headers.get("authorization", ""))
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return str(websocket.query_params.get("token", "") or "")


async def _require_ws_handshake_token(websocket: WebSocket) -> None:
    """Refuse the handshake (before ``accept()``) unless it carries a valid access token."""
    from fastapi import WebSocketException

    token = _ws_access_token(websocket)
    if not token:
        raise WebSocketException(code=1008, reason="authentication required")
    try:
        from auth.jwt import decode_access_token

        decode_access_token(token)
    except Exception as exc:  # any decode failure is a refusal, never an open socket
        logger.debug("market-data websocket token refused: %s", type(exc).__name__)
        raise WebSocketException(code=1008, reason="invalid or expired token") from None


def _require_ws_token(router: Any) -> None:
    """Gate every WebSocket route on *router* behind a valid access token.

    ``_require_on_every_route`` only reaches ``APIRoute``; a WebSocket route is an
    ``APIWebSocketRoute`` and would keep accepting anonymous callers. The check runs as a
    route dependency, so it fires before the handler's ``accept()`` and no data is sent to a
    refused caller.
    """
    from fastapi import Depends
    from fastapi.dependencies.utils import get_parameterless_sub_dependant
    from fastapi.routing import APIWebSocketRoute

    for route in router.routes:
        if not isinstance(route, APIWebSocketRoute):
            continue
        if any(getattr(d, "dependency", None) is _require_ws_handshake_token for d in route.dependencies):
            continue  # already attached
        dep = Depends(_require_ws_handshake_token)
        route.dependencies.append(dep)
        route.dependant.dependencies.insert(0, get_parameterless_sub_dependant(depends=dep, path=route.path_format))


def _include_router_deduped(app: FastAPI, router: Any, **kwargs: Any) -> None:
    """
    Include a router on *app*, skipping any routes whose (method, full-path)
    pair is already registered.

    The dedup key uses the *full* path (effective_prefix + route.path) so it
    matches the paths that FastAPI stores on app.routes after include_router.
    The effective prefix is the mount-time prefix kwarg (if supplied) combined
    with the router's own prefix, to correctly handle routers that carry no
    built-in prefix (e.g. the nuclear router mounted at /api/nuclear).
    """
    mount_prefix = kwargs.get("prefix", "") or ""
    router_prefix = getattr(router, "prefix", "") or ""

    def _relative_path(route_path: str) -> str:
        """Strip the router's own baked-in prefix from route_path, if present.

        Newer FastAPI/Starlette bakes an APIRouter's own `prefix` into each
        route's `.path` at route-definition time, rather than deferring that
        to include_router() as older versions did. Detect and strip it so the
        rest of this function can keep treating route paths as relative,
        regardless of which behaviour the installed FastAPI version has.

        A route declared as ``@router.get("")`` sits exactly at the prefix, so
        its relative path is the empty string — **not** ``"/"``. Returning
        ``"/"`` there is what published `/api/indicators/` alongside
        `/api/indicators` when the two indicator routers collided (S-32): the
        remount below re-added the route one character off its real path, and
        two different subsystems then answered the same URL with and without a
        trailing slash.

        The prefix is only stripped on a segment boundary, so a router at
        ``/api/ml`` does not mangle a route at ``/api/mlops``.
        """
        if router_prefix and route_path.startswith(router_prefix):
            remainder = route_path[len(router_prefix) :]
            if remainder == "" or remainder.startswith("/"):
                return remainder
        return route_path

    def _full_path(route_path: str) -> str:
        """Combine mount prefix + router prefix + relative route path."""
        rel = _relative_path(route_path)
        if mount_prefix and router_prefix:
            prefix = mount_prefix.rstrip("/") + "/" + router_prefix.lstrip("/")
        else:
            prefix = mount_prefix or router_prefix
        if not prefix:
            return rel or "/"
        if not rel:
            return prefix.rstrip("/")
        return prefix.rstrip("/") + "/" + rel.lstrip("/")

    skipped = 0
    for route in router.routes:
        if not isinstance(route, APIRoute):
            continue
        full = _full_path(route.path)
        for method in route.methods or {"GET"}:
            key = (method.upper(), full)
            if key in _registered_routes:
                skipped += 1
                logger.debug(
                    "Router dedup: skipping duplicate %s %s (already registered)",
                    method,
                    full,
                )

    if skipped:
        # Build a filtered router with only non-duplicate routes
        from fastapi import APIRouter as _APIRouter

        filtered = _APIRouter(
            prefix=router.prefix,
            tags=router.tags,
            dependencies=router.dependencies,
            default_response_class=router.default_response_class,
        )
        for route in router.routes:
            if not isinstance(route, APIRoute):
                # Non-API routes (WebSocket, Mount, etc.) — always include
                filtered.routes.append(route)
                continue
            full = _full_path(route.path)
            methods = route.methods or {"GET"}
            if any((m.upper(), full) in _registered_routes for m in methods):
                continue
            filtered.add_api_route(
                _relative_path(route.path),
                route.endpoint,
                methods=list(methods),
                response_model=route.response_model,
                status_code=route.status_code,
                tags=list(route.tags) if route.tags else None,
                summary=route.summary,
                description=route.description,
                include_in_schema=route.include_in_schema,
                dependencies=route.dependencies,
                name=route.name,
            )
        app.include_router(filtered, **kwargs)
    else:
        app.include_router(router, **kwargs)

    # Record all routes now on the app (full paths as FastAPI stores them).
    # Must descend into _IncludedRouter wrappers — see iter_api_routes().
    for route in iter_api_routes(app.routes):
        for method in route.methods or {"GET"}:
            _registered_routes.add((method.upper(), route.path))


def register_routers(
    app: FastAPI,
    feature_flags: Any,
    graphql_router: Any | None = None,
    graphql_available: bool = False,
    signals_router: Any | None = None,
) -> None:
    """Register all API routers on *app*, respecting feature flags."""
    # Reset dedup registry for this registration pass (supports test isolation)
    _registered_routes.clear()

    # ── Core routers (always on) ──────────────────────────────────────────────
    from api.accounts import router as accounts_router
    from api.admin import router as admin_router
    from api.admin_jobs import router as admin_jobs_router
    from api.admin_improve import router as admin_improve_router
    from api.analysis import router as analysis_router
    from api.backtesting import _compat_router as backtesting_compat_router
    from api.backtesting import router as backtesting_router
    from api.ai_core import router as ai_core_router
    from api.ai_os import router as ai_os_router
    from api.ai_presence_signals import router as ai_presence_signals_router
    from api.privacy_consent import router as privacy_consent_router
    from api.presence_turn import router as presence_turn_router
    from api.presence_character import router as presence_character_router
    from api.presence_world_page import router as presence_world_page_router
    from api.presence_voice import router as presence_voice_router
    from api.ai_core_actions import router as ai_core_actions_router
    from api.ai_core_jobs import router as ai_core_jobs_router
    from api.ai_core_tasks import router as ai_core_tasks_router
    from api.ai_core_thread import router as ai_core_thread_router
    from api.redteam import router as redteam_router
    from api.telephony_webhook import router as telephony_webhook_router
    from api.devices import router as devices_router
    from api.geospatial import router as geospatial_router
    from api.ai_memory import router as ai_memory_router
    from api.ai_notifications import router as ai_notifications_router
    from api.brain import router as brain_router
    from api.support import router as support_router
    from api.broker import router as broker_router
    from api.calendar import router as calendar_router
    from api.chat import router as chat_router
    from api.professional_control_plane import router as control_plane_router
    from api.safe_agent_platform import router as safe_agent_platform_router
    from api.nucleus import router as nucleus_router

    # Registered here, not only in api/server.py::create_api_app: production runs
    # `python app.py`, which registers routers through this module. create_api_app
    # is called only from within api/server.py itself, so a router registered
    # there alone has no reachable endpoints on the running app -- which is what
    # security/code_analyzer.py's broken_router rule caught here.
    from api.superadmin.ai_operations import router as superadmin_ai_operations_router
    from api.explain import router as explain_router
    from api.health import router as health_router

    # The old static landing (api/landing.py + templates/landing.html) has been
    # REMOVED. It shadowed the live React SPA landing (frontend LandingPage.tsx,
    # which has the real-time WebSocket price ticker). With it gone, '/' and
    # '/landing' fall through to the SPA catch-all in core/page_routes.py and
    # render the live landing page.
    from api.pages import router as pages_router
    from api.macro import router as macro_router
    from api.ml import router as ml_router
    from api.ml_anomaly import router as ml_anomaly_router
    from api.mobile import router as mobile_router
    from api.monetization import router as monetization_router
    from api.online_learner import router as online_learner_router
    from api.payments import router as payments_router
    from api.performance import router as performance_router
    from api.platform import router as platform_router
    from api.portfolio import router as portfolio_router
    from api.portfolio_allocator import router as portfolio_allocator_router
    from api.profiles import router as profiles_router
    from api.prop_firm import router as prop_firm_router
    from api.settings import router as settings_router
    from api.settings_extended import router as settings_extended_router
    from api.settings_new_endpoints import router as settings_new_router
    from api.web_vitals import router as web_vitals_router
    from api.social_feed import _copy_router as social_copy_router
    from api.social_feed import _copy_alias_router as social_copy_alias_router
    from api.social_feed import _social_feed_ws_router as social_feed_ws_router
    from api.social_feed import _lb_compat_router as social_lb_compat_router
    from api.social_feed import leaderboard_router as social_leaderboard_router
    from api.social_feed import router as social_feed_router
    from api.status import router as status_router
    from api.tracing import router as tracing_router
    from api.trading import router as trading_router
    from api.whitelabel_admin import router as whitelabel_router
    from auth.router import router as auth_router

    # New routers added for full frontend coverage
    try:
        from api.notifications import router as notifications_router

        _notifications_router = notifications_router
    except Exception as _e:
        logger.warning("Notifications router not loaded: %s", _e)
        _notifications_router = None

    try:
        from api.community_chat import router as community_chat_router
        from api.community_chat import ws_router as community_chat_ws_router

        _community_chat_router = community_chat_router
        _community_chat_ws_router = community_chat_ws_router
    except Exception as _e:
        logger.warning("Community chat router not loaded: %s", _e)
        _community_chat_router = None
        _community_chat_ws_router = None

    try:
        from api.kyc import kyc_alias_router as _kyc_alias_router

        _kyc_alias = _kyc_alias_router
    except Exception as _e:
        logger.warning("KYC alias router not loaded: %s", _e)
        _kyc_alias = None

    try:
        from api.webhooks import router as _webhooks_router

        _webhooks = _webhooks_router
    except Exception as _e:
        logger.warning("Webhooks router not loaded: %s", _e)
        _webhooks = None

    try:
        from api.voice import router as _voice_router

        _voice = _voice_router
    except Exception as _e:
        logger.warning("Voice router not loaded: %s", _e)
        _voice = None

    for _router in [
        auth_router,
        trading_router,
        admin_router,
        admin_jobs_router,
        admin_improve_router,
        ai_presence_signals_router,
        privacy_consent_router,
        presence_turn_router,
        presence_character_router,
        presence_world_page_router,
        presence_voice_router,
        analysis_router,
        monetization_router,
        backtesting_router,
        backtesting_compat_router,
        online_learner_router,
        chat_router,
        prop_firm_router,
        performance_router,
        explain_router,
        macro_router,
        broker_router,
        payments_router,
        settings_router,
        settings_extended_router,
        settings_new_router,
        web_vitals_router,
        status_router,
        brain_router,
        calendar_router,
        control_plane_router,
        safe_agent_platform_router,
        nucleus_router,
        superadmin_ai_operations_router,
        ai_core_router,
        ai_os_router,
        ai_core_actions_router,
        redteam_router,
        ai_core_tasks_router,
        ai_core_jobs_router,
        ai_core_thread_router,
        telephony_webhook_router,
        devices_router,
        geospatial_router,
        ai_notifications_router,
        ai_memory_router,
        support_router,
        profiles_router,
        social_feed_router,
        social_leaderboard_router,
        social_copy_router,
        social_copy_alias_router,
        social_feed_ws_router,
        social_lb_compat_router,
        mobile_router,
        whitelabel_router,
        platform_router,
        ml_router,
        ml_anomaly_router,
        accounts_router,
        portfolio_router,
        portfolio_allocator_router,
        health_router,
        tracing_router,
        pages_router,
    ]:
        _include_router_deduped(app, _router)

    # Register optional new routers
    for _opt_router, _name in [
        (_notifications_router, "Notifications"),
        (_community_chat_router, "Community Chat REST"),
        (_community_chat_ws_router, "Community Chat WS"),
        (_kyc_alias, "KYC alias"),
        (_webhooks, "Webhooks (TradingView)"),
        (_voice, "Voice (cloud TTS/STT)"),
    ]:
        if _opt_router is not None:
            try:
                _include_router_deduped(app, _opt_router)
                logger.info("%s router registered", _name)
            except Exception as _re:
                logger.warning("%s router registration failed: %s", _name, _re)

    logger.info("Health router registered (/api/health)")
    logger.info("Analysis router registered (/api/analysis)")
    logger.info("Tracing router registered (/api/tracing)")
    logger.info("ML anomaly router registered (/api/ml/anomaly)")
    logger.info("Portfolio allocator router registered (/api/portfolio/allocator)")
    logger.info(
        "Pages router registered (/login, /register, /about, /privacy, /terms, /security, /marketplace, /affiliate, /docs/*)"
    )

    # ── Feature-gated routers ─────────────────────────────────────────────────
    if feature_flags.TWO_FACTOR_AUTH:
        from api.two_factor import router as two_factor_router

        _include_router_deduped(app, two_factor_router)
        logger.info("Two-factor auth router registered (/api/2fa)")
    else:
        logger.debug("TWO_FACTOR_AUTH disabled — set FEATURE_TWO_FACTOR_AUTH=true to enable")

    if feature_flags.WATCHLIST:
        from api.watchlist import router as watchlist_router

        _include_router_deduped(app, watchlist_router)
        logger.info("Watchlist router registered (/api/watchlist)")
    else:
        logger.debug("WATCHLIST disabled — set FEATURE_WATCHLIST=true to enable")

    if feature_flags.TRADE_JOURNAL:
        from api.journal import router as journal_router

        _include_router_deduped(app, journal_router)
        logger.info("Trade journal router registered (/api/journal)")
    else:
        logger.debug("TRADE_JOURNAL disabled — set FEATURE_TRADE_JOURNAL=true to enable")

    # Billing is registered unconditionally. It used to sit behind
    # FEATURE_BILLING_SUBSCRIPTION, which hid all 31 of its endpoints — including
    # /balance and /transactions, which the Wallet page calls on every load and
    # which need no payment provider at all (/balance reads the broker account;
    # /transactions documents that it returns an empty list when nothing is
    # configured). With billing off, that page showed the user two red 404s.
    #
    # The flag's own description says it governs "GET /api/billing/subscription",
    # a single endpoint — so its blast radius was 31x its stated scope, and the
    # platform's diagnostics reported the consequence as
    # "route_families CRITICAL — every page under a missing prefix will 404".
    #
    # Money-moving endpoints now carry require_payments_configured and answer 503
    # ("exists, not configured yet") instead of 404 ("does not exist"). The Stripe
    # webhook keeps its own fail-closed check: verify_webhook raises in production
    # when STRIPE_WEBHOOK_SECRET is absent, so registering it never accepts an
    # unsigned event.
    from api.billing import router as billing_router

    _include_router_deduped(app, billing_router)
    if feature_flags.BILLING_SUBSCRIPTION:
        logger.info("Billing router registered (/api/billing)")
    else:
        logger.info(
            "Billing router registered (/api/billing) — FEATURE_BILLING_SUBSCRIPTION is off, "
            "so payment endpoints answer 503 until a provider is configured. Account balance "
            "and transaction history are unaffected."
        )

    # ── Public pricing catalogue (/api/pricing) — no auth required ────────────
    try:
        from api.pricing import router as pricing_router

        if pricing_router is not None:
            _include_router_deduped(app, pricing_router)
            logger.info("Pricing router registered (/api/pricing)")
    except Exception as _pricing_err:
        logger.warning("Pricing router not registered: %s", _pricing_err)

    # ── Video tutorials / Academy (/api/tutorials) ────────────────────────────
    try:
        from api.tutorials import router as tutorials_router

        if tutorials_router is not None:
            _include_router_deduped(app, tutorials_router)
            logger.info("Tutorials router registered (/api/tutorials)")
    except Exception as _tut_err:
        logger.warning("Tutorials router not registered: %s", _tut_err)

    if feature_flags.ADVANCED_TRADING:
        from api.advanced_trading import _adv_router as advanced_compat_router
        from api.advanced_trading import public_router as advanced_public_router
        from api.advanced_trading import router as advanced_router

        _include_router_deduped(app, advanced_router)
        _include_router_deduped(app, advanced_compat_router)
        # public_router carries no auth dependency — shared backtest view
        _include_router_deduped(app, advanced_public_router)
        logger.info("Advanced trading router registered (/api/advanced)")
    else:
        logger.debug("ADVANCED_TRADING disabled — set FEATURE_ADVANCED_TRADING=true to enable")

    if feature_flags.PRICE_ALERTS:
        from api.alerts import router as alerts_router

        _include_router_deduped(app, alerts_router)
        logger.info("Price alerts router registered (/api/alerts)")
    else:
        logger.debug("PRICE_ALERTS disabled — set FEATURE_PRICE_ALERTS=true to enable")

    # ── Signals router ────────────────────────────────────────────────────────
    if signals_router is not None:
        _include_router_deduped(app, signals_router)
        logger.info("Signals router registered (/api/signals)")
    else:
        # Always register signals router even when not passed explicitly
        try:
            from api.signals import create_signals_router as _create_sig_router

            _sig_router = _create_sig_router()
            if _sig_router is not None:
                _include_router_deduped(app, _sig_router)
                logger.info("Signals router auto-registered (/api/signals)")
        except Exception as _sig_err:
            logger.warning("Signals router not registered: %s", _sig_err)

    # ── GraphQL ───────────────────────────────────────────────────────────────
    if feature_flags.GRAPHQL_API and graphql_available and graphql_router is not None:
        # include_in_schema=False: strawberry uses from __future__ import annotations
        # internally, making Request/Response params ForwardRefs that pydantic v2
        # cannot resolve during OpenAPI schema generation.  The GraphQL endpoint
        # is self-documenting via GraphiQL; it does not need OpenAPI coverage.
        _include_router_deduped(app, graphql_router, prefix="/graphql", include_in_schema=False)
        logger.info("GraphQL endpoint mounted at /graphql")
    elif graphql_available and not feature_flags.GRAPHQL_API:
        logger.debug("GRAPHQL_API disabled — set FEATURE_GRAPHQL_API=true to enable")

    # ── Security fixes (LLM auto-heal queue + GitHub PR pipeline) ─────────────
    #
    # Registered BEFORE security.global_fortress deliberately. Both declare
    # /api/security/fixes, /fixes/approve and /fixes/decline, so whichever is
    # included first wins and the other's copies are deduped away. This one is
    # the dedicated implementation and is the better winner on every count
    # (S-32): it takes a `limit`, tolerates a malformed queue record instead of
    # 500ing the whole listing, validates bodies through typed models (the
    # decline reason among them), and — the one that matters — approves a fix
    # without requiring the security brain to be running, where the
    # global_fortress copy answers 503 "Security brain not started". Both carry
    # the same require_role("admin") gate, so this is not an auth question.
    try:
        from api.security.fixes import router as fixes_router

        _include_router_deduped(app, fixes_router)
        logger.info("Security fixes router registered (/api/security/fixes)")
    except Exception as _fixes_err:
        logger.warning("Security fixes router not registered: %s", _fixes_err)

    # ── Security: HOPEFXBrain (/api/security/*) ───────────────────────────────
    # Eager module-level router — delegates to get_brain() at request time so
    # the live instance created by start_brain() is used once startup completes.
    try:
        from security.global_fortress import security_router as _security_router

        _include_router_deduped(app, _security_router)
        logger.info("Security brain router registered (/api/security/*)")
    except Exception as _brain_err:
        logger.warning("Security brain router not registered: %s", _brain_err)

    # ── Security: SelfHealer (/api/security/heal/*) ───────────────────────────
    try:
        from security.self_healer import heal_router as _heal_router

        _include_router_deduped(app, _heal_router)
        logger.info("SelfHealer router registered (/api/security/heal/*)")
    except Exception as _heal_err:
        logger.warning("SelfHealer router not registered: %s", _heal_err)

    # ── Security: AntivirusScanner (/api/security/av/*) ───────────────────────
    try:
        from security.antivirus import av_router as _av_router

        _include_router_deduped(app, _av_router)
        logger.info("Antivirus router registered (/api/security/av/*)")
    except Exception as _av_err:
        logger.warning("Antivirus router not registered: %s", _av_err)

    # ── Custom Indicators (/api/custom-indicators) ───────────────────────────
    #
    # Deliberately *not* /api/indicators: that prefix belongs to
    # api/advanced_trading.py, which serves formula-based chart overlays from
    # a different store. Both used to be mounted on it — see S-32 and the
    # module docstring in api/custom_indicators.py.
    try:
        from api.custom_indicators import router as custom_indicators_router

        _include_router_deduped(app, custom_indicators_router)
        logger.info("Custom indicators router registered (/api/custom-indicators)")
    except Exception as _ci_err:
        logger.warning("Custom indicators router not registered: %s", _ci_err)

    # ── TCA (Transaction Cost Analysis) ──────────────────────────────────────
    try:
        from api.tca import router as tca_router

        _include_router_deduped(app, tca_router)
        logger.info("TCA router registered (/api/tca)")
    except Exception as _tca_err:
        logger.warning("TCA router not registered: %s", _tca_err)

    # ── P&L Dashboard ─────────────────────────────────────────────────────────
    try:
        from api.pnl_dashboard import router as pnl_router

        _include_router_deduped(app, pnl_router)
        logger.info("P&L dashboard router registered (/api/pnl)")
    except Exception as _pnl_err:
        logger.warning("P&L dashboard router not registered: %s", _pnl_err)

    # ── Saved views (/api/saved-views) ────────────────────────────────────────
    try:
        from api.saved_views import router as saved_views_router

        _include_router_deduped(app, saved_views_router)
        logger.info("Saved views router registered (/api/saved-views)")
    except Exception as _sv_err:
        logger.warning("Saved views router not registered: %s", _sv_err)

    # ── Risk Calculator (/api/risk/live-price, /api/risk/calculator) ──────────
    try:
        from api.risk_calculator import router as risk_calc_router

        _include_router_deduped(app, risk_calc_router)
        logger.info("Risk calculator router registered (/api/risk)")
    except Exception as _rc_err:
        logger.warning("Risk calculator router not registered: %s", _rc_err)

    # ── SuperAdmin ────────────────────────────────────────────────────────────
    try:
        from api.superadmin import router as superadmin_router

        _include_router_deduped(app, superadmin_router)
        logger.info("SuperAdmin router registered (/api/superadmin)")
    except Exception as _sa_err:
        logger.warning("SuperAdmin router not registered: %s", _sa_err)

    # ── Nuclear strategy ──────────────────────────────────────────────────────
    try:
        from api.nuclear import router as nuclear_router
        from api.nuclear_strategy import router as nuclear_strategy_router

        _include_router_deduped(
            app,
            nuclear_router,
            prefix="/api/nuclear",
            tags=["nuclear"],
        )
        _include_router_deduped(
            app,
            nuclear_strategy_router,
            prefix="/api/nuclear-strategy",
            tags=["nuclear-strategy"],
        )
        logger.info("Nuclear routers registered (/api/nuclear, /api/nuclear-strategy)")
    except Exception as _nuc_err:
        logger.warning("Nuclear routers not registered: %s", _nuc_err)

    # ── KYC ───────────────────────────────────────────────────────────────────
    try:
        from api.kyc import router as kyc_router

        _include_router_deduped(app, kyc_router)
        logger.info("KYC router registered (/kyc)")
    except Exception as _kyc_err:
        logger.warning("KYC router not registered: %s", _kyc_err)

    # ── Chaos / mutation testing ──────────────────────────────────────────────
    try:
        from api.chaos import router as chaos_router

        _include_router_deduped(app, chaos_router)
        logger.info("Chaos router registered (/api/chaos)")
    except Exception as _chaos_err:
        logger.warning("Chaos router not registered: %s", _chaos_err)

    # ── Data layer (orchestrator) ─────────────────────────────────────────────
    try:
        from api.data_layer import router as data_layer_router

        _include_router_deduped(app, data_layer_router)
        logger.info("Data layer router registered (/api/data-layer)")
    except Exception as _dl_err:
        logger.warning("Data layer router not registered: %s", _dl_err)

    # (api/security/fixes.py is registered further up, ahead of
    # security.global_fortress — see the note there.)

    # ── Security dashboard (attacks, lockdown, heal, AV) ──────────────────────
    try:
        from api.security_dashboard import router as sec_dashboard_router

        _include_router_deduped(app, sec_dashboard_router)
        logger.info("Security dashboard router registered (/api/security/*)")
    except Exception as _sec_err:
        logger.warning("Security dashboard router not registered: %s", _sec_err)

    # ── Market data streaming (/api/stream) ───────────────────────────────────
    if feature_flags.MARKET_DATA_STREAMING:
        try:
            from api.auth import get_current_user as _md_caller
            from data.streaming import router as streaming_router

            # T0-02 (owner decision 2026-11-27): market data requires a token. Attached
            # here because the data package may not import api (package boundaries);
            # per route, so websocket routes keep their own handshake.
            _require_on_every_route(streaming_router, _md_caller)
            _require_ws_token(streaming_router)  # the WebSocket route is not an APIRoute
            _include_router_deduped(app, streaming_router)
            logger.info("Market data streaming router registered (/api/stream)")
        except Exception as _stream_err:
            logger.warning("Market data streaming router not registered: %s", _stream_err)
    else:
        logger.debug("MARKET_DATA_STREAMING disabled — set FEATURE_MARKET_DATA_STREAMING=true to enable")

    # ── Depth of Market (/api/dom) ────────────────────────────────────────────
    if feature_flags.DEPTH_OF_MARKET:
        try:
            from api.auth import get_current_user as _md_caller
            from data.depth_of_market import router as dom_router

            # T0-02 (owner decision 2026-11-27): market data requires a token. Attached
            # here because the data package may not import api (package boundaries);
            # per route, so websocket routes keep their own handshake.
            _require_on_every_route(dom_router, _md_caller)
            _include_router_deduped(app, dom_router)
            logger.info("Depth of Market router registered (/api/dom)")
        except Exception as _dom_err:
            logger.warning("Depth of Market router not registered: %s", _dom_err)
    else:
        logger.debug("DEPTH_OF_MARKET disabled — set FEATURE_DEPTH_OF_MARKET=true to enable")

    # ── Time & Sales (/api/timesales) ─────────────────────────────────────────
    if feature_flags.TIME_AND_SALES:
        try:
            from api.auth import get_current_user as _md_caller
            from data.time_and_sales import router as timesales_router

            # T0-02 (owner decision 2026-11-27): market data requires a token. Attached
            # here because the data package may not import api (package boundaries);
            # per route, so websocket routes keep their own handshake.
            _require_on_every_route(timesales_router, _md_caller)
            _include_router_deduped(app, timesales_router)
            logger.info("Time & Sales router registered (/api/timesales)")
        except Exception as _ts_err:
            logger.warning("Time & Sales router not registered: %s", _ts_err)
    else:
        logger.debug("TIME_AND_SALES disabled — set FEATURE_TIME_AND_SALES=true to enable")

    # ── Order Flow Analysis (/api/orderflow) ──────────────────────────────────
    if feature_flags.ORDER_FLOW_ANALYSIS:
        try:
            from analysis.order_flow import router as orderflow_router

            _include_router_deduped(app, orderflow_router)
            logger.info("Order Flow router registered (/api/orderflow)")
        except Exception as _of_err:
            logger.warning("Order Flow router not registered: %s", _of_err)
    else:
        logger.debug("ORDER_FLOW_ANALYSIS disabled — set FEATURE_ORDER_FLOW_ANALYSIS=true to enable")

    # ── Order Flow Dashboard (/api/dashboard) ─────────────────────────────────
    if feature_flags.ORDER_FLOW_DASHBOARD:
        try:
            from analysis.order_flow_dashboard import router as of_dashboard_router

            _include_router_deduped(app, of_dashboard_router)
            logger.info("Order Flow Dashboard router registered (/api/dashboard)")
        except Exception as _ofd_err:
            logger.warning("Order Flow Dashboard router not registered: %s", _ofd_err)
    else:
        logger.debug("ORDER_FLOW_DASHBOARD disabled — set FEATURE_ORDER_FLOW_DASHBOARD=true to enable")

    # ── Market Scanner (/api/scanner) ─────────────────────────────────────────
    if feature_flags.MARKET_SCANNER:
        try:
            from analysis.market_scanner import router as scanner_router

            _include_router_deduped(app, scanner_router)
            logger.info("Market Scanner router registered (/api/scanner)")
        except Exception as _scan_err:
            logger.warning("Market Scanner router not registered: %s", _scan_err)
    else:
        logger.debug("MARKET_SCANNER disabled — set FEATURE_MARKET_SCANNER=true to enable")

    # ── Authorised scan runner (/api/superadmin/scans) ───────────────────────
    # Mounted here because create_api_app (api/server.py) is not called on the
    # production path (python app.py). Every route is behind require_superadmin_2fa.
    # Measured 2026-10-21: the production app had no /api/superadmin/scans routes.
    try:
        from security.authorized_scan import anomalies as _scan_anomalies
        from security.authorized_scan.api import router as authorized_scan_router

        _scan_anomalies.set_default_tick_provider(_scan_tick_rows)
        _include_router_deduped(app, authorized_scan_router, prefix="/api/superadmin")
        logger.info("Authorised scan runner registered (/api/superadmin/scans)")
    except Exception as _scan_err:
        logger.error("Authorised scan runner NOT registered: %s", _scan_err)

    # ── Portfolio Strategy Allocator (/api/portfolio/allocator) ───────────────
    try:
        from portfolio.strategy_allocator import router as allocator_router

        _include_router_deduped(app, allocator_router)
        logger.info("Portfolio allocator router registered (/api/portfolio/allocator)")
    except Exception as _alloc_err:
        logger.warning("Portfolio allocator router not registered: %s", _alloc_err)

    # ── Research module (/api/research) ───────────────────────────────────────
    if feature_flags.RESEARCH_MODULE:
        try:
            from research import router as research_router

            _include_router_deduped(app, research_router)
            logger.info("Research router registered (/api/research)")
        except Exception as _res_err:
            logger.warning("Research router not registered: %s", _res_err)
    else:
        logger.debug("RESEARCH_MODULE disabled — set FEATURE_RESEARCH=true to enable")

    # ── No-Code Strategy Builder (/api/nocode) ────────────────────────────────
    if feature_flags.NOCODE_BUILDER:
        try:
            from nocode.router import router as nocode_router

            _include_router_deduped(app, nocode_router)
            logger.info("No-Code builder router registered (/api/nocode)")
        except Exception as _nc_err:
            logger.warning("No-Code builder router not registered: %s", _nc_err)
    else:
        logger.debug("NOCODE_BUILDER disabled — set FEATURE_NOCODE=true to enable")

    # ── Teams (/api/teams) ────────────────────────────────────────────────────
    if feature_flags.TEAMS_MODULE:
        try:
            from teams import router as teams_router

            _include_router_deduped(app, teams_router)
            logger.info("Teams router registered (/api/teams)")
        except Exception as _teams_err:
            logger.warning("Teams router not registered: %s", _teams_err)
    else:
        logger.debug("TEAMS_MODULE disabled — set FEATURE_TEAMS=true to enable")

    # ── Replay Engine (/api/replay) ───────────────────────────────────────────
    if feature_flags.REPLAY_ENGINE:
        try:
            from replay.router import router as replay_router

            _include_router_deduped(app, replay_router)
            logger.info("Replay engine router registered (/api/replay)")
        except Exception as _replay_err:
            logger.warning("Replay engine router not registered: %s", _replay_err)
    else:
        logger.debug("REPLAY_ENGINE disabled — set FEATURE_REPLAY=true to enable")

    # ── Push notifications ────────────────────────────────────────────────────
    # PUSH_NOTIFICATIONS used to mount `notifications.alert_engine.router`, a
    # SECOND router claiming the /api/alerts prefix that PRICE_ALERTS already
    # gives to api/alerts.py. Two problems, both verified by building the app
    # under each flag combination:
    #
    #   1. The two implementations blended. `_include_router_deduped` skipped
    #      the eight paths api/alerts.py had already claimed, so with default
    #      flags GET /api/alerts/stats — the one path api/alerts.py lacks — was
    #      served by the other module while its eight siblings were not.
    #   2. `FEATURE_PRICE_ALERTS=false` did not disable price alerts. It handed
    #      all nine paths to `notifications.alert_engine` instead, and that
    #      router has **no ownership checks**: GET/DELETE/pause/resume take any
    #      alert id and act on it, `GET /` lists every user's alerts with no
    #      user filter, and `POST /` stores alerts with no user_id at all. It
    #      also skips the require_plan("starter") gate. api/alerts.py does all
    #      of that correctly via `_get_owned_alert`, which returns 404 rather
    #      than 403 so it does not leak which ids exist.
    #
    # So the documented way to switch the feature off actually replaced a
    # scoped implementation with an unscoped one. /api/alerts now has exactly
    # one owner: api/alerts.py, under FEATURE_PRICE_ALERTS.
    #
    # Nothing is lost here. `api/notifications.py` (/api/notifications) is
    # mounted unconditionally with the core routers above — the name collision
    # between the two `notifications_router` imports is probably how this
    # happened. No client calls /api/alerts/stats: both SPAs use only the six
    # paths api/alerts.py serves. Push delivery itself is a service concern,
    # not a router, so this flag currently gates nothing; that is recorded in
    # docs/HARDENING_BACKLOG.md rather than papered over with a fake mount.
    if not feature_flags.PUSH_NOTIFICATIONS:
        logger.debug("PUSH_NOTIFICATIONS disabled — set FEATURE_PUSH_NOTIFICATIONS=true to enable")

    # ── Transparency Reports (/api/transparency) ───────────────────────────��──
    if feature_flags.TRANSPARENCY_REPORTS:
        try:
            from transparency.router import router as transparency_router

            _include_router_deduped(app, transparency_router)
            logger.info("Transparency router registered (/api/transparency)")
        except Exception as _trans_err:
            logger.warning("Transparency router not registered: %s", _trans_err)
    else:
        logger.debug("TRANSPARENCY_REPORTS disabled — set FEATURE_TRANSPARENCY=true to enable")

    # ── Explainability (/api/explainability) ──────────────────────────────────
    if feature_flags.EXPLAINABILITY:
        try:
            from explainability.router import router as explainability_router

            _include_router_deduped(app, explainability_router)
            logger.info("Explainability router registered (/api/explainability)")
        except Exception as _expl_err:
            logger.warning("Explainability router not registered: %s", _expl_err)
    else:
        logger.debug("EXPLAINABILITY disabled — set FEATURE_EXPLAINABILITY=true to enable")

    # ── Mobile API v2 (/mobile) ───────────────────────────────────────────────
    # Strategy: include_router for REST routes (visible in OpenAPI schema) +
    # app.mount for the full sub-app so WebSocket routes are also reachable.
    if feature_flags.MOBILE_API:
        try:
            from mobile.api_v2 import app as mobile_v2_app
            from mobile.api_v2 import router as mobile_v2_router

            # REST routes — included so they appear in the main OpenAPI schema
            # and pass through the main app's auth/rate-limit middleware.
            _include_router_deduped(app, mobile_v2_router)

            # Sub-app mount — required for WebSocket routes (/mobile/api/v2/ws/*)
            # which cannot be expressed as APIRoute objects on an APIRouter.
            # Mounted at /mobile so paths like /mobile/api/v2/ws/quotes work.
            # The page moved to /mobile-app (F198). A bare /mobile GET used to be
            # a JSON 404 because the mount claims that prefix; this exact-path
            # redirect is registered before the mount so old links still land on
            # the page. The mount itself, and every /mobile/api/v2 client path,
            # is unchanged.
            from fastapi.responses import RedirectResponse as _MobileRedirect

            @app.get("/mobile", include_in_schema=False)
            async def _mobile_page_moved() -> _MobileRedirect:
                return _MobileRedirect(url="/mobile-app", status_code=308)

            app.mount("/mobile", mobile_v2_app)

            logger.info("Mobile API v2 registered: REST routes via include_router + WebSocket via mount(/mobile)")
        except Exception as _mob_err:
            logger.warning("Mobile API v2 router not registered: %s", _mob_err)
    else:
        logger.debug("MOBILE_API disabled — set FEATURE_MOBILE_API=true to enable")

    # ── News & Geopolitical Intelligence (/api/news) ─────────────────────────
    try:
        from news import create_news_router as _create_news_router

        _news_router = _create_news_router()
        if _news_router is not None:
            # T0-02 (owner decision 2026-11-27): news and analysis require a token.
            # Attached to each route (not as an include-time dependency, which
            # scripts/route_auth_matrix.py cannot measure and refuses), so every
            # route of this router and its /api/v1 mirror carries it.
            from api.auth import get_current_user as _news_caller

            _require_on_every_route(_news_router, _news_caller)
            _include_router_deduped(app, _news_router)
            logger.info("News & Geopolitical router registered (/api/news)")
    except Exception as _news_err:
        logger.warning("News router not registered: %s", _news_err)

    # ── Public WebSocket (no auth — landing page ticker) ──────────────────────
    try:
        from api.ws_public import router as ws_public_router

        _include_router_deduped(app, ws_public_router)
        logger.info("Public WebSocket router registered (/ws/public)")
    except Exception as _ws_pub_err:
        logger.warning("Public WebSocket router not registered: %s", _ws_pub_err)

    # ── Live WebSocket ────────────────────────────────────────────────────────
    try:
        from api.ws_live import router as ws_live_router

        _include_router_deduped(app, ws_live_router)
        logger.info("Live WebSocket router registered (/ws/live)")
    except Exception as _ws_live_err:
        logger.warning("Live WebSocket router not registered: %s", _ws_live_err)

    # Legacy /ws endpoint removed — all WebSocket traffic uses /ws/live (ws_live.py)

    # ── Dynamic Strategy Registry (/api/strategies/dynamic) ───────────────────
    try:
        from api.dynamic_strategies import router as dynamic_strategies_router

        _include_router_deduped(app, dynamic_strategies_router)
        logger.info("Dynamic Strategy Registry router registered (/api/strategies/dynamic)")
    except Exception as _dsr_err:
        logger.warning("Dynamic Strategy Registry router not registered: %s", _dsr_err)

    # ── Advanced Orders (/api/orders/advanced) ────────────────────────────────
    try:
        from api.advanced_orders import router as advanced_orders_router

        _include_router_deduped(app, advanced_orders_router)
        logger.info("Advanced Orders router registered (/api/orders/advanced)")
    except Exception as _ao_err:
        logger.warning("Advanced Orders router not registered: %s", _ao_err)

    # ── ML Ops Continuous Learning (/api/ml-ops) ──────────────────────────────
    try:
        from api.ml_ops import router as ml_ops_router

        _include_router_deduped(app, ml_ops_router)
        logger.info("ML Ops router registered (/api/ml-ops)")
    except Exception as _mlops_err:
        logger.warning("ML Ops router not registered: %s", _mlops_err)

    # ── Transparency Router (/api/transparency) ──────────────────────────────────
    try:
        from api.transparency import router as transparency_router

        _include_router_deduped(app, transparency_router)
        logger.info("Transparency router registered (/api/transparency)")
    except Exception as _trans_err:
        logger.warning("Transparency router not registered: %s", _trans_err)

    # ── News Feed & Sentiment Router (/api/news, /api/sentiment) ─────────────────
    try:
        from api.news_feed import router as news_feed_router
        from api.news_feed import sentiment_router

        _include_router_deduped(app, news_feed_router)
        _include_router_deduped(app, sentiment_router)
        logger.info("News Feed & Sentiment routers registered (/api/news, /api/sentiment)")
    except Exception as _news_err:
        logger.warning("News Feed router not registered: %s", _news_err)

    # ── Observability Router (/api/observability) ─────────────────────────────────
    try:
        from api.observability import router as observability_router

        _include_router_deduped(app, observability_router)
        logger.info("Observability router registered (/api/observability)")
    except Exception as _obs_err:
        logger.warning("Observability router not registered: %s", _obs_err)

    # ── Copy Trading Router (/api/copy-trading) ──────────────────────────────────
    try:
        from api.copy_trading import router as copy_trading_router

        _include_router_deduped(app, copy_trading_router)
        logger.info("Copy Trading router registered (/api/copy-trading)")
    except Exception as _copy_err:
        logger.warning("Copy Trading router not registered: %s", _copy_err)

    # ── No-Code Builder Router (/api/nocode) ─────────────────────────────────────
    try:
        from api.nocode import router as nocode_router

        _include_router_deduped(app, nocode_router)
        logger.info("No-Code Builder router registered (/api/nocode)")
    except Exception as _nocode_err:
        logger.warning("No-Code Builder router not registered: %s", _nocode_err)

    # ── Panel Evidence Router (/api/evidence) ────────────────────────────────────
    # Where a panel's numbers come from, so a surface can account for itself
    # instead of presenting a figure with no provenance. The registry it serves
    # is generated from audit-2026-10/spec/DISPLAY-PLAN.md by
    # scripts/build_panel_registry.py.
    #
    # Registered HERE, with the other routers and above the /api/v1/* alias
    # loop, for two reasons that were both measured rather than assumed:
    #
    #   1. Something included after `register_page_routes(app)` is unreachable.
    #      That call ends by adding the SPA catch-all `/{full_path:path}` and a
    #      StaticFiles mount at "/"; Starlette matches in registration order, so
    #      the catch-all matched first and answered its own
    #      `{"detail": "No route for GET /api/evidence/panels"}` — while
    #      `iter_api_routes(app.routes)` listed the route as present. Resolving
    #      is not the same as being reachable.
    #   2. The alias loop below walks the route table once, at this point. A
    #      router added afterwards silently gets no /api/v1/ alias.
    try:
        from api.evidence import router as evidence_router

        _include_router_deduped(app, evidence_router)
        logger.info("Panel evidence router registered (/api/evidence)")
    except Exception as _evidence_err:
        logger.warning("Panel evidence router not registered: %s", _evidence_err)

    # ── API v1 versioned prefix ��───────────────────────────────────────────────
    # Mount a thin /api/v1/* prefix that re-exports the existing /api/* routes.
    # New clients should use /api/v1/; existing /api/* routes remain unchanged
    # for backward compatibility with current frontend and external integrations.
    #
    # Implementation: we mount a sub-application that strips the /api/v1 prefix
    # and re-dispatches to the main app, so every /api/v1/<path> automatically
    # resolves to the equivalent /api/<path> handler without duplicating routes.
    try:
        # Collect all existing /api/* routes and re-register them under /v1.
        # We create lightweight forwarding entries rather than copying handlers,
        # keeping the route list in sync automatically via this loop.
        #
        # Must use iter_api_routes() rather than a flat `for route in app.routes`
        # walk: with this FastAPI version, app.routes holds opaque
        # _IncludedRouter wrappers for every included router, not flat
        # APIRoute instances, so a naive isinstance() filter here found ~0
        # matches and this alias mechanism was silently creating zero
        # /api/v1/* routes despite logging a success message.
        _v1_count = 0
        for route in list(iter_api_routes(app.routes)):
            if route.path.startswith("/api/") and "/v1/" not in route.path:
                _v1_path = "/api/v1" + route.path[len("/api") :]
                app.add_api_route(
                    _v1_path,
                    route.endpoint,
                    methods=list(route.methods) if route.methods else ["GET"],
                    response_model=route.response_model,
                    tags=list(route.tags) if route.tags else [],
                    summary=route.summary,
                    description=route.description,
                    dependencies=list(route.dependencies) if route.dependencies else [],
                    include_in_schema=False,  # hide from OpenAPI to avoid duplicate docs
                )
                _v1_count += 1

        logger.info(
            "API v1 versioned routes registered (/api/v1/* aliases for /api/* — %d routes)",
            _v1_count,
        )
    except Exception as _v1_err:
        logger.warning("API v1 versioned routes not registered: %s", _v1_err)
