# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Prometheus metrics for the HOPEFX trading API.

Exposes standard metrics via prometheus_client. The /metrics endpoint
in app.py serves these in the Prometheus text exposition format.

Metrics defined here:
  hopefx_http_requests_total           — request count by method/path/status
  hopefx_http_request_duration_seconds — request latency histogram
  hopefx_orders_total                  — orders placed by symbol/side/status
  hopefx_active_positions              — current open position count
  hopefx_pnl_total                     — cumulative realised P&L
  hopefx_ws_connections_active         — live WebSocket connections
  hopefx_auth_attempts_total           — login attempts by outcome
  hopefx_aml_blocks_total              — AML-blocked withdrawal count
  hopefx_reconciler_cycles_total       — position reconciler cycle count
  hopefx_reconciler_mismatches_total   — position mismatches detected
  hopefx_news_queue_enqueued_total     — news events successfully enqueued
  hopefx_news_queue_drops_total        — news events dropped (queue full)
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from starlette.middleware.base import RequestResponseEndpoint
    from starlette.requests import Request
    from starlette.responses import Response


class _Stub:
    """No-op replacement for a Prometheus metric when the client is absent."""

    def labels(self, **kwargs: object) -> _Stub:
        return self

    def inc(self, *args: object, **kwargs: object) -> None:
        pass

    def set(self, *args: object, **kwargs: object) -> None:
        pass

    def observe(self, *args: object, **kwargs: object) -> None:
        pass

    def time(self) -> _NullCtx:
        return _NullCtx()


class _NullCtx:
    def __enter__(self) -> _NullCtx:
        return self

    def __exit__(self, *args: object) -> None:
        pass


try:
    from prometheus_client import (
        CONTENT_TYPE_LATEST,
        Counter,
        Gauge,
        Histogram,
        generate_latest,
    )

    _PROM_AVAILABLE = True
except ImportError:
    _PROM_AVAILABLE = False

import logging

logger = logging.getLogger(__name__)

# ── Metric definitions ────────────────────────────────────────────────────────

HTTP_REQUESTS: Counter | _Stub
HTTP_LATENCY: Histogram | _Stub
ORDERS_TOTAL: Counter | _Stub
ACTIVE_POSITIONS: Gauge | _Stub
PNL_TOTAL: Gauge | _Stub
WS_CONNECTIONS: Gauge | _Stub
AUTH_ATTEMPTS: Counter | _Stub
AML_BLOCKS: Counter | _Stub
RECONCILER_CYCLES: Counter | _Stub
RECONCILER_MISMATCHES: Counter | _Stub
SHARPE_N_TRADES: Gauge | _Stub
SHARPE_RATIO: Gauge | _Stub
SHARPE_GATE_PASSED: Gauge | _Stub
NEWS_QUEUE_ENQUEUED: Counter | _Stub
NEWS_QUEUE_DROPS: Counter | _Stub

if _PROM_AVAILABLE:
    HTTP_REQUESTS = Counter(
        "hopefx_http_requests_total",
        "Total HTTP requests",
        ["method", "path", "status"],
    )
    HTTP_LATENCY = Histogram(
        "hopefx_http_request_duration_seconds",
        "HTTP request latency",
        ["method", "path"],
        buckets=[0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0],
    )
    ORDERS_TOTAL = Counter(
        "hopefx_orders_total",
        "Orders placed",
        ["symbol", "side", "status"],
    )
    ACTIVE_POSITIONS = Gauge(
        "hopefx_active_positions",
        "Number of open positions",
    )
    PNL_TOTAL = Gauge(
        "hopefx_pnl_total",
        "Cumulative realised P&L (USD)",
    )
    WS_CONNECTIONS = Gauge(
        "hopefx_ws_connections_active",
        "Active WebSocket connections",
    )
    AUTH_ATTEMPTS = Counter(
        "hopefx_auth_attempts_total",
        "Login attempts",
        ["outcome"],  # success | failure | locked
    )
    AML_BLOCKS = Counter(
        "hopefx_aml_blocks_total",
        "Withdrawals blocked by AML gate",
        ["reason"],
    )
    RECONCILER_CYCLES = Counter(
        "hopefx_reconciler_cycles_total",
        "Position reconciler cycles completed",
    )
    RECONCILER_MISMATCHES = Counter(
        "hopefx_reconciler_mismatches_total",
        "Position mismatches detected by reconciler",
    )
    # ── Sharpe progress tracker ───────────────────────────────────────────────
    SHARPE_N_TRADES = Gauge(
        "hopefx_sharpe_n_trades",
        "Number of paper trades recorded by SharpeProgressTracker",
    )
    SHARPE_RATIO = Gauge(
        "hopefx_sharpe_ratio",
        "Rolling annualised Sharpe ratio from SharpeProgressTracker",
    )
    SHARPE_GATE_PASSED = Gauge(
        "hopefx_sharpe_gate_passed",
        "1 when the Sharpe credibility gate has passed, 0 otherwise",
    )
    # ── News queue (H-5) ─────────────────────────────────────────────────────
    # Registered here (not in hopefx_engine.py) so they appear in /metrics
    # regardless of whether the engine module has been imported.
    NEWS_QUEUE_ENQUEUED = Counter(
        "hopefx_news_queue_enqueued_total",
        "News events successfully enqueued for poll-mode consumers",
    )
    NEWS_QUEUE_DROPS = Counter(
        "hopefx_news_queue_drops_total",
        "News events dropped because the internal queue was full",
    )
else:
    import os as _os

    _app_env = _os.getenv("APP_ENV", "development").lower()
    if _app_env in ("production", "staging"):
        logger.warning(
            "prometheus_client is not installed — Prometheus metrics are DISABLED. "
            "Install with: pip install prometheus-client>=0.19.0. "
            "All metric calls will be no-ops. This is a production observability gap."
        )

    # Stub objects keep call sites safe when the optional client is unavailable.
    HTTP_REQUESTS = HTTP_LATENCY = ORDERS_TOTAL = ACTIVE_POSITIONS = _Stub()
    PNL_TOTAL = WS_CONNECTIONS = AUTH_ATTEMPTS = AML_BLOCKS = _Stub()
    RECONCILER_CYCLES = RECONCILER_MISMATCHES = _Stub()
    SHARPE_N_TRADES = SHARPE_RATIO = SHARPE_GATE_PASSED = _Stub()
    NEWS_QUEUE_ENQUEUED = NEWS_QUEUE_DROPS = _Stub()


# ── Middleware helper ─────────────────────────────────────────────────────────


def make_metrics_middleware() -> Callable[[Request, RequestResponseEndpoint], Awaitable[Response]]:
    """
    Returns a Starlette middleware callable that records HTTP metrics.
    Attach with: app.middleware("http")(make_metrics_middleware())
    """

    async def metrics_middleware(request: Request, call_next: RequestResponseEndpoint) -> Response:
        # Recorded in `finally`, so a handler that raises is still counted.
        #
        # This used to be a plain `response = await call_next(request)` followed
        # by the `.inc()`. A handler exception propagates straight out of the
        # middleware, so neither line ran: Starlette's own error middleware
        # turned it into the 500 the client saw, and `hopefx_http_requests_total`
        # never heard about it. An error-rate alert on `status=~"5.."` read zero
        # during exactly the outage it exists to catch, and the latency
        # histogram lost the failing requests, which are usually the slow ones.
        #
        # `finally` rather than `except` so the exception still propagates —
        # counting a crash must not turn it into a silent success.
        start = time.perf_counter()
        status = "500"
        try:
            response = await call_next(request)
            status = str(response.status_code)
            return response
        finally:
            duration = time.perf_counter() - start
            # Normalise path to avoid high-cardinality label explosion
            path = _normalise_path(request.url.path)
            method = request.method

            HTTP_REQUESTS.labels(method=method, path=path, status=status).inc()
            HTTP_LATENCY.labels(method=method, path=path).observe(duration)

    return metrics_middleware


def _normalise_path(path: str) -> str:
    """Replace numeric path segments with {id} to limit label cardinality."""
    parts = path.split("/")
    normalised = []
    for p in parts:
        if p.isdigit() or (len(p) == 36 and p.count("-") == 4):  # UUID
            normalised.append("{id}")
        else:
            normalised.append(p)
    return "/".join(normalised)


# ── Endpoint helper ───────────────────────────────────────────────────────────


def metrics_response() -> tuple[bytes, str]:
    """
    Generate a Prometheus text-format response body and content-type.
    Returns (body_bytes, content_type_str).
    """
    if not _PROM_AVAILABLE:
        return b"# prometheus_client not installed\n", "text/plain"
    return generate_latest(), CONTENT_TYPE_LATEST
