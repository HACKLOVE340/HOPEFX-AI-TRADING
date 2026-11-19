# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""monitoring/slo.py
==================
Service Level Objective (SLO) definitions and measurement for
HOPEFX critical workflows.

SLOs are not documentation — they are measurable, enforced targets.
Each SLO defines a metric, a target threshold, a measurement window,
and a failure condition. The SLO monitor evaluates whether each
objective is being met and reports violations.

Critical workflows with SLOs:
1. Market data freshness — quotes must be < 2s old
2. Order submission latency — submission must complete < 500ms
3. Ledger posting latency — transaction must be posted < 1s
4. Risk gate latency — pre-trade gate must complete < 100ms
5. Event delivery latency — outbox events must be delivered < 30s
6. API response time — 95th percentile < 200ms
7. Database query latency — 95th percentile < 100ms
8. Worker task completion — tasks must complete within their deadline
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
import enum
from typing import Any

logger = logging.getLogger(__name__)


class SLOStatus(enum.Enum):
    """SLO compliance status."""

    COMPLIANT = "compliant"
    WARNING = "warning"  # approaching the error budget limit
    VIOLATION = "violation"  # error budget exhausted


@dataclass
class SLODefinition:
    """A single SLO definition."""

    name: str
    metric: str  # what is being measured
    target_ms: float  # target threshold in milliseconds
    window_seconds: int = 300  # rolling measurement window
    error_budget_pct: float = 10.0  # percentage of failures allowed
    description: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "metric": self.metric,
            "target_ms": self.target_ms,
            "window_seconds": self.window_seconds,
            "error_budget_pct": self.error_budget_pct,
            "description": self.description,
        }


@dataclass
class SLOMeasurement:
    """A single measurement of an SLO at a point in time."""

    slo_name: str
    observed_ms: float
    observed_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    passed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "slo_name": self.slo_name,
            "observed_ms": self.observed_ms,
            "observed_at": self.observed_at.isoformat(),
            "passed": self.passed,
        }


class SLOMonitor:
    """Measures and evaluates SLO compliance.

    Records measurements for each SLO and computes the current status
    against the error budget over the rolling window.
    """

    #: Canonical SLO definitions for HOPEFX critical workflows
    SLOS: dict[str, SLODefinition] = {
        "market_data_freshness": SLODefinition(
            name="market_data_freshness",
            metric="quote age in milliseconds",
            target_ms=2000.0,
            window_seconds=300,
            error_budget_pct=5.0,
            description="Market data quotes must be less than 2 seconds old",
        ),
        "order_submission_latency": SLODefinition(
            name="order_submission_latency",
            metric="order submission round-trip time",
            target_ms=500.0,
            window_seconds=300,
            error_budget_pct=1.0,
            description="Order submission must complete within 500ms",
        ),
        "ledger_posting_latency": SLODefinition(
            name="ledger_posting_latency",
            metric="ledger transaction posting time",
            target_ms=1000.0,
            window_seconds=600,
            error_budget_pct=1.0,
            description="Ledger transactions must be posted within 1 second",
        ),
        "risk_gate_latency": SLODefinition(
            name="risk_gate_latency",
            metric="pre-trade risk gate evaluation time",
            target_ms=100.0,
            window_seconds=300,
            error_budget_pct=2.0,
            description="Pre-trade risk gate must complete within 100ms",
        ),
        "event_delivery_latency": SLODefinition(
            name="event_delivery_latency",
            metric="outbox event delivery time",
            target_ms=30000.0,
            window_seconds=600,
            error_budget_pct=5.0,
            description="Outbox events must be delivered within 30 seconds",
        ),
        "api_response_p95": SLODefinition(
            name="api_response_p95",
            metric="API response 95th percentile latency",
            target_ms=200.0,
            window_seconds=600,
            error_budget_pct=5.0,
            description="95% of API responses must be under 200ms",
        ),
        "db_query_p95": SLODefinition(
            name="db_query_p95",
            metric="Database query 95th percentile latency",
            target_ms=100.0,
            window_seconds=600,
            error_budget_pct=5.0,
            description="95% of database queries must be under 100ms",
        ),
        "worker_task_deadline": SLODefinition(
            name="worker_task_deadline",
            metric="worker task completion time vs deadline",
            target_ms=300000.0,  # 5 minutes
            window_seconds=600,
            error_budget_pct=2.0,
            description="Worker tasks must complete within their deadline (5 min default)",
        ),
    }

    def __init__(self) -> None:
        self._measurements: dict[str, list[SLOMeasurement]] = {}

    def record(self, slo_name: str, observed_ms: float) -> SLOMeasurement:
        """Record a measurement for an SLO."""
        if slo_name not in self.SLOS:
            raise ValueError(f"Unknown SLO: {slo_name}")

        slo = self.SLOS[slo_name]
        passed = observed_ms <= slo.target_ms
        measurement = SLOMeasurement(
            slo_name=slo_name,
            observed_ms=observed_ms,
            passed=passed,
        )

        self._measurements.setdefault(slo_name, []).append(measurement)

        # Trim to the rolling window
        cutoff = datetime.now(UTC) - timedelta(seconds=slo.window_seconds)
        self._measurements[slo_name] = [
            m for m in self._measurements[slo_name]
            if m.observed_at >= cutoff
        ]

        return measurement

    def measure(self, slo_name: str, func: Any, *args: Any, **kwargs: Any) -> SLOMeasurement:
        """Measure an SLO by timing a function call.

        Returns the measurement with the elapsed time.
        """
        start = time.monotonic()
        result = func(*args, **kwargs)
        elapsed_ms = (time.monotonic() - start) * 1000.0
        return self.record(slo_name, elapsed_ms), result

    def evaluate(self, slo_name: str) -> dict[str, Any]:
        """Evaluate the current compliance status of an SLO.

        Computes the failure rate over the rolling window and
        compares it to the error budget.
        """
        slo = self.SLOS[slo_name]
        measurements = self._measurements.get(slo_name, [])

        if not measurements:
            return {
                "slo_name": slo_name,
                "status": SLOStatus.WARNING.value,
                "measurement_count": 0,
                "failure_rate": 0.0,
                "error_budget_pct": slo.error_budget_pct,
                "description": "No measurements recorded — cannot confirm compliance",
            }

        failures = sum(1 for m in measurements if not m.passed)
        failure_rate = (failures / len(measurements)) * 100.0

        if failure_rate > slo.error_budget_pct:
            status = SLOStatus.VIOLATION
        elif failure_rate > (slo.error_budget_pct / 2):
            status = SLOStatus.WARNING
        else:
            status = SLOStatus.COMPLIANT

        return {
            "slo_name": slo_name,
            "status": status.value,
            "measurement_count": len(measurements),
            "failure_count": failures,
            "failure_rate": round(failure_rate, 2),
            "error_budget_pct": slo.error_budget_pct,
            "target_ms": slo.target_ms,
            "description": slo.description,
        }

    def evaluate_all(self) -> dict[str, Any]:
        """Evaluate all SLOs and return a summary."""
        results = {}
        for name in self.SLOS:
            results[name] = self.evaluate(name)

        # Overall status: worst of all
        statuses = [r["status"] for r in results.values()]
        if SLOStatus.VIOLATION.value in statuses:
            overall = SLOStatus.VIOLATION.value
        elif SLOStatus.WARNING.value in statuses:
            overall = SLOStatus.WARNING.value
        else:
            overall = SLOStatus.COMPLIANT.value

        return {
            "overall_status": overall,
            "slos": results,
            "total_slos": len(self.SLOS),
        }


#: Module-level singleton
slo_monitor = SLOMonitor()
