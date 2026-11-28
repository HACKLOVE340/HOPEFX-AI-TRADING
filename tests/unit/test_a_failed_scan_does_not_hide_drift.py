"""A failed self-healer scan must not move the cutoff past what it missed.

`core/self_healer.py` had 0% statement coverage. It is the compatibility shim
Celery's periodic integrity scan runs through, and it filters drift events with a
watermark: events older than `_last_celery_scan_ts` are not reported, because they
were reported last time.

Measured 2026-11-14, the watermark advanced **unconditionally**:

    scan() -> {"actions_taken": []}
    watermark advanced to: 2026-11-18T16:17:25

even though the scan had raised, because `_scan_wrapper` swallowed every exception
and returned an empty action list. Two consequences, both silent:

1. **A broken healer looked exactly like a quiet one.** Both returned
   `{"actions_taken": []}`. Nothing above this could tell "I checked and there was
   no drift" from "I could not check".
2. **The outage window was permanently skipped.** The watermark moved to *now*
   despite nothing having been examined, so drift that occurred while the integrity
   store was unreachable was filtered out of every subsequent scan as "older than
   the watermark". Measured: an event timestamped before the failed scan was still
   not reported after the healer recovered.

The fix: a failed scan reports `scan_failed: True` and leaves the watermark alone,
so the next successful scan still sees the window it missed.

`--id SELF-HEALER-FAILED-SCAN-SKIPS-DRIFT`
"""

from __future__ import annotations

import asyncio

import pytest

from core.self_healer import _SelfHealerProxy


class _Healer:
    """The minimum surface `_scan_wrapper` touches."""

    def __init__(self, *, failing: bool = True, events: list[dict] | None = None) -> None:
        self.failing = failing
        self._drift_events = events or []

    async def _scan_integrity(self) -> None:
        if self.failing:
            raise RuntimeError("integrity store unreachable")


def _proxy(healer: _Healer) -> _SelfHealerProxy:
    return _SelfHealerProxy(healer)  # type: ignore[arg-type]


def _run(coro):
    return asyncio.run(coro)


def test_a_failed_scan_does_not_advance_the_watermark():
    """The finding: the cutoff must stay put when nothing was examined."""
    healer = _Healer(failing=True)
    result = _run(_proxy(healer).scan())

    assert result["scan_failed"] is True
    assert "unreachable" in result["error"]
    assert not hasattr(healer, "_last_celery_scan_ts"), (
        "a scan that raised still advanced the watermark, so the window it could not "
        "examine is now permanently excluded"
    )


def test_a_failed_scan_is_distinguishable_from_a_quiet_one():
    """Both used to return {"actions_taken": []}; that is the invisible failure."""

    quiet = _run(_proxy(_Healer(failing=False, events=[])).scan())
    broken = _run(_proxy(_Healer(failing=True)).scan())

    assert quiet["actions_taken"] == []
    assert quiet["scan_failed"] is False
    assert broken["scan_failed"] is True
    assert quiet != broken, "a broken healer is still indistinguishable from a quiet one"


def test_drift_during_an_outage_is_reported_after_recovery():
    """The consequence that makes this worth fixing.

    Timeline: scan fails (watermark must not move), then the store is reachable
    again and contains an event that occurred during the outage. It must be
    reported. Before the fix the watermark had already jumped past it.
    """
    healer = _Healer(failing=True)
    proxy = _proxy(healer)

    first = _run(proxy.scan())
    assert first["scan_failed"] is True

    # Recovery, with drift that happened while the healer was blind.
    healer.failing = False
    healer._drift_events = [{"path": "risk/limits.py", "type": "modified", "ts": "2020-01-01T00:00:00+00:00"}]

    after = _run(proxy.scan())
    assert after["scan_failed"] is False
    assert after["actions_taken"], "drift that occurred during the outage was lost"
    assert after["actions_taken"][0]["path"] == "risk/limits.py"


def test_a_successful_scan_advances_the_watermark():
    """The control: the watermark still works, or every event is re-reported forever."""
    # An event well in the PAST, so it is older than the watermark set by the first
    # scan and must not be reported a second time. (A future timestamp is always
    # newer than the watermark and would be re-reported — my first version of this
    # test used 2030 and failed against correct code.)
    healer = _Healer(failing=False, events=[{"path": "a.py", "type": "modified", "ts": "2001-01-01T00:00:00+00:00"}])
    proxy = _proxy(healer)

    first = _run(proxy.scan())
    assert first["scan_failed"] is False
    assert len(first["actions_taken"]) == 1
    assert hasattr(healer, "_last_celery_scan_ts"), "a successful scan must set the watermark"

    # The same event, now older than the watermark, is not reported twice.
    second = _run(proxy.scan())
    assert second["actions_taken"] == [], "a successful scan should not re-report old drift"


def test_an_exception_in_the_wrapper_still_leaves_the_watermark_alone():
    """Even an unexpected failure inside the shim must not claim a completed scan."""

    class _Broken(_Healer):
        async def _scan_integrity(self) -> None:
            raise ValueError("shape changed")

    healer = _Broken()
    result = _run(_proxy(healer).scan())
    assert result["scan_failed"] is True
    assert not hasattr(healer, "_last_celery_scan_ts")


def test_the_proxy_still_forwards_unknown_attributes():
    """The fix must not break the shim's pass-through contract."""

    class _WithExtra(_Healer):
        some_attribute = "forwarded"

    proxy = _proxy(_WithExtra(failing=False))
    assert proxy.some_attribute == "forwarded"
