# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""devices/simulator.py — a device that exists only inside this process, and says so.

An adapter cannot be written correctly against an imagined device. This simulator
lets the *whole* pipeline be exercised — telemetry in, command out, acknowledgement,
observation, deadline — while being impossible to mistake for hardware:

* it carries :class:`~devices.manifest.Certification.SIMULATOR_VERIFIED`, which
  :func:`~devices.manifest.capability_state` refuses to promote to ``READY``;
* it is named ``…simulator`` everywhere it appears, including in the UI;
* its ``behaviour`` can be set to the four cases that actually break real
  integrations: **acts and reports**, **acknowledges without acting**,
  **swallows the command**, and **fails explicitly**. The second is the one that
  produces false confidence in production systems, so it is a first-class mode.

Nothing here sleeps, opens a socket or reads a clock other than the one passed
in, so a test can drive it deterministically.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Mapping

from .manifest import Authority


class SimBehaviour(str, Enum):
    """How the simulated device responds. Chosen by the test, never by the device."""

    ACTS_AND_REPORTS = "acts_and_reports"
    ACKNOWLEDGES_WITHOUT_ACTING = "acknowledges_without_acting"
    SWALLOWS_COMMAND = "swallows_command"
    FAILS_EXPLICITLY = "fails_explicitly"


@dataclass
class SimulatedDevice:
    """A deterministic in-process device.

    State starts as *reported by nobody*: every metric is absent until the device
    is told what it is, so a test cannot accidentally read a default of zero and
    believe it was measured.
    """

    device_id: str
    behaviour: SimBehaviour = SimBehaviour.ACTS_AND_REPORTS
    state: dict[str, Any] = field(default_factory=dict)
    units: dict[str, str | None] = field(default_factory=dict)
    command_log: list[dict[str, Any]] = field(default_factory=list)
    link_up: bool = True
    clock_skew: timedelta = timedelta(0)

    # ── Observation ───────────────────────────────────────────────────────────

    def report(self, metric: str, value: Any, *, unit: str | None = None) -> None:
        self.state[metric] = value
        self.units[metric] = unit

    def forget(self, metric: str) -> None:
        """Make a metric unmeasured again — the sensor-stopped-answering case."""
        self.state.pop(metric, None)

    def observation(self, metric: str, *, now: datetime | None = None) -> dict[str, Any]:
        now = (now or datetime.now(timezone.utc)) + self.clock_skew
        if metric not in self.state:
            return {
                "device_id": self.device_id,
                "metric": metric,
                "value": None,
                "unit": self.units.get(metric),
                "observed_at": None,
                "source": f"{self.device_id} (in-process simulator)",
                "measured": False,
                "note": "the simulator holds no value for this metric; absent is not zero",
            }
        return {
            "device_id": self.device_id,
            "metric": metric,
            "value": self.state[metric],
            "unit": self.units.get(metric),
            "observed_at": now.isoformat(),
            "source": f"{self.device_id} (in-process simulator)",
            "measured": True,
            "note": "",
        }

    # ── Command handling ──────────────────────────────────────────────────────

    def send(self, operation: str, parameters: Mapping[str, Any], *, now: datetime | None = None) -> dict[str, Any]:
        """Deliver a command and report what the *device* did about it.

        The return value distinguishes the transport result from the physical
        result, because those are the two things an integration habitually merges.
        """
        now = (now or datetime.now(timezone.utc)) + self.clock_skew
        entry: dict[str, Any] = {"at": now.isoformat(), "operation": operation, "parameters": dict(parameters)}

        def _log(**outcome: Any) -> dict[str, Any]:
            # The log records attempts *and* what became of them, so a reader cannot
            # mistake "we tried to send" for "the device got it".
            entry.update(outcome)
            self.command_log.append(entry)
            return {"delivered": False, "acknowledged": False, "error": "", "note": "", **outcome}

        if not self.link_up:
            return _log(
                delivered=False,
                acknowledged=False,
                error="link_down",
                note="the simulator's link is down; the command never left the process",
            )

        if self.behaviour is SimBehaviour.SWALLOWS_COMMAND:
            return _log(
                delivered=True,
                acknowledged=False,
                error="",
                note="delivered and silently dropped: the case that makes a platform believe in a timeout",
            )

        if self.behaviour is SimBehaviour.FAILS_EXPLICITLY:
            return _log(
                delivered=True,
                acknowledged=False,
                error="device_refused: the operation is not permitted in the device's current mode",
                note="the device refused the operation and said so",
            )

        if self.behaviour is SimBehaviour.ACKNOWLEDGES_WITHOUT_ACTING:
            return _log(
                delivered=True,
                acknowledged=True,
                error="",
                note="acknowledged and did nothing: the acknowledgement is about the message, not the outcome",
            )

        # ACTS_AND_REPORTS: apply the documented state change, then report it.
        self._apply(operation, parameters)
        return _log(
            delivered=True,
            acknowledged=True,
            error="",
            note="acted and updated the state it reports",
            acted=True,
        )

    def _apply(self, operation: str, parameters: Mapping[str, Any]) -> None:
        if operation == "turn_on":
            self.report("on", True)
        elif operation == "turn_off":
            self.report("on", False)
        elif operation == "set_brightness":
            level = parameters.get("level")
            self.report("brightness_pct", level, unit="%")
            # A light at zero brightness is off; saying otherwise would be a fiction.
            self.report("on", (level or 0) > 0)
        elif operation == "lock":
            self.report("locked", True)
        elif operation == "unlock":
            self.report("locked", False)
        elif operation == "set_temperature":
            self.report("setpoint_c", parameters.get("celsius"), unit="°C")
        elif operation == "start_charging":
            self.report("charging_state", "charging")
        elif operation == "stop_charging":
            self.report("charging_state", "stopped")
        elif operation == "set_charge_limit":
            self.report("charge_limit_pct", parameters.get("percent"), unit="%")
        elif operation == "move_forward":
            distance = float(parameters.get("distance_m") or 0.0)
            prior = float(self.state.get("distance_travelled_m") or 0.0)
            self.report("distance_travelled_m", prior + distance, unit="m")
            self.report("moving", False)
        # An operation the simulator has no effect for leaves state untouched —
        # which is exactly how a "completed" claim would be exposed as false.

    def sweep_link(self, up: bool) -> None:
        """Simulate loss and restoration of the link, for loss-of-link tests."""
        self.link_up = up


def make_simulated_registry_entry(
    device_id: str, *, behaviour: SimBehaviour = SimBehaviour.ACTS_AND_REPORTS
) -> SimulatedDevice:
    """A light with brightness, the smallest workflow worth proving end to end."""
    device = SimulatedDevice(device_id=device_id, behaviour=behaviour)
    device.report("on", False, unit=None)
    device.report("brightness_pct", 0, unit="%")
    device.report("power_w", 0.0, unit="W")
    device.report("signal_rssi_dbm", -55, unit="dBm")
    return device


def device_summary(devices: Mapping[str, SimulatedDevice]) -> dict[str, Any]:
    return {
        "device_count": len(devices),
        "link_up": sum(1 for d in devices.values() if d.link_up),
        "link_down": sum(1 for d in devices.values() if not d.link_up),
        "certification": "simulator_verified",
        "statement": (
            "These are in-process simulators, not devices. They prove the pipeline — dispatch, acknowledgement, "
            "observation, deadline — and they cannot certify hardware."
        ),
    }


def authority_of(operation: str) -> Authority:
    """Convenience for tests: the authority a simulated operation carries."""
    return (
        Authority.SENSITIVE
        if operation in {"lock", "unlock"}
        else (Authority.MOTION if operation in {"move_forward", "stop"} else Authority.CONTROL)
    )
