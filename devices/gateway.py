# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""devices/gateway.py — the local bridge, and why a stale one must not receive commands.

A cloud service cannot reach a home's Bluetooth radio. Something local has to
speak the radio and hold an outbound, authenticated connection; that is a
gateway, and it is a security boundary rather than plumbing:

* it has its own identity (``gateway_id``) and key fingerprint, rotated on a
  schedule and on suspicion;
* commands are bound to the identity that was healthy when they were dispatched,
  so a replaced or impersonated gateway cannot inherit a queue of pending
  physical actions (DEV-004);
* a gateway that is offline is a *reason* a capability is unreachable, not a
  silent retry — nothing here resends a physical action while a device's
  reachability is unknown (DEV-005).

No transport lives here. The adapter owns its socket; this module owns the
identity and the health arithmetic.
"""

from __future__ import annotations

import hmac
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any


class GatewayHealth(str, Enum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    OFFLINE = "offline"
    IDENTITY_MISMATCH = "identity_mismatch"
    DISABLED = "disabled"


class StaleGatewayError(RuntimeError):
    """Raised when a command is presented with a gateway identity that has rotated."""


@dataclass(frozen=True)
class Gateway:
    """A paired local bridge: identity, fingerprint, and the radios it fronts."""

    gateway_id: str
    fingerprint: str
    location_label: str
    transports: tuple[str, ...]
    registered_at: datetime
    last_seen_at: datetime | None = None
    disabled: bool = False
    notes: str = ""

    def as_dict(self, now: datetime | None = None) -> dict[str, Any]:
        now = now or datetime.now(timezone.utc)
        return {
            "gateway_id": self.gateway_id,
            "fingerprint": self.fingerprint[:16],
            "location_label": self.location_label,
            "transports": list(self.transports),
            "registered_at": self.registered_at.isoformat(),
            "last_seen_at": self.last_seen_at.isoformat() if self.last_seen_at else None,
            "silent_for_seconds": _seconds_between(self.last_seen_at, now),
            "health": self.health(now).value,
            "disabled": self.disabled,
            "notes": self.notes,
        }

    def health(
        self, now: datetime | None = None, *, degraded_after: int = 30, offline_after: int = 120
    ) -> GatewayHealth:
        if self.disabled:
            return GatewayHealth.DISABLED
        age = _seconds_between(self.last_seen_at, now or datetime.now(timezone.utc))
        if age is None:
            return GatewayHealth.OFFLINE
        if age > offline_after:
            return GatewayHealth.OFFLINE
        if age > degraded_after:
            return GatewayHealth.DEGRADED
        return GatewayHealth.HEALTHY

    def accepts_commands(self, now: datetime | None = None) -> tuple[bool, str]:
        health = self.health(now)
        if health is GatewayHealth.HEALTHY:
            return True, "gateway healthy"
        if health is GatewayHealth.DEGRADED:
            return True, "gateway degraded: last contact is recent but behind schedule"
        return False, f"gateway {self.gateway_id!r} is {health.value}; no command will be sent through it"


def _seconds_between(then: datetime | None, now: datetime) -> int | None:
    if then is None:
        return None
    return max(0, int((now - then).total_seconds()))


@dataclass
class GatewayRegistry:
    """Gateways, their rotation history, and the identity each device is bound to."""

    gateways: dict[str, Gateway] = field(default_factory=dict)
    # device_id -> (gateway_id, fingerprint) binding that commands must match
    bindings: dict[str, tuple[str, str]] = field(default_factory=dict)
    rotated: list[dict[str, str]] = field(default_factory=list)

    def register(self, gateway: Gateway) -> None:
        self.gateways[gateway.gateway_id] = gateway

    def bind(self, device_id: str, gateway_id: str) -> None:
        gw = self.gateways[gateway_id]
        self.bindings[device_id] = (gateway_id, gw.fingerprint)

    def rotate(
        self, gateway_id: str, new_fingerprint: str, *, now: datetime | None = None, reason: str = ""
    ) -> Gateway:
        """Replace a gateway's key. Every device bound to it is re-bound to the new key.

        Rotation is the event that voids in-flight work: anything dispatched under
        the old fingerprint must be re-authorized rather than delivered late.
        """
        now = now or datetime.now(timezone.utc)
        prior = self.gateways[gateway_id]
        rotated = Gateway(
            gateway_id=prior.gateway_id,
            fingerprint=new_fingerprint,
            location_label=prior.location_label,
            transports=prior.transports,
            registered_at=prior.registered_at,
            last_seen_at=prior.last_seen_at,
            disabled=prior.disabled,
            notes=prior.notes,
        )
        self.gateways[gateway_id] = rotated
        for device_id, (gid, _fp) in list(self.bindings.items()):
            if gid == gateway_id:
                self.bindings[device_id] = (gateway_id, new_fingerprint)
        self.rotated.append(
            {
                "gateway_id": gateway_id,
                "at": now.isoformat(),
                "reason": reason or "unspecified",
                "prior_fingerprint": prior.fingerprint[:16],
            }
        )
        return rotated

    def check_binding(self, device_id: str, gateway_id: str, fingerprint: str) -> tuple[bool, str]:
        """Refuse a command carrying an identity the device is no longer bound to."""
        bound = self.bindings.get(device_id)
        if bound is None:
            return False, f"{device_id!r} is not bound to any gateway"
        b_gateway, b_fingerprint = bound
        if b_gateway != gateway_id:
            return False, f"{device_id!r} is bound to {b_gateway!r}, not {gateway_id!r}"
        if not hmac.compare_digest(b_fingerprint.encode(), fingerprint.encode()):
            return False, (
                f"gateway {gateway_id!r} presented a fingerprint that does not match its current binding; "
                "it may have been replaced or impersonated"
            )
        return True, "binding matches"

    def device_errors(self, device_id: str, fingerprint: str, now: datetime | None = None) -> str | None:
        gw_id = self.bindings.get(device_id)
        if gw_id is None:
            return "no gateway carries this device"
        gw = self.gateways.get(gw_id[0])
        if gw is None:
            return f"gateway {gw_id[0]!r} is not registered"
        return None


def health_summary(gateways: dict[str, Gateway], now: datetime | None = None) -> dict[str, Any]:
    """Counts plus the identifiers of anything not healthy — never a bare average."""
    now = now or datetime.now(timezone.utc)
    counts: dict[str, int] = {h.value: 0 for h in GatewayHealth}
    troubled: list[dict[str, str]] = []
    for gw in gateways.values():
        h = gw.health(now)
        counts[h.value] += 1
        if h is not GatewayHealth.HEALTHY:
            ok, why = gw.accepts_commands(now)
            troubled.append(
                {"gateway_id": gw.gateway_id, "health": h.value, "reason": why, "accepts_commands": str(ok)}
            )
    return {
        "checked_at": now.isoformat(),
        "counts": counts,
        "not_healthy": troubled,
        "note": "A cloud Hub cannot reach a local radio without a healthy gateway here.",
    }


def stale_after(minutes: int) -> timedelta:
    """The default silent-for window used when a gateway has never phoned home."""
    return timedelta(minutes=minutes)
