# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
core/middleware.py
==================
FastAPI middleware registration: CORS, security headers, request-ID tracing,
cache-control, and Prometheus metrics.

Extracted from app.py to keep the application entry point under 300 lines.
"""

from __future__ import annotations

import logging
import json as _json
import os
import sys
import uuid
import re
from typing import Any, ClassVar

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send
from core.request_correlation import request_id

logger = logging.getLogger(__name__)

# ── Helpers ───────────────────────────────────────────────────────────────────


def _is_production() -> bool:
    return os.getenv("APP_ENV", "development").lower() == "production"


def _frame_ancestors() -> str:
    """Who may embed this app in a frame, from `HOPEFX_FRAME_ANCESTORS`.

    Default `none`, which is what this deployment has always sent: no framing at
    all. A hosted preview proxied in front of the app (an iframe in a review tool,
    a cloud workspace) cannot render it under `none` at all — the frame comes up
    blank and the console blames the browser — so the value is overridable
    explicitly and by name. A wildcard is refused: an operator who wants framing
    has to say who may frame, which is the whole point of the directive.

    The value is a CSP source list: `https://*.example.com`, or several separated
    by spaces. It is not free-form — a value containing `*` outside a host
    wildcard, or any scheme other than http/https, is treated as unset rather
    than passed through.
    """
    import os

    raw = (os.getenv("HOPEFX_FRAME_ANCESTORS") or "none").strip()
    if raw.lower() in {"", "none", "'none'"}:
        return "'none'"
    for token in raw.split():
        if token in {"*", "'self'", "self"}:
            return "'none'"
        if not token.startswith(("https://", "http://")):
            return "'none'"
        host = token.split("://", 1)[1]
        if "*" in host and not host.startswith("*."):
            # A path wildcard (`https://a.example/*/b`) is not a named ancestor:
            # it is a pattern, and the directive admits hosts.
            return "'none'"
        if host.count("*") > 1:
            return "'none'"
    return raw


_OWNER_PAGE_PATH = "/api/presence/world/page"


def _build_csp(allowed_origins: list[str]) -> str:
    """Build a Content-Security-Policy header value.

    connect-src includes all configured ALLOWED_ORIGINS (both https:// and
    wss:// variants) so the browser permits XHR/fetch and WebSocket connections
    to the API without needing a wildcard.
    """
    # Derive wss:// equivalents from https:// origins for WebSocket connections
    connect_srcs = ["'self'"]
    for origin in allowed_origins:
        connect_srcs.append(origin)
        if origin.startswith("https://"):
            connect_srcs.append("wss://" + origin[len("https://") :])
        elif origin.startswith("http://"):
            connect_srcs.append("ws://" + origin[len("http://") :])

    connect_src = " ".join(connect_srcs)

    # In production avoid unsafe-inline for scripts; React is bundled so it
    # doesn't need it.  Keep unsafe-inline for styles (Tailwind + LWC inline styles).
    script_src = "'self'" if _is_production() else "'self' 'unsafe-inline'"

    # Swagger UI fetches swagger-ui-bundle.js and swagger-ui.css from jsDelivr,
    # and neither script-src nor style-src admitted it, so /docs rendered blank
    # everywhere it exists — the failure visible only in the browser console
    # (F200).
    #
    # Allowed exactly where the page is mounted, and nowhere else. `app.py` and
    # `api/server.py` both set `docs_url=None if APP_ENV == "production"`, so
    # production has no /docs to serve and gains nothing from the CDN;
    # production's `script-src 'self'` is deliberately left untouched and is
    # guarded by a test.
    #
    # Vendoring swagger-ui-dist is the usual answer and is the wrong trade here:
    # `static/` is gitignored, so it would mean committing ~1.5 MB of vendor
    # JavaScript to serve a page that does not exist in the environment the CSP
    # is protecting. Development already permits 'unsafe-inline'; a pinned CDN
    # is not the weakest link there.
    docs_cdn = "" if _is_production() else " https://cdn.jsdelivr.net"

    # Production adds upgrade-insecure-requests to force HTTPS sub-resources
    upgrade = "upgrade-insecure-requests; " if _is_production() else ""

    return (
        f"{upgrade}"
        f"default-src 'self'; "
        f"script-src {script_src}{docs_cdn}; "
        f"style-src 'self' 'unsafe-inline' https://fonts.googleapis.com{docs_cdn}; "
        # QR code images for 2FA setup (api.qrserver.com), data URIs for LWC charts,
        # and OpenStreetMap tiles for the Security Operations attack map.
        f"img-src 'self' data: blob: https://api.qrserver.com https://*.tile.openstreetmap.org; "
        # Google Fonts CDN + self-hosted fonts
        f"font-src 'self' https://fonts.gstatic.com; "
        f"connect-src {connect_src}; "
        # PWA service worker must run from same origin
        f"worker-src 'self'; "
        # PWA web app manifest
        f"manifest-src 'self'; "
        # Blob URLs needed for chart image export and file downloads
        f"media-src 'none'; "
        f"object-src 'none'; "
        # AI Core frames the owner's presence page from this origin only.
        f"frame-src 'self'; "
        f"frame-ancestors {_frame_ancestors()}; "
        f"base-uri 'self'; "
        f"form-action 'self';"
    )


# ── Response compression ──────────────────────────────────────────────────────


def setup_compression(app: FastAPI) -> None:
    """Gzip responses above a size floor.

    The SPA ships ~2.8 MB of JavaScript across its chunks, the largest single
    one being ~415 kB. Uncompressed that is the dominant cost of a cold page
    load, and nothing was compressing it:

    - The app itself had no compression middleware at all. Starlette's
      `StaticFiles` does not gzip.
    - docker-compose publishes the app on `8000:8000`, so anyone hitting the
      host directly bypasses nginx entirely and gets the raw bytes.
    - Even through nginx, `gzip_types` listed `application/javascript` but not
      `text/javascript`, which is what nginx's own mime.types has mapped `.js`
      to since 1.21.1. The JS chunks were falling outside the type list.

    Registered ahead of the other middleware so it wraps their responses too.
    The 1 kB floor skips payloads where the compression round-trip costs more
    than it saves; small JSON API responses are unaffected either way.
    """
    from starlette.middleware.gzip import GZipMiddleware

    app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=6)
    logger.info("Response compression enabled (gzip, min 1 kB)")


# ── Bearer header normalization ───────────────────────────────────────────────


class BearerNormalizationMiddleware:
    """Restore ``Authorization: Bearer`` from the ``X-Access-Token`` header.

    The React SPA sends its access token both on the standard Authorization
    header and on the custom X-Access-Token header. Some proxy chains (the
    sandboxed preview edge in particular) strip the standard header, and
    endpoints guarded by a bare ``fastapi.security.HTTPBearer`` have no
    fallback — they 401'd even though the client had a perfectly valid token
    in flight, and the SPA's retry-then-logout cascade bounced the user back
    to /login a few seconds after a successful sign-in.

    Copying the custom header into Authorization at the ASGI scope level means
    every downstream security dependency sees a canonical bearer request,
    without each endpoint having to know about the fallback header.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket"):
            headers = list(scope.get("headers") or [])
            xat = None
            has_auth = False
            for key, value in headers:
                if key == b"x-access-token":
                    xat = value
                elif key == b"authorization":
                    has_auth = True
            if xat and not has_auth:
                token = xat.decode("latin-1").strip()
                if token:
                    headers.append((b"authorization", ("Bearer " + token).encode("latin-1")))
                    scope = dict(scope, headers=headers)
        await self.app(scope, receive, send)


def setup_bearer_normalization(app: FastAPI) -> None:
    """Register :class:`BearerNormalizationMiddleware`.

    Registered after (i.e. outside) CSRF and the paywall so those layers also
    observe the restored Authorization header; CORS stays outermost so
    preflight is still handled first.
    """
    app.add_middleware(BearerNormalizationMiddleware)
    logger.info("Bearer normalization enabled (X-Access-Token -> Authorization)")


# ── CORS ──────────────────────────────────────────────────────────────────────


def setup_cors(app: FastAPI) -> None:
    """Add CORS middleware with restricted origins.

    In production set ALLOWED_ORIGINS to your frontend domain(s):
        ALLOWED_ORIGINS=https://app.hopefx.io,https://hopefx.io

    The default (localhost) is intentionally restrictive so the app starts
    safely without any .env file, but it will block browser requests from
    any non-localhost origin.
    """
    raw = os.getenv("ALLOWED_ORIGINS", "http://localhost:3000,http://localhost:8000")
    allowed_origins = [o.strip() for o in raw.split(",") if o.strip()]

    if _is_production():
        if "*" in allowed_origins:
            logger.critical(
                "STARTUP BLOCKED: ALLOWED_ORIGINS contains '*' with "
                "allow_credentials=True — exposes authenticated endpoints to any "
                "origin. Set explicit HTTPS origins, e.g.: "
                "ALLOWED_ORIGINS=https://app.yourdomain.com"
            )
            sys.exit(1)

        insecure = [o for o in allowed_origins if o.startswith("http://")]
        if insecure:
            logger.critical(
                "STARTUP BLOCKED: ALLOWED_ORIGINS contains insecure http:// "
                "origins in production: %s. Use https:// only.",
                insecure,
            )
            sys.exit(1)

        if all("localhost" in o or "127." in o for o in allowed_origins):
            logger.critical(
                "STARTUP BLOCKED: ALLOWED_ORIGINS is restricted to localhost in "
                "production. Set ALLOWED_ORIGINS to your frontend domain(s), e.g.: "
                "ALLOWED_ORIGINS=https://app.yourdomain.com"
            )
            sys.exit(1)

    logger.info("CORS allowed origins: %s", allowed_origins)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Accept",
            "Accept-Language",
            "Authorization",
            "Content-Language",
            "Content-Type",
            "X-Request-ID",
            "X-Webhook-Signature",
            # The order routes' duplicate guard (api/trading.py). The ticket sends
            # it on every order; a cross-origin frontend needs it allowed here.
            "Idempotency-Key",
            # Required for CSRF double-submit cookie pattern — must be listed here
            # or the browser will block the preflight for all state-changing requests.
            "X-CSRF-Token",
        ],
        expose_headers=["X-Request-ID"],
    )

    # Store for use by CSP builder
    app.state.allowed_origins = allowed_origins


# ── Security headers ──────────────────────────────────────────────────────────


def setup_security_headers(app: FastAPI) -> None:
    """Add security response headers to every reply.

    Headers applied:
    - X-Content-Type-Options: prevent MIME sniffing
    - X-Frame-Options: clickjacking protection (also covered by CSP frame-ancestors)
    - X-XSS-Protection: legacy XSS filter (belt-and-suspenders)
    - Referrer-Policy: limit referrer leakage
    - Strict-Transport-Security: HSTS (only meaningful behind TLS)
    - Permissions-Policy: disable unused browser features
    - Content-Security-Policy: restrict resource loading
    - Cache-Control: prevent caching of API responses
    - X-Request-ID: echo the request ID for client-side correlation
    """
    from starlette.middleware.base import BaseHTTPMiddleware
    from starlette.requests import Request as _Req

    # Build CSP once at startup using the origins registered by setup_cors()
    _allowed_origins: list[str] = getattr(app.state, "allowed_origins", [])
    _csp = _build_csp(_allowed_origins)

    # X-Frame-Options cannot express more than one ancestor and cannot express a
    # host wildcard, so it is sent only when nothing may frame the app — the
    # default. When `HOPEFX_FRAME_ANCESTORS` names an ancestor, CSP
    # `frame-ancestors` is the whole rule, and sending XFO:DENY alongside it
    # would contradict it (browsers honour XFO first).
    _static_headers: dict[str, str] = {
        "X-Content-Type-Options": "nosniff",
        "X-XSS-Protection": "1; mode=block",
        "Referrer-Policy": "strict-origin-when-cross-origin",
        # Disable unused browser features and hardware APIs
        "Permissions-Policy": (
            "geolocation=(), microphone=(self), camera=(self), payment=(), "
            "autoplay=(), fullscreen=(self), gyroscope=(), magnetometer=(), "
            "accelerometer=(), ambient-light-sensor=(), battery=(), "
            "display-capture=(self), document-domain=(), encrypted-media=(), "
            "execution-while-not-rendered=(), execution-while-out-of-viewport=(), "
            "publickey-credentials-get=(), screen-wake-lock=(), serial=(), "
            "sync-xhr=(), usb=(), xr-spatial-tracking=()"
        ),
        "Content-Security-Policy": _csp,
        # Prevent cross-origin pop-ups from retaining a reference to the opener
        "Cross-Origin-Opener-Policy": "same-origin",
        # Prevent other origins from embedding our resources
        "Cross-Origin-Resource-Policy": "same-origin",
    }
    # Framing is refused outright unless an ancestor was named (§ `_frame_ancestors`).
    if _frame_ancestors() == "'none'":
        _static_headers["X-Frame-Options"] = "DENY"
    # HSTS only makes sense over TLS — skip in dev to avoid breaking http://
    if _is_production():
        _static_headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains; preload"

    class _SecurityHeaders(BaseHTTPMiddleware):
        _headers: ClassVar[dict[str, str]] = _static_headers

        async def dispatch(
            self,
            request: _Req,
            call_next: RequestResponseEndpoint,
        ) -> Response:
            # Generate or propagate a request ID for distributed tracing
            supplied = request.headers.get("X-Request-ID", "")
            req_id = supplied if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", supplied) else str(uuid.uuid4())
            token = request_id.set(req_id)
            try:
                response = await call_next(request)
            finally:
                request_id.reset(token)

            path = request.url.path
            for header, value in self._headers.items():
                # One exception, and it is narrower than the alternative. The
                # audit's review documents (`/review/...`, served by
                # `core/review_surfaces.py`) are self-contained single files whose
                # inline script *is* the document, and this middleware overwrites
                # every header it sets. Letting them bring their own policy keeps
                # the application's own CSP exactly as strict as it was; the
                # alternative — adding 'unsafe-inline' to the global policy —
                # would have loosened it for the entire platform to make one
                # review page work.
                if header == "Content-Security-Policy" and path.startswith("/review/"):
                    continue
                # The owner's presence world page (api/presence_world_page.py) is
                # framed by AI Core as the Stage layout and brings a policy built
                # from its own pinned bytes, with `frame-ancestors 'self'`. Only
                # that exact path, and only when the route set the policy (a 200):
                # a 401/403 there keeps the global CSP and X-Frame-Options: DENY.
                if (
                    path == _OWNER_PAGE_PATH
                    and header in ("Content-Security-Policy", "X-Frame-Options")
                    and "frame-ancestors 'self'" in response.headers.get("Content-Security-Policy", "")
                ):
                    continue
                response.headers[header] = value

            # Echo request ID so clients can correlate logs
            response.headers["X-Request-ID"] = req_id

            # Prevent API responses from being cached by proxies / browsers.
            # Static assets served by StaticFiles already set their own headers.
            if path.startswith("/api/") or path.startswith("/ws/"):
                response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
                response.headers["Pragma"] = "no-cache"

            return response

    app.add_middleware(_SecurityHeaders)
    logger.info("Security headers middleware registered (CSP: %d chars)", len(_csp))


# ── Prometheus metrics ────────────────────────────────────────────────────────


def setup_metrics_middleware(app: FastAPI) -> None:
    """Add Prometheus HTTP metrics middleware."""
    try:
        from starlette.middleware.base import BaseHTTPMiddleware

        from core.metrics import make_metrics_middleware

        app.add_middleware(BaseHTTPMiddleware, dispatch=make_metrics_middleware())
        logger.info("Prometheus metrics middleware registered")
    except Exception as exc:
        logger.warning("Metrics middleware not available: %s", exc)


# ── Request body size cap ─────────────────────────────────────────────────────

# nginx sets `client_max_body_size 10M`, which is the right place for this — but
# it is the *only* place it was set, and nginx is not always in the path.
# docker-compose publishes the app on `8000:8000`, so anyone reaching the host
# directly bypasses nginx entirely; setup_compression() in this same file already
# documents that exact bypass as the reason it compresses in-app rather than
# relying on nginx's gzip. The same reasoning applies to body size: without an
# app-level cap, a direct caller can post a body of any size and the worker will
# buffer it (pre-launch finding Q-03).
_MAX_BODY_BYTES: int = int(os.getenv("MAX_REQUEST_BODY_BYTES", str(10 * 1024 * 1024)))

# Uploads legitimately carry the largest bodies in the product. These already
# enforce their own per-route caps (avatars 2 MiB, journal screenshots 10 MiB,
# KYC documents), so the global limit only needs to not undercut them.
_BODY_LIMIT_EXEMPT_PREFIXES: tuple[str, ...] = (
    "/api/kyc/",
    "/api/profiles/me/avatar",
    "/api/journal/trades/",
    "/api/voice/stt",
)


class BodySizeLimitMiddleware:
    """Reject oversized request bodies with 413 without ever buffering them.

    Checks Content-Length when present, which is the cheap path and covers
    ordinary clients. A chunked request omits it, so bytes are counted as the
    handler pulls them and the connection is answered 413 the moment the cap is
    crossed — otherwise the header check is trivially skipped by sending
    `Transfer-Encoding: chunked`.

    Pure ASGI, deliberately. As a `BaseHTTPMiddleware` this drained
    `request.stream()` and reassigned `request._receive` to replay the body,
    with a comment claiming that is "the documented way". It is not: Starlette
    binds its own wrapped receive before `dispatch` runs and short-circuits on
    `_stream_consumed`, so the reassignment was ignored and **every chunked
    request reached its handler with a zero-byte body**. Silent data loss, and
    invisible because the size cap itself still worked. Wrapping `receive` keeps
    the metering without ever taking the body away from the route.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        if path.startswith(_BODY_LIMIT_EXEMPT_PREFIXES):
            await self.app(scope, receive, send)
            return

        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        declared = headers.get("content-length")
        if declared is not None:
            try:
                if int(declared) > _MAX_BODY_BYTES:
                    await _send_413(send)
                    return
            except ValueError:
                await _send_json(send, 400, {"detail": "Invalid Content-Length header"})
                return

        received = 0
        too_large = False

        async def metered_receive() -> Message:
            nonlocal received, too_large
            message = await receive()
            if message.get("type") == "http.request":
                received += len(message.get("body", b"") or b"")
                if received > _MAX_BODY_BYTES:
                    too_large = True
                    # End the stream rather than handing the route a partial
                    # body it would parse as a malformed request.
                    return {"type": "http.request", "body": b"", "more_body": False}
            return message

        route_response_started = False
        replaced_with_413 = False

        async def guarded_send(message: Message) -> None:
            nonlocal route_response_started, replaced_with_413
            if replaced_with_413:
                # Already answered 413; drop whatever the route still emits.
                return
            if too_large and not route_response_started:
                # The route read past the cap before writing anything, so its
                # reply can still be replaced.
                replaced_with_413 = True
                await _send_413(send)
                return
            if message.get("type") == "http.response.start":
                route_response_started = True
            await send(message)

        await self.app(scope, metered_receive, guarded_send)


async def _send_json(send: Send, status: int, payload: dict[str, Any]) -> None:
    body = _json.dumps(payload).encode()
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


async def _send_413(send: Send) -> None:
    await _send_json(send, 413, {"detail": f"Request body exceeds {_MAX_BODY_BYTES} bytes"})


def setup_body_size_limit(app: FastAPI) -> None:
    """Install the app-level request body cap (MAX_REQUEST_BODY_BYTES)."""
    if os.getenv("BODY_SIZE_LIMIT_ENABLED", "true").lower() in ("false", "0", "no"):
        logger.warning("Request body size limit DISABLED via BODY_SIZE_LIMIT_ENABLED")
        return
    app.add_middleware(BodySizeLimitMiddleware)
    logger.info("Request body size limit registered (%d bytes)", _MAX_BODY_BYTES)


# ── Default API rate limit ────────────────────────────────────────────────────

# rate_limiting_configuration.GLOBAL_DEFAULT_RATE has always documented itself as
# "applied to every endpoint that has no explicit decorator", and
# api/platform.py::setup_rate_limiting() builds a slowapi Limiter and stores it
# on app.state. But nothing ever consumed either one: there is not a single
# @limiter.limit() decorator in the codebase, so the Limiter only ever installed
# its 429 exception handler. The endpoints that do enforce a limit each brought
# their own — auth/router.py has a per-IP limiter on login/register/reset,
# api/payments.py uses rate_limit_dependency(WITHDRAWAL_RATE), and the WS
# handshakes use rate_limiting.websocket_limiter. Everything else — every ML
# inference route, every backtest submission, every LLM-backed endpoint — was
# unmetered. This middleware supplies the documented default so an endpoint has
# to opt *out* rather than remember to opt in.

# Paths that must not be metered by the default limit.
_RL_EXEMPT_PREFIXES: tuple[str, ...] = (
    # Liveness/readiness probes: an orchestrator polls these far faster than any
    # human, and a 429 to Kubernetes reads as an unhealthy pod.
    "/health",
    "/api/health",
    "/metrics",
    # WebSocket upgrades carry their own per-IP handshake limiter.
    "/ws",
    # Provider webhooks retry in bursts after an outage and are authenticated by
    # HMAC signature, not by session. Throttling them drops real payment and
    # KYC events; the signature check is what protects these.
    "/api/billing/webhook",
    "/api/monetization/webhook",
    "/api/payments/webhook",
    "/api/email/webhook",
    "/api/kyc/webhooks",
)

#: Suffixes that are files on disk, not work the application does.
#:
#: The default limit is a *per-caller* budget expressed in **requests**, and a
#: browser spends it on things nobody wants metered: one page load of the SPA
#: pulls its JavaScript chunks, its stylesheets, the fonts and every image the
#: screen shows. Measured on the review surface: `GET /review/` alone is ten
#: frame images plus the page. With the limit at 120 per minute, an operator
#: who opens a few pages quickly is throttled out of their own platform, and the
#: symptom — a screen that half-loads, or a login that answers 429 — reads as a
#: broken application, not as a rate limit. (The audit hit exactly that while
#: driving the browser checks, which is why those runs disable the default limit
#: by hand. This makes the exemption part of the product instead.)
#:
#: Only reachable outside `/api/`: a PNG an API route *generates* is real work and
#: stays metered.
_RL_EXEMPT_SUFFIXES: tuple[str, ...] = (
    ".js",
    ".mjs",
    ".css",
    ".map",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    ".ico",
    ".webp",
    ".avif",
    ".woff",
    ".woff2",
    ".ttf",
    ".otf",
    ".eot",
)


def _is_static_asset(path: str) -> bool:
    """A file the application serves from disk rather than a route that acts.

    Deliberately conservative: an unknown extension is metered, because metering
    something cheap costs a caller a request while exempting something expensive
    costs the platform its protection.
    """
    if path.startswith("/api/") or path.startswith("/ws"):
        return False
    lowered = path.lower()
    return lowered.endswith(_RL_EXEMPT_SUFFIXES)


def _record_rate_limit_attack(request: Request) -> None:
    """Feed a rate-limit rejection into the security attack feed (A15).

    Recorded only on the rejection path, which already returns a 429, so
    successful requests pay nothing. The append is an in-process deque write;
    a recorder failure must never change the response the caller receives.
    """
    try:
        from security.monitor import record_attack

        client = request.client
        record_attack(
            {
                "event_type": "rate_limited",
                "ip": client.host if client else None,
                "method": request.method,
                "path": request.url.path,
            }
        )
    except Exception as exc:  # pragma: no cover - defensive, see docstring
        logger.debug("Attack feed record failed: %s", exc)


class DefaultRateLimitMiddleware(BaseHTTPMiddleware):
    """Apply GLOBAL_DEFAULT_RATE to every request not covered by a tighter limit.

    Keyed per bearer token when the caller presents one, else per client IP.
    Keying solely on IP would put an entire office behind one NAT address into a
    single bucket, which is a denial of service against paying users rather than
    protection from anyone; keying on the token gives each session its own
    allowance and still leaves anonymous traffic metered per address.

    Backed by the same Redis sliding window as rate_limiting/advanced.py, so the
    limit holds across replicas. When Redis is unreachable that module falls back
    to an in-process counter, which is per-worker — degraded but not open.

    Fails open on an unexpected internal error: a bug in the limiter must not be
    able to take the whole API down. A limiter that 500s every request is a worse
    outage than one that briefly stops counting, and the exemption is logged.
    """

    def __init__(self, app: ASGIApp, rate: str | None = None) -> None:
        super().__init__(app)
        from rate_limiting_configuration import GLOBAL_DEFAULT_RATE

        self._rate_str = rate or GLOBAL_DEFAULT_RATE
        from rate_limiting.advanced import _parse_rate

        self._limit, self._window = _parse_rate(self._rate_str)

    def _key(self, request: Request) -> str:
        auth = request.headers.get("authorization", "")
        if auth.startswith("Bearer "):
            import hashlib

            token = auth[7:].strip()
            if token:
                # Hash rather than store the token: this key reaches Redis, and a
                # raw JWT sitting in a rate-limit key is a credential at rest.
                return "default:tok:" + hashlib.sha256(token.encode()).hexdigest()[:32]
        from rate_limiting.websocket_limiter import get_client_ip

        # get_client_ip() reads .client and .headers, which Request and WebSocket
        # both expose, so the trusted-proxy handling is shared rather than
        # reimplemented (and X-Forwarded-For is honoured only behind a proxy in
        # TRUSTED_PROXY_IPS — otherwise any client could forge its own key).
        return "default:ip:" + get_client_ip(request)

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        path = request.url.path
        if request.method == "OPTIONS" or path.startswith(_RL_EXEMPT_PREFIXES) or _is_static_asset(path):
            return await call_next(request)

        try:
            from rate_limiting.advanced import _redis_is_allowed

            allowed = await _redis_is_allowed(self._key(request), self._limit, self._window)
        except Exception as exc:
            logger.warning("Default rate limiter errored (%s) — allowing request", exc)
            return await call_next(request)

        if not allowed:
            logger.info("Default rate limit exceeded: %s %s", request.method, path)
            _record_rate_limit_attack(request)
            return JSONResponse(
                status_code=429,
                content={"detail": f"Rate limit exceeded ({self._rate_str})"},
                headers={"Retry-After": str(self._window)},
            )
        return await call_next(request)


def setup_default_rate_limit(app: FastAPI) -> None:
    """Install the default per-caller rate limit.

    Set RATE_LIMIT_DEFAULT_ENABLED=false to disable, and RATE_GLOBAL_DEFAULT to
    retune it (both read at startup). Load tests that deliberately exceed the
    limit are the reason the escape hatch exists.
    """
    if os.getenv("RATE_LIMIT_DEFAULT_ENABLED", "true").lower() in ("false", "0", "no"):
        logger.warning(
            "Default API rate limiting DISABLED via RATE_LIMIT_DEFAULT_ENABLED — "
            "endpoints without their own limiter are unmetered.",
        )
        return
    try:
        app.add_middleware(DefaultRateLimitMiddleware)
        from rate_limiting_configuration import GLOBAL_DEFAULT_RATE

        logger.info("Default API rate limit registered (%s per caller)", GLOBAL_DEFAULT_RATE)
    except Exception as exc:
        logger.error("Could not register default rate limit middleware: %s", exc)


# ── Entry point ───────────────────────────────────────────────────────────────


# ── CSRF middleware ───────────────────────────────────────────────────────────

# Cookie and header names must match auth/router.py get_csrf_token()
_CSRF_COOKIE = "hopefx_csrf"
_CSRF_HEADER = "X-CSRF-Token"

# Paths exempt from CSRF validation (public endpoints, token issuance, webhooks)
_CSRF_EXEMPT_PREFIXES: tuple[str, ...] = (
    "/api/auth/csrf-token",  # token issuance — no token yet
    "/api/auth/login",  # pre-auth — no session cookie yet
    "/api/auth/register",  # pre-auth
    "/api/auth/activate-free-tier",  # post-registration setup, called before session cookie exists
    "/api/billing/auth/activate-free-tier",  # billing router alias — same semantics
    "/api/auth/refresh",  # uses refresh token, not session
    "/api/auth/forgot-password",
    "/api/auth/reset-password",
    "/api/auth/verify-email",
    "/api/auth/resend-verification",
    "/api/email/webhook",  # SendGrid webhook — uses HMAC signature
    "/api/billing/webhook/stripe",  # Stripe webhook — uses HMAC-SHA256 signature, no CSRF token
    "/api/monetization/webhook/stripe",  # Stripe webhook (monetization router alias)
    "/api/health",  # health checks
    "/ws",  # WebSocket — uses JWT auth
    "/metrics",  # Prometheus scrape
)

# Methods that mutate state and require CSRF validation
_CSRF_PROTECTED_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


# Disable CSRF in test/CI environments where no browser is involved.
# Evaluated at request time (not module import time) so that test modules
# can set CSRF_PROTECTION=false after the module is imported and have it
# take effect without reloading the module.
def _csrf_enabled() -> bool:
    return os.getenv("CSRF_PROTECTION", "true").lower() not in ("false", "0", "no")


class CSRFMiddleware(BaseHTTPMiddleware):
    """
    Double-submit cookie CSRF protection.

    On every state-changing request (POST/PUT/PATCH/DELETE) that is not
    exempt, validates that:
      1. The ``hopefx_csrf`` cookie is present.
      2. The ``X-CSRF-Token`` request header matches the cookie value.

    The token is issued by GET /api/auth/csrf-token and stored as a cookie
    whose SameSite comes from ``auth.router._cookie_flags`` (Lax by default,
    None behind HTTPS).  JavaScript reads the cookie and echoes it back as a
    header.  The header echo is what stops cross-origin requests — a
    cross-site page cannot read the cookie to echo it — so the defence does
    not depend on SameSite being Strict.

    Set CSRF_PROTECTION=false to disable in dev/test environments.

    Internal health-check probes from loopback addresses that carry the
    ``X-Internal-Health-Check: 1`` header are exempt — they are not
    browser-initiated and cannot carry a CSRF cookie.
    """

    # Loopback addresses allowed to use the internal health-check bypass.
    _LOOPBACK_ADDRS: frozenset[str] = frozenset({"127.0.0.1", "::1", "localhost"})
    _INTERNAL_HEADER = "X-Internal-Health-Check"

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        if not _csrf_enabled():
            return await call_next(request)

        if request.method not in _CSRF_PROTECTED_METHODS:
            return await call_next(request)

        path = request.url.path
        if any(path.startswith(prefix) for prefix in _CSRF_EXEMPT_PREFIXES):
            return await call_next(request)

        # Internal health-check bypass: loopback-only, explicit opt-in header.
        # This allows the diagnostic runner and self-healer to probe CSRF-protected
        # endpoints without a browser session while keeping the protection intact
        # for all external requests.
        client_ip = request.client.host if request.client else ""
        if client_ip in self._LOOPBACK_ADDRS and request.headers.get(self._INTERNAL_HEADER) == "1":
            return await call_next(request)

        # Token-header bypass: CSRF is an attack on AMBIENT cookie credentials.
        # A request that authenticates with an explicit token header cannot be
        # forged cross-site (browsers refuse custom headers without a CORS
        # preflight, which the origin allowlist rejects), so the double-submit
        # check adds nothing. It is also impossible to satisfy in contexts that
        # block third-party cookies entirely (cross-site iframes on WebKit/iOS),
        # where the hopefx_csrf cookie can never be stored.
        _auth_hdr = request.headers.get("authorization", "")
        if (_auth_hdr.lower().startswith("bearer ") and len(_auth_hdr) > 7) or request.headers.get("x-access-token"):
            return await call_next(request)

        cookie_token = request.cookies.get(_CSRF_COOKIE, "")
        header_token = request.headers.get(_CSRF_HEADER, "")

        if not cookie_token or not header_token:
            # Log at DEBUG — missing tokens are expected from health probes,
            # API clients, and server-side callers that don't carry a browser
            # session.  Token *mismatch* (below) is the real attack signal.
            logger.debug(
                "CSRF validation failed — missing token: path=%s method=%s cookie_present=%s header_present=%s",
                path,
                request.method,
                bool(cookie_token),
                bool(header_token),
            )
            return JSONResponse(
                status_code=403,
                content={"detail": "CSRF token missing. Fetch a token from GET /api/auth/csrf-token."},
            )

        # Constant-time comparison to prevent timing attacks
        import hmac as _hmac

        if not _hmac.compare_digest(cookie_token, header_token):
            # Token mismatch IS a warning — it indicates a forged or replayed token.
            logger.warning(
                "CSRF validation failed — token mismatch: path=%s method=%s ip=%s",
                path,
                request.method,
                client_ip or "unknown",
            )
            return JSONResponse(
                status_code=403,
                content={"detail": "CSRF token invalid."},
            )

        return await call_next(request)


def setup_csrf_middleware(app: FastAPI) -> None:
    """Add CSRF double-submit cookie middleware."""
    if _csrf_enabled():
        app.add_middleware(CSRFMiddleware)
        logger.info("CSRF middleware enabled (cookie=%s header=%s)", _CSRF_COOKIE, _CSRF_HEADER)
    else:
        logger.warning("CSRF protection DISABLED (CSRF_PROTECTION=false)")


# ── Startup health gate ───────────────────────────────────────────────────────
# Returns 503 for data-dependent endpoints until app_state.initialized is True.
# Health, auth, CSRF, docs, static assets AND the SPA's own document routes are
# allowed through so the frontend can render and users can log in while the
# trading engine is still warming up.
#
# That last clause was the intent from the start and was not delivered: /static
# was allowed but "/", "/login" and "/dashboard" were not, so a browser
# navigating during startup got {"detail": "Server is starting up..."} AS ITS
# PAGE and never reached the HTML that loads /static/*. Measured cold against
# the real server on 2026-09-19: 50 seconds of it, because startup waits on
# three FRED retries — while the message says "a few seconds".
# SubscriptionPaywallMiddleware below had already written the rule down:
# "Gating them would return raw JSON to a browser navigation."
#
# Ownership is DERIVED from the route table (core.page_routes.server_namespaces),
# not from a second hand-maintained prefix list — that list is F199, and the
# catch-all stopped keeping one in F198.

# Paths that are always allowed regardless of startup state.
_STARTUP_GATE_ALWAYS_ALLOW: tuple[str, ...] = (
    "/api/health",
    "/api/auth",
    "/health",
    "/docs",
    "/redoc",
    "/openapi.json",
    "/metrics",
    "/static",
    "/favicon.ico",
    "/ws",  # WebSocket — auth is checked inside the handler
    "/api/status",  # lightweight status page
    "/api/billing",  # billing/plans must be readable before startup completes
    "/api/pricing",  # public plan catalogue — the landing + /pricing pages need it pre-init
    "/api/public",  # public price ticks (landing ticker REST fallback) — unauthenticated
    "/api/notifications",
    "/api/kyc",
    "/api/profiles",
    "/api/settings",
    "/api/superadmin",  # admin ops must not be gated
)


#: Never handed to the SPA, whatever the route table says. Namespaces are
#: derived, and a control that reads an EMPTY table answers "nothing is
#: claimed" and passes everything — it cannot fail. This is the floor under it.
_STARTUP_GATE_FLOOR: tuple[str, ...] = ("/api", "/api/")


def _with_v1_aliases(prefixes: tuple[str, ...]) -> tuple[str, ...]:
    """Add the `/api/v1` form of each `/api/...` allow-listed prefix.

    `/api/billing` and `/api/v1/billing` are one namespace served twice (the alias
    loop in `core.router_registry`), so an allow-list naming only the v0 form
    gates the v1 form for exactly the namespaces it exists to keep readable while
    the engine warms up. Measured live during warm-up: `/api/superadmin/alerting/
    rules` answered **200** while `/api/v1/superadmin/alerting/rules` answered
    **503** `{"detail": "Server is starting up..."}` — and the entries that matter
    most are the ones whose comments say why they are pre-init: *"billing/plans
    must be readable before startup completes"*, *"the landing + /pricing pages
    need it pre-init"*. Derived from the list rather than written out a second
    time, so the two forms cannot drift apart.

    This widens nothing that is not already open in the v0 form: the floor in
    `_STARTUP_GATE_FLOOR` still holds every other `/api` path closed, and a v1
    path whose v0 form is *not* allow-listed stays gated (asserted by test).
    """
    expanded = list(prefixes)
    for prefix in prefixes:
        if prefix.startswith("/api/") and not prefix.startswith("/api/v1/"):
            expanded.append("/api/v1/" + prefix[len("/api/") :])
    return tuple(expanded)


#: What `dispatch` actually matches against: the listed prefixes and their v1
#: aliases. Computed once at import.
_STARTUP_GATE_ALLOW_EFFECTIVE: tuple[str, ...] = _with_v1_aliases(_STARTUP_GATE_ALWAYS_ALLOW)


def _server_claims_path(app: Any, path: str) -> bool:
    """True when a server route owns *path* — so the startup gate should hold it.

    False means no registered route is under this path, i.e. it is a SPA
    document navigation and the shell should be served. Fails CLOSED: if
    ownership cannot be derived, the path is treated as the server's and the
    503 stands, which is the behaviour this function replaced.
    """
    if path in _STARTUP_GATE_FLOOR or path.startswith("/api/"):
        return True
    try:
        from core.page_routes import server_namespaces

        namespaces = server_namespaces(app)
    except Exception:  # nosec B110 — cannot prove the SPA owns it, so gate it
        return True
    return any(path == ns or path.startswith(ns + "/") for ns in namespaces)


class StartupGateMiddleware(BaseHTTPMiddleware):
    """Block data-dependent endpoints with 503 until startup completes.

    Reads app_state.initialized from app.state.app_state so it works
    without importing the module-level app_state directly (avoids circular
    imports and makes the gate testable with a plain Starlette app).

    The gate is disabled when STARTUP_GATE=false (useful in unit tests that
    don't run the full startup sequence).
    """

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        if os.getenv("STARTUP_GATE", "true").lower() in ("false", "0", "no"):
            return await call_next(request)

        path = request.url.path
        if any(path.startswith(prefix) for prefix in _STARTUP_GATE_ALLOW_EFFECTIVE):
            return await call_next(request)

        # Check app_state.initialized via app.state (set in startup_event)
        app_state = getattr(request.app.state, "app_state", None)
        initialized = getattr(app_state, "initialized", False) if app_state else False

        if initialized:
            return await call_next(request)

        # Uninitialized. A path no server route claims is a browser navigating
        # to a page: serve the SPA shell, which carries no data of its own. The
        # gate is not weakened — every /api/... call the shell then makes is
        # still refused below, so nothing answers with uninitialized data.
        if not _server_claims_path(request.app, path):
            return await call_next(request)

        return JSONResponse(
            status_code=503,
            content={
                "detail": "Server is starting up. Please retry in a few seconds.",
                "status": "starting",
            },
            headers={"Retry-After": "5"},
        )


def setup_startup_gate(app: FastAPI) -> None:
    """Add the startup health gate middleware."""
    app.add_middleware(StartupGateMiddleware)
    logger.info(
        "StartupGateMiddleware registered — server-owned paths return 503 until "
        "initialized; SPA document routes serve the shell"
    )


# ── Paywall ───────────────────────────────────────────────────────────────────
#
# Paths reachable without an active subscription. Deliberately narrow: account
# management, billing, auth, health, and the public/landing surface.
#
# Non-/api paths are not listed because they are allowed wholesale — the SPA
# shell, its JS chunks and its assets must load for the app to be able to RENDER
# the upgrade wall. Gating them would return raw JSON to a browser navigation.
_PAYWALL_ALWAYS_ALLOW: tuple[str, ...] = (
    "/api/auth",  # log in, register, refresh, /me — needed to reach checkout
    "/api/health",
    "/api/status",
    "/api/billing",  # plans, checkout session, customer portal
    "/api/pricing",  # public plan catalogue
    "/api/public",  # unauthenticated landing-page data
    "/api/webhooks",  # payment provider callbacks — never gate these
    "/docs",
    "/redoc",
    "/openapi.json",
    "/metrics",
)


class SubscriptionPaywallMiddleware(BaseHTTPMiddleware):
    """Require an active subscription for every API route except the allowlist.

    Enforced here rather than per-route on purpose. A dependency has to be
    remembered on each new endpoint, and the one that is forgotten is the one
    that leaks. Middleware is the only version of this that is closed by
    default: a new route is gated the moment it exists.

    This complements — it does not replace — the frontend SubscriptionGate.
    That gate decides what to *render*; anyone can call the API directly, so
    the server has to be the thing that actually says no.

    Off unless HOPEFX_PAYWALL_ENABLED=true. Turning it on without a working
    payment provider will lock out every non-operator account, since nobody
    can complete a purchase — which is why it ships disabled.

    Operators (admin/superadmin) are always exempt. That is also the safety
    valve: if the monetization module is unavailable while the paywall is on,
    everyone else is denied (an operator explicitly demanded payment, so
    failing open would silently give the platform away), but an operator can
    still log in and turn it off.
    """

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        if os.getenv("HOPEFX_PAYWALL_ENABLED", "false").lower() not in ("true", "1", "yes"):
            return await call_next(request)

        path = request.url.path
        if not path.startswith("/api/"):
            return await call_next(request)  # SPA shell + assets
        if any(path.startswith(prefix) for prefix in _PAYWALL_ALWAYS_ALLOW):
            return await call_next(request)

        # Resolve the caller. An unauthenticated request is not the paywall's
        # problem — let the route's own auth dependency return 401.
        token = request.headers.get("authorization", "")
        if token.lower().startswith("bearer "):
            token = token[7:]
        else:
            token = request.headers.get("x-access-token") or request.cookies.get("hopefx_access_token", "")
        if not token:
            return await call_next(request)
        try:
            from api.auth import _decode_token

            payload = _decode_token(token)
        except Exception:
            return await call_next(request)  # invalid token → let auth 401 it

        if getattr(payload, "role", "") in ("admin", "superadmin"):
            return await call_next(request)

        try:
            from monetization.subscription import subscription_manager

            sub = subscription_manager.get_user_subscription(payload.sub)
            if sub is not None and sub.is_active():
                return await call_next(request)
            current_plan = getattr(getattr(sub, "tier", None), "value", "free")
        except ImportError:
            logger.critical(
                "PAYWALL ENABLED but the monetization module is unavailable — denying user=%s. "
                "Operators are still exempt; set HOPEFX_PAYWALL_ENABLED=false to restore access.",
                payload.sub,
            )
            current_plan = "unknown"
        except Exception as exc:
            logger.error("Paywall subscription lookup failed for user=%s: %s", payload.sub, exc)
            current_plan = "unknown"

        return JSONResponse(
            status_code=402,  # Payment Required
            content={
                "error": "SUBSCRIPTION_REQUIRED",
                "detail": "An active subscription is required to use HOPEFX.",
                "current_plan": current_plan,
                "checkout_url": "/pricing",
            },
        )


def setup_paywall(app: FastAPI) -> None:
    """Add the subscription paywall middleware (no-op unless enabled)."""
    app.add_middleware(SubscriptionPaywallMiddleware)
    if os.getenv("HOPEFX_PAYWALL_ENABLED", "false").lower() in ("true", "1", "yes"):
        logger.warning(
            "SubscriptionPaywallMiddleware ACTIVE — every API route outside the allowlist "
            "requires an active subscription. Operators are exempt."
        )
    else:
        logger.info("SubscriptionPaywallMiddleware registered but disabled (HOPEFX_PAYWALL_ENABLED=false)")


def register_all(app: FastAPI) -> None:
    """Register all middleware on *app* in the correct order.

    Order matters — Starlette applies middleware in reverse registration order
    (last registered = outermost = first to process the request).
    We want:
      startup_gate → CSRF → rate limit → metrics → security headers → gzip → CORS (outermost)
    """
    setup_startup_gate(app)  # innermost — gate before CSRF so 503 beats 403
    setup_paywall(app)  # after the startup gate: "still booting" beats "pay up"
    setup_csrf_middleware(app)
    # Outside CSRF so a flood is rejected before any per-request work, but inside
    # the security-header and CORS layers so a 429 still carries both.
    setup_default_rate_limit(app)
    # Outside the rate limiter: an oversized body should be refused on the header
    # alone, without first spending a token from the caller's rate-limit budget.
    setup_body_size_limit(app)
    setup_metrics_middleware(app)
    setup_security_headers(app)
    # Outside the security-header middleware so it compresses the final body,
    # but inside CORS so preflight responses are not needlessly wrapped.
    setup_compression(app)
    setup_bearer_normalization(app)
    setup_cors(app)  # outermost — handles preflight first
