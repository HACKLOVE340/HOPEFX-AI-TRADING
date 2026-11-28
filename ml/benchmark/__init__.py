"""Out-of-sample benchmark harness (owner decision 2026-11-24: evaluation harness first).

``data`` is the only read boundary and never returns a frozen-test bar;
``models`` is the only place an estimator is fitted; ``harness`` runs the
declared trial family and writes the report. See ``docs/ai/ML_BENCHMARK.md``.
"""

__all__ = ["data", "harness", "models"]
