#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Every mounted route, the caller it requires, and proof that the rest are refused.

## What this holds

``docs/ROUTE_AUTH_MATRIX.json`` records, for every route the real application
(``app.py``) mounts, who may call it:

* ``auth`` — ``"token"`` (an access token is required), ``"anonymous"`` (no
  token is asked for), or ``"self"`` (the handler authenticates the caller
  itself, so no dependency shows it — the mobile header check, GraphQL
  resolvers, a websocket handshake);
* ``min_role`` — the lowest role in ``api.auth._ROLE_RANK`` that is accepted;
* ``two_factor`` — whether a token without ``two_factor_verified`` is refused;
* ``plan`` — the subscription plan below which a non-admin caller is refused;
* ``kyc`` — whether ``api.auth.require_kyc`` is in the dependency tree;
* ``reason`` — required for ``anonymous`` and ``self``: why nobody is asked to
  sign in, and who decided. ``"UNDECIDED: ..."`` marks a route that is
  unauthenticated today with no owner decision behind it.

## Measured, never typed

``measure()`` reads the attributes from the route's own dependency tree by
RUNNING it (``fastapi.dependencies.utils.solve_dependencies``) as each persona
— anonymous, starter, user, trader, admin, superadmin, each with and without a
proved second factor — and taking the lowest one accepted. The endpoint itself
never runs, so measuring a kill-switch route activates nothing.

The test (``tests/unit/test_route_authorization_matrix.py``) does not trust
this measurement alone. It sends real requests to each route's own ASGI handler
as the caller one step BELOW the recorded requirement and asserts 401 or 403.
Those are the requests that prove a gate: a route whose dependency is deleted
answers the anonymous probe with something other than 401, and the test fails.

## The two directions, and why ``--write`` cannot launder a hole

* A route with no entry fails the test. ``--add-new`` records it at its
  measured requirement; a new ``anonymous`` route is written with the reason
  ``UNDECIDED: new route`` and the test's ceiling on undecided anonymous routes
  then fails, so a new unauthenticated route cannot land quietly.
* A recorded requirement stronger than the measured one fails the test (and
  ``--check``). ``--add-new`` never rewrites an existing entry, so lowering a
  requirement is a hand edit of a reviewed file, visible in the diff.

Usage::

    python scripts/route_auth_matrix.py --check     # exit 1 on any drift
    python scripts/route_auth_matrix.py --add-new   # record unclassified routes
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import os
import sys
import time
import uuid
from contextlib import AsyncExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parent.parent
MATRIX_PATH = REPO / "docs" / "ROUTE_AUTH_MATRIX.json"

#: Roles in privilege order. Mirrors ``api.auth._ROLE_RANK``; ``_check_roles``
#: refuses to run if the two disagree, so a new role cannot be skipped silently.
ROLES: tuple[str, ...] = ("starter", "user", "trader", "admin", "superadmin")

#: The plan a measurement grants when it is measuring the ROLE, so a plan gate
#: cannot be mistaken for a role gate. The top of ``_PLAN_ORDER``.
TOP_PLAN = "__top__"

#: Used only when the process has no signing secret of its own (a bare checkout).
_PROBE_SECRET = "route-auth-matrix-probe-secret-min-32-chars"  # noqa: S105  # nosec B105  # pragma: allowlist secret


def _prepare_env() -> None:
    os.environ["APP_ENV"] = os.environ.get("APP_ENV") or "test"
    os.environ.setdefault("SECURITY_JWT_SECRET", _PROBE_SECRET)
    os.environ.setdefault("CSRF_PROTECTION", "false")
    os.environ.setdefault("STARTUP_GATE", "false")
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    _ensure_spa_shell()


def _ensure_spa_shell() -> None:
    """Mount the SPA page routes the way a built deployment does.

    ``core/page_routes.py`` registers ~50 page routes (``/admin``, ``/wallet``,
    …) only when ``static/index.html`` exists. Production always has the build;
    a checkout usually does not, and the root ``conftest.py`` writes a
    placeholder for the test session. The matrix must describe the route set
    production mounts, so this does what conftest does: write the same
    placeholder when no build is present, never touch a real build, and remove
    what it wrote when the process exits.
    """
    import atexit

    index = REPO / "static" / "index.html"
    if index.exists():
        return
    created_dir = not index.parent.exists()
    try:
        index.parent.mkdir(parents=True, exist_ok=True)
        index.write_text(
            "<!doctype html><title>HOPEFX route matrix SPA shell</title><div id=root></div>"
            "<!-- placeholder written by scripts/route_auth_matrix.py; not a build artifact -->",
            encoding="utf-8",
        )
    except OSError as exc:
        print(f"route_auth_matrix: could not create the SPA shell placeholder ({exc})", file=sys.stderr)
        return

    @atexit.register
    def _cleanup() -> None:
        with contextlib.suppress(OSError):
            index.unlink(missing_ok=True)
            if created_dir:
                index.parent.rmdir()


def load_app() -> Any:
    """The application production runs. Lifespan does not run; routes do not need it."""
    _prepare_env()
    from app import app

    return app


# ── enumeration ──────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class MountedRoute:
    key: str  # "GET /api/x" | "WS /ws/x" | "MOUNT /godmode"
    method: str
    path: str
    route: Any


def _join(prefix: str, path: str) -> str:
    if not prefix:
        return path
    return prefix.rstrip("/") + "/" + path.lstrip("/") if path else prefix


def mounted_routes(app: Any) -> list[MountedRoute]:
    """Every route reachable on *app*, with its dispatched path.

    Descends into ``_IncludedRouter`` wrappers (see
    ``core.router_registry.iter_api_routes``). Refuses if any inclusion carries
    its own ``dependencies``: those are applied at dispatch only and the leaf
    ``dependant`` this module measures would not show them.
    """
    from fastapi.routing import APIRoute, APIWebSocketRoute
    from starlette.routing import Mount, Route, WebSocketRoute

    out: dict[str, MountedRoute] = {}

    def walk(routes: Any, prefix: str) -> None:
        for r in routes:
            if isinstance(r, APIRoute):
                path = _join(prefix, r.path)
                for method in sorted((r.methods or {"GET"}) - {"HEAD", "OPTIONS"}):
                    key = f"{method} {path}"
                    out.setdefault(key, MountedRoute(key, method, path, r))
            elif isinstance(r, (APIWebSocketRoute, WebSocketRoute)):
                path = _join(prefix, r.path)
                out.setdefault(f"WS {path}", MountedRoute(f"WS {path}", "WS", path, r))
            elif isinstance(r, Mount):
                path = _join(prefix, r.path) or "/"
                out.setdefault(f"MOUNT {path}", MountedRoute(f"MOUNT {path}", "MOUNT", path, r))
            elif isinstance(r, Route):
                path = _join(prefix, r.path)
                for method in sorted((r.methods or {"GET"}) - {"HEAD", "OPTIONS"}):
                    out.setdefault(f"{method} {path}", MountedRoute(f"{method} {path}", method, path, r))
            elif hasattr(r, "original_router"):
                ctx = getattr(r, "include_context", None)
                if ctx is not None and getattr(ctx, "dependencies", None):
                    raise RuntimeError(
                        f"an inclusion at prefix {getattr(ctx, 'prefix', '')!r} carries include-time "
                        "dependencies; route_auth_matrix measures leaf dependants and would not see them"
                    )
                sub = (getattr(ctx, "prefix", "") or "") if ctx is not None else ""
                walk(r.original_router.routes, _join(prefix, sub) if sub else prefix)
            else:
                path = _join(prefix, str(getattr(r, "path", "")))
                out.setdefault(f"OTHER {path}", MountedRoute(f"OTHER {path}", "OTHER", path, r))

    walk(app.router.routes, "")
    return [out[k] for k in sorted(out)]


# ── personas ─────────────────────────────────────────────────────────────────


def token(role: str, *, two_factor: bool = False, sub: str | None = None) -> str:
    """A signed access token carrying the full claim set ``auth.jwt.decode_access_token``
    requires, so the stricter decoders (websocket gate, self-healer, GraphQL) accept it too."""
    import jwt as pyjwt

    from api.auth import _get_jwt_secret
    from auth.jwt import JWT_AUDIENCE, JWT_ISSUER

    now = int(time.time())
    claims = {
        "sub": sub or f"route-matrix-{role}-{uuid.uuid4().hex[:10]}",
        "type": "access",
        "role": role,
        "iat": now,
        "exp": now + 900,
        "jti": uuid.uuid4().hex,
        "iss": JWT_ISSUER,
        "aud": JWT_AUDIENCE,
    }
    if two_factor:
        claims["two_factor_verified"] = True
    return pyjwt.encode(claims, _get_jwt_secret(), algorithm="HS256")


def bearer(role: str, *, two_factor: bool = False, sub: str | None = None) -> dict[str, str]:
    return {"Authorization": "Bearer " + token(role, two_factor=two_factor, sub=sub)}


def _check_roles() -> None:
    from api.auth import _ROLE_RANK

    ordered = tuple(sorted(_ROLE_RANK, key=lambda r: _ROLE_RANK[r]))
    if ordered != ROLES:
        raise RuntimeError(f"api.auth._ROLE_RANK is {ordered}; route_auth_matrix.ROLES is {ROLES}")


# ── measurement (dependencies only; the endpoint never runs) ─────────────────

ACCEPTED = "accepted"

#: Predicates behind gates that refuse for a reason other than who the caller
#: is, and that may run BEFORE the auth dependency (``require_payments_configured``
#: is listed ahead of the auth dependency on three billing routes and answers
#: 503 to everyone on a deployment without a payment provider). Each is answered
#: with the given value while measuring and probing, so it cannot hide what the
#: auth dependency does. (module, attribute, value it returns).
NON_AUTH_GATES: tuple[tuple[str, str, Any], ...] = (("api.billing", "payments_configured", True),)


def passes_auth(status: Any) -> bool:
    """True when the identity checks let the caller through.

    401 and 403 are identity refusals. Any other HTTP status came from a gate
    AFTER identity (a 503 for an unconfigured subsystem, a 429), so the caller
    got past authentication. A crashed dependency is not a pass.
    """
    return status == ACCEPTED or (isinstance(status, int) and status not in (401, 403))


@contextlib.contextmanager
def probe_environment(app: Any):
    """What measuring and probing need, and nothing that touches a gate's logic.

    * ``NON_AUTH_GATES`` answer "not configured" before auth runs; their
      predicates are answered "configured" so the auth dependency behind them
      is what answers.
    * The access-token revocation store is unreachable in a test process, and
      ``api.auth`` fails CLOSED on that (503). The probe tokens are fresh and
      unrevoked, so the lookup is answered "not revoked" — the decode, the
      signature, the claim and the role checks all still run unchanged.
    """
    import importlib

    import auth.service as auth_service

    del app  # the patches are module-level; the argument names what they serve
    restore: list[tuple[Any, str, Any]] = []
    for module_name, attribute, value in NON_AUTH_GATES:
        module = importlib.import_module(module_name)
        restore.append((module, attribute, getattr(module, attribute)))
        setattr(module, attribute, lambda *_a, _v=value, **_k: _v)
    restore.append((auth_service, "is_access_token_revoked", auth_service.is_access_token_revoked))
    auth_service.is_access_token_revoked = lambda _jti: False  # type: ignore[assignment]
    try:
        yield
    finally:
        for module, attribute, original in reversed(restore):
            setattr(module, attribute, original)


def _path_params(path: str) -> dict[str, str]:
    import re

    return {m.group(1): "matrix-probe-1" for m in re.finditer(r"\{([^}:]+)(?::[^}]*)?\}", path)}


async def _solve(app: Any, entry: MountedRoute, headers: dict[str, str]) -> tuple[Any, Any]:
    from fastapi import HTTPException
    from fastapi.dependencies.utils import solve_dependencies
    from starlette.requests import Request

    raw_headers = [(k.lower().encode(), v.encode()) for k, v in headers.items()]
    async with AsyncExitStack() as stack:
        scope = {
            "type": "http",
            "method": entry.method,
            "path": entry.path,
            "raw_path": entry.path.encode(),
            "root_path": "",
            "scheme": "http",
            "server": ("testserver", 80),
            "client": ("127.0.0.1", 50000),
            "headers": raw_headers,
            "query_string": b"",
            "path_params": _path_params(entry.path),
            "app": app,
            "fastapi_inner_astack": stack,
            "fastapi_astack": stack,
            "fastapi_function_astack": stack,
            "state": {},
        }

        async def receive() -> dict[str, Any]:
            return {"type": "http.request", "body": b"", "more_body": False}

        request = Request(scope, receive)
        try:
            solved = await solve_dependencies(
                request=request,
                dependant=entry.route.dependant,
                body=None,
                # Never the app's overrides: a test elsewhere in the process that
                # overrode get_current_user and leaked it would otherwise read as
                # every route "accepting anonymous callers".
                dependency_overrides_provider=None,
                async_exit_stack=stack,
                embed_body_fields=bool(getattr(entry.route, "_embed_body_fields", False)),
            )
        except HTTPException as exc:
            return exc.status_code, exc.detail
        except Exception as exc:
            return "error", f"{type(exc).__name__}: {exc}"
    # A dependency that declares a REQUIRED Authorization header (the mobile API's
    # `Header(...)`) does not raise when it is missing: FastAPI records a
    # validation error and answers 422. That is a refusal of an unauthenticated
    # caller, not a pass.
    for error in getattr(solved, "errors", None) or []:
        loc = tuple(str(part).lower() for part in (error.get("loc") or ()))
        if loc[:2] == ("header", "authorization"):
            return 401, "required Authorization header missing"
    return ACCEPTED, None


@contextlib.contextmanager
def plan_of_record(plan: str):
    """Answer every plan lookup with *plan* (``TOP_PLAN`` = the highest) while probing."""
    import monetization.subscription as sub

    original = sub._plan_of_record
    value = sub._PLAN_ORDER[-1] if plan == TOP_PLAN else plan
    sub._plan_of_record = lambda _user_id: value  # type: ignore[assignment]
    try:
        yield
    finally:
        sub._plan_of_record = original  # type: ignore[assignment]


def _has_dependency(dependant: Any, name: str, module: str) -> bool:
    for dep in getattr(dependant, "dependencies", []) or []:
        call = getattr(dep, "call", None)
        if getattr(call, "__name__", "") == name and getattr(call, "__module__", "") == module:
            return True
        if _has_dependency(dep, name, module):
            return True
    return False


def _dependency_names(dependant: Any, acc: set[str] | None = None) -> set[str]:
    acc = set() if acc is None else acc
    for dep in getattr(dependant, "dependencies", []) or []:
        call = getattr(dep, "call", None)
        acc.add(f"{getattr(call, '__module__', '')}:{getattr(call, '__qualname__', type(call).__name__)}")
        _dependency_names(dep, acc)
    return acc


def measure(app: Any, entry: MountedRoute) -> dict[str, Any]:
    """The requirement *entry* enforces, read by running its dependencies."""
    from fastapi.routing import APIRoute

    if not isinstance(entry.route, APIRoute):
        return {"auth": "unmeasured", "kind": entry.method}

    async def run() -> dict[str, Any]:
        anon = await _solve(app, entry, {})
        if anon[0] == "error":
            return {"auth": "closed", "outcomes": {"anonymous": str(anon[1])}}
        if anon[0] not in (401, 403):
            return {"auth": "anonymous", "anonymous_outcome": str(anon[0])}

        result: dict[str, Any] = {"auth": "token", "min_role": None, "two_factor": False, "plan": None}
        outcomes: dict[str, str] = {}
        with plan_of_record(TOP_PLAN):
            for two_factor in (False, True):
                for role in ROLES:
                    status, detail = await _solve(app, entry, bearer(role, two_factor=two_factor))
                    outcomes[f"{role}{'+2fa' if two_factor else ''}"] = f"{status} {str(detail)[:80]}"
                    if passes_auth(status):
                        result["min_role"] = role
                        result["two_factor"] = two_factor
                        break
                if result["min_role"] is not None:
                    break
        if result["min_role"] is None:
            result["auth"] = "closed"
            result["outcomes"] = outcomes
            return result
        if result["min_role"] not in ("admin", "superadmin"):
            with plan_of_record("free"):
                status, detail = await _solve(app, entry, bearer(result["min_role"], two_factor=result["two_factor"]))
            if status == 403 and isinstance(detail, dict) and detail.get("error") == "PLAN_LIMIT_EXCEEDED":
                result["plan"] = detail.get("required_plan")
        result["kyc"] = _has_dependency(entry.route.dependant, "require_kyc", "api.auth")
        return result

    return asyncio.run(run())


def measure_all(app: Any, routes: list[MountedRoute] | None = None) -> dict[str, dict[str, Any]]:
    _check_roles()
    routes = mounted_routes(app) if routes is None else routes
    with probe_environment(app):
        return {r.key: measure(app, r) for r in routes}


# ── real requests (the endpoint runs if the gate does not stop it) ──────────


def concrete_path(path: str) -> str:
    import re

    return re.sub(r"\{[^}]+\}", "matrix-probe-1", path)


class RouteProber:
    """Send real HTTP requests to ONE route's own ASGI handler.

    Dispatching to ``route.app`` directly, rather than through the router, means
    a probe can never be answered by a different route that happens to match
    the same URL first (the SPA catch-all, an older duplicate), and no
    middleware stands between the request and the route's dependencies — the
    paywall middleware passes unauthenticated requests through by design, so
    the route's own dependency is the gate being measured.
    """

    def __init__(self, app: Any) -> None:
        from fastapi.testclient import TestClient

        self.app = app
        self._entry: MountedRoute | None = None
        handlers = getattr(app, "exception_handlers", {}) or {}
        self._handlers = (
            {k: v for k, v in handlers.items() if not isinstance(k, int)},
            {k: v for k, v in handlers.items() if isinstance(k, int)},
        )
        self._client = TestClient(self._asgi, raise_server_exceptions=False)

    async def _asgi(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] != "http" or self._entry is None:
            return
        scope["app"] = self.app
        scope["path_params"] = _path_params(self._entry.path)
        scope["route"] = self._entry.route
        scope["starlette.exception_handlers"] = self._handlers
        async with AsyncExitStack() as stack:
            # What FastAPI's own AsyncExitStackMiddleware would have put here.
            scope["fastapi_middleware_astack"] = stack
            await self._entry.route.app(scope, receive, send)

    def status(self, entry: MountedRoute, headers: dict[str, str] | None = None, content: bytes | None = None) -> int:
        self._entry = entry
        try:
            return self._client.request(
                entry.method, concrete_path(entry.path), headers=headers or {}, content=content
            ).status_code
        finally:
            self._entry = None


def forged_bearer(role: str = "superadmin") -> dict[str, str]:
    """A well-formed token for a privileged role, signed with the WRONG key."""
    import jwt as pyjwt

    now = int(time.time())
    claims = {"sub": "route-matrix-forger", "type": "access", "role": role, "iat": now, "exp": now + 900}
    claims["two_factor_verified"] = True
    forged = pyjwt.encode(claims, "not-the-platform-key-" + uuid.uuid4().hex, algorithm="HS256")
    return {"Authorization": "Bearer " + forged}


def refusing_personas(recorded: dict[str, Any]) -> list[tuple[str, dict[str, str], str]]:
    """(label, headers, plan) for each caller *recorded* says must be refused with 403.

    The caller one role below ``min_role``; ``min_role`` without a proved second
    factor when one is required; ``min_role`` on the free plan when a plan is
    required (admin and superadmin bypass plan gates by design, so no plan probe
    is built for them).
    """
    if recorded.get("auth") != "token":
        return []
    role = recorded.get("min_role") or ROLES[0]
    two_factor = bool(recorded.get("two_factor"))
    out: list[tuple[str, dict[str, str], str]] = []
    index = ROLES.index(role)
    if index > 0:
        below = ROLES[index - 1]
        out.append((f"role {below} below {role}", bearer(below, two_factor=two_factor), TOP_PLAN))
    if two_factor:
        out.append((f"{role} without a second factor", bearer(role), TOP_PLAN))
    if recorded.get("plan") and role not in ("admin", "superadmin"):
        out.append((f"{role} on the free plan", bearer(role, two_factor=two_factor), "free"))
    return out


# ── comparison ───────────────────────────────────────────────────────────────


def load_matrix(path: Path = MATRIX_PATH) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _rank(role: str | None) -> int:
    return -1 if role is None else ROLES.index(role)


def weaker_than_recorded(recorded: dict[str, Any], measured: dict[str, Any]) -> list[str]:
    """What the route enforces less of than the matrix says it does."""
    gaps: list[str] = []
    if recorded.get("auth") == "closed":
        if measured.get("auth") in ("anonymous", "token"):
            gaps.append(f"recorded closed, now accepts ({measured.get('auth')}, min_role {measured.get('min_role')})")
        return gaps
    if recorded.get("auth") != "token":
        return gaps
    if measured.get("auth") == "closed":
        return gaps  # refuses everyone: stronger, never weaker
    if measured.get("auth") != "token":
        return ["no token required"]
    if _rank(measured.get("min_role")) < _rank(recorded.get("min_role")):
        gaps.append(f"min_role {measured.get('min_role')} < {recorded.get('min_role')}")
    if recorded.get("two_factor") and not measured.get("two_factor"):
        gaps.append("second factor not required")
    if recorded.get("plan") and not measured.get("plan"):
        gaps.append(f"plan {recorded.get('plan')} not required")
    if recorded.get("kyc") and not measured.get("kyc"):
        gaps.append("kyc not required")
    return gaps


# ── why a route asks nobody to sign in ───────────────────────────────────────
#
# Consulted only when ``--add-new`` records a route that does NOT require a
# token. Every reason that is not "UNDECIDED" cites the code or test where the
# decision is written down; a route whose openness is written down nowhere is
# UNDECIDED, however harmless it looks, because deciding that is the owner's.
# Once recorded, docs/ROUTE_AUTH_MATRIX.json is the record; editing a reason
# there is a reviewed change like any other.

UNDECIDED = "UNDECIDED"

_SIGN_IN = "PUBLIC: sign-in, sign-up or recovery flow; the caller has no token yet (auth/router.py, mobile/api_v2.py)"
_PAGE = "PUBLIC: page or static asset for signed-out visitors (api/pages.py, core/page_routes.py); no account data"
_PROBE = "PUBLIC: liveness/readiness probe an orchestrator calls without credentials"
_STATUS = "PUBLIC: status page for external monitors (api/status.py: 'no auth required')"
_PRICING = (
    "PUBLIC: pricing catalogue (core/router_registry.py: 'Public pricing catalogue (/api/pricing) — no auth required')"
)
_TRANSPARENCY = (
    "PUBLIC: client/auditor verification (tests/unit/test_internal_telemetry_requires_auth.py: "
    "'deliberately public for client/auditor verification')"
)
_SHARED_BACKTEST = "PUBLIC: shared backtest link (core/router_registry.py: 'public_router carries no auth dependency')"
_SOCIAL = (
    "PUBLIC: community profiles, feed and leaderboard (api/profiles.py: 'a public route must not answer 401 to "
    "an anonymous reader'; api/social_feed.py: 'public — no auth required')"
)
_REVIEW = (
    "PUBLIC: audit review surfaces (core/review_surfaces.py: 'no authentication, and that is a deliberate decision')"
)
_KILL_STATUS = "PUBLIC: kill_switch.py: 'GET /api/kill-switch/status — current state (no auth required for monitoring)'"
_PUBLIC_FEED = (
    "PUBLIC: api/ws_public.py: 'Unauthenticated public ... No auth required — only price ticks for public symbols'"
)
_WEBHOOK = (
    "WEBHOOK: the caller is an external provider; authenticity is the handler's signature check, and "
    "tests/unit/test_route_authorization_matrix.py sends each one a forged signature"
)
_GRAPHQL = "SELF: GraphQL resolvers authenticate per field (tests/unit/test_graphql_auth_and_reachability.py)"
_WS = "SELF: the websocket handler authenticates the handshake itself; UNMEASURED by this matrix"
_MOBILE_CLOSED = (
    "CLOSED: mobile/api_v2.py::_verify_token decodes without an audience and requires type=access, so "
    "platform tokens (which carry aud) and the module's own _generate_token tokens (no type) are both refused"
)
_HYPEROPT_CLOSED = (
    "CLOSED (defect, reported): backtesting/hyperopt.py gates on require_role('professional'), a plan name "
    "that is not a role, so no caller of any role is accepted"
)
_TRACING_CLOSED = (
    "CLOSED (defect, reported): api/tracing.py::_require_auth decodes without an audience, so every "
    "access token auth.jwt issues (which carries aud) is refused"
)

DECISIONS: dict[str, tuple[str, str]] = {}


def _decide(auth: str, reason: str, *keys: str) -> None:
    for key in keys:
        DECISIONS[key] = (auth, reason)


_decide(
    "anonymous",
    _SIGN_IN,
    *(
        f"POST /api/auth/{p}"
        for p in ("forgot-password", "login", "logout", "refresh", "register", "resend-verification", "reset-password")
    ),
    "GET /api/auth/csrf-token",
    "GET /api/auth/verify-email",
    *(f"POST /mobile/api/v2/auth/{p}" for p in ("login", "refresh", "register")),
)
_decide(
    "anonymous",
    _PAGE,
    *(
        f"GET {p}"
        for p in (
            "/",
            "/about",
            "/affiliate",
            "/auth.js",
            "/docs/",
            "/docs/API.md",
            "/docs/FAQ.md",
            "/docs/MOBILE_GUIDE.md",
            "/favicon.ico",
            "/forgot-password",
            "/login",
            "/marketplace",
            "/mobile",
            "/pricing",
            "/privacy",
            "/redoc/",
            "/register",
            "/reset-password",
            "/security",
            "/terms",
        )
    ),
    "MOUNT /",  # the built React app's static assets (core/page_routes.py, 'Main React app mounted at /')
)
_decide(
    "anonymous",
    _PROBE,
    *(
        f"GET {p}"
        for p in ("/health", "/ready", "/health/ready", "/api/health/live", "/api/health/ready", "/api/health/startup")
    ),
    "GET /mobile/health",
)
_decide(
    "anonymous",
    _STATUS,
    "GET /status",
    "GET /api/status",
    *(
        f"GET /api/status/{p}"
        for p in (
            "json",
            "history",
            "incidents",
            "live-trading/gate",
            "paper-trading",
            "paper-trading/gate",
            "sharpe-progress",
        )
    ),
)
_decide(
    "anonymous",
    _PRICING,
    *(f"GET /api/pricing/{p}" for p in ("compare", "faq", "plans", "upgrade-path")),
    "POST /api/pricing/estimate",
    "GET /api/billing/plans",
)
_decide(
    "anonymous",
    _TRANSPARENCY,
    *(f"GET /api/transparency/{p}" for p in ("decisions", "explain/{trade_id}", "statement", "stats")),
)
_decide("anonymous", _SHARED_BACKTEST, "GET /api/backtesting/shared/{slug}")
_decide(
    "anonymous",
    _SOCIAL,
    "GET /api/profiles",
    "GET /api/profiles/avatar/{name}",
    *(
        f"GET /api/profiles/{{trader_id}}{p}"
        for p in ("", "/followers", "/following", "/signals", "/stats", "/strategies")
    ),
    "GET /api/feed",
    "GET /api/feed/{signal_id}/comments",
    "GET /api/leaderboard",
    "GET /api/leaderboard/{trader_id}",
    "GET /api/leaderboard/{trader_id}/stats",
)
_decide(
    "anonymous",
    _REVIEW,
    *(f"GET /review/{p}" for p in ("", "doc/{name}", "evidence/{name}", "summary.json", "surface/{path:path}")),
)
_decide("anonymous", _KILL_STATUS, "GET /api/kill-switch/status")
_decide("anonymous", _PUBLIC_FEED, "GET /api/public/prices", "GET /api/public/signals")
_decide("self", _PUBLIC_FEED, "WS /ws/public")
_decide(
    "webhook",
    _WEBHOOK,
    "POST /api/billing/webhook/stripe",
    "POST /api/monetization/webhook/stripe",
    "POST /api/payments/webhook",
    "POST /api/telephony/agentphone/webhook",
    "POST /api/webhooks/tradingview",
    "POST /api/email/webhook",
    "POST /kyc/webhooks/onfido",
    "POST /kyc/webhooks/sumsub",
)
_decide("self", _GRAPHQL, "GET /graphql", "POST /graphql", "WS /graphql")
_decide(
    "self",
    _WS,
    *(
        f"WS {p}"
        for p in (
            "/api/stream/{symbol}/ws",
            "/ws/audit-events",
            "/ws/chat/{room_id}",
            "/ws/live",
            "/ws/notifications",
            "/ws/nuclear",
            "/ws/social-feed",
        )
    ),
)
_decide(
    "closed",
    _MOBILE_CLOSED,
    *(
        f"GET /mobile/api/v2/{p}"
        for p in ("account", "news", "notifications/preferences", "performance", "quotes/{symbol}", "trades")
    ),
    # `POST /mobile/api/v2/orders` (D1, 96578a1df; owner decision §A33.2, paper only) and
    # `POST /mobile/api/v2/trades/{trade_id}/close` (independent review of #434, f0e8ef70: the REST
    # close, role >= trader) verify platform tokens through `_verify_trader_claims` and are recorded
    # as token routes, so they are not in this list.
    "POST /mobile/api/v2/notifications/preferences",
)
_decide(
    "closed",
    _HYPEROPT_CLOSED,
    *(f"GET /api/hyperopt/{p}" for p in ("metrics", "status/{job_id}", "strategies")),
    "POST /api/hyperopt/run",
)
_decide("closed", _TRACING_CLOSED, "GET /api/tracing/config", "GET /api/tracing/spans", "POST /api/tracing/test")

_MIRROR = "/api/v1/"


def _decision_for(key: str) -> tuple[str, str] | None:
    """The recorded decision for *key*, or for the route it mirrors under ``/api/v1``.

    ``app.py`` mounts a compatibility copy of every ``/api/...`` route under
    ``/api/v1/...`` with the same endpoint and dependencies, so the mirror
    inherits the decision of the route it copies.
    """
    if key in DECISIONS:
        return DECISIONS[key]
    method, _, path = key.partition(" ")
    if path.startswith(_MIRROR):
        original = DECISIONS.get(f"{method} /api/{path[len(_MIRROR) :]}")
        if original is not None:
            return original[0], original[1] + " [mirrored under /api/v1]"
    return None


_SPA_SHELL = (
    "PUBLIC: SPA page shell — the endpoint is core/page_routes.py::_spa_index, which returns static/index.html; "
    "the page's data comes from the API routes recorded separately"
)


def entry_from_measurement(key: str, measured: dict[str, Any], route: Any = None) -> dict[str, Any]:
    if measured.get("auth") == "token":
        return {k: measured.get(k) for k in ("auth", "min_role", "two_factor", "plan", "kyc")}
    endpoint = getattr(route, "endpoint", None)
    if getattr(endpoint, "_hopefx_serves_the_spa", False) and measured.get("auth") == "anonymous":
        return {"auth": "anonymous", "reason": _SPA_SHELL}
    decision = _decision_for(key)
    if decision is not None:
        return {"auth": decision[0], "reason": decision[1]}
    if measured.get("auth") == "closed":
        return {"auth": "closed", "reason": f"{UNDECIDED}: refuses every persona in the measurement"}
    if measured.get("auth") == "unmeasured":
        return {"auth": "anonymous", "reason": f"{UNDECIDED}: {measured.get('kind')} route served without a token"}
    return {"auth": "anonymous", "reason": f"{UNDECIDED}: served without a token; no owner decision recorded"}


def write_matrix(matrix: dict[str, Any], path: Path = MATRIX_PATH) -> None:
    """One route per line, sorted, so a review diff shows exactly which route changed."""
    routes = matrix.get("routes", {})
    lines = ["{", f' "_about": {json.dumps(matrix.get("_about", ABOUT))},', ' "routes": {']
    keys = sorted(routes)
    for i, key in enumerate(keys):
        comma = "," if i < len(keys) - 1 else ""
        lines.append(f"  {json.dumps(key)}: {json.dumps(routes[key], sort_keys=True)}{comma}")
    lines += [" }", "}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


ABOUT = (
    "Who may call each route the real app mounts. Measured by scripts/route_auth_matrix.py, "
    "enforced by tests/unit/test_route_authorization_matrix.py. auth: token | anonymous | webhook | self | "
    "closed. A route with no entry fails the test; record it with --add-new and review the line."
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--add-new", action="store_true")
    args = parser.parse_args(argv)

    app = load_app()
    routes = mounted_routes(app)
    matrix = load_matrix() if MATRIX_PATH.exists() else {"routes": {}}
    recorded = matrix.setdefault("routes", {})
    measured = measure_all(app, routes)

    unclassified = sorted(set(measured) - set(recorded))
    weaker = {k: weaker_than_recorded(recorded[k], m) for k, m in measured.items() if k in recorded}
    weaker = {k: v for k, v in weaker.items() if v}

    if args.add_new:
        by_key = {r.key: r for r in routes}
        for key in unclassified:
            recorded[key] = entry_from_measurement(key, measured[key], by_key[key].route)
        write_matrix(matrix)
        print(f"recorded {len(unclassified)} new route(s)")

    for key in unclassified if args.check else []:
        print(f"UNCLASSIFIED {key}: {measured[key]}")
    for key, gaps in sorted(weaker.items()):
        print(f"WEAKER {key}: {'; '.join(gaps)}")
    print(f"{len(routes)} mounted, {len(unclassified)} unclassified, {len(weaker)} weaker than recorded")
    return 1 if weaker or (args.check and unclassified) else 0


if __name__ == "__main__":
    sys.exit(main())
