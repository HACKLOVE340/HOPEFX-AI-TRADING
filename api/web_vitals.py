# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""api/web_vitals.py

Browser Web Vitals collection and reporting endpoint.

R-15 from the master technology dossier identified that the frontend had
generic telemetry but no verified Web Vitals collection and reporting
pipeline. This module provides:

- POST /api/web-vitals/report  — receive a single Web Vital measurement
- GET  /api/web-vitals/metrics — aggregate recent measurements for the dashboard
- GET  /api/web-vitals/latest — latest measurements (for health/observability)

Measured metrics (per the web-vitals library):
- LCP  (Largest Contentful Paint)
- INP  (Interaction to Next Paint)
- CLS  (Cumulative Layout Shift)
- TTFB (Time to First Byte)
- FCP  (First Contentful Paint)

Design rules:
- Missing measurements are stored as None, NOT as zero. A missing metric
  must never be represented as a healthy zero value.
- Reports are stored in memory with a bounded ring buffer (not the ledger —
  Web Vitals are operational telemetry, not financial records).
- Reporting requires a signed-in user of any real role (``starter`` and
  up). Owner decision 2026-11-23, "Require login", superseding the
  2026-11-14 exemption that left the two report routes open as beacons.
  The frontend sends nothing while signed out. Aggregation endpoints also
  require authentication. ``/health`` stays open: it returns only the
  buffer's size and capacity.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from api.auth import TokenPayload, require_role

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/web-vitals", tags=["Web Vitals"])

#: Ring buffer size — keep the most recent measurements for aggregation.
_MAX_BUFFER = 10_000

#: Bounded in-memory store: list of (timestamp, record_dict).
_buffer: deque[dict[str, Any]] = deque(maxlen=_MAX_BUFFER)
_buffer_lock = threading.Lock()

#: Metric value limits — reject implausible values (sensor bugs, fabricated data).
_MAX_METRIC_MS = 600_000.0  # 10 minutes in ms — anything above is invalid
_MAX_CLS = 100.0


class WebVitalReport(BaseModel):
    """A single Web Vital measurement reported by the browser."""

    metric: str = Field(..., description="Metric name: LCP, INP, CLS, TTFB, FCP")
    value: float | None = Field(None, description="Measured value in ms (or CLS as unitless). None = missing.")
    rating: str | None = Field(None, description="Good/needs-improvement/poor (from web-vitals library)")
    id: str | None = Field(None, description="web-vitals metric instance id")
    routing: str | None = Field(None, description="Route path where the measurement was taken")
    device: str | None = Field(None, description="Device class: mobile/tablet/desktop")
    connection: str | None = Field(None, description="Effective connection type if available")
    reported_at: float | None = Field(None, description="Client timestamp (epoch seconds)")


class WebVitalReportBatch(BaseModel):
    """Batch of Web Vital measurements."""

    reports: list[WebVitalReport]


def _validate_metric(metric: str, value: float | None) -> None:
    """Validate that the metric name and value are plausible."""
    valid_metrics = {"LCP", "INP", "CLS", "TTFB", "FCP"}
    if metric not in valid_metrics:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid metric name: {metric!r}. Must be one of {sorted(valid_metrics)}.",
        )
    if value is not None:
        if metric == "CLS":
            if value < 0 or value > _MAX_CLS:
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid CLS value: {value}. Must be between 0 and {_MAX_CLS}.",
                )
        elif value < 0 or value > _MAX_METRIC_MS:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid {metric} value: {value}. Must be between 0 and {_MAX_METRIC_MS}ms.",
            )


# The lowest real role. Reporting is telemetry, not a privilege, so any
# signed-in account may report; an anonymous caller may not (owner decision
# 2026-11-23, "Require login").
_REPORTER = require_role("starter")


@router.post("/report")
async def report_web_vital(
    report: WebVitalReport,
    _user: TokenPayload = Depends(_REPORTER),
) -> dict[str, Any]:
    """Receive a single Web Vital measurement from a signed-in browser.

    Missing values (value=None) are stored as None, never as zero.
    """
    _validate_metric(report.metric, report.value)

    record = {
        "metric": report.metric,
        "value": report.value,  # None stays None — never zero
        "rating": report.rating,
        "id": report.id,
        "routing": report.routing,
        "device": report.device,
        "connection": report.connection,
        "reported_at": report.reported_at or time.time(),
        "received_at": time.time(),
    }

    with _buffer_lock:
        _buffer.append(record)

    logger.debug(
        "WebVitals: received %s=%s (rating=%s, route=%s, device=%s)",
        report.metric,
        report.value,
        report.rating,
        report.routing,
        report.device,
    )

    return {"ok": True, "metric": report.metric, "value": report.value}


@router.post("/report-batch")
async def report_web_vitals_batch(
    batch: WebVitalReportBatch,
    _user: TokenPayload = Depends(_REPORTER),
) -> dict[str, Any]:
    """Receive multiple Web Vital measurements from a signed-in browser."""
    accepted = 0
    rejected = 0
    for report in batch.reports:
        try:
            _validate_metric(report.metric, report.value)
        except HTTPException:
            rejected += 1
            continue
        record = {
            "metric": report.metric,
            "value": report.value,
            "rating": report.rating,
            "id": report.id,
            "routing": report.routing,
            "device": report.device,
            "connection": report.connection,
            "reported_at": report.reported_at or time.time(),
            "received_at": time.time(),
        }
        with _buffer_lock:
            _buffer.append(record)
        accepted += 1

    return {"ok": True, "accepted": accepted, "rejected": rejected}


@router.get("/metrics")
async def get_web_vitals_metrics(
    _user: TokenPayload = Depends(require_role("user")),
) -> dict[str, Any]:
    """Aggregate recent Web Vital measurements for the dashboard.

    Returns per-metric statistics: count, mean, min, max, p75, and the
    percentage of each rating. Missing measurements are excluded from
    statistics (not counted as zero).
    """
    with _buffer_lock:
        records = list(_buffer)

    metrics = ["LCP", "INP", "CLS", "TTFB", "FCP"]
    result: dict[str, Any] = {}

    for metric in metrics:
        values = [r["value"] for r in records if r["metric"] == metric and r["value"] is not None]
        ratings = [r["rating"] for r in records if r["metric"] == metric and r["rating"] is not None]

        if not values:
            # No measurements — report as unavailable, not as healthy zeros
            result[metric] = {
                "count": 0,
                "available": False,
                "mean": None,
                "min": None,
                "max": None,
                "p75": None,
                "ratings": {},
            }
            continue

        sorted_vals = sorted(values)
        count = len(values)
        mean = sum(values) / count
        p75_idx = int(count * 0.75)
        p75 = sorted_vals[min(p75_idx, count - 1)]

        rating_counts: dict[str, int] = {}
        for r in ratings:
            rating_counts[r] = rating_counts.get(r, 0) + 1

        result[metric] = {
            "count": count,
            "available": True,
            "mean": round(mean, 2),
            "min": round(min(values), 2),
            "max": round(max(values), 2),
            "p75": round(p75, 2),
            "ratings": rating_counts,
        }

    # Device breakdown
    devices: dict[str, int] = {}
    for r in records:
        d = r.get("device") or "unknown"
        devices[d] = devices.get(d, 0) + 1

    # Route breakdown (top 10 routes)
    routes: dict[str, int] = {}
    for r in records:
        rt = r.get("routing") or "unknown"
        routes[rt] = routes.get(rt, 0) + 1
    top_routes = dict(sorted(routes.items(), key=lambda x: -x[1])[:10])

    return {
        "metrics": result,
        "total_reports": len(records),
        "device_breakdown": devices,
        "top_routes": top_routes,
        "buffer_size": _MAX_BUFFER,
    }


@router.get("/latest")
async def get_latest_web_vitals(
    _user: TokenPayload = Depends(require_role("user")),
) -> dict[str, Any]:
    """Return the most recent Web Vital measurements (for health checks)."""
    with _buffer_lock:
        records = list(_buffer)[-50:]

    return {
        "count": len(records),
        "latest": records,
    }


@router.get("/health")
async def web_vitals_health() -> dict[str, Any]:
    """Report whether the Web Vitals collection pipeline is operational."""
    with _buffer_lock:
        count = len(_buffer)
    return {
        "pipeline": "web_vitals",
        "status": "operational",
        "buffered_reports": count,
        "buffer_size": _MAX_BUFFER,
    }
