# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The owner's storage volume: two locations, departments, capacity up to 70 TB.

Owner decisions (2026-12-04, recorded in docs/ai/MASTER_OUTSTANDING.md):

* the volume is on the owner's own computer, attached later through Remote
  Control; nothing real is stored from a cloud container;
* capacity target 50-70 TB, over TWO LOCATIONS (A and B), each a group of one or
  more roots (disks / mount points);
* DEPARTMENTS inside the vault.

This module is a layer ON TOP of :mod:`ai.data_platform.placement`; it replaces
nothing there. The six zones, exactly-one-primary placement, quotas, the
boundary guard and the audit log are unchanged:

* a location is one ``Backend`` (:class:`LocationGroup`) over several
  :class:`~ai.data_platform.placement.LocalVolumeBackend` roots, writing each
  object to the root with the most free space and re-hashing it after the write;
* backups go to the opposite LOCATION (``Placement.backup_partner``: A->B, B->A);
  Hugging Face, when configured, is an optional third location for exportable
  classes only, and its primaries are backed up inside, on A;
* the restricted classes (trading data, user data, credentials, Dukascopy,
  CANDOR) never reach an external backend: that refusal lives in placement and
  no approval unlocks it;
* departments are zone + namespace + owner + default class + quota + allowed
  locations, recorded in each object's put metadata, not a parallel store.

Units are exact integers: decimal (KB, MB, GB, TB, PB = powers of 1000) and
binary (KiB ... PiB = powers of 1024) are distinct. Nothing here touches the
network, and no price is known or invented.
"""

from __future__ import annotations

import json
import math
import os
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import Any

from ai.data_platform.placement import (
    EXPORTABLE_CLASSES,
    IRREPLACEABLE,
    RESTRICTED_CLASSES,
    ZONE_NAMES,
    BoundaryApproval,
    CapacityExceeded,
    CorruptObject,
    LocalVolumeBackend,
    Location,
    Placement,
    QuotaExceeded,
    Zone,
    default_zones,
    normalize_class,
    sha256_of,
)

# ── units ─────────────────────────────────────────────────────────────────────
_UNITS: dict[str, int] = {"B": 1}
for _i, _p in enumerate(("K", "M", "G", "T", "P"), start=1):
    _UNITS[f"{_p}B"] = 1000**_i
    _UNITS[f"{_p}IB"] = 1024**_i
GB = 1000**3
TB = 1000**4
MAX_CAPACITY_BYTES = 70 * TB  # owner: up to 70 TB
TARGET_MIN_BYTES = 50 * TB  # owner: target 50-70 TB
_SIZE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([A-Za-z]*)\s*$")


def parse_size(text: str | int) -> int:
    """Exact bytes for ``"70TB"``, ``"1.5 GB"``, ``"1TiB"`` or a bare integer; refuses fractions of a byte."""
    if isinstance(text, int):
        if text < 0:
            raise ValueError("size must be >= 0")
        return text
    m = _SIZE.match(text)
    if not m:
        raise ValueError(f"not a size: {text!r}")
    unit = (m.group(2) or "B").upper()
    if unit not in _UNITS:
        raise ValueError(f"unknown unit {m.group(2)!r}")
    value = Fraction(m.group(1)) * _UNITS[unit]
    if value.denominator != 1:
        raise ValueError(f"{text!r} is not a whole number of bytes")
    return int(value)


def format_size(n: int) -> str:
    for unit in ("PB", "TB", "GB", "MB", "KB"):
        if n >= _UNITS[unit]:
            return f"{Fraction(n, _UNITS[unit]).__float__():.2f} {unit} ({n} bytes)"
    return f"{n} bytes"


# ── capacity plan ─────────────────────────────────────────────────────────────
class CapacityTooLarge(ValueError):
    """More internal capacity than the owner's 70 TB ceiling."""


class ReserveExceedsCapacity(ValueError):
    """A location's reserve leaves no usable space."""


@dataclass(frozen=True)
class Reserve:
    """Space kept free: the larger of a fraction of capacity and an absolute floor."""

    fraction: Fraction = Fraction(0)
    absolute_bytes: int = 0

    def __post_init__(self) -> None:
        if not 0 <= Fraction(self.fraction) < 1:
            raise ValueError("reserve fraction must be in [0, 1)")
        if self.absolute_bytes < 0:
            raise ValueError("absolute reserve must be >= 0")

    def bytes_for(self, capacity: int) -> int:
        return max(math.ceil(Fraction(self.fraction) * capacity), self.absolute_bytes)


@dataclass(frozen=True)
class RootSpec:
    path: str
    capacity_bytes: int


@dataclass(frozen=True)
class LocationSpec:
    name: str
    roots: tuple[RootSpec, ...]
    reserve: Reserve = Reserve()
    external: bool = False
    capacity_bytes: int | None = None  # only for an external location with no roots

    def capacity(self) -> int:
        return self.capacity_bytes if self.capacity_bytes is not None else sum(r.capacity_bytes for r in self.roots)

    def usable(self) -> int:
        return self.capacity() - self.reserve.bytes_for(self.capacity())


@dataclass(frozen=True)
class VolumePlan:
    locations: tuple[LocationSpec, ...]

    def internal(self) -> tuple[LocationSpec, ...]:
        return tuple(loc for loc in self.locations if not loc.external)

    def internal_capacity(self) -> int:
        return sum(loc.capacity() for loc in self.internal())

    def validate(self) -> list[str]:
        """Raise on a plan that cannot work; return warnings for one that works but misses the target."""
        names = [loc.name for loc in self.locations]
        if len(set(names)) != len(names):
            raise ValueError("location names must be unique")
        if not {"A", "B"} <= {loc.name for loc in self.internal()}:
            raise ValueError("the volume needs two internal locations named A and B")
        for loc in self.locations:
            if loc.external and loc.roots:
                raise ValueError(f"external location {loc.name} cannot have local roots")
            if not loc.external and not loc.roots:
                raise ValueError(f"location {loc.name} has no roots")
            if loc.reserve.bytes_for(loc.capacity()) >= loc.capacity():
                raise ReserveExceedsCapacity(
                    f"location {loc.name}: reserve {loc.reserve.bytes_for(loc.capacity())} bytes "
                    f"leaves nothing of {loc.capacity()} bytes"
                )
        paths = [Path(r.path) for loc in self.internal() for r in loc.roots]
        if len({p.resolve() for p in paths}) != len(paths):
            raise ValueError("a root is listed twice")
        if self.internal_capacity() > MAX_CAPACITY_BYTES:
            raise CapacityTooLarge(
                f"internal capacity {format_size(self.internal_capacity())} exceeds {format_size(MAX_CAPACITY_BYTES)}"
            )
        warnings = []
        if self.internal_capacity() < TARGET_MIN_BYTES:
            warnings.append(
                f"internal capacity {format_size(self.internal_capacity())} is below the 50 TB owner target"
            )
        return warnings

    def as_dict(self) -> dict[str, Any]:
        return {
            "locations": [
                {
                    "name": loc.name,
                    "external": loc.external,
                    "capacity_bytes": loc.capacity(),
                    "reserve": {"fraction": str(loc.reserve.fraction), "absolute_bytes": loc.reserve.absolute_bytes},
                    "reserve_bytes": loc.reserve.bytes_for(loc.capacity()),
                    "roots": [{"path": r.path, "capacity_bytes": r.capacity_bytes} for r in loc.roots],
                }
                for loc in self.locations
            ]
        }


# ── a location: one Backend over several roots ───────────────────────────────
class LocationGroup:
    """One location (A or B): a group of local roots behind the ``Backend`` protocol.

    A write goes to the root with the most free space that can hold it, is read
    back and re-hashed, and is removed again if it does not verify. Reads,
    existence checks and deletes find the root that holds the object.
    """

    external = False

    def __init__(
        self,
        name: str,
        roots: Sequence[LocalVolumeBackend],
        *,
        reserve_bytes: int = 0,
        device_free: Callable[[Path], int] | None = None,
    ) -> None:
        if not roots:
            raise ValueError(f"location {name} needs at least one root")
        self.name = name
        self.roots = list(roots)
        self.reserve_bytes = reserve_bytes
        self._device_free = device_free
        if reserve_bytes >= sum(r.capacity_bytes for r in self.roots):
            raise ReserveExceedsCapacity(f"location {name}: reserve exceeds capacity")

    @property
    def capacity_bytes(self) -> int:
        return sum(r.capacity_bytes for r in self.roots) - self.reserve_bytes

    def _free(self, root: LocalVolumeBackend) -> int:
        free = root.capacity_bytes - root.usage()
        if self._device_free is not None:
            free = min(free, self._device_free(root.root))
        return free

    def _holder(self, sha: str, area: str) -> LocalVolumeBackend | None:
        return next((r for r in self.roots if r.exists(sha, area=area)), None)

    def exists(self, sha: str, *, area: str = "objects") -> bool:
        return self._holder(sha, area) is not None

    def put(self, sha: str, data: bytes, *, area: str = "objects") -> None:
        if self.exists(sha, area=area):
            return
        if self.usage() + len(data) > self.capacity_bytes:
            raise CapacityExceeded(f"location {self.name}: capacity (after its reserve) exceeded")
        ranked = sorted(range(len(self.roots)), key=lambda i: (-self._free(self.roots[i]), i))
        target = next((self.roots[i] for i in ranked if self._free(self.roots[i]) >= len(data)), None)
        if target is None:
            raise CapacityExceeded(f"location {self.name}: no single root has room")
        target.put(sha, data, area=area)
        if sha256_of(target.get(sha, area=area)) != sha:
            target.delete(sha, audit_ref="verify-on-write-failed", area=area)
            raise CorruptObject(f"location {self.name}: the copy written did not re-hash; removed")

    def get(self, sha: str, *, area: str = "objects") -> bytes:
        holder = self._holder(sha, area)
        if holder is None:
            raise FileNotFoundError(sha)
        return holder.get(sha, area=area)

    def delete(self, sha: str, *, audit_ref: str, area: str = "objects") -> None:
        holder = self._holder(sha, area)
        if holder is not None:
            holder.delete(sha, audit_ref=audit_ref, area=area)

    def usage(self) -> int:
        return sum(r.usage() for r in self.roots)


def volume_zones(backends: Iterable[str], reserved_bytes: Mapping[str, int] | None = None) -> dict[str, Zone]:
    """The same six zones, routed A first, then B, then hf when it exists (hf only with an approval)."""
    names = list(backends)
    order = [n for n in ("A", "B", "hf") if n in names] + sorted(n for n in names if n not in ("A", "B", "hf"))
    base = default_zones(reserved_bytes)
    return {n: Zone(n, z.kinds, order[0], tuple(order[1:]), z.reserved_bytes) for n, z in base.items()}


def backup_partners(backends: Iterable[str]) -> dict[str, str]:
    """Opposite LOCATION: A<->B; any other location (hf) backs up inside, on A."""
    names = set(backends)
    if not {"A", "B"} <= names:
        raise ValueError("backup partners need locations A and B")
    return {"A": "B", "B": "A", **dict.fromkeys(names - {"A", "B"}, "A")}


def build_placement(
    plan: VolumePlan,
    *,
    hf_backend: Any | None = None,
    reserved_bytes: Mapping[str, int] | None = None,
    audit_path: str | Path | None = None,
    device_free: Callable[[Path], int] | None = None,
    hf_backup_classes: Iterable[str] = (),
) -> Placement:
    """A Placement over the plan's locations. Store roots are ``<root>/hopefx-vault/store``."""
    plan.validate()
    backends: dict[str, Any] = {}
    for loc in plan.internal():
        roots = [
            LocalVolumeBackend(Path(r.path) / "hopefx-vault" / "store", capacity_bytes=r.capacity_bytes)
            for r in loc.roots
        ]
        backends[loc.name] = LocationGroup(
            loc.name, roots, reserve_bytes=loc.reserve.bytes_for(loc.capacity()), device_free=device_free
        )
    if hf_backend is not None:
        backends["hf"] = hf_backend
    extra: dict[str, Any] = {}
    classes = tuple(hf_backup_classes)
    if classes:
        # Default () changes nothing. When set, objects of these origins/classes are backed up
        # to the private HF repo (and only there); each upload still needs its own approval.
        if hf_backend is None:
            raise ValueError("hf_backup_classes needs an hf backend")
        from ai.data_platform.placement import criticality_requiring_backup

        extra = {
            "classifier": criticality_requiring_backup(classes),
            "class_backup_partner": dict.fromkeys(classes, "hf"),
        }
    return Placement(
        backends=backends,
        zones=volume_zones(backends, reserved_bytes),
        backup_partner=backup_partners(backends),
        audit_path=audit_path,
        **extra,
    )


# ── departments ───────────────────────────────────────────────────────────────
class DepartmentConflict(ValueError):
    """A department definition that contradicts the zones, the boundary guard or capacity."""


@dataclass(frozen=True)
class VaultDepartment:
    """A department of the VAULT: an owner, a zone, a namespace, a default class, a quota, allowed locations.

    Not :mod:`ai.departments`, which groups agent ACTIONS for tool permissions;
    a vault department groups STORED OBJECTS. The two share a word and nothing else.
    """

    name: str
    owner: str
    zone: str
    namespace: str
    default_class: str
    quota_bytes: int
    allowed_locations: tuple[str, ...]


@dataclass
class DepartmentRegistry:
    placement: Placement
    departments: Sequence[VaultDepartment]
    _by_name: dict[str, VaultDepartment] = field(default_factory=dict, init=False)

    def __post_init__(self) -> None:
        spaces: set[str] = set()
        for d in self.departments:
            if not d.owner.strip():
                raise DepartmentConflict(f"department {d.name}: an owner is required")
            if d.name in self._by_name:
                raise DepartmentConflict(f"department {d.name} defined twice")
            if d.zone not in ZONE_NAMES:
                raise DepartmentConflict(f"department {d.name}: unknown zone {d.zone!r}")
            if d.namespace in spaces:
                raise DepartmentConflict(f"namespace {d.namespace!r} is used by two departments")
            if missing := set(d.allowed_locations) - set(self.placement.backends):
                raise DepartmentConflict(f"department {d.name}: unknown location(s) {sorted(missing)}")
            cls = normalize_class(d.default_class)
            if cls not in RESTRICTED_CLASSES | EXPORTABLE_CLASSES:
                raise DepartmentConflict(f"department {d.name}: unknown default class {d.default_class!r}")
            external = [n for n in d.allowed_locations if self.placement._is_external(n)]
            if cls in RESTRICTED_CLASSES and external:
                raise DepartmentConflict(f"department {d.name}: {cls!r} is restricted and may not list {external}")
            if d.quota_bytes < 0:
                raise DepartmentConflict(f"department {d.name}: negative quota")
            spaces.add(d.namespace)
            self._by_name[d.name] = d
        if sum(d.quota_bytes for d in self.departments) > self.placement.total_capacity():
            raise DepartmentConflict("department quotas exceed total capacity")

    def department_of(self, sha: str) -> str | None:
        for e in self.placement.audit_entries():
            if e.kind == "put" and e.sha256 == sha:
                return (e.detail.get("meta") or {}).get("department")
        return None

    def usage(self, name: str) -> int:
        owned: set[str] = {
            e.sha256
            for e in self.placement.audit_entries()
            if e.kind == "put" and (e.detail.get("meta") or {}).get("department") == name
        }
        return sum(loc.size for loc in self.placement.locations() if loc.sha256 in owned)

    def put(
        self,
        name: str,
        data: bytes,
        *,
        kind: str,
        actor: str,
        backend: str | None = None,
        boundary_class: str | None = None,
        approval: BoundaryApproval | None = None,
        meta: Mapping[str, str] | None = None,
    ) -> Location:
        d = self._by_name[name]
        if backend is not None and backend not in d.allowed_locations:
            raise PermissionError(f"department {name} may not use location {backend!r}")
        existing = self.placement.location(sha256_of(data))
        if existing is None and self.usage(name) + len(data) > d.quota_bytes:
            raise QuotaExceeded(f"department {name}: quota of {d.quota_bytes} bytes")
        tags = {**dict(meta or {}), "department": d.name, "namespace": d.namespace}
        cls = boundary_class or d.default_class
        allowed = self.placement.zones[d.zone].backends
        tries = [backend] if backend is not None else [n for n in d.allowed_locations if n in allowed]
        last: Exception | None = None
        for b in tries:
            if self.placement._is_external(b) and approval is None:
                continue  # nothing leaves without an approval
            try:
                return self.placement.put(
                    data, zone=d.zone, kind=kind, actor=actor, backend=b,
                    meta=tags, boundary_class=cls, approval=approval,
                )  # fmt: skip
            except CapacityExceeded as exc:
                last = exc
        raise last or CapacityExceeded(f"department {name}: no allowed location can take it")


# ── scrub and capacity report ─────────────────────────────────────────────────
@dataclass(frozen=True)
class ScrubReport:
    checked: int
    missing: tuple[str, ...]
    corrupt: tuple[str, ...]
    backup_problems: tuple[str, ...]
    done: bool


def _write_state(path: Path, state: dict[str, Any]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(state, sort_keys=True), encoding="utf-8")
    os.replace(tmp, path)


def scrub(placement: Placement, *, state_path: str | Path, max_objects: int | None = None) -> ScrubReport:
    """Re-hash primaries and backups in hash order; resumable; reports, never repairs.

    Progress is saved after every object, so an interrupted pass resumes after the
    last object checked. A finished pass is recorded with ``done: true``; the next
    call starts a new pass. A corrupt or foreign state file is refused, not reset.
    """
    path = Path(state_path)
    state: dict[str, Any] = {"version": 1, "cursor": "", "checked": 0, "missing": [], "corrupt": [],
                             "backup_problems": [], "done": False}  # fmt: skip
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"scrub state {path} is corrupt; refusing to reset it") from exc
        if not isinstance(loaded, dict) or loaded.get("version") != 1:
            raise ValueError(f"scrub state {path} is not a scrub state file")
        if not loaded.get("done"):
            state = loaded
    done_now = 0
    for loc in placement.locations():
        if loc.sha256 <= state["cursor"]:
            continue
        if max_objects is not None and done_now >= max_objects:
            _write_state(path, state)
            return _report(state)
        try:
            ok = sha256_of(placement.backends[loc.backend].get(loc.sha256)) == loc.sha256
            if not ok:
                state["corrupt"].append(loc.sha256)
        except (FileNotFoundError, OSError, KeyError):
            state["missing"].append(loc.sha256)
        if loc.criticality == IRREPLACEABLE and placement.backup_state(loc.sha256, check=True) != "verified":
            state["backup_problems"].append(loc.sha256)
        state["cursor"] = loc.sha256
        state["checked"] += 1
        done_now += 1
        _write_state(path, state)
    state["done"] = True
    _write_state(path, state)
    return _report(state)


def _report(state: Mapping[str, Any]) -> ScrubReport:
    return ScrubReport(
        int(state["checked"]), tuple(state["missing"]), tuple(state["corrupt"]),
        tuple(state["backup_problems"]), bool(state["done"]),
    )  # fmt: skip


def capacity_report(placement: Placement, departments: DepartmentRegistry | None = None) -> dict[str, Any]:
    """What each location holds and has free, zone use, and how much is counted twice for backups."""
    locs = placement.locations()
    report: dict[str, Any] = {
        "total_capacity_bytes": placement.total_capacity(),
        "locations": {
            name: {
                "capacity_bytes": b.capacity_bytes,
                "used_bytes": b.usage(),
                "free_bytes": b.capacity_bytes - b.usage(),
                "external": bool(getattr(b, "external", False)),
            }
            for name, b in placement.backends.items()
        },
        "zones": {z: placement.zone_usage(z) for z in ZONE_NAMES},
        "irreplaceable_bytes": sum(loc.size for loc in locs if loc.criticality == IRREPLACEABLE),
        "backup_bytes": sum(loc.size for loc in locs if loc.backup == "verified"),
    }
    if departments is not None:
        report["departments"] = {
            d.name: {"used_bytes": departments.usage(d.name), "quota_bytes": d.quota_bytes}
            for d in departments.departments
        }
    return report


# ── the capacity planner's honest numbers ────────────────────────────────────
#: Planned content, owner's priority order. Sizes are bf16 weight sizes as the
#: owner stated them; "None" means nobody has measured it yet.
PLANNED_CONTENT: tuple[tuple[str, int | None, str, str], ...] = (
    ("Qwen3 4B + 8B weights (bf16), first", 24 * GB, "third_party_pinned", "reproducible (pinned manifest)"),
    ("Qwen3 32B weights (bf16), later", 66 * GB, "third_party_pinned", "reproducible (pinned manifest)"),
    ("Qwen3 30B-A3B weights (bf16), later", 61 * GB, "third_party_pinned", "reproducible (pinned manifest)"),
    ("Dukascopy local archive", None, "dukascopy", "restricted: never in git, an HF bucket or outside"),
    ("distillation / eval outputs, checkpoints, ingested vault documents", None, "own_research", "irreplaceable"),
    ("backups and snapshots", None, "registry_snapshot", "a second copy of every irreplaceable byte"),
)


def capacity_plan_text(capacity_bytes: int, irreplaceable_bytes: int = 0) -> str:
    known = sum(size for _n, size, _c, _r in PLANNED_CONTENT if size)
    lines = [
        f"Volume capacity considered: {format_size(capacity_bytes)}",
        "",
        "Planned content (owner's priority order):",
    ]
    for name, size, cls, rule in PLANNED_CONTENT:
        lines.append(f"  - {name}: {format_size(size) if size else 'size not measured'} [{cls}; {rule}]")
    lines += [
        "",
        f"Known sizes add up to {format_size(known)}; with the unmeasured items the planned content is "
        "about 150-200 GB. That is well under 1% of a 50-70 TB volume: the volume is sized for growth, "
        "not for this list.",
        "Backups: every irreplaceable byte is stored twice (primary on one location, verified copy on the "
        "other), so irreplaceable data consumes capacity twice. Pinned third-party weights need no backup.",
    ]
    if irreplaceable_bytes:
        lines.append(
            f"With {format_size(irreplaceable_bytes)} irreplaceable, {format_size(2 * irreplaceable_bytes)} "
            "of capacity is used by it and its backup."
        )
    lines += [
        "Cost: not estimated. This repository holds no price for disks, power or any service, and none is invented.",
        "Nothing has been downloaded or stored: this is a plan, not an inventory.",
    ]
    return "\n".join(lines)
