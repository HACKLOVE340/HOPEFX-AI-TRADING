# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
core/prom_registry.py
=====================
Idempotent Prometheus metric factory helpers.

Prometheus raises ``ValueError`` when the same metric name is registered
twice — this happens in tests when a module is re-imported after another
test has already imported it, and in multi-worker processes that share a
registry.  These helpers look up an existing metric by name before
creating a new one, preventing duplicate-registration errors.

Usage::

    from core.prom_registry import prom_counter, prom_gauge, prom_histogram

    MY_COUNTER = prom_counter("hopefx_my_events_total", "Description", ["label"])
    MY_GAUGE   = prom_gauge("hopefx_my_value", "Description")
"""

from __future__ import annotations

from typing import Sequence, TypeVar, overload

T = TypeVar("T")

try:
    from prometheus_client import Counter, Gauge, Histogram, Summary, REGISTRY

    _AVAILABLE = True
except ImportError:  # pragma: no cover
    _AVAILABLE = False


@overload
def _lookup(name: str) -> object | None: ...


@overload
def _lookup(name: str, metric_type: type[T]) -> T | None: ...


def _lookup(name: str, metric_type: type[T] | None = None) -> object | None:
    """Return an already-registered collector for *name*, or ``None``.

    prometheus_client stores metrics under their base name (without the
    ``_total`` suffix that Counter appends automatically). When a metric type
    is supplied, only a collector of that type is returned so factory callers
    retain their declared return type.
    """
    if not _AVAILABLE:
        return None
    for candidate in (name, name.removesuffix("_total")):
        collector: object | None = REGISTRY._names_to_collectors.get(candidate)
        if collector is not None and (metric_type is None or isinstance(collector, metric_type)):
            return collector
    return None


def prom_counter(
    name: str,
    documentation: str,
    labelnames: Sequence[str] = (),
) -> Counter | None:
    """Return (or create) a Counter without raising on duplicate registration."""
    if not _AVAILABLE:
        return None
    existing = _lookup(name, Counter)
    if existing is not None:
        return existing
    return Counter(name, documentation, list(labelnames))


def prom_gauge(
    name: str,
    documentation: str,
    labelnames: Sequence[str] = (),
) -> Gauge | None:
    """Return (or create) a Gauge without raising on duplicate registration."""
    if not _AVAILABLE:
        return None
    existing = _lookup(name, Gauge)
    if existing is not None:
        return existing
    return Gauge(name, documentation, list(labelnames))


def prom_histogram(
    name: str,
    documentation: str,
    labelnames: Sequence[str] = (),
    buckets: Sequence[float] = Histogram.DEFAULT_BUCKETS if _AVAILABLE else (),
) -> Histogram | None:
    """Return (or create) a Histogram without raising on duplicate registration."""
    if not _AVAILABLE:
        return None
    existing = _lookup(name, Histogram)
    if existing is not None:
        return existing
    return Histogram(name, documentation, list(labelnames), buckets=list(buckets))


def prom_summary(
    name: str,
    documentation: str,
    labelnames: Sequence[str] = (),
) -> Summary | None:
    """Return (or create) a Summary without raising on duplicate registration."""
    if not _AVAILABLE:
        return None
    existing = _lookup(name, Summary)
    if existing is not None:
        return existing
    return Summary(name, documentation, list(labelnames))
