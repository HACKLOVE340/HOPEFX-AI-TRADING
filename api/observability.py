# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
api/observability.py
=====================
Observability API — serves the frontend Observability/Tracing page.
Provides: /api/observability/traces, /api/observability/metrics,
           /api/observability/alerts, /api/observability/services
Connected to: tracing/opentelemetry_setup.py, core/health.py
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query

from api.auth import require_role

logger = logging.getLogger(__name__)

# Every route here returns operational internals — trace IDs, service topology,
# latency distributions, and firing alerts. The frontend already routes
# /observability through adminOnly(); the router had no dependency of its own,
# so the restriction lived only in the SPA and any unauthenticated caller could
# read the same data straight off the API. Enforced server-side at the router
# level so it applies to every current and future endpoint in this module.
router = APIRouter(
    prefix="/api/observability",
    tags=["Observability"],
    dependencies=[Depends(require_role("admin"))],
)


def _get_telemetry():
    """Retrieve the telemetry system from app state."""
    try:
        from core.app_state import app_state

        return getattr(app_state, "telemetry", None)
    except Exception:
        return None


def _unavailable_metric_response(period: str, reason: str, cpu_percent: float | None = None) -> dict:
    """Return partial metrics without turning an unavailable value into zero."""
    return {
        "cpu_percent": cpu_percent,
        "memory_percent": None,
        "request_rate": None,
        "error_rate": None,
        "latency_p50_ms": None,
        "latency_p95_ms": None,
        "latency_p99_ms": None,
        "active_connections": None,
        "period": period,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "availability": "unavailable",
        "measurement_status": "partial",
        "unavailable_reason": reason,
    }


@router.get("/traces")
async def get_traces(
    limit: int = Query(50, ge=1, le=500),
    service: str | None = Query(None),
    min_duration_ms: int | None = Query(None),
):
    """
    Retrieve recent distributed traces across all services.
    Each trace includes: trace_id, service, operation, duration_ms, status, timestamp.
    """
    telemetry = _get_telemetry()
    traces = []
    availability = "unavailable"
    unavailable_reason = "telemetry_not_configured"

    if telemetry:
        try:
            raw_traces = await telemetry.get_recent_traces(limit=limit)
            traces = raw_traces if raw_traces else []
            availability = "measured"
            unavailable_reason = None
        except Exception as e:
            logger.warning(f"Trace retrieval failed: {e}")
            unavailable_reason = "telemetry_read_failed"

    # Filter by service
    if service:
        traces = [t for t in traces if t.get("service") == service]

    # Filter by minimum duration
    if min_duration_ms:
        traces = [t for t in traces if t.get("duration_ms", 0) >= min_duration_ms]

    response = {"traces": traces[:limit], "total": len(traces), "availability": availability}
    if unavailable_reason:
        response["unavailable_reason"] = unavailable_reason
    return response


@router.get("/metrics")
async def get_metrics(
    period: str = Query("1h", pattern="^(5m|15m|1h|4h|1d|7d)$"),
):
    """
    Retrieve system metrics for the specified period.
    Returns: cpu, memory, request_rate, error_rate, latency_p50/p95/p99.
    """
    telemetry = _get_telemetry()
    metrics = {}
    telemetry_reason = "telemetry_not_configured"

    if telemetry:
        try:
            metrics = await telemetry.get_metrics(period=period)
            if metrics:
                metrics = dict(metrics)
                metrics.setdefault("availability", "measured")
                metrics.setdefault("measurement_status", "measured")
                return metrics
            telemetry_reason = "telemetry_returned_no_measurement"
        except Exception as e:
            logger.warning(f"Metrics retrieval failed: {e}")
            telemetry_reason = "telemetry_read_failed"

    # Keep the local CPU fallback, but never use zero as a sentinel for values
    # that require the unavailable telemetry backend.
    import os

    try:
        load_avg = os.getloadavg()
        cpu_percent = load_avg[0] * 100 / (os.cpu_count() or 1)
    except (AttributeError, OSError):
        cpu_percent = None

    return _unavailable_metric_response(period, telemetry_reason, cpu_percent)


@router.get("/alerts")
async def get_observability_alerts(
    limit: int = Query(50, ge=1, le=200),
    severity: str | None = Query(None, pattern="^(critical|warning|info)$"),
):
    """
    Retrieve active observability alerts (latency spikes, error bursts, etc.).
    """
    alerts_available = True
    try:
        from core.app_state import app_state

        alerts = getattr(app_state, "observability_alerts", [])
    except Exception:
        alerts = []
        alerts_available = False

    entries = list(alerts) if alerts else []

    if severity:
        entries = [a for a in entries if a.get("severity") == severity]

    entries.sort(key=lambda a: a.get("timestamp", ""), reverse=True)
    return {
        "alerts": entries[:limit],
        "total": len(entries),
        "availability": "measured" if alerts_available else "unavailable",
        "unavailable_reason": None if alerts_available else "app_state_unavailable",
    }


@router.get("/services")
async def get_services():
    """
    Retrieve the list of all registered services and their health status.
    """
    app_state = None
    try:
        from core.app_state import app_state

        registry = getattr(app_state, "component_registry", None)
    except Exception:
        registry = None

    services = []
    if registry:
        try:
            components = registry.list_components() if hasattr(registry, "list_components") else []
            for comp in components:
                services.append(
                    {
                        "name": comp.get("name", "unknown"),
                        "status": comp.get("status", "unknown"),
                        "uptime_seconds": comp.get("uptime_seconds", 0),
                        "last_heartbeat": comp.get("last_heartbeat", ""),
                        "version": comp.get("version", "1.0.0"),
                    }
                )
        except Exception as e:
            logger.warning(f"Service listing failed: {e}")

    # Keep the local catalogue useful, but do not claim a service is active
    # when the component registry did not provide a measurement.
    core_services = [
        "decision_engine",
        "risk_manager",
        "trade_executor",
        "data_orchestrator",
        "ml_inference",
        "news_scorer",
        "event_bus",
        "smart_router",
    ]
    existing_names = {s["name"] for s in services}
    for svc in core_services:
        if svc not in existing_names and app_state is not None:
            services.append(
                {
                    "name": svc,
                    "status": "unavailable",
                    "uptime_seconds": None,
                    "last_heartbeat": None,
                    "version": "unknown",
                }
            )

    return {
        "services": services,
        "availability": "measured" if registry is not None else "unavailable",
        "unavailable_reason": None if registry is not None else "component_registry_not_configured",
    }


@router.get("/latency-histogram")
async def get_latency_histogram(
    service: str | None = Query(None),
    period: str = Query("1h", pattern="^(5m|15m|1h|4h|1d)$"),
):
    """
    Get latency distribution histogram for request processing.
    """
    telemetry = _get_telemetry()
    if telemetry:
        try:
            histogram = await telemetry.get_latency_histogram(service=service, period=period)
            if histogram:
                histogram = dict(histogram)
                histogram.setdefault("availability", "measured")
                histogram.setdefault("measurement_status", "measured")
                return histogram
        except Exception as _exc:
            logger.debug("latency histogram fetch failed: %s", _exc)

    return {
        "buckets": [],
        "p50": None,
        "p95": None,
        "p99": None,
        "period": period,
        "availability": "unavailable",
        "measurement_status": "unmeasured",
        "unavailable_reason": "telemetry_not_configured_or_read_failed",
    }
