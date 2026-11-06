# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""devices/manifest.py — what an adapter is allowed to claim, and what it is not.

Every device operation in this platform passes through one of these objects
before anything is dispatched. The manifest is deliberately narrow: it can
describe a capability, but it cannot *assert* one. A capability is only `ready`
when the certification attached to it was proven against the firmware the device
is actually running, which is the difference between a specification and a
working adapter.

Three distinctions this module keeps separate, because collapsing them is how a
platform comes to believe it can control something it cannot:

* **Connection vs command vs autonomy.** Being reachable is not being
  controllable; accepting a command is not performing it; performing a named
  action is not navigating a route.
* **Read vs control vs sensitive vs motion.** A grant that reads a device's
  temperature never implies it may unlock a door, and nothing implies motion.
* **Spec vs simulator vs hardware.** "It works in the simulator" is recorded as
  exactly that (``SIMULATOR_VERIFIED``) and never promoted to hardware.

Nothing here imports a network client. An adapter that wants to reach a device
supplies its own transport; the manifest only states what may be asked of it.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Iterable, Mapping


class Authority(str, Enum):
    """What a command is permitted to affect, in ascending order of consequence."""

    READ = "read"  # passive: ask for a value, change nothing
    CONTROL = "control"  # reversible, bounded, non-security: light, fan, plug, climate
    SENSITIVE = "sensitive"  # access or protection: locks, alarms, garage doors, disarming
    MOTION = "motion"  # physical movement of a vehicle, robot, drone or toy

    @property
    def rank(self) -> int:
        return _AUTHORITY_RANK[self]

    def implies(self, other: Authority) -> bool:
        """A grant of this authority may perform ``other`` (equal or weaker only)."""
        return self.rank >= other.rank


_AUTHORITY_RANK: dict[Authority, int] = {
    Authority.READ: 0,
    Authority.CONTROL: 1,
    Authority.SENSITIVE: 2,
    Authority.MOTION: 3,
}


class Certification(str, Enum):
    """How much is actually proven about an adapter, in ascending order of evidence.

    ``SERVICE_VERIFIED`` exists because a platform service is not a device and its
    proof is a different kind of fact. A service proves itself by answering a
    capability handshake *in this process* and reporting a version; that handshake
    is checked at run time, exactly as a device's firmware report is. Naming it
    separately keeps "we drove a piece of hardware" and "we talked to our own
    service" from being the same string.
    """

    SPEC_ONLY = "spec_only"  # an interface is documented; nothing has been driven
    SIMULATOR_VERIFIED = "simulator_verified"  # exercised against a simulator or fixture
    SERVICE_VERIFIED = "service_verified"  # a live service answered a capability handshake
    HARDWARE_VERIFIED = "hardware_verified"  # exercised against a real authorized device

    @property
    def rank(self) -> int:
        return _CERTIFICATION_RANK[self]


_CERTIFICATION_RANK: dict[Certification, int] = {
    Certification.SPEC_ONLY: 0,
    Certification.SIMULATOR_VERIFIED: 1,
    Certification.SERVICE_VERIFIED: 2,
    Certification.HARDWARE_VERIFIED: 3,
}


class CapabilityState(str, Enum):
    """The honest answer to "can this be done right now?", per capability.

    ``UNSUPPORTED``    the model does not expose the operation at all
    ``UNPROVEN``       the operation exists but only on paper or in a simulator
    ``STALE_PROOF``    it was proven, but the device's firmware has moved past the proof
    ``UNREACHABLE``    proven, but no gateway path is currently authenticated
    ``READY``          proven on this firmware and reachable: the only state that dispatches
    """

    UNSUPPORTED = "unsupported"
    UNPROVEN = "unproven"
    STALE_PROOF = "stale_proof"
    UNREACHABLE = "unreachable"
    READY = "ready"


class RegionError(ValueError):
    """Raised when a manifest is internally inconsistent (a build-time fault)."""


@dataclass(frozen=True)
class ParamSpec:
    """One typed parameter of a command, with its own bounds.

    Bounds are part of the contract, not advice: a dispatch that violates them is
    refused before it leaves the process (DEV-003, DEV-008).
    """

    name: str
    type: str  # "bool" | "int" | "float" | "str" | "enum"
    unit: str | None = None
    minimum: float | None = None
    maximum: float | None = None
    choices: tuple[str, ...] = ()
    required: bool = True
    description: str = ""


@dataclass(frozen=True)
class ReadingSpec:
    """One value a device can report. ``unit`` is None only for unitless states."""

    metric: str
    unit: str | None = None
    kind: str = "measurement"  # "measurement" | "state" | "event"


@dataclass(frozen=True)
class CommandSpec:
    """One operation a device class documents.

    ``requires_observation_to_complete`` exists because an acknowledgement is not
    an outcome: when True (the default), the dispatcher may not mark a command
    completed on the strength of a protocol ACK alone (DEV-009).
    """

    name: str
    authority: Authority
    parameters: tuple[ParamSpec, ...] = ()
    deadline_ms: int = 30_000
    requires_observation_to_complete: bool = True
    prerequisites: tuple[str, ...] = ()
    reversible: bool = True
    description: str = ""

    def param(self, name: str) -> ParamSpec | None:
        return next((p for p in self.parameters if p.name == name), None)


@dataclass(frozen=True)
class DeviceClass:
    """A model of device an adapter can speak to, and what it has been proven to do.

    ``firmware_proven`` is the set of firmware versions the certification was
    demonstrated against. A device reporting a version outside that set does not
    inherit the proof — its capabilities come back ``STALE_PROOF`` (DEV-020),
    because vendor interfaces change under an unchanged adapter.
    """

    adapter_id: str
    adapter_version: str
    brand: str
    model: str
    transports: tuple[str, ...]
    reads: tuple[ReadingSpec, ...] = ()
    commands: tuple[CommandSpec, ...] = ()
    certification: Certification = Certification.SPEC_ONLY
    firmware_proven: tuple[str, ...] = ()
    regions: tuple[str, ...] = ()
    certification_evidence: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()
    document_sources: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.adapter_id or not self.adapter_version or not self.brand or not self.model:
            raise RegionError("a device class needs adapter_id, adapter_version, brand and model")
        if self.certification is not Certification.SPEC_ONLY and not self.certification_evidence:
            # A certification without a citation is a claim, not evidence.
            raise RegionError(f"{self.adapter_id}: {self.certification.value} requires certification_evidence")
        if (
            self.certification in {Certification.HARDWARE_VERIFIED, Certification.SERVICE_VERIFIED}
            and not self.firmware_proven
        ):
            raise RegionError(
                f"{self.adapter_id}: {self.certification.value} must name the firmware it was proven on, "
                "because the live thing reports its own version and the proof has to be matched to it"
            )
        names = [c.name for c in self.commands]
        if len(names) != len(set(names)):
            raise RegionError(f"{self.adapter_id}: duplicate command names")

    def command(self, name: str) -> CommandSpec | None:
        return next((c for c in self.commands if c.name == name), None)

    def reading(self, metric: str) -> ReadingSpec | None:
        return next((r for r in self.reads if r.metric == metric), None)


@dataclass(frozen=True)
class Capability:
    """The computed state of one operation on one enrolled device."""

    device_id: str
    adapter_id: str
    operation: str
    authority: Authority
    state: CapabilityState
    reason: str
    missing: tuple[str, ...] = ()

    @property
    def dispatchable(self) -> bool:
        return self.state is CapabilityState.READY

    def as_dict(self) -> dict[str, Any]:
        return {
            "device_id": self.device_id,
            "adapter_id": self.adapter_id,
            "operation": self.operation,
            "authority": self.authority.value,
            "state": self.state.value,
            "reason": self.reason,
            "missing": list(self.missing),
            "dispatchable": self.dispatchable,
        }


@dataclass(frozen=True)
class MotionSafetyRecord:
    """The evidence DEV-015 requires before any physical motion is dispatchable.

    All four fields are separate because they can fail separately, and a missing
    one is reported by name rather than as a generic refusal. This record cannot
    be created by a simulator run: ``operator_accountable`` names a person.
    """

    device_id: str
    local_controller_validated: bool = False
    operating_envelope: str = ""
    supervision_policy: str = ""
    stop_mechanism_tested: bool = False
    operator_accountable: str = ""
    evidence: tuple[str, ...] = ()

    def missing(self) -> tuple[str, ...]:
        gaps: list[str] = []
        if not self.local_controller_validated:
            gaps.append("a validated device-local controller")
        if not self.operating_envelope.strip():
            gaps.append("an operating envelope")
        if not self.supervision_policy.strip():
            gaps.append("a supervision policy")
        if not self.stop_mechanism_tested:
            gaps.append("a tested stop mechanism")
        if not self.operator_accountable.strip():
            gaps.append("a named accountable operator")
        if not self.evidence:
            gaps.append("recorded safety evidence")
        return tuple(gaps)

    @property
    def complete(self) -> bool:
        return not self.missing()


@dataclass(frozen=True)
class AspirationalWorkflow:
    """A workflow the owner wants that the platform cannot honestly promise.

    Recorded here, and returned by the registry as ``unsupported`` with its
    dependency named, so the answer to "can it drive the car home?" is a specific
    reason rather than a missing feature (spec, "Remote commands versus
    autonomous transportation").
    """

    workflow_id: str
    title: str
    requested_outcome: str
    blocking_dependencies: tuple[str, ...]
    would_require: tuple[str, ...]
    sources: tuple[str, ...] = ()
    notes: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "workflow_id": self.workflow_id,
            "title": self.title,
            "requested_outcome": self.requested_outcome,
            "state": "unsupported",
            "blocking_dependencies": list(self.blocking_dependencies),
            "would_require": list(self.would_require),
            "sources": list(self.sources),
            "notes": self.notes,
        }


# ── Validation ────────────────────────────────────────────────────────────────


def validate_parameters(spec: CommandSpec, supplied: Mapping[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Return ``(accepted, refusals)`` for a set of parameters against a command.

    Refusals are specific strings an operator can act on. Nothing is coerced:
    ``"80"`` is a string where a number is expected and is refused as such, since
    silently coercing it is how an out-of-range value reaches a device.
    """
    accepted: dict[str, Any] = {}
    refusals: list[str] = []

    known = {p.name for p in spec.parameters}
    for extra in sorted(set(supplied) - known):
        refusals.append(f"unknown parameter {extra!r} for {spec.name!r}")

    for p in spec.parameters:
        if p.name not in supplied or supplied[p.name] is None:
            if p.required:
                refusals.append(f"missing required parameter {p.name!r}")
            continue
        raw = supplied[p.name]
        ok, value, why = _check_type(p, raw)
        if not ok:
            refusals.append(why)
            continue
        if p.type == "enum" and value not in p.choices:
            refusals.append(f"{p.name!r} must be one of {list(p.choices)}, got {value!r}")
            continue
        if p.type in {"int", "float"}:
            if p.minimum is not None and value < p.minimum:
                refusals.append(f"{p.name!r} is below its minimum {p.minimum}{_unit(p)}")
                continue
            if p.maximum is not None and value > p.maximum:
                refusals.append(f"{p.name!r} is above its maximum {p.maximum}{_unit(p)}")
                continue
        accepted[p.name] = value

    return accepted, refusals


def _unit(p: ParamSpec) -> str:
    return f" {p.unit}" if p.unit else ""


def _check_type(p: ParamSpec, raw: Any) -> tuple[bool, Any, str]:
    if p.type == "bool":
        if isinstance(raw, bool):
            return True, raw, ""
        return False, None, f"{p.name!r} must be true or false, got {type(raw).__name__}"
    if p.type == "int":
        if isinstance(raw, bool) or not isinstance(raw, int):
            return False, None, f"{p.name!r} must be a whole number, got {type(raw).__name__}"
        return True, raw, ""
    if p.type == "float":
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            return False, None, f"{p.name!r} must be a number, got {type(raw).__name__}"
        return True, float(raw), ""
    if p.type in {"str", "enum"}:
        if not isinstance(raw, str):
            return False, None, f"{p.name!r} must be text, got {type(raw).__name__}"
        return True, raw, ""
    return False, None, f"{p.name!r} has an unsupported parameter type {p.type!r}"


def capability_state(
    device_class: DeviceClass,
    device_id: str,
    operation: str,
    *,
    firmware: str | None,
    region: str | None = None,
    reachable: bool = True,
) -> Capability:
    """Compute the honest state of one operation on one device.

    Order matters: an operation the model never had is ``UNSUPPORTED`` regardless
    of how well it is certified, and a proven operation on unreachable hardware
    is ``UNREACHABLE`` rather than silently "fine".
    """
    spec = device_class.command(operation)
    if spec is None:
        return Capability(
            device_id,
            device_class.adapter_id,
            operation,
            Authority.READ,
            CapabilityState.UNSUPPORTED,
            f"{device_class.brand} {device_class.model} does not document an operation named {operation!r}",
        )

    if region and device_class.regions and region not in device_class.regions:
        return Capability(
            device_id,
            device_class.adapter_id,
            operation,
            spec.authority,
            CapabilityState.UNSUPPORTED,
            f"{operation!r} is not offered in region {region!r} for this model",
        )

    if device_class.certification is Certification.SPEC_ONLY:
        return Capability(
            device_id,
            device_class.adapter_id,
            operation,
            spec.authority,
            CapabilityState.UNPROVEN,
            "the interface is documented but no adapter has driven this operation",
            missing=("calling adapter", "end-to-end evidence"),
        )

    if firmware is None:
        return Capability(
            device_id,
            device_class.adapter_id,
            operation,
            spec.authority,
            CapabilityState.STALE_PROOF,
            "the device did not report its firmware version, so no proof can be matched to it",
            missing=("reported firmware version",),
        )

    if device_class.firmware_proven and firmware not in device_class.firmware_proven:
        return Capability(
            device_id,
            device_class.adapter_id,
            operation,
            spec.authority,
            CapabilityState.STALE_PROOF,
            (
                f"proven on firmware {', '.join(device_class.firmware_proven)}; "
                f"this device reports {firmware!r}, so the proof does not carry over"
            ),
            missing=(f"evidence for firmware {firmware}",),
        )

    if device_class.certification is Certification.SIMULATOR_VERIFIED:
        return Capability(
            device_id,
            device_class.adapter_id,
            operation,
            spec.authority,
            CapabilityState.UNPROVEN,
            "exercised against a simulator only; no authorized device has performed this operation",
            missing=("hardware evidence",),
        )

    if not reachable:
        return Capability(
            device_id,
            device_class.adapter_id,
            operation,
            spec.authority,
            CapabilityState.UNREACHABLE,
            "no authenticated gateway path to this device right now",
            missing=("reachable gateway",),
        )

    return Capability(
        device_id,
        device_class.adapter_id,
        operation,
        spec.authority,
        CapabilityState.READY,
        (
            f"proven against service version {firmware}"
            if device_class.certification is Certification.SERVICE_VERIFIED
            else f"proven on firmware {firmware}"
        ),
    )


def summarise(classes: Iterable[DeviceClass]) -> dict[str, int]:
    """Counts by certification, for a registry headline that cannot inflate itself."""
    counts = {c.value: 0 for c in Certification}
    for dc in classes:
        counts[dc.certification.value] += 1
    return counts
