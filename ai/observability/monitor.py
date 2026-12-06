# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Observability for AI operations (§15: Observability).

A self-contained metrics and tracing system that tracks:
- Latency per backend and per operation
- Token usage and cost estimation
- Fallback frequency (how often the primary backend fails)
- Error rates and error types
- Tool-call counts and outcomes
- Quality drift detection (eval scores over time)

Design:
- In-memory metrics store with thread-safe access
- Structured JSON log output for integration with any log pipeline
- No external dependencies — works without Langfuse, Phoenix, or OTel
- Can be exported to JSON for dashboards or external monitoring
- Alerts on threshold breaches (fallback frequency, error rate, latency)

This extends the existing `ai/gateway/audit.py` (model-call auditing) and
`ai/gateway/performance.py` (performance primitives) into a unified
observability surface.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

_DRIFT_ALERT_THRESHOLD = 0.1
_MIN_HISTORY_FOR_DRIFT = 2

logger = logging.getLogger(__name__)


# ── Metrics ─────────────────────────────────────────────────────────────────


@dataclass
class LatencyStats:
    """Latency statistics for an operation or backend."""

    count: int = 0
    total_ms: float = 0.0
    min_ms: float = float("inf")
    max_ms: float = 0.0

    @property
    def average_ms(self) -> float:
        return self.total_ms / self.count if self.count else 0.0

    def record(self, latency_ms: float) -> None:
        self.count += 1
        self.total_ms += latency_ms
        self.min_ms = min(self.min_ms, latency_ms)
        self.max_ms = max(self.max_ms, latency_ms)

    def to_dict(self) -> dict[str, float]:
        return {
            "count": self.count,
            "total_ms": round(self.total_ms, 2),
            "min_ms": round(self.min_ms, 2) if self.count else 0,
            "max_ms": round(self.max_ms, 2),
            "average_ms": round(self.average_ms, 2),
        }


@dataclass
class ErrorStats:
    """Error statistics for an operation."""

    total: int = 0
    by_type: dict[str, int] = field(default_factory=lambda: defaultdict(int))

    def record(self, error_type: str) -> None:
        self.total += 1
        self.by_type[error_type] += 1

    @property
    def rate(self) -> float:
        return self.total / (self.total + self._success_count) if (self.total + self._success_count) else 0.0

    _success_count: int = 0

    def record_success(self) -> None:
        self._success_count += 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "total": self.total,
            "success_count": self._success_count,
            "error_rate": round(self.rate, 4),
            "by_type": dict(self.by_type),
        }


@dataclass
class TokenUsage:
    """Token usage statistics."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    call_count: int = 0

    def record(self, prompt_tokens: int, completion_tokens: int) -> None:
        self.prompt_tokens += prompt_tokens
        self.completion_tokens += completion_tokens
        self.call_count += 1

    def to_dict(self) -> dict[str, int]:
        return {
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.prompt_tokens + self.completion_tokens,
            "call_count": self.call_count,
        }


@dataclass
class ToolCallStats:
    """Statistics for tool calls."""

    total: int = 0
    by_tool: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    success: int = 0
    failure: int = 0

    def record(self, tool_name: str, success: bool) -> None:
        self.total += 1
        self.by_tool[tool_name] += 1
        if success:
            self.success += 1
        else:
            self.failure += 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "total": self.total,
            "by_tool": dict(self.by_tool),
            "success": self.success,
            "failure": self.failure,
            "success_rate": round(self.success / self.total, 4) if self.total else 0,
        }


# ── Monitor ─────────────────────────────────────────────────────────────────


class AIMonitor:
    """Central observability monitor for AI operations.

    Thread-safe, in-memory metrics store with alerting capabilities.
    """

    #: Alert thresholds
    FALLBACK_RATE_THRESHOLD: float = 0.3  # Alert if fallback rate exceeds 30%
    ERROR_RATE_THRESHOLD: float = 0.1  # Alert if error rate exceeds 10%
    LATENCY_THRESHOLD_MS: float = 5000.0  # Alert if average latency exceeds 5s

    def __init__(self) -> None:
        self._lock = threading.RLock()

        # Latency by backend and by operation
        self._latency_by_backend: dict[str, LatencyStats] = defaultdict(LatencyStats)
        self._latency_by_operation: dict[str, LatencyStats] = defaultdict(LatencyStats)

        # Errors
        self._errors_by_backend: dict[str, ErrorStats] = defaultdict(ErrorStats)
        self._errors_by_operation: dict[str, ErrorStats] = defaultdict(ErrorStats)

        # Tokens
        self._tokens_by_backend: dict[str, TokenUsage] = defaultdict(TokenUsage)
        self._tokens_total = TokenUsage()

        # Tool calls
        self._tool_calls = ToolCallStats()

        # Fallback tracking
        self._total_calls: int = 0
        self._fallback_calls: int = 0

        # Eval drift tracking
        self._eval_history: list[dict[str, Any]] = []

        # Alerts
        self._alerts: list[dict[str, Any]] = []

        # Session tracking
        self._active_sessions: int = 0

    # ── Recording ──────────────────────────────────────────────────────────

    def record_latency(self, backend: str, operation: str, latency_ms: float) -> None:
        with self._lock:
            self._latency_by_backend[backend].record(latency_ms)
            self._latency_by_operation[operation].record(latency_ms)

    def record_error(self, backend: str, operation: str, error_type: str) -> None:
        with self._lock:
            self._errors_by_backend[backend].record(error_type)
            self._errors_by_operation[operation].record(error_type)

    def record_success(self, backend: str, operation: str) -> None:
        with self._lock:
            self._errors_by_backend[backend].record_success()
            self._errors_by_operation[operation].record_success()

    def record_tokens(self, backend: str, prompt_tokens: int, completion_tokens: int) -> None:
        with self._lock:
            self._tokens_by_backend[backend].record(prompt_tokens, completion_tokens)
            self._tokens_total.record(prompt_tokens, completion_tokens)

    def record_tool_call(self, tool_name: str, success: bool) -> None:
        with self._lock:
            self._tool_calls.record(tool_name, success)

    def record_call(self, fallback_used: bool = False) -> None:
        with self._lock:
            self._total_calls += 1
            if fallback_used:
                self._fallback_calls += 1

    def record_eval(self, backend: str, average_score: float, pass_rate: float) -> None:
        with self._lock:
            self._eval_history.append(
                {
                    "timestamp": time.time(),
                    "backend": backend,
                    "average_score": average_score,
                    "pass_rate": pass_rate,
                }
            )
            # Check for drift: if the latest score dropped significantly
            if len(self._eval_history) >= _MIN_HISTORY_FOR_DRIFT:
                previous = self._eval_history[-2]
                drift = previous["average_score"] - average_score
                if drift > _DRIFT_ALERT_THRESHOLD:
                    self._alerts.append(
                        {
                            "timestamp": time.time(),
                            "type": "eval_drift",
                            "severity": "warning",
                            "message": f"Eval score dropped {drift:.2f} for {backend}",
                        }
                    )

    def session_start(self) -> None:
        with self._lock:
            self._active_sessions += 1

    def session_end(self) -> None:
        with self._lock:
            self._active_sessions -= 1

    # ── Alerts ─────────────────────────────────────────────────────────────

    def check_alerts(self) -> list[dict[str, Any]]:
        """Check all thresholds and return any new alerts."""
        new_alerts: list[dict[str, Any]] = []
        with self._lock:
            # Fallback rate
            if self._total_calls > 0:
                fallback_rate = self._fallback_calls / self._total_calls
                if fallback_rate > self.FALLBACK_RATE_THRESHOLD:
                    new_alerts.append(
                        {
                            "timestamp": time.time(),
                            "type": "fallback_rate",
                            "severity": "warning",
                            "message": f"Fallback rate {fallback_rate:.1%} exceeds threshold {self.FALLBACK_RATE_THRESHOLD:.0%}",
                        }
                    )

            # Error rates
            for backend, stats in self._errors_by_backend.items():
                if stats.rate > self.ERROR_RATE_THRESHOLD and stats.total > 0:
                    new_alerts.append(
                        {
                            "timestamp": time.time(),
                            "type": "error_rate",
                            "severity": "warning",
                            "message": f"Error rate for {backend} is {stats.rate:.1%}",
                        }
                    )

            # Latency
            for backend, stats in self._latency_by_backend.items():
                if stats.average_ms > self.LATENCY_THRESHOLD_MS:
                    new_alerts.append(
                        {
                            "timestamp": time.time(),
                            "type": "high_latency",
                            "severity": "warning",
                            "message": f"Average latency for {backend} is {stats.average_ms:.0f}ms",
                        }
                    )

            self._alerts.extend(new_alerts)
            return new_alerts

    @property
    def alerts(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._alerts)

    # ── Reporting ───────────────────────────────────────────────────────────

    def get_report(self) -> dict[str, Any]:
        """Get a full metrics report."""
        with self._lock:
            fallback_rate = self._fallback_calls / self._total_calls if self._total_calls else 0
            return {
                "summary": {
                    "total_calls": self._total_calls,
                    "fallback_calls": self._fallback_calls,
                    "fallback_rate": round(fallback_rate, 4),
                    "active_sessions": self._active_sessions,
                    "total_alerts": len(self._alerts),
                },
                "latency_by_backend": {b: s.to_dict() for b, s in self._latency_by_backend.items()},
                "latency_by_operation": {op: s.to_dict() for op, s in self._latency_by_operation.items()},
                "errors_by_backend": {b: s.to_dict() for b, s in self._errors_by_backend.items()},
                "token_usage": self._tokens_total.to_dict(),
                "token_usage_by_backend": {b: s.to_dict() for b, s in self._tokens_by_backend.items()},
                "tool_calls": self._tool_calls.to_dict(),
                "eval_history": list(self._eval_history),
                "alerts": list(self._alerts),
            }

    def export_json(self) -> str:
        """Export the full report as a JSON string."""
        return json.dumps(self.get_report(), indent=2, default=str)


# ── Context manager for timing ──────────────────────────────────────────────


class timed_operation:
    """Context manager that records latency and errors for an operation."""

    def __init__(self, monitor: AIMonitor, backend: str, operation: str, fallback_used: bool = False):
        self._monitor = monitor
        self._backend = backend
        self._operation = operation
        self._fallback_used = fallback_used
        self._start: float = 0.0

    def __enter__(self):
        self._start = time.time()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        latency_ms = (time.time() - self._start) * 1000
        self._monitor.record_latency(self._backend, self._operation, latency_ms)
        self._monitor.record_call(fallback_used=self._fallback_used)
        if exc_type is not None:
            self._monitor.record_error(self._backend, self._operation, exc_type.__name__)
        else:
            self._monitor.record_success(self._backend, self._operation)
        return False  # Don't suppress exceptions


# ── Singleton ───────────────────────────────────────────────────────────────

_monitor_singleton: AIMonitor | None = None


def get_monitor() -> AIMonitor:
    """Get or create the singleton AI monitor."""
    global _monitor_singleton
    if _monitor_singleton is None:
        _monitor_singleton = AIMonitor()
    return _monitor_singleton


__all__ = [
    "AIMonitor",
    "ErrorStats",
    "LatencyStats",
    "TokenUsage",
    "ToolCallStats",
    "get_monitor",
    "timed_operation",
]
