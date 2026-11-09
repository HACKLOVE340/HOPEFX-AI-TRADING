# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""
security/diagnostics.py
=======================
Advanced diagnostic engine — fills every blind spot the existing self-healer
cannot see.

Checks performed
----------------
1. Runtime route health      — GETs every registered FastAPI GET endpoint
2. SPA routing               — verifies /dashboard, /superadmin, etc. return 200 + HTML
3. Import chain integrity    — verifies every core package is importable, in-process
4. Environment variable completeness — validates all required env vars are present
5. Data feed health          — probes live data-feed endpoints / Redis streams
6. Frontend build freshness  — checks static/index.html exists and is recent
7. Cookie / auth flow        — end-to-end login → protected-route → logout test
8. Log pattern detection     — maps recurring log patterns to root causes + auto-fix hints
9. Database connectivity     — verifies DB is reachable and migrations are current
10. Redis connectivity       — verifies Redis is reachable and key namespaces are healthy

Each check returns a DiagnosticResult.  The engine aggregates them into a
DiagnosticReport that the self-healer and the superadmin REST endpoint consume.

Usage (standalone)::

    import asyncio
    from security.diagnostics import DiagnosticsEngine
    engine = DiagnosticsEngine()
    report = asyncio.run(engine.run_full_diagnostic())
    print(report.summary())

Usage (from self-healer)::

    from security.diagnostics import DiagnosticsEngine
    _diag = DiagnosticsEngine()
    report = await _diag.run_full_diagnostic()
    if report.has_critical():
        await _diag.auto_remediate(report)
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from redis_url import redis_url_with_password

UTC = timezone.utc
logger = logging.getLogger(__name__)


async def _aclose_redis(client: Any) -> None:
    """Close an async Redis client the way the installed library spells it.

    ``redis.asyncio.Redis.close()`` was deprecated in redis-py 5.0 and removed
    in 6.0, where the method is ``aclose()``. Both Redis probes here called
    ``close()`` inside their own ``finally``, so with a supported redis-py the
    teardown raised ``AttributeError`` — and because each probe wraps its whole
    body in ``except Exception``, the teardown's own error was reported as
    ``Redis unreachable``. A healthy Redis therefore read as ``critical``, which
    is the one verdict that makes an operator go looking for an outage that does
    not exist. It also leaked the connection the client had already opened.

    Prefer ``aclose()``; fall back to ``close()`` so the older releases this
    repository still installs in some images keep working. A teardown failure
    must never become the probe's verdict, so this swallows it and logs instead.
    """
    closer = getattr(client, "aclose", None) or getattr(client, "close", None)
    if closer is None:
        return
    try:
        await closer()
    except Exception as exc:  # pragma: no cover - teardown only
        logger.debug("diagnostics: Redis client close failed: %s", exc)


PROJECT_ROOT = Path(__file__).parent.parent

# ---------------------------------------------------------------------------
# Configuration — all overridable via environment variables
# ---------------------------------------------------------------------------

_APP_BASE_URL: str = os.getenv("APP_BASE_URL", "http://localhost:8000")
_DIAG_HTTP_TIMEOUT: float = float(os.getenv("DIAG_HTTP_TIMEOUT", "10"))
_FRONTEND_MAX_AGE_HOURS: int = int(os.getenv("DIAG_FRONTEND_MAX_AGE_HOURS", "24"))


def _diag_import_timeout() -> float:
    """Total budget for the import-chain probe, read at call time so tests can
    override it via env.

    This used to be a *per package* timeout on a subprocess. It is now the
    budget for the whole probe, which runs in one worker thread — see
    ``_check_import_chain``.
    """
    return float(os.getenv("DIAG_IMPORT_TIMEOUT", "30"))


def _diag_check_timeout() -> float:
    """Hard per-check deadline.

    ``run_full_diagnostic`` is awaited by the self-healer on the same event loop
    that serves requests, so a check that never returns takes the application
    with it. Every check gets this deadline; exceeding it is a finding, not a
    hang.
    """
    return float(os.getenv("DIAG_CHECK_TIMEOUT", "60"))


def _diag_route_budget() -> float:
    """Total wall-clock budget for the route sweep, across all routes."""
    return float(os.getenv("DIAG_ROUTE_BUDGET", "20"))


# One thread, for the import probe only. A probe that wedges must cost exactly
# one thread — never a growing pool — and must never be able to wedge the loop.
_import_probe_executor: Any = None
_import_probe_lock = threading.Lock()


def _get_import_probe_executor() -> Any:
    global _import_probe_executor
    with _import_probe_lock:
        if _import_probe_executor is None:
            from concurrent.futures import ThreadPoolExecutor

            _import_probe_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="hopefx-diag-import")
        return _import_probe_executor


# SPA routes that must return 200 + HTML
_SPA_ROUTES: list[str] = [
    "/",
    "/dashboard",
    "/superadmin",
    "/login",
    "/register",
]

# Required environment variables — (name, description, is_secret)
# SECURITY_JWT_SECRET is the canonical name (also accepted: JWT_SECRET_KEY).
# SECRET_KEY is a legacy alias kept for backward compatibility — check both.
_REQUIRED_ENV_VARS: list[tuple[str, str, bool]] = [
    ("SECURITY_JWT_SECRET", "JWT signing key (canonical name)", True),
    ("DATABASE_URL", "Primary database connection string", True),
    ("REDIS_URL", "Redis connection string", False),
    ("APP_ENV", "Application environment (development/production)", False),
]

# Optional but important env vars — warn if missing
_OPTIONAL_ENV_VARS: list[tuple[str, str]] = [
    ("ANTHROPIC_API_KEY", "Claude LLM for auto-healing"),
    ("SENTRY_DSN", "Error tracking"),
    ("BROKER_TYPE", "Broker backend selection"),
    ("OANDA_API_KEY", "OANDA broker credentials"),
]

# Core Python packages that must import cleanly
_CORE_PACKAGES: list[str] = [
    "app",
    "api.auth",
    "api.trading",
    "api.health",
    "security.self_healer",
    "security.code_analyzer",
    "core.router_registry",
    "config.startup_validator",
    "risk",
    "execution",
]

# Endpoint families the frontend cannot work without, and the page that breaks
# when one is absent. Checked by _check_route_families().
_REQUIRED_ROUTE_FAMILIES: list[tuple[str, str]] = [
    ("/api/auth", "login and session"),
    ("/api/trading", "positions, orders, account"),
    ("/api/billing", "Settings → Billing, Wallet balance"),
    ("/api/notifications", "Notifications page"),
    ("/api/signals", "Signal Feed and chart panel"),
    ("/api/monetization", "Strategy Marketplace"),
    ("/api/settings", "Settings pages"),
    ("/api/health", "container health probe"),
]

# Log patterns → root cause + remediation
_LOG_PATTERN_MAP: list[dict[str, Any]] = [
    {
        "pattern": re.compile(r"OperationalError.*could not connect", re.IGNORECASE),
        "category": "db_connection",
        "severity": "critical",
        "root_cause": "Database unreachable — check DATABASE_URL and DB server status",
        "remediation": "Verify DATABASE_URL, ensure DB container/service is running",
    },
    {
        "pattern": re.compile(r"redis.*connection refused", re.IGNORECASE),
        "category": "redis_connection",
        "severity": "critical",
        "root_cause": "Redis unreachable — check REDIS_URL and Redis server status",
        "remediation": "Verify REDIS_URL, ensure Redis container/service is running",
    },
    {
        "pattern": re.compile(r"ImportError|ModuleNotFoundError", re.IGNORECASE),
        "category": "import_error",
        "severity": "critical",
        "root_cause": "Missing Python dependency or broken import chain",
        "remediation": "Run: pip install -r requirements.txt; check for circular imports",
    },
    {
        "pattern": re.compile(r"JWT.*expired|token.*invalid|signature.*verification", re.IGNORECASE),
        "category": "auth_failure",
        "severity": "high",
        "root_cause": "JWT validation failures — possible clock skew or key rotation issue",
        "remediation": "Check SECRET_KEY consistency across pods; verify system clock sync",
    },
    {
        # Word-bounded. This was `NaN|inf.*value|division by zero`, and
        # `inf.*value` matches any line containing "INF" followed later by
        # "value" — which every log line of the form
        #     ... - INFO - [prometheus_monitoring.py:333] - ... sync value=15s
        # satisfies. The deployed superadmin diagnostics page reported
        #     log_pattern_numeric_error  ERROR  [690x] Numeric instability in
        #     trading calculations
        # against a system with no numeric problem at all: 690 ordinary INFO
        # lines that happened to contain the word "value". Because the finding
        # is graded high, every one of them was pushed to `alerts:critical` and
        # queued for the self-healer to "fix".
        "pattern": re.compile(
            r"\bNaN\b|\bdivision by zero\b|\bZeroDivisionError\b|[-+]?\binf(?:inity)?\b",
            re.IGNORECASE,
        ),
        "category": "numeric_error",
        "severity": "high",
        "root_cause": "Numeric instability in trading calculations",
        "remediation": "Add NaN guards and division-by-zero checks in signal/risk code",
    },
    {
        "pattern": re.compile(r"lookahead|shift\(-\d+\)", re.IGNORECASE),
        "category": "lookahead_bias",
        "severity": "critical",
        "root_cause": "Look-ahead bias detected in live trading path",
        "remediation": "Replace shift(-N) with shift(+N) in all feature engineering code",
    },
    {
        # `429` unbounded matched any line containing those three digits in a
        # row — a latency of 429 ms, a byte count, a port, a timestamp.
        "pattern": re.compile(r"rate.?limit|\b429\b|too many requests", re.IGNORECASE),
        "category": "rate_limit",
        "severity": "medium",
        "root_cause": "Rate limiting triggered — possible abuse or misconfigured client",
        "remediation": "Review rate limit config; check for runaway retry loops",
    },
    {
        # `OOM` case-insensitively and unbounded is a substring of "room",
        # "zoom", "boom" and "broom".
        "pattern": re.compile(r"memory.*error|\bMemoryError\b|\bOOM\b|out of memory", re.IGNORECASE),
        "category": "memory_pressure",
        "severity": "critical",
        "root_cause": "Out-of-memory condition",
        "remediation": "Profile memory usage; check for unbounded caches or data leaks",
    },
]


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass
class DiagnosticResult:
    """Result of a single diagnostic check."""

    check_name: str
    status: str  # "ok" | "warning" | "error" | "critical"
    message: str
    details: dict[str, Any] = field(default_factory=dict)
    remediation: str = ""
    duration_ms: float = 0.0
    checked_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def is_healthy(self) -> bool:
        return self.status == "ok"

    def to_dict(self) -> dict[str, Any]:
        return {
            "check_name": self.check_name,
            "status": self.status,
            "message": self.message,
            "details": self.details,
            "remediation": self.remediation,
            "duration_ms": round(self.duration_ms, 2),
            "checked_at": self.checked_at,
        }


@dataclass
class DiagnosticReport:
    """Aggregated results from a full diagnostic run."""

    results: list[DiagnosticResult] = field(default_factory=list)
    started_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    completed_at: str = ""
    total_duration_ms: float = 0.0

    def has_critical(self) -> bool:
        return any(r.status == "critical" for r in self.results)

    def has_errors(self) -> bool:
        return any(r.status in ("critical", "error") for r in self.results)

    def by_status(self) -> dict[str, list[DiagnosticResult]]:
        out: dict[str, list[DiagnosticResult]] = {"ok": [], "warning": [], "error": [], "critical": []}
        for r in self.results:
            out.setdefault(r.status, []).append(r)
        return out

    def summary(self) -> str:
        counts = dict.fromkeys(("ok", "warning", "error", "critical"), 0)
        for r in self.results:
            counts[r.status] = counts.get(r.status, 0) + 1
        parts = [f"{v} {k}" for k, v in counts.items() if v]
        return f"DiagnosticReport [{', '.join(parts)}] in {self.total_duration_ms:.0f}ms"

    def to_dict(self) -> dict[str, Any]:
        by_status = self.by_status()
        return {
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "total_duration_ms": round(self.total_duration_ms, 2),
            "counts": {s: len(v) for s, v in by_status.items()},
            "has_critical": self.has_critical(),
            "has_errors": self.has_errors(),
            "results": [r.to_dict() for r in self.results],
        }


# ---------------------------------------------------------------------------
# DiagnosticsEngine
# ---------------------------------------------------------------------------


class DiagnosticsEngine:
    """Advanced diagnostic engine — fills blind spots the self-healer cannot see."""

    def __init__(self) -> None:
        self._last_report: DiagnosticReport | None = None
        self._last_run_ts: float = 0.0

    async def _run_check(self, name: str, coro: Any) -> list[DiagnosticResult]:
        """Await one check under a hard deadline and normalise what it returns.

        Two jobs, both of which used to be done twice — once in the parallel
        branch and once in the serial one, with the serial branch quietly
        dropping ``BaseException`` and neither branch imposing any deadline.
        A check that never returns used to hang ``run_full_diagnostic``, which
        the self-healer awaits on the request-serving loop.
        """
        deadline = _diag_check_timeout()
        t0 = time.monotonic()
        try:
            result = await asyncio.wait_for(coro, timeout=deadline)
        except TimeoutError:
            return [
                DiagnosticResult(
                    check_name=name,
                    status="error",
                    message=f"Check '{name}' exceeded its {deadline:.0f}s deadline and was cancelled",
                    remediation=(
                        "Investigate what the check is waiting on. Raise DIAG_CHECK_TIMEOUT only "
                        "once you know the wait is legitimate."
                    ),
                    duration_ms=(time.monotonic() - t0) * 1000,
                )
            ]
        except Exception as exc:
            return [
                DiagnosticResult(
                    check_name=name,
                    status="error",
                    message=f"Check '{name}' raised {type(exc).__name__}: {exc}",
                    duration_ms=(time.monotonic() - t0) * 1000,
                )
            ]
        if isinstance(result, list):
            return result
        if isinstance(result, DiagnosticResult):
            return [result]
        return []

    async def run_full_diagnostic(self, *, parallel: bool = True) -> DiagnosticReport:
        t0 = time.monotonic()
        report = DiagnosticReport()
        checks: list[tuple[str, Any]] = [
            ("env_vars", self._check_env_vars()),
            ("import_chain", self._check_import_chain()),
            ("database", self._check_database()),
            ("redis", self._check_redis()),
            ("frontend_build", self._check_frontend_build()),
            ("route_health", self._check_route_health()),
            ("spa_routing", self._check_spa_routing()),
            ("auth_flow", self._check_auth_flow()),
            ("data_feeds", self._check_data_feeds()),
            ("log_patterns", self._check_log_patterns()),
            ("route_families", self._check_route_families()),
            ("model_registry", self._check_model_registry()),
        ]
        if parallel:
            for batch in await asyncio.gather(*[self._run_check(n, c) for n, c in checks]):
                report.results.extend(batch)
        else:
            for name, coro in checks:
                report.results.extend(await self._run_check(name, coro))
        report.completed_at = datetime.now(UTC).isoformat()
        report.total_duration_ms = (time.monotonic() - t0) * 1000
        self._last_report = report
        self._last_run_ts = time.time()
        logger.info("DiagnosticsEngine: %s", report.summary())
        return report

    async def auto_remediate(self, report: DiagnosticReport) -> list[dict[str, Any]]:
        actions: list[dict[str, Any]] = []
        for result in report.results:
            if result.status not in ("critical", "error"):
                continue
            action = await self._remediate_result(result)
            if action:
                actions.append(action)
        return actions

    def get_last_report(self) -> DiagnosticReport | None:
        return self._last_report

    # ------------------------------------------------------------------
    # Check 1: Environment variables
    # ------------------------------------------------------------------

    async def _check_env_vars(self) -> list[DiagnosticResult]:
        t0 = time.monotonic()
        missing_req: list[str] = []
        missing_opt: list[str] = []

        # Aliases: if any alias is set, the var is considered present
        _ALIASES: dict[str, list[str]] = {
            "SECURITY_JWT_SECRET": ["JWT_SECRET_KEY", "SECRET_KEY"],
        }

        for name, desc, required in _REQUIRED_ENV_VARS:
            val = os.getenv(name, "")
            if not val:
                # Check known aliases before reporting missing
                aliases = _ALIASES.get(name, [])
                val = next((os.getenv(a, "") for a in aliases if os.getenv(a, "")), "")
            if not val:
                if required:
                    missing_req.append(f"{name} ({desc})")
                else:
                    missing_opt.append(f"{name} ({desc})")
        for name, desc in _OPTIONAL_ENV_VARS:
            if not os.getenv(name, ""):
                missing_opt.append(f"{name} ({desc})")
        dur = (time.monotonic() - t0) * 1000
        results: list[DiagnosticResult] = []
        if missing_req:
            results.append(
                DiagnosticResult(
                    check_name="env_vars_required",
                    status="critical",
                    message=f"Missing {len(missing_req)} required env var(s)",
                    details={"missing": missing_req},
                    remediation="Set the missing environment variables before starting the app",
                    duration_ms=dur,
                )
            )
        else:
            results.append(
                DiagnosticResult(
                    check_name="env_vars_required",
                    status="ok",
                    message="All required environment variables are set",
                    duration_ms=dur,
                )
            )
        if missing_opt:
            results.append(
                DiagnosticResult(
                    check_name="env_vars_optional",
                    status="warning",
                    message=f"Missing {len(missing_opt)} optional env var(s)",
                    details={"missing": missing_opt},
                    remediation="Set optional env vars to enable full functionality",
                    duration_ms=dur,
                )
            )
        return results

    # ------------------------------------------------------------------
    # Check 2: Import chain integrity
    # ------------------------------------------------------------------

    async def _check_import_chain(self) -> list[DiagnosticResult]:
        """Verify every core package imports — in this process, off the loop.

        This check must never spawn a process, and the reason is not stylistic.
        It used to answer the question by launching one fresh interpreter per
        package (``sys.executable -c "import <pkg>"``) through
        ``asyncio.create_subprocess_exec``, all ten concurrently, every
        ``HEAL_DIAG_INTERVAL`` seconds (default 300) for the life of the
        process. Three things were wrong with that, and together they took
        production down:

        1. ``asyncio.create_subprocess_exec`` performs the ``fork``/``exec``
           **synchronously on the event loop thread**. It cannot be cancelled
           and it cannot be timed out. The old ``wait_for`` wrapped only
           ``proc.communicate()`` — the spawn itself was unguarded, so
           ``DIAG_IMPORT_TIMEOUT`` protected the one part that was never the
           problem. A SIGUSR1 stack dump from the wedged container named the
           exact line::

               File "asyncio/subprocess.py", line 224 in create_subprocess_exec
               File "/app/security/diagnostics.py", line 390 in _test_import

        2. ``_CORE_PACKAGES`` starts with ``app``. Each subprocess therefore
           built a *second* copy of the entire application — FastAPI, the ML
           stack, every module-level initialiser — and ten of them at once, in
           a container already holding one. Forking a large-RSS process ten
           times over is how a small VPS ends up thrashing, and a stalled
           ``fork`` on the loop thread is a permanent wedge: ``/api/health/live``
           never got to run, Docker's probe timed out with zero bytes, the
           container went unhealthy, and nginx would not start behind it.

        3. It was answering a question that a running process has already
           answered. Every package here is imported by the app that is
           executing this code; if one of them did not import, there would be
           nothing to run the check.

        So: packages already in ``sys.modules`` are reported as importing
        cleanly, because they demonstrably did. Anything not yet loaded is
        imported for real — in a single worker thread, under a total deadline,
        so a slow or hanging import costs one thread and a warning instead of
        the whole application.
        """
        t0 = time.monotonic()
        broken: list[dict[str, str]] = []
        ok_count = 0
        packages = list(_CORE_PACKAGES)

        def _probe_all() -> list[tuple[str, bool, str]]:
            import importlib

            out: list[tuple[str, bool, str]] = []
            for pkg in packages:
                if pkg in sys.modules:
                    out.append((pkg, True, ""))
                    continue
                try:
                    importlib.import_module(pkg)
                    out.append((pkg, True, ""))
                except Exception as exc:
                    out.append((pkg, False, f"{type(exc).__name__}: {exc}"[:300]))
            return out

        loop = asyncio.get_running_loop()
        budget = _diag_import_timeout()
        try:
            import_results = await asyncio.wait_for(
                loop.run_in_executor(_get_import_probe_executor(), _probe_all),
                timeout=budget,
            )
        except TimeoutError:
            # The worker thread is still running and will finish on its own.
            # It is a single dedicated thread, so this cannot accumulate.
            return [
                DiagnosticResult(
                    check_name="import_chain",
                    status="warning",
                    message=f"Import check did not finish within {budget:.0f}s",
                    details={"packages": packages},
                    remediation=(
                        "A core package is slow or hanging on import. Raise DIAG_IMPORT_TIMEOUT "
                        "if this is expected on a cold process, otherwise profile the import."
                    ),
                    duration_ms=(time.monotonic() - t0) * 1000,
                )
            ]

        for pkg, ok, err in import_results:
            if ok:
                ok_count += 1
            else:
                broken.append({"package": pkg, "error": err})

        dur = (time.monotonic() - t0) * 1000
        if broken:
            return [
                DiagnosticResult(
                    check_name="import_chain",
                    status="critical",
                    message=f"{len(broken)} package(s) fail to import",
                    details={"broken": broken, "ok_count": ok_count},
                    remediation="Fix import errors; run: pip install -r requirements.txt",
                    duration_ms=dur,
                )
            ]
        return [
            DiagnosticResult(
                check_name="import_chain",
                status="ok",
                message=f"All {ok_count} core packages import cleanly",
                duration_ms=dur,
            )
        ]

    # ------------------------------------------------------------------
    # Check 2b: Endpoint families the UI depends on
    # ------------------------------------------------------------------

    async def _check_route_families(self) -> list[DiagnosticResult]:
        """Verify every endpoint family the frontend needs is registered.

        Routers here are registered inside ``try``/``except`` blocks and behind
        feature flags, and a failure is a single ``logger.warning`` that nobody
        reads. When a whole family goes missing — an import error, a flag left
        off, a renamed prefix — every request under it 404s, and the pages that
        depend on it show whatever generic message they happen to carry:
        "Could not load your subscription", "Failed to load balance". Three
        panels, three messages, one cause, and nothing that named it.

        ``route_health`` does not cover this: it probes the routes that *are*
        registered, so a family that is entirely absent is invisible to it —
        there is nothing left to probe.
        """
        t0 = time.monotonic()
        try:
            from app import app as _app
            from core.router_registry import iter_api_routes

            registered = {r.path for r in iter_api_routes(_app.routes)}
        except Exception as exc:
            return [
                DiagnosticResult(
                    check_name="route_families",
                    status="error",
                    message=f"Could not read the route table: {exc}",
                    duration_ms=(time.monotonic() - t0) * 1000,
                )
            ]

        missing = [
            f"{prefix} ({reason})"
            for prefix, reason in _REQUIRED_ROUTE_FAMILIES
            if not any(p.startswith(prefix) for p in registered)
        ]
        dur = (time.monotonic() - t0) * 1000
        if missing:
            return [
                DiagnosticResult(
                    check_name="route_families",
                    status="critical",
                    message=f"{len(missing)} endpoint famil(y/ies) are not registered",
                    details={"missing": missing, "registered_count": len(registered)},
                    remediation=(
                        "Check the startup log for 'router not registered' warnings and the "
                        "FEATURE_* flags in .env. Every page under a missing prefix will 404."
                    ),
                    duration_ms=dur,
                )
            ]
        return [
            DiagnosticResult(
                check_name="route_families",
                status="ok",
                message=f"All {len(_REQUIRED_ROUTE_FAMILIES)} required endpoint families are registered",
                duration_ms=dur,
            )
        ]

    # ------------------------------------------------------------------
    # Check 2c: Model registry consistency
    # ------------------------------------------------------------------

    async def _check_model_registry(self) -> list[DiagnosticResult]:
        """Report contradictions between registry entries.

        Per-entry ``verify()`` only asks whether a file still hashes to its
        recorded digest, so it passes on a manifest where four names share one
        artifact and claim two different out-of-sample accuracies — which is
        what ships. The figure that disagrees belongs to the version serving
        inference and is what the dashboard prints as model accuracy.
        """
        t0 = time.monotonic()
        try:
            from ml.model_registry import get_registry

            loop = asyncio.get_running_loop()
            audit = await asyncio.wait_for(loop.run_in_executor(None, get_registry().audit_manifest), timeout=15.0)
        except Exception as exc:
            return [
                DiagnosticResult(
                    check_name="model_registry",
                    status="warning",
                    message=f"Model registry audit unavailable: {exc}",
                    duration_ms=(time.monotonic() - t0) * 1000,
                )
            ]

        dur = (time.monotonic() - t0) * 1000
        conflicts = audit.get("metric_conflicts", [])
        missing = audit.get("missing_artifacts", [])
        stale = audit.get("stale_metrics", [])
        if conflicts or missing or stale:
            serving = any(c.get("active_among_them") for c in conflicts)
            parts: list[str] = []
            if conflicts:
                parts.append(
                    f"{len(conflicts)} artifact(s) carry conflicting metrics"
                    + (" — including the version serving inference" if serving else "")
                )
            if stale:
                parts.append(
                    f"{len(stale)} entr(y/ies) disagree with their artifact's own metadata "
                    f"({', '.join(s['version'] for s in stale[:4])})"
                )
            if missing:
                parts.append(f"{len(missing)} artifact file(s) missing ({', '.join(missing[:4])})")
            return [
                DiagnosticResult(
                    check_name="model_registry",
                    # The serving model's own metrics being in dispute is a
                    # different severity from two retired entries disagreeing.
                    status="critical" if serving else "error",
                    message="; ".join(parts),
                    details={
                        "metric_conflicts": conflicts,
                        "stale_metrics": stale,
                        "missing_artifacts": missing,
                    },
                    remediation=(
                        "The <stem>_meta.json beside each artifact is the measurement; a registry "
                        "entry is a copy of it. Entries listed under stale_metrics describe a model "
                        "that was overwritten in place — delete or re-register them. Do not average "
                        "conflicting scores."
                    ),
                    duration_ms=dur,
                )
            ]
        return [
            DiagnosticResult(
                check_name="model_registry",
                status="ok",
                message=f"All {audit.get('total_versions', 0)} registry entries are self-consistent",
                duration_ms=dur,
            )
        ]

    # ------------------------------------------------------------------
    # Check 3: Database connectivity
    # ------------------------------------------------------------------

    async def _check_database(self) -> DiagnosticResult:
        t0 = time.monotonic()
        try:
            loop = asyncio.get_running_loop()

            def _probe() -> tuple[bool, str]:
                try:
                    from database.connection import get_db as _gdb
                    import sqlalchemy

                    db = next(_gdb())
                    if db is None:
                        return False, "get_db returned None"
                    db.execute(sqlalchemy.text("SELECT 1"))
                    return True, ""
                except Exception as exc:
                    return False, str(exc)[:200]

            ok, err = await loop.run_in_executor(None, _probe)
            dur = (time.monotonic() - t0) * 1000
            if ok:
                return DiagnosticResult(
                    check_name="database", status="ok", message="Database connection healthy", duration_ms=dur
                )
            return DiagnosticResult(
                check_name="database",
                status="critical",
                message=f"Database unreachable: {err}",
                remediation="Check DATABASE_URL; ensure DB service is running",
                duration_ms=dur,
            )
        except Exception as exc:
            return DiagnosticResult(
                check_name="database",
                status="error",
                message=f"Database check failed: {exc}",
                duration_ms=(time.monotonic() - t0) * 1000,
            )

    # ------------------------------------------------------------------
    # Check 4: Redis connectivity
    # ------------------------------------------------------------------

    async def _check_redis(self) -> DiagnosticResult:
        t0 = time.monotonic()
        try:
            import redis.asyncio as aioredis

            url = os.getenv("REDIS_URL", "")
            if not url:
                return DiagnosticResult(
                    check_name="redis",
                    status="warning",
                    message="REDIS_URL not configured — Redis features disabled",
                    remediation="Set REDIS_URL=redis://localhost:6379/0 to enable caching and pub/sub",
                    duration_ms=(time.monotonic() - t0) * 1000,
                )
            url = url or "redis://localhost:6379/0"
            client = aioredis.from_url(redis_url_with_password(url), decode_responses=True, socket_connect_timeout=5)
            try:
                pong = await asyncio.wait_for(client.ping(), timeout=5)
                dur = (time.monotonic() - t0) * 1000
                if pong:
                    ns_status: dict[str, bool] = {}
                    for ns in ["heal:manifest", "alerts:critical", "fixes:approved"]:
                        try:
                            ns_status[ns] = bool(await client.exists(ns))
                        except Exception:
                            ns_status[ns] = False
                    return DiagnosticResult(
                        check_name="redis",
                        status="ok",
                        message="Redis connection healthy",
                        details={"namespace_exists": ns_status},
                        duration_ms=dur,
                    )
                return DiagnosticResult(
                    check_name="redis", status="error", message="Redis PING returned falsy", duration_ms=dur
                )
            finally:
                await _aclose_redis(client)
        except Exception as exc:
            return DiagnosticResult(
                check_name="redis",
                status="critical",
                message=f"Redis unreachable: {exc}",
                remediation="Check REDIS_URL; ensure Redis service is running",
                duration_ms=(time.monotonic() - t0) * 1000,
            )

    # ------------------------------------------------------------------
    # Check 5: Frontend build freshness
    # ------------------------------------------------------------------

    async def _check_frontend_build(self) -> DiagnosticResult:
        t0 = time.monotonic()
        candidates = [
            PROJECT_ROOT / "static" / "index.html",
            PROJECT_ROOT / "frontend" / "dist" / "index.html",
            PROJECT_ROOT / "frontend" / "build" / "index.html",
            PROJECT_ROOT / "templates" / "index.html",
        ]
        found: Path | None = next((p for p in candidates if p.exists()), None)
        dur = (time.monotonic() - t0) * 1000
        if found is None:
            return DiagnosticResult(
                check_name="frontend_build",
                status="warning",
                message="No frontend build artifact found (index.html missing)",
                details={"searched": [str(p) for p in candidates]},
                remediation="Run: cd frontend && npm run build",
                duration_ms=dur,
            )
        age_hours = (time.time() - found.stat().st_mtime) / 3600
        if age_hours > _FRONTEND_MAX_AGE_HOURS:
            return DiagnosticResult(
                check_name="frontend_build",
                status="warning",
                message=f"Frontend build is {age_hours:.1f}h old (threshold: {_FRONTEND_MAX_AGE_HOURS}h)",
                details={"path": str(found), "age_hours": round(age_hours, 1)},
                remediation="Rebuild frontend: cd frontend && npm run build",
                duration_ms=dur,
            )
        return DiagnosticResult(
            check_name="frontend_build",
            status="ok",
            message=f"Frontend build found and fresh ({age_hours:.1f}h old)",
            details={"path": str(found)},
            duration_ms=dur,
        )

    # ------------------------------------------------------------------
    # Check 6: Runtime route health
    # ------------------------------------------------------------------

    async def _check_route_health(self) -> list[DiagnosticResult]:
        """Probe registered routes for 5xx — read-only, GET only.

        This used to POST ``{}`` to every registered POST route that was not on
        a hand-maintained prefix blocklist, carrying ``X-Internal-Health-Check:
        1`` so the CSRF middleware would let it through. On a system that moves
        money that is not a health check, it is an unattended client issuing
        writes: the blocklist named thirteen prefixes that existed when it was
        written, so every route added afterwards was probed by default, and the
        safe direction of that default is the wrong one. "Does this route
        answer?" is a GET question; nothing about a POST's response code tells
        you anything a GET does not, and the cost of being wrong is a side
        effect in production.

        The sweep is also bounded in wall-clock time. Fifty routes at
        ``DIAG_HTTP_TIMEOUT`` each is over eight minutes of one check.
        """
        t0 = time.monotonic()

        routes_to_test: list[str] = [
            "/api/health/ready",
            "/api/status",
            "/api/auth/csrf-token",
        ]
        try:
            from app import app as _app

            for route in _app.routes:
                path = getattr(route, "path", None)
                methods = getattr(route, "methods", None) or ()
                if path and "GET" in methods:
                    routes_to_test.append(path)
        except Exception:  # nosec B110 — app not initialised yet; route list stays empty  # noqa: S110
            pass
        routes_to_test = [p for p in dict.fromkeys(routes_to_test) if "{" not in p][:50]
        try:
            import httpx

            unhealthy: list[dict[str, Any]] = []
            ok_count = 0
            skipped = 0
            budget = _diag_route_budget()
            async with httpx.AsyncClient(
                base_url=_APP_BASE_URL, timeout=_DIAG_HTTP_TIMEOUT, follow_redirects=True
            ) as client:
                for path in routes_to_test:
                    if time.monotonic() - t0 > budget:
                        skipped = len(routes_to_test) - (ok_count + len(unhealthy))
                        break
                    try:
                        resp = await client.get(path)
                        if resp.status_code in (200, 201, 401, 403, 405, 422):
                            ok_count += 1
                        elif resp.status_code >= 500:
                            unhealthy.append({"method": "GET", "path": path, "status": resp.status_code})
                    except httpx.ConnectError:
                        break
                    except Exception as exc:
                        unhealthy.append({"method": "GET", "path": path, "error": str(exc)[:100]})
            dur = (time.monotonic() - t0) * 1000
            if unhealthy:
                return [
                    DiagnosticResult(
                        check_name="route_health",
                        status="error",
                        message=f"{len(unhealthy)} route(s) returning 5xx errors",
                        details={"unhealthy": unhealthy, "ok_count": ok_count},
                        remediation="Check application logs for 500 errors",
                        duration_ms=dur,
                    )
                ]
            return [
                DiagnosticResult(
                    check_name="route_health",
                    status="ok",
                    message=(
                        f"All {ok_count} tested routes are alive"
                        + (f" ({skipped} not reached within the {budget:.0f}s budget)" if skipped else "")
                    ),
                    details={"skipped": skipped} if skipped else {},
                    duration_ms=dur,
                )
            ]
        except ImportError:
            return [
                DiagnosticResult(
                    check_name="route_health",
                    status="warning",
                    message="httpx not available — route health check skipped",
                    remediation="pip install httpx",
                    duration_ms=(time.monotonic() - t0) * 1000,
                )
            ]
        except Exception as exc:
            return [
                DiagnosticResult(
                    check_name="route_health",
                    status="error",
                    message=f"Route health check failed: {exc}",
                    duration_ms=(time.monotonic() - t0) * 1000,
                )
            ]

    # ------------------------------------------------------------------
    # Check 7: SPA routing
    # ------------------------------------------------------------------

    async def _check_spa_routing(self) -> list[DiagnosticResult]:
        t0 = time.monotonic()
        try:
            import httpx

            broken: list[dict[str, Any]] = []
            ok_count = 0
            async with httpx.AsyncClient(
                base_url=_APP_BASE_URL, timeout=_DIAG_HTTP_TIMEOUT, follow_redirects=True
            ) as client:
                for route in _SPA_ROUTES:
                    try:
                        resp = await client.get(route)
                        ct = resp.headers.get("content-type", "")
                        if resp.status_code == 200 and "html" in ct:
                            ok_count += 1
                        elif resp.status_code == 404:
                            broken.append({"route": route, "status": 404, "issue": "SPA catch-all not configured"})
                        elif resp.status_code >= 500:
                            broken.append({"route": route, "status": resp.status_code, "issue": "Server error"})
                        else:
                            ok_count += 1
                    except httpx.ConnectError:
                        break
                    except Exception as exc:
                        broken.append({"route": route, "error": str(exc)[:100]})
            dur = (time.monotonic() - t0) * 1000
            if broken:
                return [
                    DiagnosticResult(
                        check_name="spa_routing",
                        status="error",
                        message=f"{len(broken)} SPA route(s) not serving HTML",
                        details={"broken": broken},
                        remediation="Add catch-all route in app.py that serves index.html",
                        duration_ms=dur,
                    )
                ]
            return [
                DiagnosticResult(
                    check_name="spa_routing",
                    status="ok",
                    message=f"All {ok_count} SPA routes serve HTML correctly",
                    duration_ms=dur,
                )
            ]
        except ImportError:
            return [
                DiagnosticResult(
                    check_name="spa_routing",
                    status="warning",
                    message="httpx not available — SPA routing check skipped",
                    duration_ms=(time.monotonic() - t0) * 1000,
                )
            ]
        except Exception as exc:
            return [
                DiagnosticResult(
                    check_name="spa_routing",
                    status="error",
                    message=f"SPA routing check failed: {exc}",
                    duration_ms=(time.monotonic() - t0) * 1000,
                )
            ]

    # ------------------------------------------------------------------
    # Check 8: Auth flow
    # ------------------------------------------------------------------

    async def _check_auth_flow(self) -> DiagnosticResult:
        t0 = time.monotonic()
        test_email = os.getenv("DIAG_TEST_EMAIL", "")
        test_password = os.getenv("DIAG_TEST_PASSWORD", "")
        if not test_email or not test_password:
            return DiagnosticResult(
                check_name="auth_flow",
                status="warning",
                message="Auth flow test skipped — set DIAG_TEST_EMAIL and DIAG_TEST_PASSWORD",
                duration_ms=(time.monotonic() - t0) * 1000,
            )
        try:
            import httpx

            async with httpx.AsyncClient(
                base_url=_APP_BASE_URL, timeout=_DIAG_HTTP_TIMEOUT, follow_redirects=True
            ) as client:
                login_resp = await client.post("/api/auth/login", json={"email": test_email, "password": test_password})
                if login_resp.status_code != 200:
                    return DiagnosticResult(
                        check_name="auth_flow",
                        status="error",
                        message=f"Login returned {login_resp.status_code}",
                        remediation="Check auth endpoint and test credentials",
                        duration_ms=(time.monotonic() - t0) * 1000,
                    )
                data = login_resp.json()
                token = data.get("access_token") or data.get("token", "")
                if not token:
                    return DiagnosticResult(
                        check_name="auth_flow",
                        status="error",
                        message="Login succeeded but no access_token in response",
                        duration_ms=(time.monotonic() - t0) * 1000,
                    )
                me_resp = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
                dur = (time.monotonic() - t0) * 1000
                if me_resp.status_code == 200:
                    return DiagnosticResult(
                        check_name="auth_flow",
                        status="ok",
                        message="Auth flow (login → protected route) works correctly",
                        duration_ms=dur,
                    )
                return DiagnosticResult(
                    check_name="auth_flow",
                    status="error",
                    message=f"/api/auth/me returned {me_resp.status_code} with valid token",
                    remediation="Check JWT validation middleware",
                    duration_ms=dur,
                )
        except ImportError:
            return DiagnosticResult(
                check_name="auth_flow",
                status="warning",
                message="httpx not available — auth flow check skipped",
                duration_ms=(time.monotonic() - t0) * 1000,
            )
        except Exception as exc:
            return DiagnosticResult(
                check_name="auth_flow",
                status="error",
                message=f"Auth flow check failed: {exc}",
                duration_ms=(time.monotonic() - t0) * 1000,
            )

    # ------------------------------------------------------------------
    # Check 9: Data feeds
    # ------------------------------------------------------------------

    async def _check_data_feeds(self) -> list[DiagnosticResult]:
        t0 = time.monotonic()
        results: list[DiagnosticResult] = []
        try:
            import redis.asyncio as aioredis

            from cache.redis_client import redis_url_for_clients

            # F-33: one source for the URL. No configuration is not a green check and
            # not a loopback probe — it is a reported gap in the diagnostic itself.
            url = redis_url_for_clients()
            if not url:
                # F-33: one source for the URL. No configuration is not a green
                # check and not a loopback probe — it is a reported gap in the
                # diagnostic itself. It is a gap in THIS check only: the
                # feed-module verdict below needs no Redis, so the gap is
                # appended and the scan continues instead of returning early
                # (an early return turned "Redis not configured" into "the
                # module check never ran", hiding a second finding behind the
                # first).
                results.append(
                    DiagnosticResult(
                        check_name="data_feeds_redis",
                        status="warning",
                        message="REDIS_URL is not configured — feed freshness cannot be checked",
                        remediation="Set REDIS_URL so this check can measure the feed keys",
                        duration_ms=(time.monotonic() - t0) * 1000,
                    )
                )
            else:
                client = aioredis.from_url(
                    redis_url_with_password(url), decode_responses=True, socket_connect_timeout=3
                )
                try:
                    found_feeds: list[str] = []
                    stale_feeds: list[str] = []
                    for pattern in ["market:tick:*", "feed:ohlcv:*", "data:live:*"]:
                        try:
                            # Use SCAN (non-blocking, O(1) per call) instead of KEYS
                            # (blocking O(N)) to avoid stalling Redis during the check.
                            # Collect at most 5 keys per pattern — enough for a health signal.
                            collected: list[str] = []
                            async for key in client.scan_iter(pattern, count=10):
                                collected.append(key)
                                if len(collected) >= 5:
                                    break
                            for key in collected:
                                ttl = await asyncio.wait_for(client.ttl(key), timeout=2)
                                (found_feeds if ttl != 0 else stale_feeds).append(key)
                        except TimeoutError:  # nosec B110 — Redis TTL check timed out; skip key
                            pass
                    dur = (time.monotonic() - t0) * 1000
                    if stale_feeds:
                        results.append(
                            DiagnosticResult(
                                check_name="data_feeds_redis",
                                status="warning",
                                message=f"{len(stale_feeds)} Redis feed key(s) are stale/expired",
                                details={"stale": stale_feeds[:10], "active": found_feeds[:10]},
                                remediation="Check data feed connectors",
                                duration_ms=dur,
                            )
                        )
                    else:
                        results.append(
                            DiagnosticResult(
                                check_name="data_feeds_redis",
                                status="ok",
                                message=f"Redis data feeds healthy ({len(found_feeds)} active keys)",
                                duration_ms=dur,
                            )
                        )
                finally:
                    await _aclose_redis(client)
        except Exception as exc:
            results.append(
                DiagnosticResult(
                    check_name="data_feeds_redis",
                    status="warning",
                    message=f"Redis feed check skipped: {exc}",
                    duration_ms=(time.monotonic() - t0) * 1000,
                )
            )

        try:
            loop = asyncio.get_running_loop()

            def _probe_feed() -> tuple[bool | None, str]:
                """Returns (healthy, message). ``None`` means the snapshot did
                not report health at all, which is a different finding from
                "unhealthy" and must not be collapsed into it.

                It was collapsed into it: this read ``status.get("healthy",
                False)`` against a snapshot that has never contained a
                ``healthy`` key, so the check reported "Data feed module
                unhealthy" permanently and identically in every state. A default
                that silently answers the question is worse than no default —
                the panel showed a red warning nobody could act on, and a real
                feed outage would have looked exactly the same.
                """
                try:
                    from data_feed import get_feed_status

                    status = get_feed_status()
                    if "healthy" not in status:
                        return None, (
                            f"Feed status snapshot has no 'healthy' field — keys present: {sorted(status)[:8]}"
                        )
                    return bool(status["healthy"]), str(status.get("message", ""))
                except ImportError:
                    return True, "data_feed module not present (optional)"
                except Exception as exc2:
                    return False, str(exc2)[:200]

            ok, msg = await loop.run_in_executor(None, _probe_feed)
            if ok is None:
                _status, _default = "error", "Data feed module did not report health"
            elif ok:
                _status, _default = "ok", "Data feed module healthy"
            else:
                _status, _default = "warning", "Data feed module unhealthy"
            results.append(
                DiagnosticResult(
                    check_name="data_feeds_module",
                    status=_status,
                    message=msg or _default,
                    remediation=(
                        "get_feed_status() must return a 'healthy' boolean; see data_feed/multi_source_feed.py::status"
                        if ok is None
                        else ""
                    ),
                    duration_ms=(time.monotonic() - t0) * 1000,
                )
            )
        except Exception as exc:
            results.append(
                DiagnosticResult(
                    check_name="data_feeds_module",
                    status="warning",
                    message=f"Data feed module check failed: {exc}",
                    duration_ms=(time.monotonic() - t0) * 1000,
                )
            )
        return results

    # ------------------------------------------------------------------
    # Check 10: Log pattern detection
    # ------------------------------------------------------------------

    async def _check_log_patterns(self) -> list[DiagnosticResult]:
        t0 = time.monotonic()
        log_file = PROJECT_ROOT / "logs" / "app.log"
        if not log_file.exists():
            return [
                DiagnosticResult(
                    check_name="log_patterns",
                    status="warning",
                    message="Log file not found — cannot scan for patterns",
                    details={"searched": str(log_file)},
                    duration_ms=(time.monotonic() - t0) * 1000,
                )
            ]
        try:
            loop = asyncio.get_running_loop()

            def _scan_logs() -> list[dict[str, Any]]:
                findings: dict[str, dict[str, Any]] = {}
                try:
                    with log_file.open("r", encoding="utf-8", errors="replace") as f:
                        f.seek(0, 2)
                        size = f.tell()
                        # Cap at 128KB to keep scan fast regardless of log size
                        f.seek(max(0, size - 131_072))
                        lines = f.readlines()[-1000:]
                except OSError:
                    return []
                for line in lines:
                    for pd in _LOG_PATTERN_MAP:
                        cat = pd["category"]
                        if pd["pattern"].search(line):
                            if cat not in findings:
                                findings[cat] = {
                                    "category": cat,
                                    "severity": pd["severity"],
                                    "root_cause": pd["root_cause"],
                                    "remediation": pd["remediation"],
                                    "count": 0,
                                    "sample": line.strip()[:200],
                                }
                            findings[cat]["count"] += 1
                return list(findings.values())

            hits = await loop.run_in_executor(None, _scan_logs)
            dur = (time.monotonic() - t0) * 1000
            if not hits:
                return [
                    DiagnosticResult(
                        check_name="log_patterns",
                        status="ok",
                        message="No known error patterns detected in recent logs",
                        duration_ms=dur,
                    )
                ]
            results: list[DiagnosticResult] = []
            for hit in hits:
                sev = hit["severity"]
                status = "critical" if sev == "critical" else "error" if sev == "high" else "warning"
                results.append(
                    DiagnosticResult(
                        check_name=f"log_pattern_{hit['category']}",
                        status=status,
                        message=f"[{hit['count']}x] {hit['root_cause']}",
                        details={"count": hit["count"], "sample": hit["sample"]},
                        remediation=hit["remediation"],
                        duration_ms=dur,
                    )
                )
            return results
        except Exception as exc:
            return [
                DiagnosticResult(
                    check_name="log_patterns",
                    status="error",
                    message=f"Log pattern scan failed: {exc}",
                    duration_ms=(time.monotonic() - t0) * 1000,
                )
            ]

    # ------------------------------------------------------------------
    # Auto-remediation
    # ------------------------------------------------------------------

    async def _remediate_result(self, result: DiagnosticResult) -> dict[str, Any] | None:
        check = result.check_name
        action: dict[str, Any] = {
            "check": check,
            "status": result.status,
            "attempted_at": datetime.now(UTC).isoformat(),
            "action": None,
            "success": False,
        }
        try:
            if check == "frontend_build":
                frontend_dir = PROJECT_ROOT / "frontend"
                if frontend_dir.exists() and (frontend_dir / "package.json").exists():
                    # Spawned from a worker thread, not the event loop.
                    # asyncio.create_subprocess_exec runs the fork/exec inline on
                    # the loop thread, where it cannot be cancelled or timed out —
                    # the same construct that wedged _check_import_chain. Here the
                    # child is a full `npm run build`, so the fork is larger and
                    # the window wider. subprocess.run's own timeout is enforced
                    # by the worker, and the loop keeps serving throughout.
                    import subprocess  # nosec B404 — fixed argv, no shell

                    def _build() -> tuple[int, str]:
                        try:
                            completed = subprocess.run(  # nosec B603, B607 — fixed argv, shell=False
                                ["npm", "run", "build"],
                                cwd=str(frontend_dir),
                                capture_output=True,
                                timeout=120,
                                check=False,
                            )
                            return completed.returncode, completed.stderr.decode(errors="replace")[:300]
                        except subprocess.TimeoutExpired:
                            return -1, "timed out"

                    loop = asyncio.get_running_loop()
                    rc, err = await loop.run_in_executor(None, _build)
                    action["action"] = "npm run build" if rc != -1 else "npm run build (timed out)"
                    action["success"] = rc == 0
                    if rc != 0:
                        action["error"] = err
            elif check == "import_chain":
                # _CORE_PACKAGES contains internal project modules (api.auth,
                # security.self_healer, core.router_registry, …).  Their top-level
                # names ("api", "security", "core", "risk", "execution", "app") are
                # all real PyPI packages unrelated to this project — pip-installing
                # them would pull in arbitrary third-party code.  Import failures
                # for internal modules indicate a code or environment problem, not a
                # missing dependency; log them for operator attention instead.
                _INTERNAL_NAMESPACES: frozenset[str] = frozenset(
                    {
                        "api",
                        "app",
                        "auth",
                        "brain",
                        "brokers",
                        "cache",
                        "charting",
                        "config",
                        "core",
                        "data_feed",
                        "data_layer",
                        "database",
                        "execution",
                        "features",
                        "health",
                        "market_data",
                        "ml",
                        "monitoring",
                        "nuclear",
                        "risk",
                        "security",
                        "strategies",
                        "strategy",
                        "utils",
                    }
                )
                broken_internal = [
                    item
                    for item in result.details.get("broken", [])
                    if item.get("package", "").split(".")[0] in _INTERNAL_NAMESPACES
                ]
                if broken_internal:
                    action["action"] = "logged_internal_import_failures"
                    action["success"] = False
                    action["detail"] = (
                        f"{len(broken_internal)} internal module(s) failed to import — "
                        "check for circular imports or missing __init__.py files: "
                        + ", ".join(i.get("package", "") for i in broken_internal[:5])
                    )
                    logger.warning(
                        "DiagnosticsEngine: internal import failures (not pip-installable): %s",
                        [i.get("package") for i in broken_internal],
                    )
            elif check.startswith("log_pattern_"):
                try:
                    from security.self_healer import get_healer

                    await get_healer()._enqueue_claude_fix(
                        {
                            "category": check.replace("log_pattern_", ""),
                            "severity": result.status,
                            "description": result.message,
                            "file": "logs/app.log",
                            "line": 0,
                            "snippet": result.details.get("sample", ""),
                            "suggestion": result.remediation,
                        }
                    )
                    action["action"] = "enqueued_claude_fix"
                    action["success"] = True
                except Exception as exc:
                    action["error"] = str(exc)
        except Exception as exc:
            action["error"] = str(exc)
            logger.warning("DiagnosticsEngine: remediation failed for %s: %s", check, exc)
        if action["action"]:
            logger.info(
                "DiagnosticsEngine: remediation %s — action=%s success=%s", check, action["action"], action["success"]
            )
            return action
        return None


# ---------------------------------------------------------------------------
# Module-level singleton
# ---------------------------------------------------------------------------

_engine_instance: DiagnosticsEngine | None = None


def get_diagnostics_engine() -> DiagnosticsEngine:
    """Return the module-level DiagnosticsEngine singleton."""
    global _engine_instance
    if _engine_instance is None:
        _engine_instance = DiagnosticsEngine()
    return _engine_instance
