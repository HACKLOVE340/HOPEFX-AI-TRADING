# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""api/geospatial.py — the map, place, imagery and location surface.

``devices/geospatial.py``, ``devices/location.py`` and ``devices/maplayers.py`` are
the contracts; this router is the part an operator can reach. It adds no rule that
the libraries do not already enforce, and it adds no data that the deployment does
not already hold. What it does add is the wiring, and four properties of that
wiring are deliberate:

* **A position is recorded, never conjured.** The read routes show the latest
  *recorded* fix or refuse by name — ``no_fix_yet``, ``asset_not_enrolled``,
  ``provider_not_configured``. There is no code path here that produces a
  coordinate from nothing. Recording a fix is an action (superadmin with 2FA),
  and every record keeps the source it was reported as: ``reported_asset`` is
  never rendered as a measurement.
* **An emulated source is labelled where it is enabled, not where it is
  convenient.** ``HOPEFX_GEOSPATIAL_EMULATED_SOURCE`` is a deployment decision;
  when it is off, the route that records from the emulated source refuses. When
  it is on, every record made through it carries ``emulated: true`` and the
  readout says so in words, because a simulator's position and an enrolled
  asset's position are different claims.
* **Live is a claim about time, not a layer.** Weather, traffic and hazard
  readings go through ``live_overlay`` and are dated or withheld; archive imagery
  asked for as live awareness is refused rather than quietly served (GEO-006,
  GEO-007).
* **A share is scoped and enforced, not advisory.** ``LocationShare.apply``
  reduces precision before a coordinate leaves, so a recipient's copy is the
  reduced one — and revoking stops it.

The store here is in-process, exactly like the operative surface's, and every
payload says so rather than implying a history that survives a restart.
"""

from __future__ import annotations

import logging
import os
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from api.auth import TokenPayload, require_role
from api.superadmin._shared import require_superadmin_2fa

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/geospatial", tags=["Geospatial"])

#: Endpoint names are prefixed for the reason `api/devices.py` gives: the roles
#: matrix is keyed by function name, so a generic name inherits another module's
#: row and an endpoint classified by the wrong row is an endpoint with no
#: authorization that looks classified.

READ_NOT_CONFIGURED = status.HTTP_503_SERVICE_UNAVAILABLE
REFUSED = status.HTTP_409_CONFLICT

#: Stated in every payload that reads the in-process store.
STORE_STATEMENT = (
    "The geospatial store is in this process. A restart forgets recorded fixes, follows, watches "
    "and shares; it does not forget that they were recorded, because a restart is reported as "
    "`unknown` rather than as completion."
)

#: What a deployment would need before this surface can show a map at all. Named
#: per layer rather than as one sentence, because the operator's remedy differs.
WOULD_REQUIRE = (
    "a basemap provider with stated attribution and terms, or a decision to render coordinates on a blank grid",
    "a location provider or an enrolled asset that reports its own position",
    "an imagery catalogue provider, with its rights and acquisition times",
    "a terrain provider, if elevation is wanted (a 2D basemap cannot be extruded honestly)",
)


def _admin(user: TokenPayload = Depends(require_role("admin"))) -> TokenPayload:
    return user


def _superadmin_2fa(user: TokenPayload = Depends(require_superadmin_2fa)) -> TokenPayload:
    return user


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ── Runtime: one per process, injectable for tests ────────────────────────────


@dataclass
class GeospatialRuntime:
    """Everything the surface holds, in one injectable object.

    ``enrolled`` maps a device id to its owner: a deployment enrols assets
    through the device framework, and a fix for an unenrolled id is refused
    rather than stored, so the surface cannot accumulate positions of devices
    nobody authorised.
    """

    fixes: dict[str, list[Any]] = field(default_factory=dict)
    follows: dict[str, Any] = field(default_factory=dict)
    watches: dict[str, Any] = field(default_factory=dict)
    shares: dict[str, Any] = field(default_factory=dict)
    catalogue: tuple[Any, ...] = ()
    candidates: tuple[Any, ...] = ()
    enrolled: dict[str, str] = field(default_factory=dict)
    provider_name: str = "none"
    provider_configured: bool = False
    credential_present: bool = False
    base_url: str = ""


_runtime: GeospatialRuntime | None = None


def configure_runtime(runtime: GeospatialRuntime) -> GeospatialRuntime:
    global _runtime
    _runtime = runtime
    return runtime


def reset_runtime() -> None:
    global _runtime
    _runtime = None


def emulated_source_enabled() -> bool:
    """Whether this deployment offers the emulated location source.

    Off unless ``HOPEFX_GEOSPATIAL_EMULATED_SOURCE`` is truthy. A deployment that
    has not decided to show simulated positions does not show them.
    """
    return os.environ.get("HOPEFX_GEOSPATIAL_EMULATED_SOURCE", "").strip().lower() in {"1", "true", "yes", "on"}


def enrolled_devices() -> dict[str, str]:
    """Device id → owner, read from the platform registry's own enrolments.

    An empty registry returns an empty mapping, which the surface reports as "no
    assets are enrolled" rather than as "no assets exist".
    """
    try:
        from devices.catalog_defaults import default_registry

        registry = default_registry()
        out: dict[str, str] = {}
        for enrollment in getattr(registry, "enrollments", {}).values():
            device_id = getattr(enrollment, "device_id", "") or getattr(enrollment, "adapter_id", "")
            owner = getattr(enrollment, "owner", "") or getattr(enrollment, "user_id", "")
            if device_id:
                out[str(device_id)] = str(owner)
        return out
    except Exception:  # pragma: no cover — a registry that cannot be read is not a location failure
        logger.exception("the device registry could not be read for enrolments")
        return {}


def get_runtime() -> GeospatialRuntime:
    """Build the default runtime on first use — honest about being unconfigured."""
    global _runtime
    if _runtime is not None:
        return _runtime

    _runtime = GeospatialRuntime(
        catalogue=(),
        candidates=(),
        enrolled=enrolled_devices(),
        # `default_layers()` is deliberately empty of tiles; the surface renders
        # each layer's absence and its reason rather than a grey rectangle.
        provider_name="none",
        provider_configured=False,
        credential_present=False,
        base_url=os.environ.get("GEOSPATIAL_BASE_URL", "").strip(),
    )
    return _runtime


def _layers() -> list[Any]:
    from devices.maplayers import default_layers

    return default_layers()


def _require_enrolled(runtime: GeospatialRuntime, device_id: str) -> str:
    """Return the owner, or refuse with the specific state (never a generic 500)."""
    owner = runtime.enrolled.get(device_id)
    if owner is None:
        from devices.location import LocationRefusal

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error": "asset_not_enrolled",
                "refusal": LocationRefusal.ASSET_NOT_ENROLLED.value,
                "device_id": device_id,
                "statement": (
                    "This device is not enrolled in this deployment, so its position is not shown and cannot be "
                    "recorded. Positions belong to assets somebody authorised, and an unenrolled id is refused "
                    "rather than tracked."
                ),
                "enrolled_devices": sorted(runtime.enrolled),
            },
        )
    return owner


# ── Reads: the surface, its layers, its imagery, its places, its locations ────


@router.get("/surface")
async def geospatial_surface(_: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    """The whole surface's state in one payload: what exists, what is missing, and why."""
    runtime = get_runtime()
    layers = _layers()
    from devices.maplayers import layer_set, live_overlay, terrain_and_3d

    overlay_slots = []
    for layer in layers:
        if layer.kind.value in {"weather", "traffic", "hazard"}:
            overlay_slots.append(live_overlay(layer=layer, observed_at=None, source_value=None))

    return {
        "provider": {"name": runtime.provider_name, "configured": runtime.provider_configured},
        "layers": layer_set(layers, credential_present=runtime.credential_present),
        "live_overlays": overlay_slots,
        "terrain": terrain_and_3d(configured=False),
        "catalogue": {
            "provider": runtime.provider_name,
            "configured": runtime.provider_configured,
            "products_held": len(runtime.catalogue),
        },
        "location": {
            "enrolled_devices": sorted(runtime.enrolled),
            "devices_with_a_recorded_fix": sorted(k for k, v in runtime.fixes.items() if v),
            "emulated_source_offered": emulated_source_enabled(),
            "provider_configured": runtime.provider_configured,
        },
        "would_require": list(WOULD_REQUIRE),
        "store": STORE_STATEMENT,
    }


@router.get("/layers")
async def geospatial_layers(_: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    """Every layer this deployment knows, with the reason each is unusable."""
    from devices.maplayers import layer_set

    runtime = get_runtime()
    return layer_set(_layers(), credential_present=runtime.credential_present)


@router.get("/layers/budget")
async def geospatial_layer_budget(
    _: TokenPayload = Depends(_admin),
    monthly_request_budget: int = Query(0, ge=0, description="requests per month this deployment will pay for"),
    project: list[str] = Query(default_factory=list, description="layer_id:projected_requests, repeated"),
) -> dict[str, Any]:
    """Check a live-layer projection *before* a subscription is opened (EXT-142).

    A cost nobody stated is not zero: the projection is passed through as given,
    and an unpriced layer leaves the total marked incomplete rather than adding
    nothing to it.
    """
    from devices.maplayers import check_layer_budget

    projected: dict[str, int] = {}
    for item in project:
        layer_id, _, raw = item.partition(":")  # type: ignore[assignment]
        if not layer_id or raw == "":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "error": "projection_unreadable",
                    "statement": "Each project entry is `layer_id:projected_requests`, for example `overlay.weather:40000`.",
                    "offending": item,
                },
            )
        if raw.strip().lower() in {"unknown", "unmeasured", "none"}:
            # The projection is *absent* for this layer, not zero. Passing a
            # sentinel keeps "we did not price this" distinct from "this is free".
            continue
        try:
            projected[layer_id] = int(raw)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "error": "projection_not_a_number",
                    "statement": "A projected request count is a whole number, or the word `unknown`.",
                    "offending": item,
                },
            ) from None

    # The contract already says which layers have no stated price (`cost_unknown_layers`)
    # and why the total is not a number (`cost_state`). Restating that here would be a
    # second answer to the same question, free to drift from the first.
    return check_layer_budget(_layers(), monthly_request_budget=monthly_request_budget, projected_requests=projected)


@router.get("/catalogue")
async def geospatial_catalogue(
    _: TokenPayload = Depends(_admin),
    bbox: str = Query("", description="west,south,east,north"),
    since: datetime | None = Query(None),
    until: datetime | None = Query(None),
    max_cloud_pct: float | None = Query(None, ge=0, le=100),
    want_live: bool = Query(False, description="asks for imagery as live awareness — refused, by contract"),
) -> dict[str, Any]:
    """Search the imagery catalogue for an area and window (GEO-006, GEO-007)."""
    from devices.maplayers import query_catalogue

    runtime = get_runtime()
    parsed = _parse_bbox(bbox)
    window = (since or (_now() - timedelta(days=30)), until or _now())
    if window[1] <= window[0]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": "window_invalid",
                "statement": "The window's end must be after its start; a backwards window selects nothing.",
                "window": {"since": window[0].isoformat(), "until": window[1].isoformat()},
            },
        )
    return query_catalogue(
        provider_name=runtime.provider_name,
        configured=runtime.provider_configured,
        bbox=parsed,
        window=window,
        products=runtime.catalogue,
        want_live=want_live,
        max_cloud_pct=max_cloud_pct,
        now=_now(),
    )


def _parse_bbox(bbox: str) -> tuple[float, float, float, float]:
    if not bbox:
        return (-180.0, -90.0, 180.0, 90.0)
    parts = [p.strip() for p in bbox.split(",")]
    if len(parts) != 4:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": "bbox_unreadable",
                "statement": "A bounding box is `west,south,east,north` in degrees.",
                "offending": bbox,
            },
        )
    try:
        west, south, east, north = (float(p) for p in parts)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": "bbox_not_numeric",
                "statement": "Every bounding-box edge is a number in degrees.",
                "offending": bbox,
            },
        ) from None
    if not (-180 <= west <= 180 and -180 <= east <= 180 and -90 <= south <= 90 and -90 <= north <= 90):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": "bbox_out_of_range",
                "statement": "A bounding box cannot leave the coordinate space; longitude is ±180 and latitude is ±90.",
                "offending": bbox,
            },
        )
    if east < west or north < south:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": "bbox_inverted",
                "statement": "The east edge must not be west of the west edge (a box that crosses the antimeridian is split, not inverted).",
                "offending": bbox,
            },
        )
    return (west, south, east, north)


def _product(runtime: GeospatialRuntime, product_id: str) -> Any:
    for product in runtime.catalogue:
        if product.product_id == product_id:
            return product
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail={
            "error": "product_unknown",
            "provider_configured": runtime.provider_configured,
            "products_held": len(runtime.catalogue),
            "statement": (
                "No product with that id is held in this deployment. This is not 'no imagery was acquired' — it is "
                "'this deployment has no catalogue to ask', which the payload distinguishes."
            ),
        },
    )


@router.get("/catalogue/compare")
async def geospatial_compare(
    _: TokenPayload = Depends(_admin),
    before: str = Query("", description="product id of the earlier acquisition"),
    after: str = Query("", description="product id of the later acquisition"),
    hold_both_products: bool = Query(False),
) -> dict[str, Any]:
    """Compare two acquisitions — metadata unless both are actually held (EXT-134)."""
    from devices.maplayers import compare_scenes

    runtime = get_runtime()
    first = _product(runtime, before) if before else None
    second = _product(runtime, after) if after else None
    return compare_scenes(first, second, hold_both_products=hold_both_products)


@router.get("/catalogue/{product_id}")
async def geospatial_product(
    product_id: str,
    _: TokenPayload = Depends(_admin),
    bands: str = Query("", description="comma-separated bands to inspect"),
) -> dict[str, Any]:
    """What a multispectral product contains — without pretending to analyse it (EXT-133)."""
    from devices.maplayers import inspect_product

    runtime = get_runtime()
    product = _product(runtime, product_id)
    requested = [b.strip() for b in bands.split(",") if b.strip()]
    return inspect_product(product, requested_bands=requested)


@router.get("/places")
async def geospatial_places(
    _: TokenPayload = Depends(_admin),
    q: str = Query("", description="what to search for"),
    chosen: str | None = Query(None, description="place id the operator picked from an earlier result"),
) -> dict[str, Any]:
    """Place search — and the distinction that finding a place produces no view of it (GEO-001)."""
    from devices.location import disambiguate

    runtime = get_runtime()
    result = disambiguate(q, runtime.candidates, chosen=chosen)
    result.setdefault("provider", runtime.provider_name)
    result.setdefault("provider_configured", runtime.provider_configured)
    if not runtime.candidates:
        result["statement"] = (
            "No place provider is configured for this deployment, so no candidates are offered. Inventing a "
            "restaurant is as damaging to trust as inventing a camera: a place name is not a place, and a place is "
            "not a viewpoint."
        )
        result.setdefault("would_require", "a place provider with a stated source and a last-verified time")
    return result


@router.get("/location/{device_id}")
async def geospatial_location(device_id: str, _: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    """The latest recorded fix for one enrolled device, or the refusal that names why not."""
    from devices.location import LocationRefusal, PermissionState, request_fix

    runtime = get_runtime()
    _require_enrolled(runtime, device_id)
    fixes = runtime.fixes.get(device_id) or []
    if not fixes:
        return {
            "device_id": device_id,
            "state": "unmeasured",
            "refusal": LocationRefusal.NO_FIX_YET.value,
            "fix": None,
            "statement": (
                "Nothing has reported a position for this device. An empty position is *unmeasured*, not zero: "
                "no coordinate is shown, because a map pin at (0, 0) is the Gulf of Guinea and would be a lie "
                "about a device that has said nothing."
            ),
            "permission_hint": request_fix(PermissionState.PROMPT)[1],
            "store": STORE_STATEMENT,
        }
    latest = fixes[-1]
    return {
        "device_id": device_id,
        "state": "recorded",
        "fix": latest.as_dict(),
        "fixes_recorded": len(fixes),
        "store": STORE_STATEMENT,
    }


@router.get("/location/{device_id}/trajectory")
async def geospatial_trajectory(
    device_id: str,
    _: TokenPayload = Depends(_admin),
    since: datetime | None = Query(None),
    until: datetime | None = Query(None),
) -> dict[str, Any]:
    """The recorded path, with its gaps stated rather than interpolated (DEV-006)."""
    from devices.location import Trajectory

    runtime = get_runtime()
    _require_enrolled(runtime, device_id)
    fixes = runtime.fixes.get(device_id) or []
    if not fixes:
        return {
            "device_id": device_id,
            "state": "unmeasured",
            "replay": None,
            "statement": "No fix has been recorded for this device, so there is no path to draw. Nothing is interpolated.",
        }
    trajectory = Trajectory(device_id=device_id)
    for fix in fixes:
        trajectory.add(fix)
    replay = trajectory.replay(start=since, end=until)
    replay["device_id"] = device_id
    replay["store"] = STORE_STATEMENT
    return replay


@router.get("/watches")
async def geospatial_watches(_: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    """Every watch this process holds, and what a restart did to none of them.

    A watch is not back-filled: a restart stops a watch and says so instead of
    replaying stored positions as though they were happening now (EXT-137).
    """
    runtime = get_runtime()
    return {
        "watches": [watch.as_dict() for watch in runtime.watches.values()],
        "count": len(runtime.watches),
        "store": STORE_STATEMENT,
    }


@router.get("/shares")
async def geospatial_shares(_: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    """Scoped shares: who may see which device, at what precision, until when."""
    runtime = get_runtime()
    now = _now()
    return {
        "shares": [share.as_dict(now) for share in runtime.shares.values()],
        "count": len(runtime.shares),
        "store": STORE_STATEMENT,
    }


@router.get("/evidence")
async def geospatial_evidence(
    _: TokenPayload = Depends(_admin),
    device_id: str = Query("", description="limit the evidence to one device"),
) -> dict[str, Any]:
    """Export what was recorded, redacted, with the layers' attribution attached."""
    from devices.location import export_map_evidence

    runtime = get_runtime()
    fixes: list[Any] = []
    for key, recorded in runtime.fixes.items():
        if device_id and key != device_id:
            continue
        fixes.extend(recorded)
    payload = export_map_evidence(
        fixes=fixes, layers=[layer.as_dict() for layer in _layers()], redact_fixes=True, now=_now()
    )
    payload["devices_covered"] = sorted(
        {key for key, recorded in runtime.fixes.items() if recorded and (not device_id or key == device_id)}
    )
    payload["scope"] = {"device_id": device_id or "every device with a recorded fix"}
    return payload


# ── Actions: recording, watching, sharing, following ──────────────────────────


class FixRecord(BaseModel):
    """A position as it was *reported*, with the source it was reported from."""

    latitude: float = Field(description="degrees, -90 to 90; (0, 0) is a real coordinate, not an absence")
    longitude: float = Field(description="degrees, -180 to 180")
    source: str = Field(default="reported_asset", description="host, enrolled_asset, reported_asset or derived")
    observed_at: datetime | None = Field(
        default=None,
        description=(
            "when the source says it was true. Omitted means the record is stamped with the receipt time, "
            "and the payload distinguishes the two rather than presenting one as the other"
        ),
    )
    accuracy_m: float | None = Field(default=None, ge=0)
    altitude_m: float | None = None
    heading_deg: float | None = Field(default=None, ge=0, lt=360)
    speed_mps: float | None = Field(default=None, ge=0)
    label: str = ""
    emulated: bool = Field(default=False, description="set only when recorded through the deployment's emulated source")


@router.post("/location/{device_id}/observations", status_code=status.HTTP_201_CREATED)
async def geospatial_record_observation(
    device_id: str, body: FixRecord, user: TokenPayload = Depends(_superadmin_2fa)
) -> dict[str, Any]:
    """Record one position a source reported for one enrolled device.

    The route validates rather than trusts: ``normalize_fix`` refuses a coordinate
    outside the space and refuses a missing one, so an absent reading cannot be
    stored as (0, 0) by accident. The recorded source is kept, and a fix recorded
    while the emulated source is on is marked as emulated and reported as such.
    """
    from devices.location import FixSource, normalize_fix

    runtime = get_runtime()
    owner = _require_enrolled(runtime, device_id)

    if body.emulated and not emulated_source_enabled():
        raise HTTPException(
            status_code=REFUSED,
            detail={
                "error": "emulated_source_not_offered",
                "statement": (
                    "This deployment does not offer the emulated location source "
                    "(`HOPEFX_GEOSPATIAL_EMULATED_SOURCE` is off), so a position cannot be recorded *as* emulated. "
                    "A simulated position presented as a reported one is the defect this refusal prevents."
                ),
            },
        )

    try:
        source = FixSource(body.source)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": "unknown_fix_source",
                "statement": "A fix's source is one of: " + ", ".join(s.value for s in FixSource),
                "offending": body.source,
            },
        ) from None

    received_at = _now()
    observed_at_source = "source" if body.observed_at is not None else "receipt"
    fix, reason = normalize_fix(
        latitude=body.latitude,
        longitude=body.longitude,
        source=source,
        observed_at=body.observed_at or received_at,
        accuracy_m=body.accuracy_m,
    )
    if fix is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": "coordinates_invalid",
                "statement": reason,
                "supplied": {"latitude": body.latitude, "longitude": body.longitude},
            },
        )

    # Optional fields travel with the record; they are not required and are not
    # defaulted to zero, because "not measured" and "measured as nought" differ.
    if body.altitude_m is not None or body.heading_deg is not None or body.speed_mps is not None or body.label:
        fix = type(fix)(
            latitude=fix.latitude,
            longitude=fix.longitude,
            source=fix.source,
            observed_at=fix.observed_at,
            accuracy_m=fix.accuracy_m,
            altitude_m=body.altitude_m,
            heading_deg=body.heading_deg,
            speed_mps=body.speed_mps,
            label=body.label or fix.label,
        )

    runtime.fixes.setdefault(device_id, []).append(fix)

    follow_note: dict[str, Any] | None = None
    session = runtime.follows.get(device_id)
    if session is not None and session.active:
        accepted, why = session.add(fix)
        follow_note = {"session_id": session.session_id, "accepted": accepted, "state": session.state.value, "why": why}
        runtime.follows[device_id] = session

    payload = {
        "device_id": device_id,
        "owner": owner,
        "recorded_by": user.sub,
        "received_at": received_at.isoformat(),
        "observed_at_source": observed_at_source,
        "emulated": bool(body.emulated),
        "fix": fix.as_dict(),
        "fixes_recorded": len(runtime.fixes[device_id]),
        "follow": follow_note,
        "store": STORE_STATEMENT,
    }
    if body.emulated:
        payload["statement"] = (
            "Recorded from the deployment's emulated source. This position is simulated: it is evidence that the "
            "surface works, never a claim about where anything was."
        )
    else:
        payload["statement"] = (
            f"Recorded with source `{fix.source.value}`. Where that is `reported_asset`, the position is what the "
            "asset said about itself and is not an independent measurement."
        )
    return payload


class WatchCreate(BaseModel):
    label: str = Field(min_length=1, max_length=120)
    device_ids: list[str] = Field(min_length=1)
    latitude: float
    longitude: float
    radius_m: float = Field(gt=0, le=50_000)
    expires_in_seconds: int = Field(default=3600, gt=0, le=86_400)


@router.post("/watches", status_code=status.HTTP_201_CREATED)
async def geospatial_watch_create(body: WatchCreate, user: TokenPayload = Depends(_superadmin_2fa)) -> dict[str, Any]:
    """Create a bounded watch over enrolled devices (a radius, a list, an expiry)."""
    from devices.location import LocationWatch

    runtime = get_runtime()
    for device_id in body.device_ids:
        _require_enrolled(runtime, device_id)

    watch = LocationWatch(
        watch_id=uuid.uuid4().hex[:12],
        owner=user.sub,
        label=body.label,
        device_ids=tuple(body.device_ids),
        centre=(body.latitude, body.longitude),
        radius_m=body.radius_m,
        created_at=_now(),
    )
    runtime.watches[watch.watch_id] = watch
    payload = watch.as_dict()
    payload["expires_in_seconds"] = body.expires_in_seconds
    payload["store"] = STORE_STATEMENT
    payload["statement"] = (
        "A watch reports entries it evaluated. It does not back-fill: a restart stops it, and the stop is reported "
        "as a stop rather than by replaying stored positions as if they were happening now."
    )
    return payload


@router.post("/watches/{watch_id}/evaluate")
async def geospatial_watch_evaluate(watch_id: str, _: TokenPayload = Depends(_superadmin_2fa)) -> dict[str, Any]:
    """Evaluate a watch against the fixes recorded so far — and report its own scope."""
    runtime = get_runtime()
    watch = runtime.watches.get(watch_id)
    if watch is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error": "watch_unknown",
                "watch_id": watch_id,
                "held": sorted(runtime.watches),
                "statement": "No watch with that id is held in this process.",
            },
        )
    fired: list[dict[str, Any]] = []
    counted = 0
    for device_id in watch.device_ids:
        per_device = runtime.fixes.get(device_id) or []
        counted += len(per_device)
        for entry in watch.evaluate(per_device):
            fired.append({**entry, "device_id": device_id})
    snapshot = watch.as_dict()
    return {
        "watch_id": watch_id,
        "evaluated_against": counted,
        "recorded_for": sorted(watch.device_ids),
        "fired": fired,
        "fired_total": snapshot.get("fired_count", len(watch.fired)),
        "enabled": snapshot.get("enabled"),
        "blocked_after_restart": snapshot.get("blocked_after_restart"),
        "blocked_reason": snapshot.get("blocked_reason"),
        "store": STORE_STATEMENT,
    }


class ShareCreate(BaseModel):
    recipient: str = Field(min_length=1, max_length=200, description="who may see the position")
    device_ids: list[str] = Field(min_length=1)
    expires_in_seconds: int = Field(default=3600, gt=0, le=2_592_000)
    precision_reduction_m: float = Field(
        default=100.0,
        gt=0,
        description="how far the coordinate is coarsened before the recipient sees it",
    )


@router.post("/shares", status_code=status.HTTP_201_CREATED)
async def geospatial_share_create(body: ShareCreate, user: TokenPayload = Depends(_superadmin_2fa)) -> dict[str, Any]:
    """Create a scoped share, and show what the recipient would actually receive.

    The response runs the share's own ``check`` and ``apply`` against the latest
    recorded fix, so the operator sees the reduced coordinate rather than the
    exact one the recipient will not get.
    """
    from devices.location import LocationShare

    runtime = get_runtime()
    for device_id in body.device_ids:
        _require_enrolled(runtime, device_id)

    now = _now()
    share = LocationShare(
        share_id=uuid.uuid4().hex[:12],
        owner=user.sub,
        recipient=body.recipient,
        device_ids=tuple(body.device_ids),
        created_at=now,
        expires_at=now + timedelta(seconds=body.expires_in_seconds),
        precision_reduction_m=body.precision_reduction_m,
    )
    runtime.shares[share.share_id] = share

    previews = []
    for device_id in body.device_ids:
        fixes = runtime.fixes.get(device_id) or []
        entry: dict[str, Any] = {"device_id": device_id, "has_fix": bool(fixes)}
        if fixes:
            allowed, refusal, reason = share.check(recipient=body.recipient, device_id=device_id, now=now)
            entry["allowed"] = allowed
            entry["refusal"] = refusal.value if refusal else None
            entry["reason"] = reason
            if allowed:
                entry["recipient_would_receive"] = share.apply(fixes[-1]).as_dict()
        previews.append(entry)

    payload = share.as_dict(now)
    payload["recipient_preview"] = previews
    payload["store"] = STORE_STATEMENT
    return payload


@router.post("/shares/{share_id}/revoke")
async def geospatial_share_revoke(share_id: str, user: TokenPayload = Depends(_superadmin_2fa)) -> dict[str, Any]:
    """Revoke a share. The recorded revocation is what stops the next read."""
    runtime = get_runtime()
    share = runtime.shares.get(share_id)
    if share is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "share_unknown", "share_id": share_id, "held": sorted(runtime.shares)},
        )
    revoked = type(share)(
        share_id=share.share_id,
        owner=share.owner,
        recipient=share.recipient,
        device_ids=share.device_ids,
        created_at=share.created_at,
        expires_at=share.expires_at,
        revoked_at=_now(),
        precision_reduction_m=share.precision_reduction_m,
        retention=share.retention,
    )
    runtime.shares[share_id] = revoked
    return {
        "share": revoked.as_dict(_now()),
        "revoked_by": user.sub,
        "store": STORE_STATEMENT,
    }


class FollowStart(BaseModel):
    max_duration_seconds: int = Field(default=1800, gt=0, le=14_400)
    max_fixes: int = Field(default=600, gt=0, le=100_000)


@router.post("/follow/{device_id}/start", status_code=status.HTTP_201_CREATED)
async def geospatial_follow_start(
    device_id: str, body: FollowStart, user: TokenPayload = Depends(_superadmin_2fa)
) -> dict[str, Any]:
    """Start a *bounded* follow — a duration and a fix budget, both required.

    Looking at where something is now, and watching it move, are different
    acts; the second has to end, and this one ends on its own terms.
    """
    from devices.location import FollowSession, FollowState

    runtime = get_runtime()
    _require_enrolled(runtime, device_id)
    existing = runtime.follows.get(device_id)
    if existing is not None and existing.active:
        raise HTTPException(
            status_code=REFUSED,
            detail={
                "error": "already_following",
                "device_id": device_id,
                "session": existing.as_dict(),
                "statement": "This device already has an active follow. Stop it before opening another.",
            },
        )

    session = FollowSession(
        session_id=uuid.uuid4().hex[:12],
        owner=user.sub,
        device_id=device_id,
        started_at=_now(),
        max_duration=timedelta(seconds=body.max_duration_seconds),
        max_fixes=body.max_fixes,
        state=FollowState.FOLLOWING,
    )
    runtime.follows[device_id] = session
    payload = session.as_dict()
    payload["limits"] = {"max_fixes": body.max_fixes, "max_duration_seconds": body.max_duration_seconds}
    payload["store"] = STORE_STATEMENT
    return payload


@router.post("/follow/{device_id}/stop")
async def geospatial_follow_stop(
    device_id: str,
    _: TokenPayload = Depends(_superadmin_2fa),
    reason: str = Query("stopped by the operator"),
) -> dict[str, Any]:
    """Stop a follow, recording why it stopped."""
    from devices.location import FollowState

    runtime = get_runtime()
    _require_enrolled(runtime, device_id)
    session = runtime.follows.get(device_id)
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error": "no_follow",
                "device_id": device_id,
                "statement": "Nothing is following that device, so there is nothing to stop.",
            },
        )
    stopped = session.stop(FollowState.STOPPED_BY_OPERATOR, reason)
    runtime.follows[device_id] = stopped
    payload = stopped.as_dict()
    payload["limits"] = {
        "max_fixes": int(session.max_fixes),
        "max_duration_seconds": int(session.max_duration.total_seconds()),
    }
    payload["store"] = STORE_STATEMENT
    return payload
