"""Tests for performance benchmarking (§17)."""

import time


from ai.observability.benchmark import (
    BenchmarkReport,
    BenchmarkResult,
    PerformanceBenchmark,
    get_benchmark,
)


class TestBenchmarkResult:
    def test_to_dict(self):
        r = BenchmarkResult(
            backend="deterministic",
            operation="generate",
            samples=10,
            latency_ms={"p50": 5.0, "p95": 10.0, "p99": 15.0, "mean": 7.5, "min": 1.0, "max": 20.0},
            tokens_per_second=100.0,
            total_tokens=500,
            success_rate=1.0,
            errors=0,
            duration_ms=100.0,
        )
        d = r.to_dict()
        assert d["backend"] == "deterministic"
        assert d["samples"] == 10
        assert d["latency_ms"]["p50"] == 5.0


class TestPerformanceBenchmark:
    def test_singleton(self):
        b1 = get_benchmark()
        b2 = get_benchmark()
        assert b1 is b2

    def test_benchmark_latency(self):
        bench = PerformanceBenchmark()

        def fake_generate(prompt):
            time.sleep(0.001)  # Ensure non-zero latency
            return "A stop-loss locks in your maximum loss on a trade. " * 3

        result = bench.benchmark_latency(
            "deterministic",
            "generate",
            fake_generate,
            samples=5,
        )
        assert result.samples == 5
        assert result.latency_ms["p50"] >= 0
        assert result.latency_ms["min"] <= result.latency_ms["max"]
        assert result.success_rate == 1.0

    def test_benchmark_latency_with_errors(self):
        bench = PerformanceBenchmark()

        def failing_generate(prompt):
            if "error" in prompt:
                raise ValueError("test error")
            return "A stop-loss locks in your maximum loss."

        result = bench.benchmark_latency(
            "deterministic",
            "generate",
            failing_generate,
            prompts=["What is a stop-loss?", "trigger error", "What is RSI?"],
            samples=6,
        )
        assert result.errors > 0
        assert result.success_rate < 1.0

    def test_benchmark_token_throughput(self):
        bench = PerformanceBenchmark()

        def fake_generate(prompt):
            return "word " * 20  # 100 chars

        result = bench.benchmark_latency(
            "deterministic",
            "generate",
            fake_generate,
            samples=3,
        )
        assert result.total_tokens > 0
        assert result.tokens_per_second > 0

    def test_benchmark_concurrent(self):
        bench = PerformanceBenchmark()

        def fake_generate(prompt):
            time.sleep(0.001)
            return "A stop-loss locks in your maximum loss on a trade."

        result = bench.benchmark_concurrent(
            "deterministic",
            fake_generate,
            num_requests=10,
            concurrency=3,
        )
        assert result["backend"] == "deterministic"
        assert result["num_requests"] == 10
        assert result["concurrency"] == 3
        assert result["throughput_req_s"] >= 0

    def test_get_report(self):
        bench = PerformanceBenchmark()

        def fake_generate(prompt):
            return "A stop-loss locks in your maximum loss on a trade."

        bench.benchmark_latency("deterministic", "generate", fake_generate, samples=3)
        report = bench.get_report()
        assert isinstance(report, BenchmarkReport)
        assert len(report.results) == 1
        assert report.total_samples == 3

    def test_report_to_dict(self):
        bench = PerformanceBenchmark()

        def fake_generate(prompt):
            return "A stop-loss locks in your maximum loss on a trade."

        bench.benchmark_latency("deterministic", "generate", fake_generate, samples=3)
        d = bench.get_report().to_dict()
        assert "results" in d
        assert "total_samples" in d
        assert d["total_samples"] == 3
