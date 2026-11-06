# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""devices/registry.py — the catalog of what exists, what is enrolled, and what is proven.

This is the single place that can answer "can this be done?", and it answers with
a state rather than a boolean so the caller can say *why not*. It holds three
things apart on purpose:

* **classes** — device models an adapter understands (a capability catalog);
* **enrollments** — actual devices an owner paired, with fingerprints;
* **aspirations** — workflows the owner wants that no proof supports yet.

The headline counts are counts of records, never of working hardware. A registry
that reports "64 integrations" when it means "64 documented interfaces" is the
failure mode this module is written to avoid; :meth:`PlatformRegistry.headline`
therefore counts by certification and by enrollment, and names the aspirational
workflows in the same breath.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import Enum
from datetime import datetime, timezone
from typing import Any, Iterable

from .authority import Enrollment, Grant, ScopeVerdict, enrollment_conflicts, scope_verdict
from .manifest import (
    AspirationalWorkflow,
    Authority,
    Capability,
    DeviceClass,
    MotionSafetyRecord,
    capability_state,
    summarise,
)

logger = logging.getLogger(__name__)


class ConnectorStatus(str, Enum):
    """An adapter's life stage. Retirement is a state, not a deletion (EXT-160)."""

    ACTIVE = "active"
    DEPRECATED = "deprecated"  # still works, still tells you it is going away
    RETIRED = "retired"  # refuses, and names what replaced it


@dataclass(frozen=True)
class ConnectorLifecycle:
    """Who maintains an adapter, since when, and until when.

    A retired connector is refused rather than removed: an operator who has one
    configured needs to be *told* it is retired and what to move to, and a
    platform that silently drops it leaves them with a device that stops
    answering and no reason why.
    """

    adapter_id: str
    version: str
    status: ConnectorStatus
    since: datetime
    maintainer: str
    replacement_adapter_id: str = ""
    retirement_at: datetime | None = None
    notes: str = ""

    def accepts(self, *, now: datetime) -> tuple[bool, str]:
        if self.status is ConnectorStatus.RETIRED:
            move = f" Use {self.replacement_adapter_id!r} instead." if self.replacement_adapter_id else ""
            return False, f"adapter {self.adapter_id!r} v{self.version} is retired.{move}".rstrip()
        if self.retirement_at is not None and now >= self.retirement_at:
            return False, (
                f"adapter {self.adapter_id!r} v{self.version} reached its retirement date "
                f"({self.retirement_at.date().isoformat()}) and no longer dispatches"
            )
        if self.status is ConnectorStatus.DEPRECATED:
            return True, (
                f"adapter {self.adapter_id!r} v{self.version} is deprecated and still works; "
                "plan the move before its retirement date"
            )
        return True, "active"

    def as_dict(self, *, now: datetime) -> dict[str, Any]:
        ok, why = self.accepts(now=now)
        return {
            "adapter_id": self.adapter_id,
            "version": self.version,
            "status": self.status.value,
            "since": self.since.isoformat(),
            "maintainer": self.maintainer,
            "replacement_adapter_id": self.replacement_adapter_id or None,
            "retirement_at": self.retirement_at.isoformat() if self.retirement_at else None,
            "dispatches": ok,
            "reason": why,
            "notes": self.notes,
        }


@dataclass
class PlatformRegistry:
    """An in-memory registry. Persistence is the caller's business, not the contract's."""

    classes: dict[str, DeviceClass] = field(default_factory=dict)
    enrollments: dict[str, Enrollment] = field(default_factory=dict)
    grants: dict[str, Grant] = field(default_factory=dict)
    motions: dict[str, MotionSafetyRecord] = field(default_factory=dict)
    aspirations: dict[str, AspirationalWorkflow] = field(default_factory=dict)
    # device_id -> gateway_id currently authorized to carry its traffic
    gateway_for: dict[str, str] = field(default_factory=dict)
    name_index: dict[str, list[str]] = field(default_factory=dict)
    lifecycles: dict[str, ConnectorLifecycle] = field(default_factory=dict)

    # ── Registration ──────────────────────────────────────────────────────────

    def register_class(self, device_class: DeviceClass) -> None:
        self.classes[device_class.adapter_id] = device_class

    def register_aspiration(self, workflow: AspirationalWorkflow) -> None:
        self.aspirations[workflow.workflow_id] = workflow

    def enroll(self, enrollment: Enrollment) -> None:
        prior = self.enrollments.get(enrollment.device_id)
        if prior is not None and prior.fingerprint != enrollment.fingerprint:
            raise ValueError(
                f"{enrollment.device_id!r} is already enrolled with a different fingerprint; "
                "resolve the identity conflict before pairing"
            )
        if enrollment.adapter_id not in self.classes:
            raise ValueError(f"unknown adapter {enrollment.adapter_id!r}; register the device class first")
        self.enrollments[enrollment.device_id] = enrollment
        self.name_index.setdefault(enrollment.device_id, [])
        if enrollment.model:
            self.name_index.setdefault(enrollment.model.lower(), []).append(enrollment.device_id)

    def add_grant(self, grant: Grant) -> None:
        self.grants[grant.grant_id] = grant

    def set_motion_record(self, record: MotionSafetyRecord) -> None:
        self.motions[record.device_id] = record

    def bind_gateway(self, device_id: str, gateway_id: str) -> None:
        self.gateway_for[device_id] = gateway_id

    # ── Lookup and discovery ──────────────────────────────────────────────────

    def set_lifecycle(self, lifecycle: ConnectorLifecycle) -> None:
        self.lifecycles[lifecycle.adapter_id] = lifecycle

    def device_class(self, adapter_id: str) -> DeviceClass | None:
        return self.classes.get(adapter_id)

    def connector_state(self, adapter_id: str, *, now: datetime | None = None) -> dict[str, Any]:
        """Whether an adapter may still be used, and — if not — what to move to."""
        now = now or datetime.now(timezone.utc)
        lifecycle = self.lifecycles.get(adapter_id)
        if lifecycle is None:
            return {
                "adapter_id": adapter_id,
                "status": "unregistered",
                "dispatches": adapter_id in self.classes,
                "reason": "no lifecycle record: this adapter predates lifecycle tracking and is used as-is",
            }
        return lifecycle.as_dict(now=now)

    def connector_inventory(self, *, now: datetime | None = None) -> dict[str, Any]:
        """Every adapter with its life stage — the operator view of what is ending."""
        now = now or datetime.now(timezone.utc)
        rows = [self.connector_state(a, now=now) for a in sorted(self.classes)]
        return {
            "as_of": now.isoformat(),
            "connectors": rows,
            "retiring_soon": [
                r for r in rows if r.get("retirement_at") and r["status"] != ConnectorStatus.RETIRED.value
            ],
            "retired": [r for r in rows if r["status"] == ConnectorStatus.RETIRED.value],
            "statement": (
                "A retired adapter is refused with its replacement named, never removed silently: an operator "
                "whose device stops answering deserves the reason."
            ),
        }

    def discover(self, query: str, *, owner: str, grants: Iterable[Grant] | None = None) -> dict[str, Any]:
        """Find devices by name or model **within the caller's authorized scope**.

        Devices outside the scope are not returned as redacted rows — they are not
        returned at all, and the count of excluded matches is reported so an
        operator can tell "no such device" from "not yours" (DEV-001).
        """
        grants = list(grants if grants is not None else self.grants.values())
        needle = (query or "").strip().lower()
        matches: list[dict[str, Any]] = []
        excluded = 0
        ambiguous: list[str] = []

        for device_id, e in self.enrollments.items():
            haystack = " ".join(filter(None, [device_id, e.model, e.adapter_id, e.device_account])).lower()
            if needle and needle not in haystack:
                continue
            if e.owner != owner:
                excluded += 1
                continue
            verdict, grant, reason = scope_verdict(
                e, grants, device_id=device_id, authority=Authority.READ, owner=owner
            )
            if verdict is not ScopeVerdict.ALLOWED:
                excluded += 1
                continue
            matches.append(
                {
                    "device_id": device_id,
                    "adapter_id": e.adapter_id,
                    "model": e.model,
                    "owner": e.owner,
                    "fingerprint": e.fingerprint[:12],
                    "grant_id": grant.grant_id if grant else None,
                    "reason": reason,
                }
            )

        if needle:
            same_name = [m["device_id"] for m in matches if m["device_id"].split(":")[-1] == needle]
            if len(same_name) > 1:
                ambiguous = same_name

        return {
            "query": query,
            "matches": matches,
            "ambiguous_ids": ambiguous,
            "excluded_outside_scope": excluded,
            "note": (
                "Duplicates share a name and must be addressed by full device id."
                if ambiguous
                else "Only devices inside this account's grants are listed."
            ),
        }

    def capabilities(self, device_id: str, *, owner: str, grants: Iterable[Grant] | None = None) -> dict[str, Any]:
        """Every operation this device could be asked for, each with its honest state."""
        grants = list(grants if grants is not None else self.grants.values())
        e = self.enrollments.get(device_id)
        if e is None:
            return {"device_id": device_id, "state": "unknown_device", "operations": []}
        dc = self.classes.get(e.adapter_id)
        if dc is None:
            return {"device_id": device_id, "state": "no_adapter", "operations": []}

        reachable = device_id in self.gateway_for
        ops: list[Capability] = []
        for spec in dc.commands:
            cap = capability_state(
                dc,
                device_id,
                spec.name,
                firmware=e.firmware,
                region=e.region,
                reachable=reachable,
            )
            verdict, _grant, reason = scope_verdict(
                e, grants, device_id=device_id, authority=spec.authority, owner=owner
            )
            if verdict is not ScopeVerdict.ALLOWED and cap.state.name == "READY":
                cap = Capability(
                    cap.device_id,
                    cap.adapter_id,
                    cap.operation,
                    cap.authority,
                    cap.state,
                    reason,
                    cap.missing,
                )
            ops.append(cap)

        motion_record = self.motions.get(device_id)
        return {
            "device_id": device_id,
            "adapter_id": e.adapter_id,
            "model": e.model,
            "firmware": e.firmware,
            "certification": dc.certification.value,
            "reachable": reachable,
            "motion_authority_missing": list(motion_record.missing())
            if motion_record
            else [
                "a validated device-local controller",
                "an operating envelope",
                "a supervision policy",
                "a tested stop mechanism",
                "a named accountable operator",
                "recorded safety evidence",
            ],
            "operations": [o.as_dict() for o in ops],
        }

    def catalog(self) -> dict[str, Any]:
        """Adapters and models, with per-model proof state and named limitations."""
        rows: list[dict[str, Any]] = []
        for dc in sorted(self.classes.values(), key=lambda c: (c.brand, c.model)):
            rows.append(
                {
                    "adapter_id": dc.adapter_id,
                    "adapter_version": dc.adapter_version,
                    "brand": dc.brand,
                    "model": dc.model,
                    "transports": list(dc.transports),
                    "regions": list(dc.regions),
                    "certification": dc.certification.value,
                    "firmware_proven": list(dc.firmware_proven),
                    "reads": [{"metric": r.metric, "unit": r.unit, "kind": r.kind} for r in dc.reads],
                    "commands": [
                        {
                            "name": c.name,
                            "authority": c.authority.value,
                            "deadline_ms": c.deadline_ms,
                            "parameters": [
                                {
                                    "name": p.name,
                                    "type": p.type,
                                    "unit": p.unit,
                                    "minimum": p.minimum,
                                    "maximum": p.maximum,
                                    "choices": list(p.choices),
                                    "required": p.required,
                                }
                                for p in c.parameters
                            ],
                        }
                        for c in dc.commands
                    ],
                    "certification_evidence": list(dc.certification_evidence),
                    "limitations": list(dc.limitations),
                    "document_sources": list(dc.document_sources),
                }
            )
        return {"adapters": rows, "headline": self.headline()}

    def headline(self) -> dict[str, Any]:
        """Counts that cannot be mistaken for delivered hardware."""
        by_cert = summarise(self.classes.values())
        motion_devices = sum(
            1 for did, dc in self._enrolled_classes() if self.motions.get(did) and self.motions[did].complete
        )
        return {
            "device_classes": len(self.classes),
            "classes_by_certification": by_cert,
            "enrolled_devices": len(self.enrollments),
            "grants": len(self.grants),
            "bound_gateways": len(set(self.gateway_for.values())),
            "devices_with_complete_motion_authority": motion_devices,
            "aspirational_workflows": len(self.aspirations),
            "statement": (
                "These are catalog and enrollment counts. A device class is not a working adapter: "
                "only classes at hardware_verified, on firmware they were proven against, can dispatch."
            ),
        }

    def identity_conflicts(self) -> list[str]:
        """Spoofed or re-flashed identities, plus duplicate display names (DEV-001)."""
        conflicts = enrollment_conflicts(self.enrollments)
        by_fingerprint: dict[str, list[str]] = {}
        for device_id, e in self.enrollments.items():
            if e.fingerprint:
                by_fingerprint.setdefault(e.fingerprint, []).append(device_id)
        for fingerprint, ids in by_fingerprint.items():
            if len(ids) > 1:
                conflicts.append(
                    f"fingerprint {fingerprint[:12]!r} is presented by {len(ids)} device ids: {', '.join(sorted(ids))}"
                )
        return conflicts

    def names_in_use(self) -> dict[str, list[str]]:
        """Model names with more than one enrolled device, for addressing ambiguity."""
        out: dict[str, list[str]] = {}
        for device_id, e in self.enrollments.items():
            if e.model:
                out.setdefault(e.model.lower(), []).append(device_id)
        return {k: sorted(v) for k, v in out.items() if len(v) > 1}

    def _enrolled_classes(self) -> Iterable[tuple[str, DeviceClass]]:
        for device_id, e in self.enrollments.items():
            dc = self.classes.get(e.adapter_id)
            if dc is not None:
                yield device_id, dc


def empty_registry() -> PlatformRegistry:
    """A registry with nothing in it.

    Deliberately the default: this platform ships with **no** device adapters, so
    the first honest answer to "what can it control?" is "nothing yet", and every
    capability arrives with its evidence.
    """
    return PlatformRegistry()
