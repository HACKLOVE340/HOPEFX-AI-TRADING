"""tests/unit/test_metrics_registry_export_and_collection.py

The export, custom-collector, system-metrics and background-collection paths of
infrastructure/metrics.py. The registry is a process-wide singleton, so every
test registers collectors under a unique name and restores the custom-collector
list it found, so no test depends on another.
"""

from __future__ import annotations

import asyncio
import json
import uuid

import pytest

import infrastructure.metrics as m


def _name(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


@pytest.fixture
def registry(monkeypatch: pytest.MonkeyPatch) -> m.MetricsRegistry:
    reg = m.get_metrics_registry()
    monkeypatch.setattr(reg, "_custom_collectors", [])
    return reg


# ── collector primitives ──────────────────────────────────────────────────────


def test_a_gauge_set_inc_dec_and_read_back_per_label_set() -> None:
    g = m.Gauge(_name("g"), "desc", labels=["symbol"])
    g.set(10.0, {"symbol": "XAU"})
    g.inc(2.5, {"symbol": "XAU"})
    g.dec(1.0, {"symbol": "XAU"})
    assert g.get_value({"symbol": "XAU"}) == pytest.approx(11.5)
    assert g.get_value({"symbol": "EUR"}) == 0.0


def test_a_counter_accumulates_per_label_set() -> None:
    c = m.Counter(_name("c"), "desc")
    c.inc()
    c.inc(4.0)
    assert c.get_value() == pytest.approx(5.0)


def test_values_are_kept_only_for_the_last_thousand_observations() -> None:
    g = m.Gauge(_name("trim"), "desc")
    for i in range(1005):
        g.observe(float(i))
    values = g.get_values()
    assert len(values) == 1000
    assert values[0].value == 5.0
    assert values[-1].value == 1004.0


def test_get_all_values_is_a_copy_keyed_by_label_json() -> None:
    g = m.Gauge(_name("all"), "desc", labels=["k"])
    g.observe(1.0, {"k": "a"})
    snapshot = g.get_all_values()
    assert json.dumps({"k": "a"}, sort_keys=True) in snapshot
    snapshot.clear()
    assert g.get_all_values()  # the collector's own store is untouched


def test_clear_removes_every_value() -> None:
    g = m.Gauge(_name("clr"), "desc")
    g.observe(1.0)
    g.clear()
    assert g.get_values() == []


def test_a_histogram_fills_cumulative_buckets_sum_and_count() -> None:
    h = m.Histogram(_name("h"), "desc", buckets=[1.0, 5.0])
    h.observe(0.5)
    h.observe(3.0)
    h.observe(9.0)
    assert h.get_bucket_counts() == [1, 2]
    assert h.get_sum() == pytest.approx(12.5)
    assert h.get_count() == 3


# ── export ────────────────────────────────────────────────────────────────────


def test_prometheus_export_writes_gauge_and_counter_samples(registry: m.MetricsRegistry) -> None:
    gauge = registry.create_gauge(_name("exp_gauge"), "a gauge", labels=["symbol"])
    gauge.set(7.0, {"symbol": "XAU"})
    counter = registry.create_counter(_name("exp_counter"), "a counter")
    counter.inc(3.0)
    text = registry.export_prometheus()
    assert f'{gauge.name}{{symbol="XAU"}} 7.0' in text
    assert f"{counter.name}{{}} 3.0" in text
    assert f"# TYPE {gauge.name} " in text


def test_prometheus_export_writes_histogram_buckets_sum_and_count(registry: m.MetricsRegistry) -> None:
    hist = registry.create_histogram(_name("exp_hist"), "a histogram", labels=["op"], buckets=[1.0, 10.0])
    hist.observe(0.5, {"op": "fill"})
    hist.observe(4.0, {"op": "fill"})
    text = registry.export_prometheus()
    assert f'{hist.name}_bucket{{op="fill",le="1.0"}} 1' in text
    assert f'{hist.name}_bucket{{op="fill",le="10.0"}} 2' in text
    assert f'{hist.name}_sum{{op="fill"}} 4.5' in text
    assert f'{hist.name}_count{{op="fill"}} 2' in text


def test_prometheus_export_of_an_unlabelled_histogram_has_no_label_block(registry: m.MetricsRegistry) -> None:
    hist = registry.create_histogram(_name("exp_plain"), "plain", buckets=[1.0])
    hist.observe(0.2)
    text = registry.export_prometheus()
    assert f'{hist.name}_bucket{{le="1.0"}} 1' in text
    assert f"{hist.name}_count{{}} 1" in text


# ── custom collectors ─────────────────────────────────────────────────────────


def test_a_custom_collector_is_merged_into_all_metrics(registry: m.MetricsRegistry) -> None:
    registry.register_custom_collector(lambda: {"external": {"type": "gauge", "values": {}}})
    snapshot = registry.get_all_metrics()
    assert snapshot["collectors"]["external"] == {"type": "gauge", "values": {}}
    assert snapshot["uptime_seconds"] >= 0


def test_a_failing_custom_collector_is_logged_and_does_not_break_the_snapshot(
    registry: m.MetricsRegistry, caplog: pytest.LogCaptureFixture
) -> None:
    def broken() -> dict:
        raise RuntimeError("probe down")

    registry.register_custom_collector(broken)
    with caplog.at_level("ERROR", logger=m.logger.name):
        snapshot = registry.get_all_metrics()
    assert "collectors" in snapshot
    assert "Custom collector error" in caplog.text


# ── system metrics ────────────────────────────────────────────────────────────


def test_system_metrics_are_read_from_psutil_into_the_gauges(
    registry: m.MetricsRegistry, monkeypatch: pytest.MonkeyPatch
) -> None:
    class _Mem:
        percent = 42.0

    class _Disk:
        free = 8 * 1024**3

    monkeypatch.setattr(m, "PSUTIL_AVAILABLE", True)
    monkeypatch.setattr(
        m,
        "psutil",
        type(
            "P",
            (),
            {
                "cpu_percent": staticmethod(lambda interval: 13.0),
                "virtual_memory": staticmethod(lambda: _Mem()),
                "disk_usage": staticmethod(lambda path: _Disk()),
            },
        ),
        raising=False,
    )
    registry.update_system_metrics()
    assert registry.get_collector("system_cpu_percent").get_value() == 13.0
    assert registry.get_collector("system_memory_percent").get_value() == 42.0
    assert registry.get_collector("system_disk_free_gb").get_value() == pytest.approx(8.0)


def test_a_psutil_failure_is_logged_not_raised(
    registry: m.MetricsRegistry, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def boom(interval: float) -> float:
        raise OSError("no sensor")

    monkeypatch.setattr(m, "PSUTIL_AVAILABLE", True)
    monkeypatch.setattr(m, "psutil", type("P", (), {"cpu_percent": staticmethod(boom)}), raising=False)
    with caplog.at_level("ERROR", logger=m.logger.name):
        registry.update_system_metrics()
    assert "Error updating system metrics" in caplog.text


def test_without_psutil_system_metrics_are_skipped(
    registry: m.MetricsRegistry, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(m, "PSUTIL_AVAILABLE", False)
    registry.update_system_metrics()  # must return quietly


# ── background collection ─────────────────────────────────────────────────────


async def test_start_collection_samples_system_metrics_until_cancelled(
    registry: m.MetricsRegistry, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[int] = []
    monkeypatch.setattr(registry, "update_system_metrics", lambda: calls.append(1))
    registry.start_collection(interval=0.001)
    await asyncio.sleep(0.02)
    assert len(calls) >= 2
    for task in asyncio.all_tasks():
        if task is not asyncio.current_task():
            task.cancel()


def test_clear_empties_every_registered_collector(registry: m.MetricsRegistry) -> None:
    g = registry.create_gauge(_name("cleared"), "desc")
    g.set(5.0)
    registry.clear()
    assert g.get_value() == 0.0


# ── module-level helpers ──────────────────────────────────────────────────────


def test_update_gauge_sets_a_registered_gauge_and_ignores_other_kinds(registry: m.MetricsRegistry) -> None:
    name = _name("helper_gauge")
    registry.create_gauge(name, "desc")
    m.update_gauge(name, 3.0)
    assert registry.get_collector(name).get_value() == 3.0
    counter_name = _name("helper_counter")
    registry.create_counter(counter_name, "desc")
    m.update_gauge(counter_name, 99.0)  # not a gauge: silently ignored
    assert registry.get_collector(counter_name).get_value() == 0.0
