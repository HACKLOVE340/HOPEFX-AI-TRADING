"""A CPU percentage without its window is a number, not a measurement.

`cpu()` used to be `psutil.cpu_percent(interval=0.1)`: one sample of the whole
machine taken over a tenth of a second, handed to a council rule that compares it
to a 90% ceiling. A single GC pause or a compile pinning every core for that
tenth of a second reads exactly like a machine that is genuinely at 95%, so the
panel produced "above ceiling" concerns that were gone before an operator could
look at them — and, in the other direction, a machine that sat at 89% for six
minutes produced no warning at all because the sample landed between two spikes.

The fix is not a longer block: it is saying what the number is. `cpu()` now takes
several samples, reports the median as the value, and carries the window, the
peak and the core count alongside it. The council then compares the sustained
figure to the ceiling and names a spike that did not persist instead of turning
it into a concern.
"""

from __future__ import annotations

import pytest


class _FakePsutil:
    """Scripted `cpu_percent`, so the median is checkable without waiting on a real machine."""

    def __init__(self, samples, cores=8):
        self.samples = list(samples)
        self.cores = cores
        self.calls: list[float | None] = []

    def cpu_percent(self, interval=None):
        self.calls.append(interval)
        if interval is None:
            return 0.0  # psutil's priming call
        return self.samples.pop(0)

    def cpu_count(self, logical=True):
        return self.cores


@pytest.fixture()
def fake(monkeypatch):
    from ai.telemetry import host

    psutil = _FakePsutil([10.0, 90.0, 20.0])

    def _install(samples=None, cores=8):
        psutil.__init__(samples if samples is not None else [10.0, 90.0, 20.0], cores)
        monkeypatch.setattr(host, "_psutil", lambda: psutil)
        return psutil

    yield _install


# ── the reading itself ───────────────────────────────────────────────────────


def test_cpu_primes_before_sampling(fake):
    """Without the priming call psutil reports the average since boot, not the window."""
    from ai.telemetry import host

    psutil = fake()
    host.cpu()
    assert psutil.calls[0] is None, "the first call must be interval=None"
    assert psutil.calls[1:] == [host._CPU_WINDOW_S] * host._CPU_SAMPLES


def test_cpu_reports_the_median_of_its_samples(fake):
    from ai.telemetry import host

    fake([10.0, 90.0, 20.0])
    reading = host.cpu()
    assert reading.value == 20.0


def test_cpu_carries_the_window_the_peak_and_the_cores(fake):
    from ai.telemetry import host

    fake([10.0, 90.0, 20.0], cores=8)
    ctx = host.cpu().context
    assert ctx["samples"] == 3
    assert ctx["window_s"] == pytest.approx(0.2)
    assert ctx["peak"] == 90.0
    assert ctx["cores"] == 8
    assert ctx["samples_all"] == [10.0, 20.0, 90.0]


def test_the_context_survives_serialisation(fake):
    from ai.telemetry import host

    fake()
    blob = host.cpu().as_dict()
    assert blob["context"]["peak"] == 90.0
    assert blob["value"] == 20.0


def test_a_probe_that_raises_is_still_absent_with_a_reason(monkeypatch):
    from ai.telemetry import host

    class _Broken:
        def cpu_percent(self, interval=None):
            raise OSError("/proc is not mounted")

    monkeypatch.setattr(host, "_psutil", lambda: _Broken())
    reading = host.cpu()
    assert reading.measured is False
    assert "OSError" in reading.reason


def test_a_missing_core_count_does_not_lose_the_reading(fake):
    from ai.telemetry import host

    class _NoCores(_FakePsutil):
        def cpu_count(self, logical=True):
            raise NotImplementedError

    psutil = _NoCores([5.0, 5.0, 5.0])
    import ai.telemetry.host as host_module

    original = host_module._psutil
    try:
        host_module._psutil = lambda: psutil
        reading = host.cpu()
    finally:
        host_module._psutil = original
    assert reading.measured is True
    assert reading.value == 5.0
    assert reading.context["cores"] is None


# ── what the council says about it ───────────────────────────────────────────


def _host(cpu_value, peak, cores=8):
    from ai.council.session import interpret

    return interpret(
        "system_ops",
        "host_resources",
        {
            "available": True,
            "readings": {
                "cpu": {
                    "measured": True,
                    "value": cpu_value,
                    "context": {"samples": 3, "window_s": 0.2, "peak": peak, "cores": cores},
                },
                "memory": {"measured": True, "value": 40.0},
            },
            "unmeasured": {},
        },
    )


def test_the_council_says_the_window_the_number_came_from():
    r = _host(4.0, 9.0)
    assert "median of 3 × 0.2s samples" in r.summary
    assert "peak 9.0%" in r.summary
    assert "8 cores" in r.summary


def test_a_spike_that_did_not_persist_is_named_but_is_not_a_concern():
    """The false alarm this fixes: one 100 ms spike used to read as above ceiling."""
    r = _host(30.0, 97.0)
    assert (r.stance, r.severity) == ("clear", "info")
    assert "cpu peaked at 97.0%" in r.summary
    assert "not sustained" in r.summary


def test_a_sustained_reading_above_the_ceiling_is_still_a_concern():
    r = _host(95.0, 99.0)
    assert (r.stance, r.severity) == ("concern", "warning")
    assert "above ceiling" in r.summary
    assert "cpu 95.0%" in r.summary


def test_a_reading_without_context_still_reads():
    from ai.council.session import interpret

    r = interpret(
        "system_ops",
        "host_resources",
        {
            "available": True,
            "readings": {"memory": {"measured": True, "value": 40.0}},
            "unmeasured": {},
        },
    )
    assert (r.stance, r.severity) == ("clear", "info")
    assert "memory 40.0%" in r.summary
