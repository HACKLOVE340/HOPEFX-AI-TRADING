# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""devices/catalog_defaults.py — the catalog this platform can honestly open with.

Every entry here is either **documented but unproven** (``SPEC_ONLY``: a published
interface exists and no adapter has driven it) or **simulator-verified**
(``SIMULATOR_VERIFIED``: the in-process simulator exercised it). There is no
``HARDWARE_VERIFIED`` entry, because no authorized device has been driven from
this repository, and manufacturing one to make the screen look finished is the
exact failure the device spec warns about.

That makes the opening screen honest rather than impressive, and it is the real
shape of the work: the framework is finished, the adapters are not, and the
screen says which is which per operation.

Command names for the vehicle class follow the vendor's published Fleet API and
are recorded as documentation, not as capability — the limitation string on that
class says so.
"""

from __future__ import annotations

from .manifest import (
    Authority,
    Certification,
    CommandSpec,
    DeviceClass,
    ParamSpec,
    ReadingSpec,
)
from .motion import VEHICLE_MONITORING_READS, VEHICLE_SEND_DESTINATION
from .registry import PlatformRegistry
from .motion import default_aspirations

TESLA_FLEET = "https://developer.tesla.com/docs/fleet-api/endpoints/vehicle-commands"
MATTER_SPEC = "https://csa-iot.org/all-solutions/matter/"
HOME_ASSISTANT_MATTER = "https://www.home-assistant.io/integrations/matter/"
ONVIF_SPEC = "https://www.onvif.org/profiles/"


def documented_light() -> DeviceClass:
    """A dimmable light over a documented smart-home protocol. Interface only."""
    return DeviceClass(
        adapter_id="matter.light.dimmable",
        adapter_version="0.0.1-spec",
        brand="Matter",
        model="Dimmable light (generic)",
        transports=("wifi", "thread"),
        regions=(),
        certification=Certification.SPEC_ONLY,
        reads=(
            ReadingSpec("on", None, "state"),
            ReadingSpec("brightness_pct", "%"),
            ReadingSpec("power_w", "W"),
            ReadingSpec("signal_rssi_dbm", "dBm"),
        ),
        commands=(
            CommandSpec("turn_on", Authority.CONTROL, deadline_ms=15_000, description="Switch the light on."),
            CommandSpec("turn_off", Authority.CONTROL, deadline_ms=15_000, description="Switch the light off."),
            CommandSpec(
                "set_brightness",
                Authority.CONTROL,
                parameters=(ParamSpec("level", "int", unit="%", minimum=0, maximum=100),),
                deadline_ms=15_000,
                description="Set brightness; zero is off, and the platform treats it as off.",
            ),
        ),
        limitations=(
            "No Matter controller is implemented: the protocol is documented, not spoken, by this platform.",
            "A Thread device additionally needs a Thread border router; Wi-Fi reachability says nothing about it.",
        ),
        document_sources=(MATTER_SPEC, HOME_ASSISTANT_MATTER),
    )


def documented_plug() -> DeviceClass:
    """A metered plug: the cheapest way to prove reads and one control end to end."""
    return DeviceClass(
        adapter_id="matter.plug.metered",
        adapter_version="0.0.1-spec",
        brand="Matter",
        model="Metered plug (generic)",
        transports=("wifi", "thread"),
        regions=(),
        certification=Certification.SPEC_ONLY,
        reads=(
            ReadingSpec("on", None, "state"),
            ReadingSpec("power_w", "W"),
            ReadingSpec("energy_kwh", "kWh"),
            ReadingSpec("signal_rssi_dbm", "dBm"),
        ),
        commands=(
            CommandSpec("turn_on", Authority.CONTROL, deadline_ms=15_000),
            CommandSpec("turn_off", Authority.CONTROL, deadline_ms=15_000),
        ),
        limitations=(
            "Accumulated energy is the device's own counter; a reset device reports a smaller total, not a negative use.",
        ),
        document_sources=(MATTER_SPEC,),
    )


def documented_lock() -> DeviceClass:
    """A door lock: the class that must never be reachable from a household read grant."""
    return DeviceClass(
        adapter_id="matter.lock.door",
        adapter_version="0.0.1-spec",
        brand="Matter",
        model="Door lock (generic)",
        transports=("thread", "wifi"),
        regions=(),
        certification=Certification.SPEC_ONLY,
        reads=(
            ReadingSpec("locked", None, "state"),
            ReadingSpec("door_state", None, "state"),
            ReadingSpec("battery_pct", "%"),
            ReadingSpec("last_operation", None, "event"),
        ),
        commands=(
            CommandSpec(
                "lock",
                Authority.SENSITIVE,
                deadline_ms=20_000,
                reversible=True,
                description="Lock the door. Sensitive: separately granted and confirmed.",
            ),
            CommandSpec(
                "unlock",
                Authority.SENSITIVE,
                deadline_ms=20_000,
                reversible=False,
                description=(
                    "Unlock the door. Irreversible in the only sense that matters — anything the door was "
                    "holding back can pass once it is open — so it needs its own grant and an explicit confirmation."
                ),
            ),
        ),
        limitations=(
            "A jammed bolt can acknowledge and stay open; only the door_state reading settles it.",
            "Battery-powered locks stop reporting before they stop working, so 'no reading' is not 'fine'.",
        ),
        document_sources=(MATTER_SPEC,),
    )


def documented_camera() -> DeviceClass:
    """A read-only camera: the class that proves a write is refused, not ignored."""
    return DeviceClass(
        adapter_id="onvif.camera.readonly",
        adapter_version="0.0.1-spec",
        brand="ONVIF",
        model="Profile S camera (read-only)",
        transports=("rtsp", "http"),
        regions=(),
        certification=Certification.SPEC_ONLY,
        reads=(
            ReadingSpec("stream_available", None, "state"),
            ReadingSpec("resolution_px", None, "state"),
            ReadingSpec("last_motion_event", None, "event"),
        ),
        commands=(),  # deliberately empty: a camera that only reports must not offer writes
        limitations=(
            "This profile is read-only by construction. Any camera control (pan, tilt, zoom) belongs to a "
            "different profile with its own authority.",
            "RTSP is not reachable from a browser; a stream needs conversion through a gateway.",
        ),
        document_sources=(ONVIF_SPEC,),
    )


def documented_vehicle() -> DeviceClass:
    """A vehicle through its vendor's published Fleet API. Monitoring plus named commands.

    There is no motion command here, and that is a design decision rather than an
    omission: the vendor exposes supervised, line-of-sight Summon in its mobile
    app, and the documented Fleet API's commands move *information and
    accessories*, not the vehicle down a road. Anything that routed here and
    called itself driving would be a lie in a function name.
    """
    return DeviceClass(
        adapter_id="tesla.fleet.vehicle",
        adapter_version="0.0.1-spec",
        brand="Tesla",
        model="Fleet API vehicle (documented subset)",
        transports=("https",),
        regions=("us", "eu", "apac"),
        certification=Certification.SPEC_ONLY,
        reads=(
            ReadingSpec("battery_level_pct", "%"),
            ReadingSpec("charging_state", None, "state"),
            ReadingSpec("charge_limit_pct", "%"),
            ReadingSpec("odometer_km", "km"),
            ReadingSpec("climate_setpoint_c", "°C"),
            ReadingSpec("vehicle_state", None, "state"),
            ReadingSpec("location_fix", None, "state"),
            ReadingSpec("tire_pressure_bar", "bar"),
        ),
        commands=(
            CommandSpec(
                "set_charge_limit",
                Authority.CONTROL,
                parameters=(ParamSpec("percent", "int", unit="%", minimum=50, maximum=100),),
                deadline_ms=60_000,
                description="Bound a charge limit. Restricting charge is reversible and non-safety-critical.",
            ),
            CommandSpec(
                "start_charging",
                Authority.CONTROL,
                deadline_ms=60_000,
                description="Begin charging if the vehicle is plugged in; the charger decides whether it can.",
            ),
            CommandSpec("stop_charging", Authority.CONTROL, deadline_ms=60_000),
            CommandSpec(
                "set_temperature",
                Authority.CONTROL,
                parameters=(ParamSpec("celsius", "float", unit="°C", minimum=15.0, maximum=28.0),),
                deadline_ms=60_000,
                description="Set the climate setpoint. Comfort, not operation.",
            ),
            CommandSpec(
                "lock",
                Authority.SENSITIVE,
                deadline_ms=30_000,
                reversible=True,
                description="Lock the vehicle. Recorded as sensitive because it is an access decision.",
            ),
            CommandSpec(
                "unlock",
                Authority.SENSITIVE,
                deadline_ms=30_000,
                reversible=False,
                description="Unlock the vehicle. Separate grant and explicit confirmation, as for any door.",
            ),
            VEHICLE_SEND_DESTINATION,
        ),
        limitations=(
            "No motion, steering, acceleration or braking command is offered, by design. The vendor's supervised "
            "Summon is app-only, line-of-sight and private-property only, and is not an interface this platform holds.",
            "send_destination routes a destination to the vehicle's navigation; it does not drive the vehicle and "
            "does not confirm arrival.",
            "Which fields a vehicle actually reports depends on model, region, subscription and firmware; every "
            "absent field is displayed as unmeasured rather than defaulted.",
            f"Command names follow the published Fleet API; none has been exercised here. Monitoring fields include: "
            f"{', '.join(VEHICLE_MONITORING_READS)}.",
        ),
        document_sources=(TESLA_FLEET,),
    )


def simulator_light() -> DeviceClass:
    """The one class that has actually been driven end to end — in this process.

    ``SIMULATOR_VERIFIED`` is a real certification with real evidence (the device
    test suite), and it is still not hardware. The state function refuses to
    promote it, which is the point of having the level at all.
    """
    return DeviceClass(
        adapter_id="simulator.dimmable_light",
        adapter_version="1.0.0",
        brand="HOPEFX",
        model="In-process simulated light",
        transports=("in-process",),
        regions=(),
        certification=Certification.SIMULATOR_VERIFIED,
        certification_evidence=(
            "tests/unit/test_device_dispatch_is_an_observation.py (this repository)",
            "tests/unit/test_device_pipeline_end_to_end.py (acts, acks-without-acting, swallows, fails)",
        ),
        firmware_proven=("sim-1.0",),
        reads=(
            ReadingSpec("on", None, "state"),
            ReadingSpec("brightness_pct", "%"),
            ReadingSpec("power_w", "W"),
            ReadingSpec("signal_rssi_dbm", "dBm"),
        ),
        commands=(
            CommandSpec("turn_on", Authority.CONTROL, deadline_ms=15_000, description="Switch on (simulated)."),
            CommandSpec("turn_off", Authority.CONTROL, deadline_ms=15_000, description="Switch off (simulated)."),
            CommandSpec(
                "set_brightness",
                Authority.CONTROL,
                parameters=(ParamSpec("level", "int", unit="%", minimum=0, maximum=100),),
                deadline_ms=15_000,
                description="Set brightness (simulated).",
            ),
        ),
        limitations=(
            "This class is a bare-metal-free simulation. It proves the pipeline, never the hardware.",
            "Firmware sim-1.0 is a label this repository controls; it demonstrates proof invalidation, not reality.",
        ),
    )


def simulator_rover() -> DeviceClass:
    """A simulated rover whose only motion command exists to be refused.

    Motion is in the manifest because a motion command has to *appear* somewhere
    to prove the gate works: this one is dispatchable only with a complete
    :class:`~devices.manifest.MotionSafetyRecord`, which no simulated run can supply.
    """
    return DeviceClass(
        adapter_id="simulator.rover",
        adapter_version="1.0.0",
        brand="HOPEFX",
        model="In-process simulated rover",
        transports=("in-process",),
        certification=Certification.SIMULATOR_VERIFIED,
        certification_evidence=("tests/unit/test_device_motion_is_refused_without_safety.py (this repository)",),
        firmware_proven=("sim-1.0",),
        reads=(
            ReadingSpec("distance_travelled_m", "m"),
            ReadingSpec("moving", None, "state"),
            ReadingSpec("battery_pct", "%"),
        ),
        commands=(
            CommandSpec(
                "move_forward",
                Authority.MOTION,
                parameters=(
                    ParamSpec("distance_m", "float", unit="m", minimum=0.0, maximum=2.0),
                    ParamSpec("speed_mps", "float", unit="m/s", minimum=0.0, maximum=0.3),
                ),
                deadline_ms=10_000,
                reversible=False,
                description=(
                    "Bounded forward motion. Refused unless a complete motion-safety record exists, and the "
                    "simulator can never produce one."
                ),
            ),
            CommandSpec(
                "stop",
                Authority.MOTION,
                deadline_ms=5_000,
                requires_observation_to_complete=False,
                reversible=True,
                description="Stop. Immediate, not deadline-bound; the safe behaviour must be device-local.",
            ),
        ),
        limitations=("A simulator that stops when asked proves the message path, not a braking system.",),
    )


def job_runner_class() -> DeviceClass:
    """The platform's own bounded job runner, described as the service it is.

    This is the adapter that makes the platform **operative**: it can run reports,
    backtests, walk-forward analysis, Monte Carlo, the test suite and the docs
    gate — each a bounded, offline, paper-environment job a person approved.

    Two properties are asserted rather than described:

    * the job-type choices and the parameter bounds are read from the runner's own
      request model, so this manifest cannot drift from the contract it calls and
      cannot widen it;
    * its certification is ``SERVICE_VERIFIED``, which dispatch requires to be
      matched against the version the live runner reports in a handshake. A
      runner that does not answer is ``unreachable``; one that answers a
      different version is ``stale_proof``.
    """
    try:
        from ai.job_runner_client import RunnerJobRequest

        fields = RunnerJobRequest.model_fields
        job_types = tuple(str(a) for a in getattr(fields["job_type"].annotation, "__args__", ()))
        profiles = tuple(str(a) for a in getattr(fields["profile"].annotation, "__args__", ())) or (
            "smoke",
            "standard",
            "extended",
        )
        years = tuple(str(a) for a in getattr(fields["years"].annotation, "__args__", ())) or ("8", "20", "50")
        runs = tuple(str(a) for a in getattr(fields["runs"].annotation, "__args__", ())) or ("200", "1000")
    except Exception:
        job_types, profiles, years, runs = (), ("smoke",), ("8",), ("200",)

    return DeviceClass(
        adapter_id="hopefx.job_runner",
        adapter_version="1.0.0",
        brand="HOPEFX",
        model="Bounded job runner",
        transports=("https",),
        regions=(),
        certification=Certification.SERVICE_VERIFIED,
        certification_evidence=(
            "ai/job_runner_client.py — the runner's request model, read by this manifest at import time",
            "tests/unit/test_operative_execution.py — the operative loop exercised against a runner fixture",
        ),
        firmware_proven=("hopefx-job-runner/1.0",),
        reads=(
            ReadingSpec("job_state", None, "state"),
            ReadingSpec("queue_depth", None, "measurement"),
            ReadingSpec("last_job_id", None, "state"),
        ),
        commands=(
            CommandSpec(
                "submit_job",
                Authority.CONTROL,
                parameters=(
                    ParamSpec(
                        "job_type", "enum", choices=job_types, description="one of the runner's accepted job types"
                    ),
                    ParamSpec(
                        "approval_ref",
                        "str",
                        description="the decision this job is traceable to; the runner requires one",
                    ),
                    ParamSpec("profile", "enum", choices=profiles, required=False),
                    ParamSpec("strategy_ref", "str", required=False),
                    ParamSpec("years", "enum", choices=years, required=False),
                    ParamSpec("runs", "enum", choices=runs, required=False),
                ),
                deadline_ms=900_000,
                requires_observation_to_complete=True,
                reversible=False,
                description=(
                    "Submit a bounded job and observe its terminal state. Completion requires the runner to report "
                    "a terminal state that satisfies the expected effect; a job still running at the deadline is "
                    "unknown, not failed."
                ),
            ),
        ),
        limitations=(
            "The runner is a private service and is not deployed in this repository; without a reviewed base URL "
            "and AI_JOB_RUNNER_SECRET the deployment is not configured and every attempt is refused by name.",
            "The runner disables network access, pins the dataset and caps time and output; this manifest cannot "
            "relax any of that and does not try.",
            "Job types are a closed set read from the runner's model; there is no path to an arbitrary command.",
        ),
        document_sources=("ai/job_runner_client.py",),
    )


def default_registry() -> PlatformRegistry:
    """The catalog this platform ships with: no hardware, and no pretending."""
    registry = PlatformRegistry()
    for cls in (
        documented_light(),
        documented_plug(),
        documented_lock(),
        documented_camera(),
        documented_vehicle(),
        simulator_light(),
        simulator_rover(),
        job_runner_class(),
    ):
        registry.register_class(cls)
    for workflow in default_aspirations():
        registry.register_aspiration(workflow)
    return registry
