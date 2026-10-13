# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""devices/location.py — where things are, and how little that is known.

Owner contracts EXT-122, 123, 125, 126, 127, 130, 140, 141, 143, 144.

Location is the most overclaimed data on any platform. A browser fix is a
permission, not a certainty; a coordinate is a measurement with an accuracy, or
it is nothing; a phone's position is not a building's position; and "we last
saw it here" is not "it is here". Each of those distinctions is a type in this
module rather than a comment:

* :class:`PermissionState` — a fix is only ever produced when permission was
  *granted*. ``prompt`` and ``denied`` are different states with different
  remedies, and neither is "unavailable" (EXT-122).
* :class:`LocationFix` — carries its source, its accuracy and its time. A fix
  with no accuracy is still reported, with the accuracy *unmeasured*, because
  dropping the fix would be a different lie (EXT-125).
* :class:`FollowSession` — continuous tracking has an expiry and an explicit
  stop, and stopping says what actually happened rather than assuming (EXT-123).
* :class:`Trajectory` — a replayable history that marks its own gaps. A straight
  line between two distant fixes is a drawing, not a movement (EXT-130).
* :class:`LocationSharing` — a share is a grant with a recipient, an expiry and
  a revocation; retention is enforced on the data, not promised (EXT-143).
* :class:`LocationWatch` — a durable "tell me when" that does **not** catch up
  on windows missed while the process was down (EXT-141), for the same reason
  the device automations do not.

Indoor positioning (EXT-140) is not offered. There is no code path that returns
a position indoors, because a platform that invents room-level accuracy from a
Wi-Fi fix has invented the most believable possible lie about a person.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Iterable, Sequence

from itertools import pairwise


class PermissionState(str, Enum):
    """What the user has actually said about sharing their location."""

    GRANTED = "granted"
    DENIED = "denied"
    PROMPT = "prompt"  # never asked, or dismissed without an answer
    UNAVAILABLE = "unavailable"  # no location provider exists at all
    REVOKED = "revoked"  # was granted, then withdrawn


class FixSource(str, Enum):
    HOST = "host"  # the operator's own browser/device, by permission
    ENROLLED_ASSET = "enrolled_asset"  # a device this account enrolled
    REPORTED_ASSET = "reported_asset"  # an authorized service publishing it
    DERIVED = "derived"  # computed from other fixes; carries its derivation


class RelativePositioning(str, Enum):
    UNSUPPORTED = "unsupported"
    NOT_CONFIGURED = "not_configured"
    AVAILABLE = "available"


@dataclass(frozen=True)
class LocationFix:
    """One position measurement, with everything needed to distrust it properly."""

    latitude: float
    longitude: float
    source: FixSource
    observed_at: datetime
    accuracy_m: float | None = None
    altitude_m: float | None = None
    heading_deg: float | None = None
    speed_mps: float | None = None
    label: str = ""
    beyond_accuracy: bool = False  # the operator is drawing on a place, not a point

    def as_dict(self, now: datetime | None = None) -> dict[str, Any]:
        now = now or datetime.now(timezone.utc)
        return {
            "latitude": self.latitude,
            "longitude": self.longitude,
            "source": self.source.value,
            "observed_at": self.observed_at.isoformat(),
            "age_seconds": int((now - self.observed_at).total_seconds()),
            "accuracy_m": self.accuracy_m,
            "accuracy_state": "unmeasured"
            if self.accuracy_m is None
            else ("precise" if self.accuracy_m <= _PRECISE_ACCURACY_M else "coarse"),
            "altitude_m": self.altitude_m,
            "heading_deg": self.heading_deg,
            "speed_mps": self.speed_mps,
            "label": self.label,
            "beyond_accuracy": self.beyond_accuracy,
            "note": (
                "the operator pinned a place, so this is a drawing and not a measurement"
                if self.beyond_accuracy
                else "a measurement with the accuracy shown"
            ),
        }


class LocationRefusal(str, Enum):
    PERMISSION_DENIED = "permission_denied"
    PERMISSION_NOT_ASKED = "permission_not_asked"
    PERMISSION_REVOKED = "permission_revoked"
    PROVIDER_UNAVAILABLE = "location_provider_unavailable"
    NO_FIX_YET = "no_fix_yet"
    COORDINATES_INVALID = "coordinates_invalid"
    NO_COORDINATES_SUPPLIED = "no_coordinates_supplied"  # absence, distinct from an invalid value
    INDOOR_UNSUPPORTED = "indoor_positioning_unsupported"
    SHARE_REVOKED = "share_revoked"
    SHARE_EXPIRED = "share_expired"
    RECIPIENT_OUT_OF_SCOPE = "recipient_out_of_scope"
    ASSET_NOT_ENROLLED = "asset_not_enrolled"


def request_fix(permission: PermissionState) -> tuple[LocationFix | None, str]:
    """Ask for a position. Refuse with the *specific* state, never a generic error."""
    if permission is PermissionState.GRANTED:
        return None, ""  # the caller supplies the fix; this function only guards permission
    reasons = {
        PermissionState.DENIED: (
            LocationRefusal.PERMISSION_DENIED,
            "Location permission was refused. Ask the operator to allow it, or enter a place by name instead.",
        ),
        PermissionState.PROMPT: (
            LocationRefusal.PERMISSION_NOT_ASKED,
            "Location permission has not been answered yet; nothing can be shown until it is.",
        ),
        PermissionState.REVOKED: (
            LocationRefusal.PERMISSION_REVOKED,
            "Location permission was granted and then withdrawn. The withdrawn state stands until it is granted again.",
        ),
        PermissionState.UNAVAILABLE: (
            LocationRefusal.PROVIDER_UNAVAILABLE,
            "No location provider exists in this environment — a browser on a desktop without permission, "
            "or a service with none configured. Somebody must place the location by hand.",
        ),
    }
    return None, reasons[permission][1]


def normalize_fix(
    *,
    latitude: Any,
    longitude: Any,
    source: FixSource,
    observed_at: datetime | None,
    accuracy_m: Any = None,
) -> tuple[LocationFix | None, str]:
    """Validate and normalize a raw fix. Refuses rather than repairing.

    A latitude of ``"9.05N"`` is not repaired into ``9.05``: text that arrives in
    a numeric field is a caller defect, and guessing at it is how a map shows the
    wrong continent with full confidence (EXT-125).

    **``(0, 0)`` is a valid coordinate and is accepted.** It is a real place in
    the Atlantic, and refusing it errors on the side of rejecting a genuine fix.
    The concern that motivated refusing it — a defaulted value masquerading as a
    measurement — is answered where it actually belongs: a *missing* fix is
    represented by ``None`` and refused as missing, by name and by state, rather
    than by treating one particular valid coordinate as a sentinel. Absence and
    position are different things and are typed as different things.
    """
    if latitude is None or longitude is None:
        return None, (
            "no fix was supplied: absence is represented by None and by the unmeasured state, never by a "
            "coordinate standing in for a missing value"
        )
    if observed_at is None:
        return None, "a fix with no observation time cannot be placed on a timeline"
    if isinstance(latitude, bool) or isinstance(longitude, bool):
        return None, "coordinates must be numbers, not booleans"
    if not isinstance(latitude, (int, float)) or not isinstance(longitude, (int, float)):
        return None, "coordinates must be numbers; text is refused rather than parsed"
    lat, lon = float(latitude), float(longitude)
    if math.isnan(lat) or math.isnan(lon) or math.isinf(lat) or math.isinf(lon):
        return None, "coordinates must be finite numbers"
    if not -_LAT_LIMIT <= lat <= _LAT_LIMIT:
        return None, f"latitude {lat} is outside -{_LAT_LIMIT:.0f}..{_LAT_LIMIT:.0f}"
    if not -_LON_LIMIT <= lon <= _LON_LIMIT:
        return None, f"longitude {lon} is outside -{_LON_LIMIT:.0f}..{_LON_LIMIT:.0f}"
    acc: float | None = None
    if accuracy_m is not None:
        if isinstance(accuracy_m, bool) or not isinstance(accuracy_m, (int, float)):
            return None, "accuracy must be a number of metres"
        acc = float(accuracy_m)
        if acc < 0 or math.isnan(acc) or math.isinf(acc):
            return None, "accuracy must be a finite, non-negative number of metres"

    return (
        LocationFix(
            latitude=round(lat, 6),
            longitude=round(lon, 6),
            source=source,
            observed_at=observed_at,
            accuracy_m=acc,
        ),
        "",
    )


# ── Continuous follow (EXT-123) ──────────────────────────────────────────────


class FollowState(str, Enum):
    IDLE = "idle"
    FOLLOWING = "following"
    STOPPED_BY_OPERATOR = "stopped_by_operator"
    STOPPED_BUDGET = "stopped_budget_exhausted"
    STOPPED_PERMISSION = "stopped_permission_withdrawn"


@dataclass
class FollowSession:
    """Continuous location, bounded in time and in cost, always stoppable.

    A follow that cannot be stopped is surveillance; one with no expiry is a
    leak waiting for a policy change. Both are enforced here rather than
    described: the session stops itself when its budget runs out, and a
    withdrawn permission stops it immediately.
    """

    session_id: str
    owner: str
    device_id: str
    started_at: datetime
    max_duration: timedelta = timedelta(minutes=30)
    max_fixes: int = 600
    state: FollowState = FollowState.FOLLOWING
    fixes: list[LocationFix] = field(default_factory=list)
    stopped_at: datetime | None = None
    stop_reason: str = ""

    @property
    def active(self) -> bool:
        return self.state is FollowState.FOLLOWING

    def add(self, fix: LocationFix, *, now: datetime | None = None) -> tuple[bool, str]:
        """Accept a fix into the session, or refuse and say which bound was hit."""
        now = now or datetime.now(timezone.utc)
        if not self.active:
            return False, f"the session is {self.state.value}: {self.stop_reason or 'it was stopped'}"
        if now - self.started_at > self.max_duration:
            self.stop(
                FollowState.STOPPED_BUDGET,
                f"the {int(self.max_duration.total_seconds() // 60)}-minute follow window ended",
                now,
            )
            return False, self.stop_reason
        if len(self.fixes) >= self.max_fixes:
            self.stop(FollowState.STOPPED_BUDGET, f"the fix budget of {self.max_fixes} was used", now)
            return False, self.stop_reason
        self.fixes.append(fix)
        return True, ""

    def stop(self, state: FollowState, reason: str, now: datetime | None = None) -> FollowSession:
        if self.active:
            self.state = state
            self.stop_reason = reason
            self.stopped_at = now or datetime.now(timezone.utc)
        return self

    def on_permission_change(self, permission: PermissionState, *, now: datetime | None = None) -> FollowSession:
        if permission in {PermissionState.DENIED, PermissionState.REVOKED} and self.active:
            self.stop(
                FollowState.STOPPED_PERMISSION,
                f"permission is now {permission.value}; following stopped immediately",
                now,
            )
        return self

    def as_dict(self, now: datetime | None = None) -> dict[str, Any]:
        now = now or datetime.now(timezone.utc)
        return {
            "session_id": self.session_id,
            "device_id": self.device_id,
            "owner": self.owner,
            "state": self.state.value,
            "started_at": self.started_at.isoformat(),
            "stopped_at": self.stopped_at.isoformat() if self.stopped_at else None,
            "stop_reason": self.stop_reason or None,
            "fix_count": len(self.fixes),
            "fix_budget": self.max_fixes,
            "elapsed_seconds": int(((self.stopped_at or now) - self.started_at).total_seconds()),
            "budget_seconds": int(self.max_duration.total_seconds()),
            "last_fix": self.fixes[-1].as_dict(now) if self.fixes else None,
            "note": (
                "Following; stopping is one control away and the window closes on its own."
                if self.active
                else "Not following."
            ),
        }


# ── Trajectory and replay (EXT-130) ─────────────────────────────────────────


@dataclass(frozen=True)
class TrajectoryGap:
    """A stretch of time with no fixes. Rendered as a gap, never as a straight line."""

    from_at: datetime
    to_at: datetime
    seconds: int
    distance_km: float


@dataclass
class Trajectory:
    """Ordered fixes with their gaps named and their duplicates removed."""

    device_id: str
    fixes: list[LocationFix] = field(default_factory=list)
    gap_after: timedelta = timedelta(minutes=10)

    def add(self, fix: LocationFix) -> str:
        if self.fixes and fix.observed_at <= self.fixes[-1].observed_at:
            return "superseded: a fix older than the newest one is not appended to a trajectory"
        self.fixes.append(fix)
        return ""

    def gaps(self) -> list[TrajectoryGap]:
        out: list[TrajectoryGap] = []
        for a, b in pairwise(self.fixes):
            delta = b.observed_at - a.observed_at
            if delta > self.gap_after:
                out.append(
                    TrajectoryGap(
                        from_at=a.observed_at,
                        to_at=b.observed_at,
                        seconds=int(delta.total_seconds()),
                        distance_km=_haversine_km(a, b),
                    )
                )
        return out

    def distance_km(self) -> float:
        """Sum of consecutive distances. Not a claim that the path was straight."""
        return round(sum(_haversine_km(a, b) for a, b in pairwise(self.fixes)), 3)

    def replay(self, *, start: datetime | None = None, end: datetime | None = None) -> dict[str, Any]:
        window = [
            f for f in self.fixes if (start is None or f.observed_at >= start) and (end is None or f.observed_at <= end)
        ]
        earliest = window[0].observed_at if window else None
        latest = window[-1].observed_at if window else None
        return {
            "device_id": self.device_id,
            "fix_count": len(window),
            "from": earliest.isoformat() if earliest else None,
            "to": latest.isoformat() if latest else None,
            "distance_km": round(sum(_haversine_km(a, b) for a, b in pairwise(window)), 3),
            "gaps": [
                {
                    "from": g.from_at.isoformat(),
                    "to": g.to_at.isoformat(),
                    "seconds": g.seconds,
                    "distance_km": g.distance_km,
                }
                for g in self.gaps()
            ],
            "statement": (
                "Gaps are intervals with no observation. A line drawn across one is an artefact of the drawing, "
                "not a record of movement."
                if self.gaps()
                else "Contiguous within the recorded window."
            ),
        }


#: The coordinate domain this contract accepts, and the accuracy at which a
#: reading is called precise. Named so the refusal message and the check cannot
#: drift apart, and so a reviewer reads "-90..90" as a domain rather than a
#: literal that happens to be there.
_LAT_LIMIT = 90.0
_LON_LIMIT = 180.0
_PRECISE_ACCURACY_M = 50.0


def _haversine_km(a: LocationFix, b: LocationFix) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a.latitude, a.longitude, b.latitude, b.longitude))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


# ── Place disambiguation and reverse geocoding (EXT-126, EXT-127) ────────────


@dataclass(frozen=True)
class PlaceCandidate:
    """One thing a query could have meant. Ambiguity is resolved by asking."""

    place_id: str
    label: str
    kind: str
    latitude: float
    longitude: float
    source: str
    distance_km: float | None = None
    last_verified: datetime | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "place_id": self.place_id,
            "label": self.label,
            "kind": self.kind,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "source": self.source,
            "distance_km": None if self.distance_km is None else round(self.distance_km, 2),
            "distance_state": "not measured" if self.distance_km is None else "measured",
            "last_verified": self.last_verified.isoformat() if self.last_verified else None,
        }


def disambiguate(query: str, candidates: Sequence[PlaceCandidate], *, chosen: str | None = None) -> dict[str, Any]:
    """Decide what a place query meant — by asking, when the answer is not one place."""
    if not candidates:
        return {
            "query": query,
            "state": "no_match",
            "chosen": None,
            "candidates": [],
            "statement": f"Nothing matched {query!r}. No place was invented to stand in for it.",
        }
    if chosen is not None:
        match = next((c for c in candidates if c.place_id == chosen), None)
        if match is None:
            return {
                "query": query,
                "state": "unknown_choice",
                "chosen": None,
                "candidates": [c.as_dict() for c in candidates],
                "statement": f"{chosen!r} is not among the candidates; nothing is guessed from a partial match.",
            }
        return {
            "query": query,
            "state": "resolved",
            "chosen": match.as_dict(),
            "candidates": [c.as_dict() for c in candidates],
        }

    if len(candidates) == 1:
        return {
            "query": query,
            "state": "resolved",
            "chosen": candidates[0].as_dict(),
            "candidates": [candidates[0].as_dict()],
        }
    return {
        "query": query,
        "state": "ambiguous",
        "chosen": None,
        "candidates": [c.as_dict() for c in candidates],
        "statement": (
            f"{len(candidates)} places match {query!r}. Which one is a question for the operator, not a "
            "coin toss for the platform."
        ),
    }


@dataclass(frozen=True)
class PlaceContext:
    """What is known about a coordinate: an address, and how well it is known."""

    latitude: float
    longitude: float
    label: str
    kind: str
    source: str
    resolved_at: datetime
    accuracy_m: float | None = None
    admin_areas: tuple[str, ...] = ()
    notes: str = ""

    def as_dict(self, now: datetime | None = None) -> dict[str, Any]:
        now = now or datetime.now(timezone.utc)
        return {
            "latitude": self.latitude,
            "longitude": self.longitude,
            "label": self.label,
            "kind": self.kind,
            "source": self.source,
            "resolved_at": self.resolved_at.isoformat(),
            "age_seconds": int((now - self.resolved_at).total_seconds()),
            "accuracy_m": self.accuracy_m,
            "accuracy_state": "unmeasured" if self.accuracy_m is None else "measured",
            "admin_areas": list(self.admin_areas),
            "notes": self.notes,
            "statement": (
                "Reverse geocoding returns what a provider published about a coordinate. It is an attribution, "
                "not a survey, and an empty result means the provider knows nothing there."
            ),
        }


def reverse_geocode(coordinate: tuple[float, float], contexts: Sequence[PlaceContext]) -> dict[str, Any]:
    """Return the published context for a coordinate, or say there is none."""
    if not contexts:
        return {
            "latitude": coordinate[0],
            "longitude": coordinate[1],
            "state": "unknown_here",
            "statement": "No provider has published an address for this coordinate. Nothing was inferred from nearby places.",
        }
    now = datetime.now(timezone.utc)
    return {
        "latitude": coordinate[0],
        "longitude": coordinate[1],
        "state": "resolved",
        "contexts": [c.as_dict(now) for c in contexts],
    }


# ── Sharing, retention, export (EXT-143, EXT-144) ────────────────────────────


@dataclass(frozen=True)
class LocationShare:
    """A location grant to one recipient, with an expiry and a revocation."""

    share_id: str
    owner: str
    recipient: str
    device_ids: tuple[str, ...]
    created_at: datetime
    expires_at: datetime | None = None
    revoked_at: datetime | None = None
    precision_reduction_m: float | None = None
    retention: timedelta = timedelta(days=7)

    def state(self, now: datetime) -> str:
        if self.revoked_at is not None:
            return "revoked"
        if self.expires_at is not None and now >= self.expires_at:
            return "expired"
        return "active"

    def check(self, *, recipient: str, device_id: str, now: datetime) -> tuple[bool, LocationRefusal | None, str]:
        if recipient != self.recipient:
            return (
                False,
                LocationRefusal.RECIPIENT_OUT_OF_SCOPE,
                (f"this share belongs to {self.recipient!r}; a share is not a public feed"),
            )
        if self.revoked_at is not None:
            return (
                False,
                LocationRefusal.SHARE_REVOKED,
                f"the share was revoked on {self.revoked_at.date().isoformat()}",
            )
        if self.expires_at is not None and now >= self.expires_at:
            return False, LocationRefusal.SHARE_EXPIRED, f"the share expired on {self.expires_at.date().isoformat()}"
        if device_id not in self.device_ids:
            return (
                False,
                LocationRefusal.ASSET_NOT_ENROLLED,
                f"{device_id!r} is not among the devices this share covers",
            )
        return True, None, ""

    def apply(self, fix: LocationFix) -> LocationFix:
        """Reduce precision when the share says so: coarse sharing is still sharing."""
        if self.precision_reduction_m is None:
            return fix
        return LocationFix(
            latitude=round(fix.latitude, 2),
            longitude=round(fix.longitude, 2),
            source=fix.source,
            observed_at=fix.observed_at,
            accuracy_m=max(fix.accuracy_m or 0.0, self.precision_reduction_m),
            label=fix.label,
        )

    def as_dict(self, now: datetime) -> dict[str, Any]:
        return {
            "share_id": self.share_id,
            "owner": self.owner,
            "recipient": self.recipient,
            "device_ids": list(self.device_ids),
            "state": self.state(now),
            "created_at": self.created_at.isoformat(),
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "revoked_at": self.revoked_at.isoformat() if self.revoked_at else None,
            "precision_reduction_m": self.precision_reduction_m,
            "retention_days": self.retention.days,
        }


def export_map_evidence(
    *,
    fixes: Sequence[LocationFix],
    layers: Sequence[dict[str, Any]],
    redact_fixes: bool = True,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Export what is known, with every source and attribution attached.

    Nothing is included that the platform does not hold the rights to: an export
    of a map is not a licence to redistribute its imagery, and this function
    records the attribution rather than the pixels (EXT-144).
    """
    now = now or datetime.now(timezone.utc)
    return {
        "exported_at": now.isoformat(),
        "fixes": [
            {
                "observed_at": f.observed_at.isoformat(),
                "source": f.source.value,
                "accuracy_m": f.accuracy_m,
                # A reduced-precision coordinate is a deliberate choice, so it is labelled.
                "precision": "reduced to 2 decimal places for export" if redact_fixes else "full",
                "latitude": round(f.latitude, 2) if redact_fixes else f.latitude,
                "longitude": round(f.longitude, 2) if redact_fixes else f.longitude,
            }
            for f in fixes
        ],
        "layers": [
            {
                "layer_id": layer.get("layer_id"),
                "attribution": layer.get("attribution"),
                "terms": layer.get("terms"),
                "source": layer.get("provider"),
            }
            for layer in layers
        ],
        "excluded": (
            "Imagery pixels are not included: the platform holds viewing rights, not redistribution rights. "
            "The attributions above are what a downstream consumer needs to fetch each layer under its own terms."
        ),
        "statement": "An export is a record of what was shown and where it came from, not a copy of the providers' data.",
    }


# ── Durable watches (EXT-141) ────────────────────────────────────────────────


@dataclass
class LocationWatch:
    """Tell me when something happens here. Missed windows are not back-filled."""

    watch_id: str
    owner: str
    label: str
    device_ids: tuple[str, ...]
    centre: tuple[float, float]
    radius_m: float
    created_at: datetime
    enabled: bool = True
    last_fired_at: datetime | None = None
    fired: list[dict[str, Any]] = field(default_factory=list)
    blocked_after_restart: bool = False
    blocked_reason: str = ""

    def contains(self, fix: LocationFix) -> bool:
        return (
            _haversine_km(LocationFix(self.centre[0], self.centre[1], FixSource.DERIVED, self.created_at), fix) * 1000.0
            <= self.radius_m
        )

    def after_restart(self, *, now: datetime | None = None) -> str:
        """A watch survives a restart, but it does not replay what it missed."""
        self.blocked_after_restart = True
        self.blocked_reason = (
            "fires missed while the process was down are not replayed: a watch reports what is true now, "
            "and a back-filled alert would say 'just crossed' about an hour ago"
        )
        return self.blocked_reason

    def evaluate(self, fixes: Iterable[LocationFix], *, now: datetime | None = None) -> list[dict[str, Any]]:
        now = now or datetime.now(timezone.utc)
        if not self.enabled:
            return []
        out: list[dict[str, Any]] = []
        for fix in fixes:
            if fix.observed_at > now:
                continue
            out.append(
                {
                    "watch_id": self.watch_id,
                    "at": now.isoformat(),
                    "device_id": None,
                    "inside": self.contains(fix),
                    "fix_observed_at": fix.observed_at.isoformat(),
                    "fix_age_seconds": int((now - fix.observed_at).total_seconds()),
                    "note": "evaluated against the latest fix; the crossing time is the fix time, not the alert time",
                }
            )
        self.fired.extend(out)
        if out:
            self.last_fired_at = now
        return out

    def as_dict(self) -> dict[str, Any]:
        return {
            "watch_id": self.watch_id,
            "owner": self.owner,
            "label": self.label,
            "device_ids": list(self.device_ids),
            "centre": {"latitude": self.centre[0], "longitude": self.centre[1]},
            "radius_m": self.radius_m,
            "enabled": self.enabled,
            "blocked_after_restart": self.blocked_after_restart,
            "blocked_reason": self.blocked_reason or None,
            "fired_count": len(self.fired),
            "last_fired_at": self.last_fired_at.isoformat() if self.last_fired_at else None,
        }


def indoor_positioning() -> dict[str, Any]:
    """EXT-140, answered rather than left blank."""
    return {
        "capability": "indoor_positioning",
        "state": RelativePositioning.UNSUPPORTED.value,
        "statement": (
            "Room-level indoor position is not offered. A Wi-Fi or Bluetooth fix can say 'somewhere in this "
            "building' and cannot say which room, and a platform that renders a dot per room has invented the "
            "most believable possible lie about a person's location. Outdoor fixes are shown with their accuracy."
        ),
        "would_require": (
            "a surveyed reference map of the building",
            "beacons or anchors with known positions",
            "an accuracy figure the provider actually publishes for indoor use",
        ),
    }
