# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Provider speed profiles derived from audited gateway calls.

This is an observability surface, not a scheduler: it measures the calls the
configured chain actually made and never reorders providers or changes spend.
The live view is bounded by the existing audit ring; the configured durable
audit sink remains the longer-lived source of evidence.
"""

from __future__ import annotations

import math
from typing import Any


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    value = float(value)
    return value if math.isfinite(value) and value >= 0 else None


def _percentile(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, math.ceil(percentile * len(ordered)) - 1)
    return round(ordered[index], 2)


def summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate sanitized audit records by provider, model, and role.

    Missing values stay ``None`` and carry an explicit reason. In particular,
    buffered completions do not acquire a fabricated first-token time or decode
    rate merely because their total call time is known.
    """
    groups: dict[tuple[str, str, str], dict[str, Any]] = {}

    def group_for(provider: str, model: str, role: str) -> dict[str, Any]:
        key = (provider, model, role)
        if key not in groups:
            groups[key] = {
                "provider": provider,
                "model": model,
                "role": role,
                "successful_responses": 0,
                "fallback_responses": 0,
                "provider_attempts": 0,
                "failed_attempts": 0,
                "attempt_ms": [],
                "gateway_ms": [],
                "provider_call_ms": [],
                "first_chunk_ms": [],
                "output_tokens_per_second": [],
            }
        return groups[key]

    for record in records:
        role = str(record.get("role") or "unknown")
        raw_attempts = record.get("attempts")
        attempts: list[Any] = raw_attempts if isinstance(raw_attempts, list) else []
        for attempt in attempts:
            if not isinstance(attempt, dict):
                continue
            provider = attempt.get("provider")
            model = attempt.get("model")
            if not isinstance(provider, str) or not provider or provider == "cache":
                continue
            if not isinstance(model, str) or not model:
                model = "unknown"
            stats = group_for(provider, model, role)
            reason = attempt.get("reason")
            elapsed = _number(attempt.get("elapsed_ms"))
            if elapsed is not None:
                stats["provider_attempts"] += 1
                stats["attempt_ms"].append(elapsed)
            if reason and reason not in {"served", "no_credentials", "circuit_open", "provider_unavailable"}:
                stats["failed_attempts"] += 1

        provider = record.get("served_by")
        model = record.get("model")
        if not isinstance(provider, str) or not provider or provider == "cache":
            continue
        if not isinstance(model, str) or not model:
            model = "unknown"
        stats = group_for(provider, model, role)
        stats["successful_responses"] += 1
        gateway_ms = _number(record.get("latency_ms"))
        if gateway_ms is not None:
            stats["gateway_ms"].append(gateway_ms)

        raw_timing = record.get("timings")
        timing: dict[str, Any] = raw_timing if isinstance(raw_timing, dict) else {}
        provider_ms = _number(timing.get("provider_call_ms"))
        if provider_ms is not None:
            stats["provider_call_ms"].append(provider_ms)
        first_chunk_ms = _number(timing.get("time_to_first_chunk_ms"))
        if first_chunk_ms is not None:
            stats["first_chunk_ms"].append(first_chunk_ms)
        output_rate = _number(timing.get("output_tokens_per_second"))
        if output_rate is not None:
            stats["output_tokens_per_second"].append(output_rate)

        served_index = next(
            (
                index
                for index in range(len(attempts) - 1, -1, -1)
                if isinstance(attempts[index], dict) and attempts[index].get("reason") == "served"
            ),
            None,
        )
        if served_index is not None:
            preceding_failures = any(
                isinstance(attempt, dict)
                and attempt.get("reason")
                and attempt.get("reason") not in {"served", "no_credentials", "circuit_open", "provider_unavailable"}
                for attempt in attempts[:served_index]
            )
            if preceding_failures:
                stats["fallback_responses"] += 1

    rows: list[dict[str, Any]] = []
    for key in sorted(groups):
        stats = groups[key]
        attempts_ms = stats.pop("attempt_ms")
        gateway_ms = stats.pop("gateway_ms")
        provider_ms = stats.pop("provider_call_ms")
        first_chunk_ms = stats.pop("first_chunk_ms")
        output_rate = stats.pop("output_tokens_per_second")
        rows.append(
            {
                **stats,
                "attempt_latency_ms": {
                    "samples": len(attempts_ms),
                    "p50": _percentile(attempts_ms, 0.50),
                    "p95": _percentile(attempts_ms, 0.95),
                    "reason_unmeasured": None
                    if attempts_ms
                    else "No dispatched provider attempt has a measured duration.",
                },
                "gateway_latency_ms": {
                    "samples": len(gateway_ms),
                    "p50": _percentile(gateway_ms, 0.50),
                    "p95": _percentile(gateway_ms, 0.95),
                    "reason_unmeasured": None if gateway_ms else "No served gateway call has a measured duration.",
                },
                "provider_call_ms": {
                    "samples": len(provider_ms),
                    "p50": _percentile(provider_ms, 0.50),
                    "p95": _percentile(provider_ms, 0.95),
                    "reason_unmeasured": None if provider_ms else "No provider-call duration has been recorded.",
                },
                "time_to_first_chunk_ms": {
                    "samples": len(first_chunk_ms),
                    "p50": _percentile(first_chunk_ms, 0.50),
                    "p95": _percentile(first_chunk_ms, 0.95),
                    "reason_unmeasured": None
                    if first_chunk_ms
                    else "No streamed first-output-chunk measurement is available.",
                },
                "output_tokens_per_second": {
                    "samples": len(output_rate),
                    "p50": _percentile(output_rate, 0.50),
                    "p95": _percentile(output_rate, 0.95),
                    "reason_unmeasured": None
                    if output_rate
                    else "No streamed output-token rate is available; buffered calls do not expose one.",
                },
            }
        )

    return {
        "source": "latest records in the bounded process-local audit ring",
        "sampled_records": len(records),
        "models": rows,
        "reason": None if rows else "No successful non-cache model calls are recorded in this process.",
    }


def snapshot() -> dict[str, Any]:
    """Summarize current audit-ring evidence without exposing prompt material."""
    from ai.gateway import audit

    return summarize(audit.records())


__all__ = ["snapshot", "summarize"]
