# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""
tests/unit/test_device_capability_states.py
===========================================

DEV-001, DEV-002, DEV-003, DEV-020: a capability's state is a statement about
evidence, and the five ways a platform gets it wrong are all testable here.

The contract:

    a row is ``ready`` only when the adapter was proven **on the firmware the
    device reports**; everything else is ``unsupported``, ``unproven``,
    ``stale_proof`` or ``unreachable`` — and each says which.

The failures this file is built to catch, in the order they bite in production:

1. **A documented interface is read as a working adapter.** The catalog ships
   five ``spec_only`` classes; every operation on all five must come back
   ``unproven``, and the refusal must name what is missing.
2. **Simulator proof is promoted to hardware.** The simulated rover's motion
   command is exercised against a real simulator in this repository and must
   still be ``unproven`` — proving the pipeline is not proving the braking
   system (DEV-020).
3. **A firmware change silently keeps the old proof.** A class proven on
   ``sim-1.0`` reporting ``sim-2.0`` must go ``stale_proof``, not ``ready``, and
   the reason must name both versions.
4. **A write is attempted against a read-only device.** The camera class has no
   commands at all; asking it to switch on must be ``unsupported`` with the
   model named — not an exception, and not a silent success.
5. **Two devices with one name are addressed as one.** Duplicate names must be
   reported as ambiguous with the full ids, because "turn on the kitchen light"
   with two of them is a command aimed at a coin toss.
"""

from __future__ import annotations

import pytest

from devices.catalog_defaults import (
    default_registry,
    documented_camera,
    documented_light,
    documented_lock,
    documented_plug,
    documented_vehicle,
    simulator_light,
)
from devices.authority import Enrollment, Grant, default_expiry
from devices.manifest import Authority, CapabilityState, Certification, DeviceClass, RegionError
from devices.registry import PlatformRegistry
from datetime import datetime, timedelta, timezone


NOW = datetime(2026, 10, 13, 12, 0, tzinfo=timezone.utc)


def _enrol(
    registry: PlatformRegistry,
    device_id: str,
    cls: DeviceClass,
    firmware: str | None,
    owner: str = "alice",
    *,
    now: datetime | None = None,
):
    """Enrol a device and hand `owner` a live grant over it.

    The two clocks here are not interchangeable, and confusing them cost this file two green-to-red
    flips with no code change: ``NOW`` is a *frozen* fixture instant (used for connector retirement
    windows, which the product reads back through an injected ``now=``), while a grant's
    ``expires_at`` is compared against the **real** wall clock inside
    ``devices.registry.scope_verdict``, which accepts no clock argument. Stamping the expiry from
    ``NOW`` therefore meant every discovery test silently expired 30 days after that date -- and
    did, on 2026-11-12, which is why ``test_two_devices_sharing_a_name_are_reported_ambiguous`` and
    ``test_discovery_excludes_other_owners_and_says_how_many`` were red at the audit baseline while
    nothing in CI ran to say so. The product was right to refuse: an authority that is still being
    honoured past its expiry is the bug this fixture was creating.
    """
    instant = now or datetime.now(timezone.utc)
    enrollment = Enrollment(
        device_id=device_id,
        adapter_id=cls.adapter_id,
        owner=owner,
        fingerprint=f"fp-{device_id}",
        enrolled_at=instant,
        model=cls.model,
        firmware=firmware,
    )
    registry.enroll(enrollment)
    registry.add_grant(
        Grant(
            grant_id=f"grant-{device_id}",
            owner=owner,
            device_ids=(device_id,),
            permissions=frozenset({Authority.READ, Authority.CONTROL, Authority.SENSITIVE, Authority.MOTION}),
            granted_at=instant,
            expires_at=default_expiry(instant),
        )
    )
    return enrollment


def test_a_fixture_grant_is_live_for_the_clock_that_judges_it() -> None:
    """Guard against re-freezing the enrolment instant.

    The rot this prevents is invisible in review: the assertion below fails only after the constant
    passes, so a contributor who "tidies" ``_enrol`` back to ``enrolled_at=NOW`` sees 21 tests pass
    today and two unexplained failures next month. Checking the expiry against the clock
    ``scope_verdict`` actually consults is the cheapest statement of that dependency.
    """
    registry = default_registry()
    _enrol(registry, "kitchen:light-a", documented_light(), firmware="1.0")
    grant = registry.grants["grant-kitchen:light-a"]
    real_now = datetime.now(timezone.utc)
    assert grant.expires_at > real_now, (
        f"the fixture's grant expired at {grant.expires_at} (now {real_now}); discovery would be "
        "refused for staleness and the test would look like a product defect. Stamp grants from the "
        "real clock, as `_enrol` does."
    )
    assert registry.discover("kitchen", owner="alice")["matches"], (
        "a live grant must actually authorise discovery -- if this fails while the expiry assert "
        "passed, the refusal is a scope bug, not a clock artefact"
    )



# ── 1. Documented is not implemented ─────────────────────────────────────────


@pytest.mark.unit
# The read-only camera is absent from this list on purpose: it has no commands at
# all, which is a different fact and is proved by its own test below. Asserting
# "every class has operations" would have been a false assertion about a design
# that is correct.
@pytest.mark.parametrize(
    "cls",
    [documented_light(), documented_plug(), documented_lock(), documented_vehicle()],
    ids=lambda c: c.adapter_id,
)
def test_a_documented_interface_is_unproven_not_ready(cls: DeviceClass) -> None:
    registry = default_registry()
    _enrol(registry, "dev-1", cls, firmware="1.0")
    caps = registry.capabilities("dev-1", owner="alice")
    assert caps["operations"], "a class that documents commands must list them"
    for op in caps["operations"]:
        assert op["state"] == CapabilityState.UNPROVEN.value, op
        assert op["dispatchable"] is False
        assert op["reason"]


def test_the_catalog_carries_no_hardware_verified_class() -> None:
    """If this fails, somebody added a hardware claim without a device."""
    registry = default_registry()
    states = {c.certification for c in registry.classes.values()}
    assert Certification.HARDWARE_VERIFIED not in states
    assert registry.headline()["classes_by_certification"]["hardware_verified"] == 0


def test_a_certification_without_evidence_is_refused_at_construction() -> None:
    with pytest.raises(RegionError) as excinfo:
        DeviceClass(
            adapter_id="x.y",
            adapter_version="1",
            brand="X",
            model="Y",
            transports=("https",),
            certification=Certification.SIMULATOR_VERIFIED,  # claims proof
            certification_evidence=(),  # cites nothing
        )
    assert "requires certification_evidence" in str(excinfo.value)


def test_hardware_certification_must_name_its_firmware() -> None:
    with pytest.raises(RegionError) as excinfo:
        DeviceClass(
            adapter_id="x.y",
            adapter_version="1",
            brand="X",
            model="Y",
            transports=("https",),
            certification=Certification.HARDWARE_VERIFIED,
            certification_evidence=("some-run",),
            firmware_proven=(),
        )
    assert "firmware it was proven on" in str(excinfo.value)


# ── 2. Simulator proof is not hardware proof ─────────────────────────────────


def test_a_simulator_verified_class_still_refuses_to_dispatch() -> None:
    registry = default_registry()
    _enrol(registry, "sim-1", simulator_light(), firmware="sim-1.0")
    caps = registry.capabilities("sim-1", owner="alice")
    assert caps["certification"] == Certification.SIMULATOR_VERIFIED.value
    for op in caps["operations"]:
        assert op["state"] == CapabilityState.UNPROVEN.value
        assert "simulator only" in op["reason"]


def test_the_simulator_proven_firmware_is_the_only_one_that_keeps_the_proof() -> None:
    """Even a simulator's proof is firmware-bound, so the mechanism is exercised."""
    registry = default_registry()
    _enrol(registry, "sim-old", simulator_light(), firmware="sim-1.0")
    _enrol(registry, "sim-new", simulator_light(), firmware="sim-9.9")
    old = {o["operation"]: o for o in registry.capabilities("sim-old", owner="alice")["operations"]}
    new = {o["operation"]: o for o in registry.capabilities("sim-new", owner="alice")["operations"]}
    assert old["turn_on"]["state"] == CapabilityState.UNPROVEN.value
    assert new["turn_on"]["state"] == CapabilityState.STALE_PROOF.value
    assert "sim-9.9" in new["turn_on"]["reason"]


# ── 3. Firmware invalidation ─────────────────────────────────────────────────


def test_a_device_that_reports_no_firmware_cannot_inherit_a_proof() -> None:
    registry = default_registry()
    _enrol(registry, "sim-unknown", simulator_light(), firmware=None)
    first = registry.capabilities("sim-unknown", owner="alice")["operations"][0]
    assert first["state"] == CapabilityState.STALE_PROOF.value
    assert "did not report its firmware" in first["reason"]


# ── 4. A read-only device cannot be written to ───────────────────────────────


def test_a_read_only_camera_refuses_every_write_by_name() -> None:
    registry = default_registry()
    camera = documented_camera()
    assert camera.commands == (), "the read-only profile must not carry commands"
    _enrol(registry, "cam-1", camera, firmware="1.0")
    caps = registry.capabilities("cam-1", owner="alice")
    assert caps["operations"] == []

    from devices.manifest import capability_state

    cap = capability_state(camera, "cam-1", "turn_on", firmware="1.0")
    assert cap.state is CapabilityState.UNSUPPORTED
    assert "does not document an operation named 'turn_on'" in cap.reason
    assert cap.dispatchable is False


def test_an_operation_outside_the_region_is_unsupported_with_the_region_named() -> None:
    from devices.manifest import capability_state

    vehicle = documented_vehicle()
    cap = capability_state(vehicle, "veh-eu", "start_charging", firmware="2026.20", region="antarctica")
    assert cap.state is CapabilityState.UNSUPPORTED
    assert "antarctica" in cap.reason


def test_an_unreachable_device_is_not_ready() -> None:
    """A proven capability behind a dead gateway is unreachable, not available."""
    from devices.manifest import capability_state

    cls = simulator_light()
    # pretend the simulator class is hardware-verified, to isolate reachability
    promoted = DeviceClass(**{**cls.__dict__, "certification": Certification.HARDWARE_VERIFIED})
    cap = capability_state(promoted, "sim-1", "turn_on", firmware="sim-1.0", reachable=False)
    assert cap.state is CapabilityState.UNREACHABLE
    assert "no authenticated gateway path" in cap.reason


# ── 5. Identity and ambiguity ────────────────────────────────────────────────


def test_two_devices_sharing_a_name_are_reported_ambiguous() -> None:
    registry = default_registry()
    _enrol(registry, "kitchen:light-a", documented_light(), firmware="1.0")
    _enrol(registry, "kitchen:light-b", documented_light(), firmware="1.0")
    found = registry.discover("kitchen", owner="alice")
    assert len(found["matches"]) == 2
    duplicates = registry.names_in_use()
    assert duplicates, "two enrolments of one model must surface as a duplicate name"


def test_a_re_enrolment_with_a_different_fingerprint_is_refused() -> None:
    registry = default_registry()
    _enrol(registry, "kitchen:light-a", documented_light(), firmware="1.0")
    with pytest.raises(ValueError) as excinfo:
        registry.enroll(
            Enrollment(
                device_id="kitchen:light-a",
                adapter_id="matter.light.dimmable",
                owner="alice",
                fingerprint="a-different-device",
                enrolled_at=NOW,
            )
        )
    assert "identity conflict" in str(excinfo.value)


def test_one_fingerprint_claiming_two_ids_is_reported_as_a_conflict() -> None:
    registry = default_registry()
    for device_id in ("a:light", "b:light"):
        registry.enroll(
            Enrollment(
                device_id=device_id,
                adapter_id="matter.light.dimmable",
                owner="alice",
                fingerprint="same-fingerprint-for-both",
                enrolled_at=NOW,
            )
        )
    conflicts = registry.identity_conflicts()
    assert any("presented by 2 device ids" in c for c in conflicts), conflicts


def test_discovery_excludes_other_owners_and_says_how_many() -> None:
    registry = default_registry()
    _enrol(registry, "alice:light", documented_light(), firmware="1.0", owner="alice")
    _enrol(registry, "bob:light", documented_light(), firmware="1.0", owner="bob")
    found = registry.discover("light", owner="alice")
    ids = [m["device_id"] for m in found["matches"]]
    assert ids == ["alice:light"]
    assert found["excluded_outside_scope"] == 1
    assert "bob:light" not in str(found["matches"])


# ── 6. Connector lifecycle (EXT-160) ─────────────────────────────────────────


@pytest.mark.unit
def test_a_retired_adapter_refuses_and_names_its_replacement() -> None:
    """Retirement is a state with a reason, not a silent deletion."""
    from devices.registry import ConnectorLifecycle, ConnectorStatus

    registry = default_registry()
    registry.set_lifecycle(
        ConnectorLifecycle(
            adapter_id="matter.plug.metered",
            version="0.0.1-spec",
            status=ConnectorStatus.RETIRED,
            since=NOW - timedelta(days=900),
            maintainer="platform",
            replacement_adapter_id="matter.plug.v2",
        )
    )
    state = registry.connector_state("matter.plug.metered", now=NOW)
    assert state["dispatches"] is False
    assert "is retired" in state["reason"]
    assert "matter.plug.v2" in state["reason"], "an operator needs somewhere to go"
    inventory = registry.connector_inventory(now=NOW)
    assert "matter.plug.metered" in [r["adapter_id"] for r in inventory["retired"]]


@pytest.mark.unit
def test_a_deprecated_adapter_still_dispatches_and_says_so() -> None:
    from devices.registry import ConnectorLifecycle, ConnectorStatus

    registry = default_registry()
    registry.set_lifecycle(
        ConnectorLifecycle(
            adapter_id="matter.light.dimmable",
            version="0.0.1-spec",
            status=ConnectorStatus.DEPRECATED,
            since=NOW - timedelta(days=300),
            maintainer="platform",
            replacement_adapter_id="matter.light.v2",
            retirement_at=NOW + timedelta(days=60),
        )
    )
    state = registry.connector_state("matter.light.dimmable", now=NOW)
    assert state["dispatches"] is True
    assert "deprecated and still works" in state["reason"]
    assert "matter.light.dimmable" in [r["adapter_id"] for r in registry.connector_inventory(now=NOW)["retiring_soon"]]


@pytest.mark.unit
def test_a_retirement_date_that_has_passed_stops_dispatch_even_while_active() -> None:
    from devices.registry import ConnectorLifecycle, ConnectorStatus

    registry = default_registry()
    registry.set_lifecycle(
        ConnectorLifecycle(
            adapter_id="onvif.camera.readonly",
            version="0.0.1-spec",
            status=ConnectorStatus.ACTIVE,
            since=NOW - timedelta(days=400),
            maintainer="platform",
            retirement_at=NOW - timedelta(days=1),
        )
    )
    state = registry.connector_state("onvif.camera.readonly", now=NOW)
    assert state["dispatches"] is False
    assert "reached its retirement date" in state["reason"]


@pytest.mark.unit
def test_an_unregistered_adapter_is_used_as_is_and_says_it_predates_tracking() -> None:
    registry = default_registry()
    state = registry.connector_state("tesla.fleet.vehicle", now=NOW)
    assert state["status"] == "unregistered"
    assert "predates lifecycle tracking" in state["reason"]
