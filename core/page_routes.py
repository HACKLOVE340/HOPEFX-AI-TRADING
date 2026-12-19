# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
core/page_routes.py
===================
HTML page routes and static dashboard mounting.

Extracted from app.py to keep the application entry point under 300 lines.

Register with:
    from core.page_routes import register_page_routes
    register_page_routes(app)
"""

import asyncio
import logging
import os
import re
from collections.abc import Iterable, Iterator
from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.types import Scope

logger = logging.getLogger(__name__)

_TEMPLATES = Path(__file__).parent.parent / "templates"

# Shape of a servable static asset path, e.g. "assets/index-a1b2c3.js",
# "favicon.svg", "images/logo.png".
#
# Every segment must begin with an alphanumeric. That single rule is what makes
# traversal unspellable: "." and ".." can never BE a segment, so there is no
# input that climbs out of the build directory for the confinement check to
# catch. Backslashes, NUL, and a leading "/" are excluded by the character
# class.
_ASSET_PATH_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.\-]*(?:/[A-Za-z0-9][A-Za-z0-9_.\-]*)*")

# Length bound applied before matching, so a pathological URL never reaches the
# regex or the filesystem. Comfortably above any real Vite asset path.
_MAX_ASSET_PATH_LEN = 255


# ── Caching ───────────────────────────────────────────────────────────────────
#
# Vite emits content-hashed filenames — `app-analytics-DUbayt-I.js`. The hash
# changes whenever the contents change, so the file at a given URL is immutable
# by construction and can be cached for as long as the browser will keep it.
#
# Nothing was setting Cache-Control, so the browser fell back to revalidating
# on every navigation: roughly fifteen conditional requests, each a full round
# trip, before any page could paint. On a distant VPS that is most of the
# perceived load time even when every response is a 304.
#
# index.html is the opposite case and must never be cached — it is the document
# that names the current hashed bundles. Caching it pins the browser to a stale
# build after a deploy, and the assets it references may no longer exist.
_IMMUTABLE_CACHE = "public, max-age=31536000, immutable"
_NO_CACHE = "no-cache, no-store, must-revalidate"

_INDEX_CACHE_HEADERS = {"Cache-Control": _NO_CACHE}

# Vite's content hash: `<name>-<hash>.<ext>`, where the hash is 8 characters of
# the base64url alphabet. Only files carrying one are safe to treat as immutable.
#
# Deliberately not a regex. The obvious pattern for this —
# `.+-[A-Za-z0-9_-]{8,}\.[A-Za-z0-9]+$` — is quadratic, because `.+` and the
# character class can both match '-' and have to be split between them: on a
# non-matching input of "-a" repeated, 4 k chars took 10 ms, 8 k took 39 ms,
# 16 k took 163 ms. `_CachingStaticFiles` calls this with the raw request path
# and no length bound, so that was reachable from a URL.
#
# The scan below is a single pass with no backtracking.
_HASH_LEN = 8
_HASH_ALPHABET = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_")


def _has_content_hash(name: str) -> bool:
    """True when *name* ends in Vite's `-<8-char hash>.<ext>` form."""
    stem, dot, ext = name.rpartition(".")
    if not dot or not ext or not ext.isalnum():
        return False
    # Room for at least one name character, the separator, and the hash.
    if len(stem) < _HASH_LEN + 2:
        return False
    if stem[-(_HASH_LEN + 1)] != "-":
        return False
    return all(c in _HASH_ALPHABET for c in stem[-_HASH_LEN:])


def _asset_cache_headers(rel_path: str) -> dict[str, str]:
    """Immutable for content-hashed files, revalidate for everything else."""
    name = rel_path.rsplit("/", 1)[-1]
    if name == "index.html":
        return {"Cache-Control": _NO_CACHE}
    if _has_content_hash(name):
        return {"Cache-Control": _IMMUTABLE_CACHE}
    # No hash in the name (favicon.ico, manifest.json, robots.txt): the URL is
    # stable across deploys, so it has to be revalidated to pick up changes.
    return {"Cache-Control": "public, max-age=0, must-revalidate"}


class _CachingStaticFiles(StaticFiles):
    """StaticFiles that applies the same cache policy as the catch-all above.

    The mount serves most asset requests in practice; without this the policy
    would only apply on the catch-all's fallback path, which is not where the
    hot requests go.
    """

    def file_response(
        self,
        full_path: str | os.PathLike[str],
        stat_result: os.stat_result,
        scope: Scope,
        status_code: int = 200,
    ) -> Response:
        response = super().file_response(full_path, stat_result, scope, status_code=status_code)
        rel = scope.get("path", "").lstrip("/")
        for header, value in _asset_cache_headers(rel).items():
            response.headers[header] = value
        return response


# ── Who owns a path: the server, or the React router ─────────────────────────
#
# The catch-all at the bottom of this file has to answer one question for every
# path that reaches it — is this the API's, or is it a page? It used to answer
# from a hand-maintained tuple of string prefixes (`_passthrough_prefixes`),
# and a list is wrong in both directions the moment either side changes:
#
#   * A page path whose name happened to be in the list was refused although
#     nothing was mounted there. That was F198: a user following a KYC
#     verification email got `{"detail":"No route for GET /kyc"}` on a
#     regulatory gate. Editing the string fixed `/kyc` and left the shape, and
#     `/replay/<session>` and `/decision/<id>` were refused the same way.
#   * An API namespace nobody added to the list was answered with the SPA
#     shell — measured, a router at `/webhooks` returned `200 text/html` for
#     every path inside it that had no route. That is the worse direction: a
#     JSON client gets HTML and a 200, so a missing endpoint reads as a parse
#     error somewhere else entirely.
#
# So the answer is now derived from what is actually registered, read at
# request time:
#
#   1. something is registered at exactly this path        -> the server's
#   2. something is registered at this path + "/"          -> redirect there
#   3. the path sits INSIDE a namespace something is
#      registered under (`/api/…`, `/kyc/…`, `/ws/…`)      -> the server's
#   4. otherwise                                           -> the SPA's
#
# Rule 3 is deliberately about paths strictly BELOW a namespace, never the
# namespace root itself. `/kyc/applicants` being registered makes `/kyc/*` the
# server's; it does not make `/kyc` the server's, because nothing is registered
# there and the frontend has a page of that name. That single distinction is
# F198, expressed as a rule instead of as an edit to a string.


def _iter_route_paths(routes: Iterable[object], _prefix: str = "") -> Iterator[str]:
    """Yield the fully-prefixed path of every route reachable from *routes*.

    The generalisation of ``core.router_registry.iter_api_routes`` — same walk
    and same prefix accumulation, but it yields Mounts, WebSocket routes and
    plain Starlette routes too, because a path can be claimed by any of them.
    ``test_the_route_walk_agrees_with_iter_api_routes`` holds the two together.

    The walk is not optional. With this FastAPI, ``app.routes`` holds an opaque
    ``_IncludedRouter`` per ``include_router()`` call rather than flat routes,
    and a route nested two inclusions deep carries only its own router's
    prefix on ``.path`` — the ancestors' prefixes live on each wrapper's
    ``include_context``. Reading ``.path`` off ``app.routes`` therefore sees
    almost nothing: that is precisely how the catch-all's previous
    ``_claimed_by_a_real_route`` check answered "nothing claims /kyc" while six
    ``/kyc/*`` routes were registered.
    """
    for route in routes:
        original_router = getattr(route, "original_router", None)
        if original_router is not None and hasattr(original_router, "routes"):
            ctx = getattr(route, "include_context", None)
            sub_prefix = (getattr(ctx, "prefix", "") or "") if ctx is not None else ""
            if _prefix and sub_prefix:
                combined = _prefix.rstrip("/") + "/" + sub_prefix.lstrip("/")
            else:
                combined = _prefix or sub_prefix
            yield from _iter_route_paths(original_router.routes, combined)
            continue
        if _serves_the_spa(route):
            # The pages and the catch-all are the thing being decided about;
            # counting them as claims would make every page path the server's.
            continue
        path = getattr(route, "path", None)
        if not isinstance(path, str) or not path.startswith("/"):
            continue
        yield (_prefix.rstrip("/") + "/" + path.lstrip("/")) if _prefix else path


#: Set on every endpoint this module registers to serve index.html, so the walk
#: above can tell a page from a claim without importing the closures.
_SPA_OWNED_ATTR = "_hopefx_serves_the_spa"

#: The name of the StaticFiles mount at "/" — it matches every path, so it can
#: never be evidence that anything in particular is claimed.
_SPA_MOUNT_NAME = "frontend_spa"


def _serves_the_spa(route: object) -> bool:
    """True for the page routes, the catch-all, and the SPA static mount."""
    endpoint = getattr(route, "endpoint", None)
    if endpoint is not None and getattr(endpoint, _SPA_OWNED_ATTR, False):
        return True
    return getattr(route, "name", None) == _SPA_MOUNT_NAME


@lru_cache(maxsize=512)
def _registered_paths(route_count: int, app_id: int) -> frozenset[str]:
    """Every registered path, flattened. Cached per (route count, app identity).

    The cache key is the same one ``_slashed_paths`` used before it: a router
    included AFTER the pages changes ``len(app.routes)`` and re-derives. A
    router that gains routes in place does not, which is why the answer is
    recomputed from the app rather than frozen at registration.
    """
    app = _APP_BY_ID.get(app_id)
    if app is None:
        return frozenset()
    return frozenset(_iter_route_paths(app.routes))


@lru_cache(maxsize=512)
def _namespaces(route_count: int, app_id: int) -> frozenset[str]:
    """Every proper path prefix something is registered under.

    `/api/v1/auth/login` contributes `/api`, `/api/v1` and `/api/v1/auth` — and
    deliberately NOT `/api/v1/auth/login` itself. A path is inside a namespace
    only when something is registered strictly below it; see rule 3 above.
    """
    out: set[str] = set()
    for path in _registered_paths(route_count, app_id):
        parts = path.strip("/").split("/")
        for i in range(1, len(parts)):
            out.add("/" + "/".join(parts[:i]))
    return frozenset(out)


def server_namespaces(app: FastAPI) -> frozenset[str]:
    """The derived namespace set for *app* — public so a test can prove it is live.

    A control that reads an empty route table answers "the SPA owns everything"
    and cannot fail; the test asserts this is non-empty and contains namespaces
    it registered itself, so a FastAPI upgrade that changes the internals turns
    a test red instead of turning the catch-all into a wildcard.
    """
    _APP_BY_ID[id(app)] = app
    return _namespaces(len(app.routes), id(app))


_APP_BY_ID: dict[int, FastAPI] = {}


def _slashed_route_exists(app: FastAPI, path: str) -> bool:
    """True when *path* (which ends in '/') is a real registered route."""
    _APP_BY_ID[id(app)] = app
    try:
        return path in _registered_paths(len(app.routes), id(app))
    except Exception:  # nosec B110 — a redirect aid must never break a request
        return False


#: Served wherever a page is requested but the React bundle is not built.
#: One copy: the "only the legacy dashboard is built" branch and the "nothing
#: is built" branch are the same situation to the person in the browser, and
#: they drifted apart while they were two literals.
_BUILD_REQUIRED_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1.0"/>
  <title>HOPEFX — Build Required</title>
  <style>
    body{background:#0f172a;color:#f1f5f9;font-family:system-ui,sans-serif;
         display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0}
    .card{background:#1e293b;border:1px solid #334155;border-radius:12px;
          padding:40px;max-width:520px;text-align:center}
    h1{color:#3b82f6;margin-bottom:8px}
    code{background:#0f172a;padding:4px 8px;border-radius:4px;font-size:0.9em;color:#94a3b8}
    pre{background:#0f172a;padding:16px;border-radius:8px;text-align:left;
        overflow-x:auto;color:#94a3b8;font-size:0.85em}
    a{color:#3b82f6;text-decoration:none}
    a:hover{text-decoration:underline}
    .badge{display:inline-block;background:#1d4ed8;color:#fff;padding:4px 12px;
           border-radius:20px;font-size:0.8em;margin-top:8px}
  </style>
</head>
<body>
  <div class="card">
    <h1>HOPEFX AI Trading</h1>
    <span class="badge">Frontend Build Required</span>
    <p style="color:#94a3b8;margin-top:16px">
      The React frontend has not been built yet.<br>
      Run the following command to build it:
    </p>
    <pre>cd frontend &amp;&amp; npm install &amp;&amp; npm run build</pre>
    <p style="color:#94a3b8">Or use the quick-start script:</p>
    <pre>./start.sh</pre>
    <p style="margin-top:24px">
      <a href="/docs">API Documentation →</a>
      &nbsp;&nbsp;
      <a href="/health">Health Check →</a>
    </p>
  </div>
</body>
</html>"""


def _serve_template(name: str, fallback_html: str) -> HTMLResponse:
    """Return the named template file, or *fallback_html* if missing."""
    path = _TEMPLATES / name
    if path.exists():
        return HTMLResponse(content=path.read_text(encoding="utf-8"))
    return HTMLResponse(content=fallback_html, status_code=200)


def register_page_routes(app: FastAPI, root: Path | None = None) -> None:
    """Mount all HTML page routes and the React dashboard on *app*.

    *root* overrides the repository root the build outputs are looked up under.
    Production passes nothing. It exists so the unbuilt-frontend branches can be
    exercised by a test: they are reached only when `static/index.html` is
    absent, and with the path hard-coded the only way to reach them was to move
    the real directory aside, which no test will do to a shared checkout. Those
    branches shipped a redirect to a two-week-old bundle for that reason.
    """

    # FastAPI may mount the UIs somewhere other than their default paths. A
    # redirect from /docs/ to /docs alone loops when the actual UI is mounted
    # at /api/docs: Starlette redirects /docs straight back to /docs/.
    def _docs_alias(target: str | None) -> Response:
        if not target or not app.openapi_url:
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        return RedirectResponse(url=target, status_code=301)

    @app.get("/docs/", include_in_schema=False)
    async def docs_trailing_slash() -> Response:
        return _docs_alias(app.docs_url)

    if app.docs_url != "/docs" or not app.openapi_url:
        app.add_api_route("/docs", docs_trailing_slash, methods=["GET"], include_in_schema=False)

    @app.get("/redoc/", include_in_schema=False)
    async def redoc_trailing_slash() -> Response:
        return _docs_alias(app.redoc_url)

    if app.redoc_url != "/redoc" or not app.openapi_url:
        app.add_api_route("/redoc", redoc_trailing_slash, methods=["GET"], include_in_schema=False)

    @app.get("/favicon.ico", include_in_schema=False)
    async def favicon() -> Response:
        """Return the favicon from dashboard/dist or a minimal 1×1 transparent ICO."""
        _ico_candidates = [
            Path(__file__).parent.parent / "dashboard" / "dist" / "favicon.ico",
            Path(__file__).parent.parent / "static" / "favicon.ico",
            Path(__file__).parent.parent / "assets" / "favicon.ico",
        ]
        for _p in _ico_candidates:
            if _p.exists():
                return Response(content=await asyncio.to_thread(_p.read_bytes), media_type="image/x-icon")
        # Minimal 1×1 transparent ICO (46 bytes) — avoids 404 noise in logs
        _ico_bytes = (
            b"\x00\x00\x01\x00\x01\x00\x01\x01\x00\x00\x01\x00\x18\x00"
            b"\x30\x00\x00\x00\x16\x00\x00\x00\x28\x00\x00\x00\x01\x00"
            b"\x00\x00\x02\x00\x00\x00\x01\x00\x18\x00\x00\x00\x00\x00"
            b"\x00\x00\x00\x00"
        )
        return Response(content=_ico_bytes, media_type="image/x-icon")

    # NOTE: /login, /register, /dashboard, /admin, /superadmin are intentionally
    # NOT registered here. The React SPA (mounted below with html=True) serves
    # index.html for all unmatched paths, which lets React Router handle them.
    # SuperAdminDashboard.tsx is the React component for /superadmin — it calls
    # /api/superadmin/* endpoints directly with the Bearer token in the header.

    @app.get("/pricing", response_class=HTMLResponse, tags=["Monetization"])
    async def pricing_page() -> HTMLResponse:
        """Pricing tiers and subscription options."""
        return _serve_template(
            "pricing.html",
            """<html>
            <head><title>HOPEFX Pricing</title></head>
            <body style="background:#0a0f1c;color:#ffffff;font-family:sans-serif;padding:40px;text-align:center;">
                <h1>Pricing</h1>
                <p>Pricing page template not found. Please ensure templates/pricing.html exists.</p>
                <a href="/docs" style="color:#00d4aa;">Go to API Docs</a>
            </body></html>""",
        )

    @app.get("/paper-trading", response_class=HTMLResponse, tags=["Trading"])
    async def paper_trading_dashboard() -> HTMLResponse:
        """Paper trading simulation dashboard."""
        return _serve_template(
            "paper_trading.html",
            """<html>
            <head><title>Paper Trading</title></head>
            <body style="background:#131722;color:#d1d4dc;font-family:sans-serif;padding:40px;text-align:center;">
                <h1>Paper Trading Dashboard</h1>
                <p>Template not found. Please ensure templates/paper_trading.html exists.</p>
                <a href="/docs" style="color:#26a69a;">Go to API Docs</a>
            </body></html>""",
        )

    from fastapi import Depends

    from api.auth import get_current_user

    # T0-02 (owner decision 2026-11-27): the stream dashboard requires a token. A
    # browser navigation authenticates with the hopefx_access_token cookie, which
    # get_current_user accepts as its navigation fallback.
    @app.get("/stream", response_class=HTMLResponse, tags=["Dashboard"], dependencies=[Depends(get_current_user)])
    async def stream_dashboard() -> HTMLResponse:
        """Live streaming dashboard (prices, signals, news, alerts)."""
        return _serve_template(
            "stream_dashboard.html",
            """<html>
            <head><title>Live Stream</title></head>
            <body style="background:#131722;color:#d1d4dc;font-family:sans-serif;padding:40px;text-align:center;">
                <h1>Live Stream</h1>
                <p>Template not found. Please ensure templates/stream_dashboard.html exists.</p>
                <a href="/docs" style="color:#26a69a;">Go to API Docs</a>
            </body></html>""",
        )

    # ── React SPA mounts — loaded LAST so all /api/* routes take precedence ──
    #
    # Priority order (first match wins):
    #   1. frontend/static/  — main React app (Vite outDir: ../static)
    #   2. dashboard/dist/   — legacy GodMode dashboard (fallback)
    #
    # Build commands:
    #   Main app:   cd frontend && npm run build   → outputs to ../static/
    #   GodMode:    cd dashboard && npm run build  → outputs to dashboard/dist/
    _root = root if root is not None else Path(__file__).parent.parent

    # The audit's own review surfaces, served before anything else claims a path.
    # They are the one part of this repository whose whole point is to be looked
    # at, and until this mount existed the honest answer to "show me the progress"
    # was a filesystem path — every prototype, frame and evidence file lived in
    # docs/ and audit-2026-10/ with nothing linking to them from the platform.
    # Registered here, ahead of the SPA catch-all, because the catch-all claims
    # every unmatched path and returning 404 from a route that has *matched* does
    # not hand the request onward (the same ordering defect this file documents
    # for the /godmode mount).
    try:
        from core.review_surfaces import mount as _mount_review_surfaces

        _mount_review_surfaces(app, _root)
    except Exception:  # pragma: no cover — a review page must not stop the app booting
        logger.exception("the audit review surfaces could not be mounted; the application continues")

    _frontend_dist = _root / "static"  # frontend Vite build output
    _dashboard_dist = _root / "dashboard" / "dist"  # legacy dashboard build

    if _frontend_dist.exists() and (_frontend_dist / "index.html").exists():
        _index_html = _frontend_dist / "index.html"
        # Resolved once here so the catch-all below can confine every asset
        # lookup to this directory without re-resolving on each request.
        _frontend_dist_resolved = _frontend_dist.resolve()

        # ── Legacy GodMode dashboard — mounted BEFORE the catch-all ──────────
        #
        # This mount used to be registered after `_spa_catchall`, and Starlette
        # matches routes in registration order, so `/{full_path:path}` claimed
        # every /godmode/* request before the mount could see it. The catch-all
        # does list "godmode/" among its passthrough prefixes, but as the long
        # comment down there already explains for the /api case, returning 404
        # from a route that has *matched* does not hand the request onward —
        # the response ends it. Net effect: GET /godmode/ answered
        # `{"detail": "No route for GET /godmode/"}` in exactly the deployment
        # that has both UIs built, which is the Docker/production one.
        #
        # Registering it here makes the mount win, and leaves the catch-all's
        # "godmode" passthrough entry as the correct answer for the case where
        # dashboard/dist was never built and no mount exists.
        if _dashboard_dist.exists() and (_dashboard_dist / "index.html").exists():
            app.mount(
                "/godmode",
                StaticFiles(directory=str(_dashboard_dist), html=True),
                name="godmode_dashboard",
            )
            logger.info("GodMode dashboard mounted at /godmode/ (dashboard/dist/)")

        # ── SPA catch-all: serve index.html for every React Router path ──────
        #
        # Starlette's StaticFiles(html=True) only serves index.html for the
        # exact root path ("/") and for paths that match real files on disk.
        # SPA routes like /dashboard, /trade, /superadmin have no corresponding
        # file, so StaticFiles returns 404. Fix: register explicit GET routes
        # for every known SPA path BEFORE the StaticFiles mount, all returning
        # index.html. React Router then handles the path client-side.
        #
        # The wildcard catch-all below handles any path not matched by an
        # earlier /api/* or static-asset route.

        _SPA_ROUTES = [
            # ── Public / auth ──────────────────────────────────────────────
            "/",
            "/login",
            "/register",
            "/forgot-password",
            "/reset-password",
            "/onboarding",
            "/pricing",
            "/terms",
            "/risk-disclosure",
            "/privacy",
            "/status",
            # ── Core trading ───────────────────────────────────────────────
            "/dashboard",
            "/home",
            "/trade",
            "/trading",
            "/terminal",
            "/portfolio",
            "/performance",
            "/watchlist",
            "/alerts",
            "/calendar",
            # ── Analysis & research ────────────────────────────────────────
            "/nuclear",
            "/geopolitical",
            "/correlation",
            "/tca",
            "/ai-workspace",
            # Old AI paths stay served so their client-side redirects work on a direct visit.
            "/ai-strategy",
            "/indicators",
            "/walk-forward",
            "/ab-testing",
            "/replay",
            "/research",
            "/backtest",
            # ── Tools ──────────────────────────────────────────────────────
            "/journal",
            "/prop-firm",
            "/copy-trading",
            "/risk-calc",
            "/risk-calculator",
            # ── Community / social ─────────────────────────────────────────
            "/leaderboard",
            "/feed",
            "/social",
            "/marketplace",
            "/affiliate",
            "/teams",
            # ── Account ────────────────────────────────────────────────────
            "/profile",
            "/wallet",
            "/sub-accounts",
            "/elite",
            "/checkout",
            "/crypto-checkout",
            "/settings",
            "/2fa-setup",
            # ── Admin ──────────────────────────────────────────────────────
            "/admin",
            "/audit",
            "/audit-log",
            "/security",
            "/security-dashboard",
            "/auto-heal",
            "/whitelabel",
            # ── Super admin ────────────────────────────────────────────────
            "/superadmin",
            "/system-reliability",
        ]

        async def _spa_index(_req: Request) -> FileResponse:
            return FileResponse(str(_index_html))

        # Marked so `_iter_route_paths` can tell a page from a claim: a page
        # route is the thing being decided about, not evidence of ownership.
        setattr(_spa_index, _SPA_OWNED_ATTR, True)

        for _spa_path in _SPA_ROUTES:
            app.add_api_route(
                _spa_path,
                _spa_index,
                methods=["GET"],
                include_in_schema=False,
            )

        # Catch-all for any other SPA sub-path not listed above.
        # Must NOT intercept API routes, WebSocket paths, or static assets.
        @app.get("/{full_path:path}", include_in_schema=False, response_model=None)
        async def _spa_catchall(full_path: str, request: Request) -> Response:
            # Does the server own this path, or does the React router?
            #
            # Answered from the route table, not from a list of strings — see
            # the four rules at the top of this file, and F198 for what the
            # list did in each direction. `request.app` rather than the
            # closed-over `app`, so a router included after this one is still
            # seen.
            _path = "/" + full_path
            _live_app = request.app
            _APP_BY_ID[id(_live_app)] = _live_app
            _route_count = len(_live_app.routes)
            _registered = _registered_paths(_route_count, id(_live_app))
            _ns = _namespaces(_route_count, id(_live_app))

            def _inside_a_registered_namespace(path: str) -> bool:
                """True when something is registered strictly BELOW an ancestor.

                `/kyc/webhooks/sumsub` is inside `/kyc`; `/kyc` is not inside
                itself. That asymmetry is the whole of F198 — the KYC router
                owning `/kyc/*` must not take `/kyc` away from the page.
                """
                parts = path.strip("/").split("/")
                return any("/" + "/".join(parts[:i]) in _ns for i in range(1, len(parts)))

            _is_server = (
                _path in _registered
                or _path + "/" in _registered
                or _inside_a_registered_namespace(_path)
                # The floor. Derivation gives the right answer for every
                # namespace that exists; it cannot give one for a namespace
                # that failed to register, and "the API routers did not load"
                # must not present as an HTML 200 on every API path. These two
                # prefixes are ones the React router never owns — this is a
                # floor under the derivation, not the list coming back.
                or full_path.startswith(("api/", "ws/"))
            )

            if _is_server:
                # Restore the trailing-slash redirect this route otherwise eats.
                #
                # The comment here used to say returning 404 "passes through so
                # Starlette tries the next matching route". It does not: this
                # route has already matched, and returning a response ends the
                # request. Starlette's automatic redirect for a path whose only
                # registered form carries a trailing slash runs *after* no route
                # matched, so a catch-all that matches everything disables it.
                #
                # Concretely: /api/notifications 404s while
                # /api/notifications/ returns 200. api/notifications.py declares
                # the route at both "" and "/" specifically to avoid this, and
                # that mitigation does not survive router inclusion — both
                # declarations end up registered as /api/notifications/, so the
                # bare form has no route at all. The same holds for /api/admin,
                # /api/alerts, /api/dom and /api/superadmin.
                #
                # Redirecting here fixes every such endpoint, including ones
                # added later, instead of patching one router at a time.
                if request.method == "GET" and _slashed_route_exists(request.app, "/" + full_path + "/"):
                    _qs = request.url.query
                    return RedirectResponse(
                        url="/" + full_path + "/" + (f"?{_qs}" if _qs else ""),
                        status_code=307,
                    )
                # Say what was not found.
                #
                # This returned a bodiless 404, and the frontend's
                # `extractApiError` has an explicit branch for exactly that:
                #     // For 404 with no body, return the fallback rather than
                #     // the raw Axios message
                # so every missing endpoint surfaced as whatever generic string
                # the calling page happened to pass — "Could not load
                # notifications", "Could not load your subscription", "Failed to
                # load balance." Three panels, three different messages, one
                # cause, and nothing on screen or in the network tab that named
                # it. A whole endpoint family can go missing — a feature flag
                # off, a router that failed to import, a prefix renamed — and it
                # is indistinguishable from a server error or a bad session.
                return JSONResponse(
                    status_code=404,
                    content={
                        "detail": f"No route for {request.method} /{full_path}",
                        "path": f"/{full_path}",
                        "method": request.method,
                    },
                )
            # Serve real static assets (JS/CSS/images) from the build output.
            #
            # `full_path` is the raw catch-all segment. `Path / "x"` applies no
            # traversal check of its own, and the passthrough list above only
            # screens known route prefixes, so nothing here stopped a segment
            # climbing out of the build directory.
            #
            # Two independent guards, in the order the rest of the codebase uses
            # (security/antivirus.py, api/backtesting.py, ml/online_learner.py):
            #
            #   1. Allowlist. Every segment must begin with an alphanumeric, so
            #      "." and ".." cannot BE a segment — traversal is unspellable
            #      rather than merely detected. No backslashes, no NUL, no
            #      leading "/". The path is then rebuilt from the match output,
            #      so the tainted string never reaches path construction.
            #   2. Confinement. Resolve and prove the result is still inside the
            #      build output, in case the allowlist is ever loosened.
            #
            # A path failing either check is not an asset, so it falls through
            # to index.html like any other unknown route — the response does not
            # distinguish "escaped" from "not found".
            _is_asset = False
            _asset: Path | None = None
            _m = _ASSET_PATH_RE.fullmatch(full_path) if len(full_path) <= _MAX_ASSET_PATH_LEN else None
            if _m is not None:
                _safe_rel: str = _m.group(0)  # untainted — output of a pattern match
                try:
                    _asset = Path(os.path.join(str(_frontend_dist_resolved), _safe_rel)).resolve()
                    _asset.relative_to(_frontend_dist_resolved)
                    _is_asset = _asset.is_file()
                except (ValueError, OSError):
                    _is_asset = False
            if _is_asset and _asset is not None:
                return FileResponse(str(_asset), headers=_asset_cache_headers(_safe_rel))
            # Everything else is a React Router path → serve index.html
            return FileResponse(str(_index_html), headers=_INDEX_CACHE_HEADERS)

        # The catch-all matches every path, so it can never be evidence that a
        # particular path is claimed. Marked for the same walk as _spa_index.
        setattr(_spa_catchall, _SPA_OWNED_ATTR, True)

        app.mount(
            "/",
            _CachingStaticFiles(directory=str(_frontend_dist), html=True),
            name="frontend_spa",
        )
        logger.info("Main React app mounted at / (static/)")
        # The GodMode mount is registered further up, before the catch-all —
        # putting it here left it unreachable.

    elif _dashboard_dist.exists() and (_dashboard_dist / "index.html").exists():
        # Only the legacy dashboard is built.
        #
        # This used to answer "/" with a 302 to /godmode/, which is how an
        # operator whose frontend build had failed was shown a committed bundle
        # weeks old and told nothing about it. It reads as the product being
        # stale rather than as a build that did not run, and it hands the person
        # a UI whose links go nowhere the current application has.
        #
        # The bundle is committed deliberately and stays reachable, explicitly,
        # at /godmode/. What it no longer does is stand in for the application.
        @app.get("/", include_in_schema=False)
        async def _root_build_required() -> HTMLResponse:
            return HTMLResponse(content=_BUILD_REQUIRED_HTML, status_code=503)

        app.mount(
            "/godmode",
            StaticFiles(directory=str(_dashboard_dist), html=True),
            name="godmode_dashboard",
        )
        logger.error(
            "Main React app is NOT built (no %s) - serving the build-required page at /. "
            "The legacy dashboard stays reachable at /godmode/ but is not the application. "
            "Build with: cd frontend && npm install && npm run build",
            _frontend_dist / "index.html",
        )

    else:
        # Nothing is built. From the browser's point of view this is the same
        # situation as the branch above, so it gets the same page and the same
        # status: the server cannot serve the application, and answering 200
        # tells every probe, cache and uptime check that it can.
        @app.get("/", include_in_schema=False)
        async def _root_no_frontend() -> HTMLResponse:
            return HTMLResponse(content=_BUILD_REQUIRED_HTML, status_code=503)

        logger.warning(
            "No React build found — serving placeholder at /. Build the frontend with: cd frontend && npm run build"
        )
