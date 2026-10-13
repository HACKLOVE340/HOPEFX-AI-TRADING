# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""devices/geospatial.py — maps, places, published viewpoints and imagery metadata.

Five things this module refuses to let the platform conflate, because users
conflate them and the difference is the whole safety argument:

* **A place is not a camera.** Finding an address does not produce a view of it,
  and a search result never implies a feed exists there (GEO-001).
* **A public webpage is not a grant.** A feed that is technically reachable is
  labelled with its access class and its *rights* separately — viewing and
  recording are different permissions (GEO-002, GEO-003).
* **A map is not a controller.** Directions are guidance; nothing here steers a
  vehicle, and no map module is allowed to say otherwise (GEO-004).
* **A geolocation fix is not a fact about the world.** It is a measurement with
  an accuracy, a source and a time, or it is refused (GEO-004, GEO-008).
* **Satellite imagery is not live perception.** Archive imagery carries its
  acquisition time, resolution, coverage, cloud mask and rights, and a request
  that asks for it as live awareness is refused rather than quietly served
  (GEO-006, GEO-007).

The default state of the world here is **nothing configured**: with no provider
the geospatial surface reports ``provider_not_configured`` and shows no places,
because inventing a restaurant is as damaging to trust as inventing a camera.

Nearby-vehicle availability comes only from a service that publishes it or a
device the owner enrolled. There is deliberately no code path that looks up an
arbitrary private car (GEO-005).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Iterable, Mapping, Protocol, Sequence


class AccessClass(str, Enum):
    """Who may open a source — and, separately, what may be done with it."""

    PUBLIC = "public"
    PERMISSION_REQUIRED = "permission_required"
    SUBSCRIPTION_REQUIRED = "subscription_required"
    UNAVAILABLE = "unavailable"
    UNKNOWN = "unknown"


class Rights(str, Enum):
    VIEWING = "viewing"
    VIEWING_AND_RECORDING = "viewing_and_recording"
    RESTRICTED = "restricted"
    UNKNOWN = "unknown"


class ProviderState(str, Enum):
    NOT_CONFIGURED = "provider_not_configured"
    CONFIGURED = "provider_configured"
    FIXTURE = "fixture_not_a_live_service"

    @property
    def is_live(self) -> bool:
        return self is ProviderState.CONFIGURED

    def label(self) -> str:
        return {
            ProviderState.NOT_CONFIGURED: "no provider configured",
            ProviderState.CONFIGURED: "live provider",
            ProviderState.FIXTURE: "supplied fixture — not a live service",
        }[self]


class GeospatialError(RuntimeError):
    """Raised when a request asks for something the framework must not do."""


# ── Provider contracts ────────────────────────────────────────────────────────


class PlaceProvider(Protocol):
    """A searchable directory of places. Implementations own their network access."""

    name: str
    state: ProviderState

    def search(self, query: str, *, near: tuple[float, float] | None, limit: int) -> Sequence[Place]: ...


class ViewDirectory(Protocol):
    """A directory of *deliberately published* viewpoints — not a scanner."""

    name: str
    state: ProviderState

    def find(self, place_id: str, *, limit: int) -> Sequence[PublicView]: ...


class ImageryProvider(Protocol):
    """An archive/imagery service. Tasking is a separate contract and is not assumed."""

    name: str
    state: ProviderState

    def request(
        self, *, bbox: tuple[float, float, float, float], window: tuple[datetime, datetime], max_resolution_m: float
    ) -> ImageryResult: ...


class NotConfiguredPlaceProvider:
    """The default: a directory that exists as a contract and answers honestly."""

    name = "none"
    state = ProviderState.NOT_CONFIGURED

    def search(self, query: str, *, near: tuple[float, float] | None, limit: int) -> Sequence[Place]:
        return ()


class NotConfiguredViewDirectory:
    name = "none"
    state = ProviderState.NOT_CONFIGURED

    def find(self, place_id: str, *, limit: int) -> Sequence[PublicView]:
        return ()


class NotConfiguredImageryProvider:
    name = "none"
    state = ProviderState.NOT_CONFIGURED

    def request(
        self, *, bbox: tuple[float, float, float, float], window: tuple[datetime, datetime], max_resolution_m: float
    ) -> ImageryResult:
        return ImageryResult(
            provider=self.name,
            provider_state=self.state,
            state=ImageryState.PROVIDER_NOT_CONFIGURED,
            note=(
                "No imagery provider is configured. This platform connects to a provider; it cannot task a "
                "satellite directly, and it will not render a placeholder as if it were imagery."
            ),
        )


# ── Places and viewpoints ─────────────────────────────────────────────────────


@dataclass(frozen=True)
class Place:
    """A place from an authorized directory, with where the claim came from."""

    place_id: str
    name: str
    kind: str
    latitude: float
    longitude: float
    source: str
    source_link: str = ""
    last_verified: datetime | None = None
    access_class: AccessClass = AccessClass.UNKNOWN
    rights: Rights = Rights.UNKNOWN
    has_public_view: bool | None = None
    notes: str = ""

    def as_dict(self, now: datetime | None = None) -> dict[str, Any]:
        now = now or datetime.now(timezone.utc)
        age_days = None if self.last_verified is None else max(0, (now - self.last_verified).days)
        return {
            "place_id": self.place_id,
            "name": self.name,
            "kind": self.kind,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "source": self.source,
            "source_link": self.source_link,
            "last_verified": self.last_verified.isoformat() if self.last_verified else None,
            "listing_age_days": age_days,
            "freshness": "unverified"
            if self.last_verified is None
            else ("stale" if age_days and age_days > _LISTING_STALE_AFTER_DAYS else "current"),
            "access_class": self.access_class.value,
            "rights": self.rights.value,
            "has_public_view": self.has_public_view,
            "notes": self.notes,
        }


@dataclass(frozen=True)
class PublicView:
    """A feed somebody published on purpose. Compatibility is proven, not assumed."""

    view_id: str
    place_id: str
    label: str
    url: str
    provider: str
    media_format: str
    requires_auth: bool
    access_class: AccessClass
    rights: Rights
    last_verified: datetime | None = None
    compatible: bool | None = None
    incompatibility_reason: str = ""

    def open_check(self) -> tuple[bool, str]:
        """Whether this may be shown, with the reason if not."""
        if self.access_class is AccessClass.UNAVAILABLE:
            return False, "the publisher has withdrawn this feed"
        if self.requires_auth and self.access_class is not AccessClass.PUBLIC:
            return False, (
                "this feed needs a grant this account does not hold; a reachable URL is not permission to view it"
            )
        if self.compatible is False:
            return False, self.incompatibility_reason or "the format could not be played here after a real attempt"
        if self.compatible is None:
            return False, "compatibility has not been verified by an actual attempt yet"
        return True, "published feed, compatible format, rights stated"

    def as_dict(self) -> dict[str, Any]:
        ok, why = self.open_check()
        return {
            "view_id": self.view_id,
            "place_id": self.place_id,
            "label": self.label,
            "url": self.url,
            "provider": self.provider,
            "media_format": self.media_format,
            "requires_auth": self.requires_auth,
            "access_class": self.access_class.value,
            "rights": self.rights.value,
            "last_verified": self.last_verified.isoformat() if self.last_verified else None,
            "compatible": self.compatible,
            "openable": ok,
            "openable_reason": why,
        }


def search_places(
    provider: PlaceProvider, query: str, *, near: tuple[float, float] | None = None, limit: int = 10
) -> dict[str, Any]:
    """Search a directory, and say plainly when there is nothing to search."""
    if provider.state is ProviderState.NOT_CONFIGURED:
        return {
            "query": query,
            "provider": provider.name,
            "provider_state": provider.state.value,
            "provider_label": provider.state.label(),
            "results": [],
            "refusal": "provider_not_configured",
            "statement": (
                "Place search needs a directory provider. None is configured, so there are no results — "
                "and none will be invented to fill the panel."
            ),
        }
    results = list(provider.search(query, near=near, limit=limit))
    return {
        "query": query,
        "provider": provider.name,
        "provider_state": provider.state.value,
        "provider_label": provider.state.label(),
        "results": [p.as_dict() for p in results],
        "result_count": len(results),
        "ambiguous": len(results) > 1,
        "statement": (
            "A place listing is a claim by its publisher. A camera is never assumed at a place, and a public "
            "listing is not permission to view or record anything."
        ),
        "provenance_note": (
            "These results came from a supplied fixture, not a live directory."
            if provider.state is ProviderState.FIXTURE
            else "These results came from the configured live directory."
        ),
    }


def find_public_views(directory: ViewDirectory, place_id: str, *, limit: int = 10) -> dict[str, Any]:
    """Discover published viewpoints, verifying compatibility before offering to open."""
    if directory.state is ProviderState.NOT_CONFIGURED:
        return {
            "place_id": place_id,
            "provider": directory.name,
            "provider_state": directory.state.value,
            "provider_label": directory.state.label(),
            "views": [],
            "refusal": "provider_not_configured",
            "statement": "No published-view directory is configured. Nothing is scanned or probed on your behalf.",
        }
    views = list(directory.find(place_id, limit=limit))
    return {
        "place_id": place_id,
        "provider": directory.name,
        "provider_state": directory.state.value,
        "views": [v.as_dict() for v in views],
        "view_count": len(views),
        "statement": (
            "Only deliberately published feeds from approved directories appear here. Authentication and "
            "unsupported formats stay visible rather than being bypassed."
        ),
    }


# ── Routes ────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class RouteLeg:
    summary: str
    distance_m: float
    duration_s: int
    source: str
    traffic_as_of: datetime | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "summary": self.summary,
            "distance_km": round(self.distance_m / 1000, 2),
            "duration_minutes": round(self.duration_s / 60, 1),
            "source": self.source,
            "traffic_as_of": self.traffic_as_of.isoformat() if self.traffic_as_of else None,
        }


def plan_route(
    *,
    origin: tuple[float, float] | None,
    destination: tuple[float, float] | None,
    fix_accuracy_m: float | None,
    legs: Sequence[RouteLeg] = (),
    location_denied: bool = False,
) -> dict[str, Any]:
    """Return route alternatives, or refuse explicitly when a fix is refused or absent."""
    if location_denied:
        return {
            "state": "location_denied",
            "refusal": "the device refused a location fix; there is no origin to route from",
            "alternatives": [],
        }
    if origin is None:
        return {
            "state": "no_origin",
            "refusal": "no current position is available, so no route can be offered",
            "alternatives": [],
        }
    if destination is None:
        return {
            "state": "no_destination",
            "refusal": "no destination was given",
            "alternatives": [],
        }
    return {
        "state": "routes_available",
        "alternatives": [leg.as_dict() for leg in legs],
        "alternative_count": len(legs),
        "origin_accuracy_m": fix_accuracy_m,
        "accuracy_note": (
            "not measured" if fix_accuracy_m is None else f"the fix carries an accuracy of about {fix_accuracy_m:.0f} m"
        ),
        "statement": (
            "Navigation guidance is not vehicle control. Choosing a route here does not drive anything; "
            "an authorized vehicle integration would be a separate, separately proven command."
        ),
    }


# ── Nearby vehicles ───────────────────────────────────────────────────────────


class VehicleSource(str, Enum):
    """Where a vehicle claim may come from. There is no 'any car' member."""

    ENROLLED_OWNER_DEVICE = "enrolled_owner_device"
    AUTHORIZED_FLEET_SERVICE = "authorized_fleet_service"


@dataclass(frozen=True)
class NearbyVehicle:
    vehicle_id: str
    source: VehicleSource
    provider: str
    latitude: float
    longitude: float
    position_as_of: datetime
    detail: str = ""

    def as_dict(self, now: datetime | None = None) -> dict[str, Any]:
        now = now or datetime.now(timezone.utc)
        age = int((now - self.position_as_of).total_seconds())
        return {
            "vehicle_id": self.vehicle_id,
            "source": self.source.value,
            "provider": self.provider,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "position_as_of": self.position_as_of.isoformat(),
            "position_age_seconds": age,
            "staleness": "fresh" if age <= _POSITION_FRESH_WITHIN_S else "stale",
            "detail": self.detail,
        }


def nearby_vehicles(
    vehicles: Iterable[NearbyVehicle],
    *,
    requested_source: VehicleSource | str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """List vehicles published by a service or enrolled by the owner — nothing else."""
    now = now or datetime.now(timezone.utc)
    try:
        source = VehicleSource(requested_source)
    except ValueError:
        return {
            "refusal": "unsupported_vehicle_source",
            "vehicles": [],
            "statement": (
                "Vehicles can be shown only if a rental/fleet/transport service publishes them or the owner "
                "has enrolled the vehicle. This platform does not identify, locate or track anybody else's car."
            ),
        }
    rows = [v.as_dict(now=now) for v in vehicles if v.source is source]
    return {
        "vehicle_source": source.value,
        "vehicles": rows,
        "vehicle_count": len(rows),
        "unmeasured": len(rows) == 0,
        "statement": (
            "Availability comes from the provider that publishes it. An empty list means none are published, "
            "which is not the same as none existing."
            if rows
            else "No vehicles are published to this account right now. That is 'none available', not 'none nearby'."
        ),
    }


# ── Environment observation ───────────────────────────────────────────────────


class ObservationKind(str, Enum):
    OBSERVED = "observed"  # a sensor reported it
    INFERRED = "inferred"  # a model produced it
    REPORTED = "reported"  # a third party stated it


@dataclass(frozen=True)
class EnvironmentItem:
    kind: ObservationKind
    what: str
    source: str
    observed_at: datetime | None = None
    confidence: float | None = None
    detail: str = ""

    def as_dict(self, now: datetime | None = None) -> dict[str, Any]:
        now = now or datetime.now(timezone.utc)
        return {
            "kind": self.kind.value,
            "what": self.what,
            "source": self.source,
            "observed_at": self.observed_at.isoformat() if self.observed_at else None,
            "age_seconds": None if self.observed_at is None else int((now - self.observed_at).total_seconds()),
            "confidence": self.confidence,
            "confidence_state": "not measured" if self.confidence is None else f"{self.confidence:.2f}",
            "detail": self.detail,
        }


def environment_snapshot(
    items: Sequence[EnvironmentItem], *, sensors: Sequence[str], missing_sensors: Sequence[str]
) -> dict[str, Any]:
    """Combine observations, keeping 'observed' and 'inferred' visibly apart."""
    return {
        "items": [i.as_dict() for i in items],
        "sensors_reporting": list(sensors),
        "sensors_missing": list(missing_sensors),
        "coverage_statement": (
            "This is not complete coverage of the surroundings. A camera sees what its lens and position allow, "
            "an inference is a guess with a number attached, and only sensors listed above reported anything."
        ),
        "blind_spots": (
            f"no reading from: {', '.join(missing_sensors)}" if missing_sensors else "sensor set complete as declared"
        ),
    }


# ── Satellite imagery ─────────────────────────────────────────────────────────


#: A listing whose verification is older than this is reported as stale rather
#: than current. Named because a bare 180 inside a freshness string is a number
#: a reviewer has to guess at.
_LISTING_STALE_AFTER_DAYS = 180
#: How long a position reading stays "fresh" for evidence purposes.
_POSITION_FRESH_WITHIN_S = 300


class ImageryState(str, Enum):
    METADATA_ONLY = "metadata_only"
    PROVIDER_NOT_CONFIGURED = "provider_not_configured"
    CLOUD_OBSTRUCTED = "cloud_obstructed"
    INSUFFICIENT_RESOLUTION = "insufficient_resolution"
    NO_IMAGERY = "no_imagery_in_window"
    PROVIDER_OUTAGE = "provider_outage"
    REFUSED_AS_LIVE = "refused_historical_is_not_live"


@dataclass(frozen=True)
class ImageryResult:
    provider: str
    provider_state: ProviderState
    state: ImageryState
    product_id: str = ""
    acquisition_time: datetime | None = None
    resolution_m: float | None = None
    coverage_pct: float | None = None
    cloud_cover_pct: float | None = None
    no_data_pct: float | None = None
    rights: Rights = Rights.UNKNOWN
    source_link: str = ""
    note: str = ""

    def as_dict(self, now: datetime | None = None) -> dict[str, Any]:
        now = now or datetime.now(timezone.utc)
        return {
            "provider": self.provider,
            "provider_state": self.provider_state.value,
            "provider_label": self.provider_state.label(),
            "state": self.state.value,
            "product_id": self.product_id or None,
            "acquisition_time": self.acquisition_time.isoformat() if self.acquisition_time else None,
            "age_hours": None
            if self.acquisition_time is None
            else round((now - self.acquisition_time).total_seconds() / 3600, 1),
            "resolution_m": self.resolution_m,
            "resolution_label": "not stated by provider"
            if self.resolution_m is None
            else f"{self.resolution_m} m per pixel",
            "coverage_pct": self.coverage_pct,
            "cloud_cover_pct": self.cloud_cover_pct,
            "no_data_pct": self.no_data_pct,
            "rights": self.rights.value,
            "source_link": self.source_link or None,
            "is_live": False,
            "note": self.note,
            "labelling": (
                "Archive imagery. The acquisition time above is when the satellite passed, and that is the "
                "only sense in which it shows anything. It is not a live view and not awareness of what is there now."
            ),
        }


def request_imagery(
    provider: ImageryProvider,
    *,
    bbox: tuple[float, float, float, float],
    window: tuple[datetime, datetime],
    max_resolution_m: float,
    want_live: bool = False,
) -> dict[str, Any]:
    """Fetch imagery metadata for an area and window, refusing any 'live' framing.

    ``want_live`` is not a preference that gets quietly ignored: it is refused,
    because a historical image presented as current awareness is the specific
    misreading this module exists to prevent.
    """
    if want_live:
        return ImageryResult(
            provider=getattr(provider, "name", "unknown"),
            provider_state=getattr(provider, "state", ProviderState.NOT_CONFIGURED),
            state=ImageryState.REFUSED_AS_LIVE,
            note=(
                "Imagery archives are historical and providers control when they acquire. Neither this "
                "platform nor a browse endpoint can point a satellite, so a live view cannot be requested. "
                "Real-time awareness needs device-local sensors and an appropriate controller."
            ),
        ).as_dict()

    if window[1] <= window[0]:
        raise GeospatialError("the acquisition window ends before it starts")
    if max_resolution_m <= 0:
        raise GeospatialError("a resolution requirement must be positive")

    result = provider.request(bbox=bbox, window=window, max_resolution_m=max_resolution_m)
    return result.as_dict()


# ── Location boundaries ───────────────────────────────────────────────────────


@dataclass(frozen=True)
class Geofence:
    """A boundary around named devices, with an expiry on the data it produces."""

    fence_id: str
    owner: str
    label: str
    device_ids: tuple[str, ...]
    centre: tuple[float, float]
    radius_m: float
    created_at: datetime
    retention: timedelta = timedelta(days=30)
    expires_at: datetime | None = None
    revoked_at: datetime | None = None
    events: tuple[dict[str, Any], ...] = ()

    @property
    def revoked(self) -> bool:
        return self.revoked_at is not None

    def expired(self, now: datetime | None = None) -> bool:
        now = now or datetime.now(timezone.utc)
        return self.expires_at is not None and now >= self.expires_at

    def contains(self, point: tuple[float, float]) -> bool:
        return haversine_m(self.centre, point) <= self.radius_m

    def as_dict(self, now: datetime | None = None) -> dict[str, Any]:
        now = now or datetime.now(timezone.utc)
        oldest = min((e["at"] for e in self.events), default=None)
        return {
            "fence_id": self.fence_id,
            "owner": self.owner,
            "label": self.label,
            "device_ids": list(self.device_ids),
            "centre": {"latitude": self.centre[0], "longitude": self.centre[1]},
            "radius_m": self.radius_m,
            "created_at": self.created_at.isoformat(),
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "revoked": self.revoked,
            "expired": self.expired(now),
            "retention_days": self.retention.days,
            "oldest_event_at": oldest,
            "retention_note": (
                f"events older than {_days(self.retention)} are dropped"
                if oldest is None
                else f"oldest event {oldest[:10]}, dropped after {_days(self.retention)}"
            ),
            "events": [dict(e) for e in self.events],
        }


def _days(delta: timedelta) -> str:
    """Retention is shown to people; '1 days' reads like a bug even when it is not."""
    return "1 day" if delta.days == 1 else f"{delta.days} days"


def haversine_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Great-circle distance in metres. Cheap, and honest about its spherical assumption."""
    lat1, lon1 = math.radians(a[0]), math.radians(a[1])
    lat2, lon2 = math.radians(b[0]), math.radians(b[1])
    dlat, dlon = lat2 - lat1, lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * 6371000.0 * math.asin(math.sqrt(h))


def record_breach(
    fence: Geofence,
    *,
    point: tuple[float, float],
    device_id: str,
    at: datetime | None = None,
) -> tuple[Geofence, dict[str, Any]]:
    """Record a crossing, refusing anything the fence's own scope does not cover."""
    at = at or datetime.now(timezone.utc)
    if fence.revoked:
        refusal = {
            "refusal": "fence_revoked",
            "statement": "this boundary was revoked; no crossing is recorded against it",
        }
        return fence, refusal
    if fence.expired(at):
        return fence, {"refusal": "fence_expired", "statement": "this boundary's grant has expired"}
    if device_id not in fence.device_ids:
        return fence, {
            "refusal": "device_outside_fence_scope",
            "statement": f"{device_id!r} is not among the devices this boundary covers",
        }
    event = {
        "at": at.isoformat(),
        "device_id": device_id,
        "inside": fence.contains(point),
        "latitude": point[0],
        "longitude": point[1],
    }
    return _with_events(fence, (*fence.events, event)), event


def _with_events(fence: Geofence, events: tuple[dict[str, Any], ...]) -> Geofence:
    return Geofence(
        fence_id=fence.fence_id,
        owner=fence.owner,
        label=fence.label,
        device_ids=fence.device_ids,
        centre=fence.centre,
        radius_m=fence.radius_m,
        created_at=fence.created_at,
        retention=fence.retention,
        expires_at=fence.expires_at,
        revoked_at=fence.revoked_at,
        events=events,
    )


def expire_events(fence: Geofence, *, now: datetime | None = None) -> Geofence:
    """Drop events past the retention window, so 'retained' is a fact and not a promise."""
    now = now or datetime.now(timezone.utc)
    keep = tuple(e for e in fence.events if now - datetime.fromisoformat(e["at"]) <= fence.retention)
    return _with_events(fence, keep)


def granted_devices(fence: Geofence, *, owner: str) -> tuple[tuple[str, ...], str]:
    """The fence's scope, checked against the asking account."""
    if fence.owner != owner:
        return (), "this boundary belongs to another account"
    return fence.device_ids, "granted devices for this owner"


def provider_summary(providers: Mapping[str, Any]) -> dict[str, Any]:
    """What is configured, in the provider's own words, with no optimistic default."""
    rows = []
    for role, provider in providers.items():
        state = getattr(provider, "state", ProviderState.NOT_CONFIGURED)
        rows.append(
            {
                "role": role,
                "provider": getattr(provider, "name", "none"),
                "state": state.value,
                "label": state.label(),
            }
        )
    return {
        "providers": rows,
        "live_count": sum(1 for r in rows if r["state"] == ProviderState.CONFIGURED.value),
        "statement": (
            "Geospatial answers depend on configured providers. Until one exists, the surfaces say so "
            "rather than showing sample data."
        ),
    }
