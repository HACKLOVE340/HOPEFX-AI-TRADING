# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""devices/telemetry.py — readings that keep their provenance, or say they have none.

The rule this module exists to enforce is the same one the rest of the platform
uses: **an unmeasured value is absent, never zero.** A battery level the device
did not report is not 0 %; a sensor that stopped answering is not 0 °C; a
position fix that was refused is not (0, 0). Each of those would look like a real
observation to a chart and to an operator, and each would be a lie with a
plausible shape.

Four things travel with every reading, because a value without them is
unactionable: the **unit**, the **source**, the time the device **observed** it,
and the time this process **received** it. The gap between the last two is where
staleness lives, and staleness is computed here rather than guessed at the edge.

Reordering and replay are expected, not exceptional: an edge gateway buffers
while offline, then delivers a burst. A reading older than the newest one already
held for that metric is recorded as *superseded* rather than overwriting it, and
an exact duplicate (same device, metric and observation time) is folded into one.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Iterable


class Freshness(str, Enum):
    """How much weight a reading can carry right now."""

    FRESH = "fresh"
    STALE = "stale"
    UNMEASURED = "unmeasured"  # nothing was ever reported
    IMPLAUSIBLE_CLOCK = "implausible_clock"  # observed in the future, relative to this process


class Delivery(str, Enum):
    """What happened to this reading on the way in."""

    ACCEPTED = "accepted"
    SUPERSEDED = "superseded"  # older than the newest held value
    DUPLICATE = "duplicate"  # same metric and observation time as one already held
    REJECTED = "rejected"  # unusable: no observation time, or a value the unit cannot hold


@dataclass(frozen=True)
class Reading:
    """One observation, as the device reported it.

    ``value`` is ``None`` when the device did not report a value — which is
    different from a device reporting zero, and is why this is not defaulted.
    """

    device_id: str
    metric: str
    value: Any = None
    unit: str | None = None
    observed_at: datetime | None = None
    received_at: datetime | None = None
    source: str = ""
    quality: str = "reported"  # "reported" | "derived" | "estimated"
    notes: str = ""

    @property
    def measured(self) -> bool:
        return self.value is not None and self.observed_at is not None


@dataclass(frozen=True)
class Measurement:
    """A reading plus the freshness arithmetic, as it will be displayed."""

    device_id: str
    metric: str
    value: Any
    unit: str | None
    observed_at: datetime | None
    received_at: datetime | None
    source: str
    quality: str
    delivery: Delivery
    freshness: Freshness
    age_seconds: int | None
    note: str

    @property
    def measured(self) -> bool:
        return self.value is not None and self.observed_at is not None

    def as_dict(self) -> dict[str, Any]:
        """Serialise so that 'not measured' can never be read as zero.

        ``value`` and ``unit`` stay ``None``; the state says ``unmeasured``. A
        consumer that charts this must branch on the state, because there is no
        number to plot.
        """
        return {
            "device_id": self.device_id,
            "metric": self.metric,
            "value": self.value,
            "unit": self.unit,
            "state": "measured" if self.measured else "unmeasured",
            "freshness": self.freshness.value,
            "observed_at": self.observed_at.isoformat() if self.observed_at else None,
            "received_at": self.received_at.isoformat() if self.received_at else None,
            "age_seconds": self.age_seconds,
            "source": self.source,
            "quality": self.quality,
            "delivery": self.delivery.value,
            "note": self.note,
        }


def _age(observed_at: datetime | None, now: datetime) -> int | None:
    if observed_at is None:
        return None
    return int((now - observed_at).total_seconds())


def evaluate(
    reading: Reading,
    *,
    now: datetime | None = None,
    stale_after: timedelta = timedelta(minutes=5),
    delivery: Delivery = Delivery.ACCEPTED,
) -> Measurement:
    """Turn a reading into a display fact, naming every way it can be weak."""
    now = now or datetime.now(timezone.utc)

    if reading.observed_at is None:
        return Measurement(
            reading.device_id,
            reading.metric,
            None,
            reading.unit,
            None,
            reading.received_at,
            reading.source,
            reading.quality,
            Delivery.REJECTED,
            Freshness.UNMEASURED,
            None,
            "the device reported no observation time, so this cannot be dated or trusted",
        )

    age = _age(reading.observed_at, now)
    if age is not None and age < 0:
        return Measurement(
            reading.device_id,
            reading.metric,
            reading.value,
            reading.unit,
            reading.observed_at,
            reading.received_at,
            reading.source,
            reading.quality,
            delivery,
            Freshness.IMPLAUSIBLE_CLOCK,
            age,
            f"the observation is dated {abs(age)} s in the future; treat the device clock as suspect",
        )

    if reading.value is None:
        return Measurement(
            reading.device_id,
            reading.metric,
            None,
            reading.unit,
            reading.observed_at,
            reading.received_at,
            reading.source,
            reading.quality,
            delivery,
            Freshness.UNMEASURED,
            age,
            "the device responded but reported no value for this metric",
        )

    freshness = Freshness.STALE if (age or 0) > stale_after.total_seconds() else Freshness.FRESH
    note = (
        f"observed {age} s ago"
        if freshness is Freshness.FRESH
        else f"last observed {age} s ago, beyond the {int(stale_after.total_seconds())} s staleness window"
    )
    if delivery is Delivery.SUPERSEDED:
        note = f"{note}; a newer value is already held for this metric"
    return Measurement(
        reading.device_id,
        reading.metric,
        reading.value,
        reading.unit,
        reading.observed_at,
        reading.received_at,
        reading.source,
        reading.quality,
        delivery,
        freshness,
        age,
        note,
    )


@dataclass
class TelemetryStore:
    """Newest-wins per (device, metric), keeping provenance and refusing to invent values."""

    stale_after: timedelta = timedelta(minutes=5)
    # (device_id, metric) -> Reading accepted as newest
    newest: dict[tuple[str, str], Reading] = field(default_factory=dict)
    history: dict[tuple[str, str], list[Reading]] = field(default_factory=dict)
    counters: dict[str, int] = field(default_factory=dict)
    max_history: int = 200

    def ingest(self, reading: Reading, *, now: datetime | None = None) -> Measurement:
        """Accept, supersede or reject a reading, and say which it was."""
        now = now or datetime.now(timezone.utc)
        key = (reading.device_id, reading.metric)
        self.counters[f"received:{reading.metric}"] = self.counters.get(f"received:{reading.metric}", 0) + 1

        if reading.observed_at is None:
            self.counters["rejected:undated"] = self.counters.get("rejected:undated", 0) + 1
            return evaluate(reading, now=now, stale_after=self.stale_after, delivery=Delivery.REJECTED)

        held = self.newest.get(key)
        if held is not None and held.observed_at is not None:
            if held.observed_at == reading.observed_at:
                self.counters["duplicate"] = self.counters.get("duplicate", 0) + 1
                return evaluate(held, now=now, stale_after=self.stale_after, delivery=Delivery.DUPLICATE)
            if held.observed_at > reading.observed_at:
                self.counters["superseded"] = self.counters.get("superseded", 0) + 1
                self._remember(key, reading)
                return evaluate(reading, now=now, stale_after=self.stale_after, delivery=Delivery.SUPERSEDED)

        self.newest[key] = reading
        self._remember(key, reading)
        self.counters["accepted"] = self.counters.get("accepted", 0) + 1
        return evaluate(reading, now=now, stale_after=self.stale_after, delivery=Delivery.ACCEPTED)

    def _remember(self, key: tuple[str, str], reading: Reading) -> None:
        bucket = self.history.setdefault(key, [])
        bucket.append(reading)
        if len(bucket) > self.max_history:
            del bucket[: len(bucket) - self.max_history]

    def snapshot(self, device_id: str, metrics: Iterable[str], *, now: datetime | None = None) -> list[dict[str, Any]]:
        """One row per requested metric — including the ones with nothing in them."""
        now = now or datetime.now(timezone.utc)
        rows: list[dict[str, Any]] = []
        for metric in metrics:
            reading = self.newest.get((device_id, metric))
            if reading is None:
                rows.append(
                    Measurement(
                        device_id,
                        metric,
                        None,
                        None,
                        None,
                        None,
                        "no reading received",
                        "none",
                        Delivery.ACCEPTED,
                        Freshness.UNMEASURED,
                        None,
                        "this device has never reported this metric; there is no value to show",
                    ).as_dict()
                )
                continue
            rows.append(evaluate(reading, now=now, stale_after=self.stale_after).as_dict())
        return rows

    def counters_as_dict(self) -> dict[str, int]:
        return dict(sorted(self.counters.items()))
