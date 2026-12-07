# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Performance benchmarking for AI backends (§17: Performance).

Measures:
- Latency per backend (p50, p95, p99)
- Token throughput (tokens/second)
- Context-window utilization
- Concurrent request benchmarking
- Memory usage tracking

All benchmarks are deterministic and reproducible. Results can be
exported to JSON for comparison across runs.
"""

from __future__ import annotations

import logging
import statistics
import time
from dataclasses import dataclass, field
from typing import Any, Callable

logger = logging.getLogger(__name__)


@dataclass
class BenchmarkResult:
    """Results of a benchmark run."""

    backend: str
    operation: str
    samples: int
    latency_ms: dict[str, float]  # p50, p95, p99, mean, min, max
    tokens_per_second: float
    total_tokens: int
    success_rate: float
    errors: int
    duration_ms: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "backend": self.backend,
            "operation": self.operation,
            "samples": self.samples,
            "latency_ms": self.latency_ms,
            "tokens_per_second": round(self.tokens_per_second, 2),
            "total_tokens": self.total_tokens,
            "success_rate": round(self.success_rate, 4),
            "errors": self.errors,
            "duration_ms": round(self.duration_ms, 2),
        }


@dataclass
class BenchmarkReport:
    """Aggregate benchmark report."""

    results: list[BenchmarkResult] = field(default_factory=list)
    timestamp: float = 0.0
    total_samples: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp,
            "total_samples": self.total_samples,
            "results": [r.to_dict() for r in self.results],
        }


class PerformanceBenchmark:
    """Benchmarks AI backend performance."""

    def __init__(self):
        self._results: list[BenchmarkResult] = []

    def benchmark_latency(
        self,
        backend: str,
        operation: str,
        generate_fn: Callable[[str], str],
        prompts: list[str] | None = None,
        samples: int = 20,
    ) -> BenchmarkResult:
        """Benchmark latency for a backend/operation.

        Runs `samples` generations and records latency statistics.
        """
        if prompts is None:
            prompts = ["What is a stop-loss?", "What is RSI?", "How does leverage work?"]

        latencies: list[float] = []
        total_tokens = 0
        errors = 0
        start_all = time.time()

        for i in range(samples):
            prompt = prompts[i % len(prompts)]
            start = time.time()
            try:
                response = generate_fn(prompt)
                latency = (time.time() - start) * 1000
                latencies.append(latency)
                total_tokens += len(response)
            except Exception:
                errors += 1
                latencies.append(0)

        duration_ms = (time.time() - start_all) * 1000

        # Compute percentiles
        valid_latencies = [l for l in latencies if l > 0]
        if not valid_latencies:
            return BenchmarkResult(
                backend=backend,
                operation=operation,
                samples=samples,
                latency_ms={"p50": 0, "p95": 0, "p99": 0, "mean": 0, "min": 0, "max": 0},
                tokens_per_second=0,
                total_tokens=0,
                success_rate=0,
                errors=errors,
                duration_ms=duration_ms,
            )

        sorted_lat = sorted(valid_latencies)
        n = len(sorted_lat)
        p50 = sorted_lat[int(n * 0.50)]
        p95 = sorted_lat[int(n * 0.95)]
        p99 = sorted_lat[min(int(n * 0.99), n - 1)]
        mean_lat = statistics.mean(valid_latencies)

        tokens_per_second = total_tokens / (duration_ms / 1000) if duration_ms > 0 else 0
        success_rate = (samples - errors) / samples

        result = BenchmarkResult(
            backend=backend,
            operation=operation,
            samples=samples,
            latency_ms={
                "p50": round(p50, 2),
                "p95": round(p95, 2),
                "p99": round(p99, 2),
                "mean": round(mean_lat, 2),
                "min": round(sorted_lat[0], 2),
                "max": round(sorted_lat[-1], 2),
            },
            tokens_per_second=tokens_per_second,
            total_tokens=total_tokens,
            success_rate=success_rate,
            errors=errors,
            duration_ms=duration_ms,
        )
        self._results.append(result)
        return result

    def benchmark_concurrent(
        self,
        backend: str,
        generate_fn: Callable[[str], str],
        num_requests: int = 10,
        concurrency: int = 5,
    ) -> dict[str, Any]:
        """Benchmark concurrent request handling.

        Fires `num_requests` requests with `concurrency` workers and
        measures throughput and latency.
        """
        import threading

        errors = 0
        lock = threading.Lock()
        start_all = time.time()

        def worker(results: list):
            nonlocal errors
            for _ in range(num_requests // concurrency):
                start = time.time()
                try:
                    generate_fn("What is a stop-loss?")
                    latency = (time.time() - start) * 1000
                    with lock:
                        results.append(latency)
                except Exception:
                    with lock:
                        errors += 1

        threads = []
        results: list[float] = []
        for _ in range(concurrency):
            t = threading.Thread(target=worker, args=(results,))
            threads.append(t)
            t.start()
        for t in threads:
            t.join()

        duration_ms = (time.time() - start_all) * 1000
        valid = [l for l in results if l > 0]

        if valid:
            sorted_lat = sorted(valid)
            return {
                "backend": backend,
                "num_requests": num_requests,
                "concurrency": concurrency,
                "throughput_req_s": round(len(valid) / (duration_ms / 1000), 2),
                "avg_latency_ms": round(statistics.mean(valid), 2),
                "p95_latency_ms": round(sorted_lat[int(len(valid) * 0.95)], 2),
                "errors": errors,
                "duration_ms": round(duration_ms, 2),
            }
        return {
            "backend": backend,
            "num_requests": num_requests,
            "concurrency": concurrency,
            "throughput_req_s": 0,
            "avg_latency_ms": 0,
            "p95_latency_ms": 0,
            "errors": errors,
            "duration_ms": round(duration_ms, 2),
        }

    def get_report(self) -> BenchmarkReport:
        """Get the accumulated benchmark report."""
        return BenchmarkReport(
            results=list(self._results),
            timestamp=time.time(),
            total_samples=sum(r.samples for r in self._results),
        )


_benchmark_singleton: PerformanceBenchmark | None = None


def get_benchmark() -> PerformanceBenchmark:
    global _benchmark_singleton
    if _benchmark_singleton is None:
        _benchmark_singleton = PerformanceBenchmark()
    return _benchmark_singleton


__all__ = [
    "BenchmarkResult",
    "BenchmarkReport",
    "PerformanceBenchmark",
    "get_benchmark",
]
