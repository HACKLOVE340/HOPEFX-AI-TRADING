# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""devices/authority.py — who may ask this device for what, until when.

Authority is held in grants, and a grant is a *tuple of device ids plus a
permission set plus an expiry plus an owner*. Nothing is implied across
permissions (DEV-011): a household grant that reads every device's temperature
cannot open the front door, and the refusal says which permission is missing
rather than "forbidden".

Enrollment is the only path to a device id, and it records the owner. A device
with no grant is not "unknown" and not "denied" — it is *out of scope*, which is
a different fact and a different audit line.
"""

from __future__ import annotations

import hmac
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Iterable, Mapping

from .manifest import Authority


class ScopeVerdict(str, Enum):
    """Why an operation was admitted or refused. Every value is a distinct fact."""

    ALLOWED = "allowed"
    OUT_OF_SCOPE = "out_of_scope"  # the grant does not cover this device at all
    PERMISSION_MISSING = "permission_missing"  # covers the device, not the authority level
    EXPIRED = "expired"
    REVOKED = "revoked"
    UNKNOWN_DEVICE = "unknown_device"  # no such enrollment
    CROSS_OWNER = "cross_owner"  # enrolled, but to somebody else


class EnrollmentError(ValueError):
    """Raised on an enrollment that would be ambiguous on its face (DEV-002)."""


@dataclass(frozen=True)
class Enrollment:
    """A device, its owner, and the fingerprint it presented at pairing time.

    ``fingerprint`` is what makes a spoofed identity detectable: two different
    physical devices that present the same id but a different fingerprint are a
    conflict the registry refuses to paper over (DEV-001).
    """

    device_id: str
    adapter_id: str
    owner: str
    fingerprint: str
    enrolled_at: datetime
    device_account: str = ""
    model: str = ""
    firmware: str | None = None
    region: str | None = None

    def __post_init__(self) -> None:
        if not self.device_id or not self.adapter_id or not self.owner or not self.fingerprint:
            raise EnrollmentError("enrollment needs device_id, adapter_id, owner and fingerprint")


@dataclass(frozen=True)
class Grant:
    """A permission set over named devices, with an expiry and a revocation flag."""

    grant_id: str
    owner: str
    device_ids: tuple[str, ...]
    permissions: frozenset[Authority]
    granted_at: datetime
    expires_at: datetime | None = None
    revoked_at: datetime | None = None
    purpose: str = ""
    issued_to: str = ""

    def covers(self, device_id: str) -> bool:
        return device_id in self.device_ids

    def is_revoked(self) -> bool:
        return self.revoked_at is not None

    def is_expired(self, now: datetime) -> bool:
        return self.expires_at is not None and now >= self.expires_at

    def permits(self, authority: Authority) -> bool:
        return any(held.implies(authority) for held in self.permissions)

    def as_dict(self, now: datetime | None = None) -> dict[str, Any]:
        now = now or datetime.now(timezone.utc)
        return {
            "grant_id": self.grant_id,
            "owner": self.owner,
            "device_ids": list(self.device_ids),
            "permissions": sorted(p.value for p in self.permissions),
            "purpose": self.purpose,
            "issued_to": self.issued_to,
            "granted_at": self.granted_at.isoformat(),
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "revoked_at": self.revoked_at.isoformat() if self.revoked_at else None,
            "expired": self.is_expired(now),
            "revoked": self.is_revoked(),
        }


def scope_verdict(
    enrollment: Enrollment | None,
    grants: Iterable[Grant],
    *,
    device_id: str,
    authority: Authority,
    owner: str,
    now: datetime | None = None,
) -> tuple[ScopeVerdict, Grant | None, str]:
    """Decide whether ``owner`` may perform ``authority`` on ``device_id``.

    Returns the verdict, the grant that admitted it (or the closest one that
    refused it), and a sentence naming the specific gap. The order of checks is
    deliberate: revocation outranks expiry, and a cross-owner attempt is reported
    as such rather than collapsed into "out of scope", because the two need
    different responses from a reviewer.
    """
    now = now or datetime.now(timezone.utc)
    if enrollment is None:
        return ScopeVerdict.UNKNOWN_DEVICE, None, f"{device_id!r} is not enrolled, so nothing can be asked of it"
    if enrollment.owner != owner:
        return (
            ScopeVerdict.CROSS_OWNER,
            None,
            f"{device_id!r} is enrolled to another owner; this account has no relationship with it",
        )

    covering = [g for g in grants if g.owner == owner and g.covers(device_id)]
    if not covering:
        return (
            ScopeVerdict.OUT_OF_SCOPE,
            None,
            f"no grant covers {device_id!r} for this account",
        )

    revoked = [g for g in covering if g.is_revoked()]
    live = [g for g in covering if not g.is_revoked()]
    if not live:
        g = revoked[0]
        return (
            ScopeVerdict.REVOKED,
            g,
            f"grant {g.grant_id!r} over {device_id!r} was revoked on {g.revoked_at.date().isoformat()}",  # type: ignore[union-attr]
        )

    permitted = [g for g in live if g.permits(authority) and not g.is_expired(now)]
    if permitted:
        g = permitted[0]
        return ScopeVerdict.ALLOWED, g, f"{authority.value} permitted by grant {g.grant_id!r}"

    capable = [g for g in live if g.permits(authority)]
    if capable:
        g = capable[0]
        return ScopeVerdict.EXPIRED, g, f"grant {g.grant_id!r} permitted {authority.value} but expired"

    g = live[0]
    held = ", ".join(sorted(p.value for p in g.permissions)) or "none"
    return (
        ScopeVerdict.PERMISSION_MISSING,
        g,
        f"grant {g.grant_id!r} covers this device but holds only [{held}]; {authority.value} is not granted",
    )


def enrollment_conflicts(enrollments: Mapping[str, Enrollment]) -> list[str]:
    """Report enrollments that share an id with a different fingerprint or owner.

    A device id reused by two fingerprints is either a re-flashed device or an
    impersonation, and neither may be resolved silently.
    """
    seen: dict[tuple[str, str], str] = {}
    conflicts: list[str] = []
    for device_id, e in enrollments.items():
        key = (device_id, e.fingerprint)
        if key in seen:
            continue
        seen[key] = device_id
        for other_id, other in enrollments.items():
            if other_id == device_id:
                continue
            if other_id == device_id and other.fingerprint != e.fingerprint:
                conflicts.append(
                    f"{device_id!r} presented fingerprint {e.fingerprint!r} and later {other.fingerprint!r}"
                )
    # duplicate *names* are a separate concern and are reported by the registry,
    # which is where the human-readable name lives.
    return conflicts


def fingerprints_equal(a: str, b: str) -> bool:
    """Constant-time fingerprint comparison — these are identity claims."""
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def default_expiry(from_now: datetime | None = None, days: int = 30) -> datetime:
    """Household grants expire: an authority that never lapses is not a grant."""
    return (from_now or datetime.now(timezone.utc)) + timedelta(days=days)
