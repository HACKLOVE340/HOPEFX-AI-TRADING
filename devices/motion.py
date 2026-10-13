# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""devices/motion.py — the workflows the owner wants that no proof supports.

The owner asked for a car to be brought home from a distance. The honest answer
is not "not implemented yet" and not a dispatcher that sends coordinates and
declares success. It is a named capability, in a known-unsupported state, with
the dependency that is actually missing written down — so the request is
*answered*, precisely, every time it is made.

The refusal rests on documented limits rather than an opinion, checked
2026-10-13:

* Tesla's Summon is **supervised**: the operator keeps the vehicle in view and
  stays ready to stop it, with an operating range on the order of 65–85 m.
* Actually Smart Summon is **disabled on public roads** and is intended only for
  parking lots and driveways on private property.
* A destination command sends a destination. It does not provide perception,
  planning, control or permission — and Tesla's own manual says the vehicle
  cannot detect everything.

None of that is a defect in Tesla's product; it is the limit of what a remote
command is. So this module's job is to keep *routing* and *driving* apart, and to
say which one the platform can do.

The same rule is applied to every other vendor: a future provider must prove an
authorized autonomous service, in territory it is allowed to operate, for an
eligible vehicle, with a responsible controller and an incident-recovery path —
independently, before anything here calls it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .manifest import AspirationalWorkflow, Authority, CommandSpec, ParamSpec

TESLA_SUMMON_MANUAL = (
    "https://www.tesla.com/ownersmanual/models/en_us/GUID-7D207174-88CD-4795-8265-9162A72AA578.html"
)
TESLA_FLEET_COMMANDS = "https://developer.tesla.com/docs/fleet-api/endpoints/vehicle-commands"


#: The command a vehicle integration *can* legitimately offer. It routes a
#: destination. Its name says so, because a name is the first place an
#: overclaim happens.
VEHICLE_SEND_DESTINATION = CommandSpec(
    name="send_destination",
    authority=Authority.CONTROL,
    parameters=(
        ParamSpec("latitude", "float", minimum=-90.0, maximum=90.0, description="destination latitude"),
        ParamSpec("longitude", "float", minimum=-180.0, maximum=180.0, description="destination longitude"),
        ParamSpec("label", "str", required=False, description="human label shown on the vehicle screen"),
    ),
    deadline_ms=60_000,
    requires_observation_to_complete=True,
    reversible=True,
    description=(
        "Routes a destination to the vehicle's navigation. It does not drive the vehicle and does not "
        "confirm that a vehicle reached the destination."
    ),
)

VEHICLE_MONITORING_READS = (
    "battery_level_pct",
    "odometer_km",
    "charging_state",
    "climate_setpoint_c",
    "location_fix",
    "vehicle_state",
)


def vehicle_retrieval_workflow() -> AspirationalWorkflow:
    """The owner's longest-distance request, recorded exactly as unsupported."""
    return AspirationalWorkflow(
        workflow_id="transport.vehicle_retrieval_from_distance",
        title="Bring the vehicle to the user, unattended, from far away",
        requested_outcome=(
            "The owner asks the platform to have the car return to them from a distant location without a "
            "driver in it."
        ),
        blocking_dependencies=(
            "an authorized autonomous-driving service with a real operating territory",
            "vehicle eligibility for that service, verified per vehicle and region",
            "a responsible controller accountable for the trip",
            "perception, planning and control supplied by the vehicle — not by this platform",
            "an incident-recovery path for a vehicle that stops mid-route",
        ),
        would_require=(
            "a transport provider integration that proves the above independently, per region",
            "an operating envelope published by that provider, not derived here",
            "a stop mechanism whose authority is device-local",
            "regulatory permission for driverless operation on the roads involved",
        ),
        sources=(TESLA_SUMMON_MANUAL, TESLA_FLEET_COMMANDS),
        notes=(
            "Tesla's Summon is supervised, line-of-sight, on the order of 65-85 m, and Actually Smart Summon "
            "is disabled on public roads. Connectivity plus a destination is not autonomous retrieval. "
            "This state does not change until an authorized service exists and is proven per region."
        ),
    )


def default_aspirations() -> list[AspirationalWorkflow]:
    """Every workflow the owner wants that this platform must refuse *specifically*."""
    return [
        vehicle_retrieval_workflow(),
        AspirationalWorkflow(
            workflow_id="motion.unsupervised_robot_task",
            title="Run a robot or drone task with nobody watching",
            requested_outcome="A robot or drone completes a task at a distance with no accountable operator present.",
            blocking_dependencies=(
                "a validated device-local controller",
                "a tested stop mechanism",
                "an operating envelope enforced on the device",
                "a supervision policy stating what is allowed unattended",
            ),
            would_require=(
                "simulation evidence and bounded physical tests with an accountable operator first",
                "a capability registry entry per device, per firmware",
            ),
            sources=("spec DEV-014, DEV-015",),
            notes="Bounded, supervised operation may be proven first; unattended operation is a separate claim.",
        ),
        AspirationalWorkflow(
            workflow_id="perception.live_satellite_surveillance",
            title="Use satellite imagery as live awareness of what is nearby",
            requested_outcome="Watch a location in real time through satellite imagery and detect vehicles or people.",
            blocking_dependencies=(
                "a tasking contract with an imagery provider (this platform cannot point a satellite)",
                "imagery resolution and cadence sufficient for the claim being made",
                "a delivery path whose latency is stated, not assumed",
            ),
            would_require=(
                "provider tasking, not a browse endpoint; acquisition windows are provider-controlled",
                "cloud, resolution and no-data states displayed alongside every image",
            ),
            sources=(
                "https://documentation.dataspace.copernicus.eu/Applications/Browser.html",
                "spec GEO-007",
            ),
            notes=(
                "Public imagery archives are historical. Real-time local awareness requires device-local "
                "sensors and an appropriate controller."
            ),
        ),
        AspirationalWorkflow(
            workflow_id="access.unattended_property_access",
            title="Let a courier in while nobody is home",
            requested_outcome="Open a lock or garage door for a third party without an owner present.",
            blocking_dependencies=(
                "a grant scoped to the visitor, the door and a time window",
                "an audit trail tying the open event to the visitor's identity",
                "a rule for what happens if the door cannot be confirmed closed",
            ),
            would_require=(
                "sensitive authority granted separately from household control",
                "an observation that the door closed, not an acknowledgement that it was told to",
            ),
            sources=("spec DEV-011, DEV-009",),
            notes="The framework supports this shape; no lock adapter is certified, so it is not offered.",
        ),
    ]


def refusal_for(workflow_id: str, workflow: AspirationalWorkflow | None = None) -> dict[str, Any]:
    """The answer to "why can't you just do it?" — with the missing pieces named."""
    wf = workflow or vehicle_retrieval_workflow()
    return {
        "requested": workflow_id,
        "state": "unsupported",
        "title": wf.title,
        "blocking_dependencies": list(wf.blocking_dependencies),
        "would_require": list(wf.would_require),
        "sources": list(wf.sources),
        "notes": wf.notes,
        "statement": (
            "This platform will not claim this outcome. Sending a destination or an acknowledgement is not "
            "delivering the outcome, and a refusal that names the missing dependency is more useful than a "
            "button that appears to work."
        ),
    }


@dataclass(frozen=True)
class MotionEnvelope:
    """The bounds a motion command must be constrained to, when one is ever allowed."""

    device_id: str
    max_speed_mps: float
    max_distance_m: float
    require_line_of_sight: bool
    supervised_by: str
    stop_authority: str = "device-local watchdog"

    def check(self, *, speed_mps: float | None, distance_m: float | None) -> tuple[bool, str]:
        if speed_mps is not None and speed_mps > self.max_speed_mps:
            return False, f"requested {speed_mps} m/s exceeds the envelope's {self.max_speed_mps} m/s"
        if distance_m is not None and distance_m > self.max_distance_m:
            return False, f"requested {distance_m} m exceeds the envelope's {self.max_distance_m} m"
        if self.require_line_of_sight and not self.supervised_by.strip():
            return False, "the envelope requires line-of-sight supervision and none is named"
        return True, "inside the envelope"
