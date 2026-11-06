# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""devices — the authorized-device and geospatial framework.

A typed, fail-closed framework for anything outside this process that can be
observed or actuated: household devices, vehicles, robots, cameras, and the
geospatial facts that surround them. It provides the contracts and the refusals;
adapters supply the reach.

What it guarantees, in the order the guarantees matter:

1. **Nothing is claimed without evidence.** A capability is ``READY`` only when it
   was proven on the firmware the device is actually running. Simulator proof is
   labelled as simulator proof and cannot promote itself.
2. **An acknowledgement is not an outcome.** ``completed`` requires an observation
   of the device's own state; a deadline with no observation yields ``unknown``.
3. **Motion and access are gated twice.** Once by authority (a read grant never
   implies a lock), and again by physical evidence (no motion without a validated
   local controller, a tested stop, and a named accountable operator).
4. **Absent is absent.** An unmeasured value is ``None`` and renders as
   "not measured", never as zero.
5. **The things that cannot be done are named.** Vehicle retrieval from a
   distance, unattended robot work and live satellite awareness are recorded as
   blocked workflows with their missing dependencies, so asking for them gets an
   answer instead of a button.

Nothing in this package opens a socket or sleeps. Transport belongs to adapters.
"""

from __future__ import annotations

from typing import Any

from .authority import (
    Enrollment,
    EnrollmentError,
    Grant,
    ScopeVerdict,
    default_expiry,
    fingerprints_equal,
    scope_verdict,
)
from .automation import (
    Automation,
    AutomationEngine,
    AutomationState,
    RunLog,
    RunOutcome,
    blocked_after_restart_summary,
)
from .catalog_defaults import default_registry
from .credentials import (
    CredentialError,
    CredentialRef,
    RevokedCredentialError,
    ScopeViolation,
    audit_row,
    leaked_secrets,
    redact,
    rotation_due,
)
from .dispatch import (
    ActionRecord,
    ActionState,
    DispatchContext,
    Dispatcher,
    ExpectedEffect,
    Refusal,
    outcome_statement,
    summarise_actions,
)
from .gateway import Gateway, GatewayHealth, GatewayRegistry, health_summary
from .geospatial import (
    AccessClass,
    EnvironmentItem,
    Geofence,
    GeospatialError,
    ImageryResult,
    ImageryState,
    NearbyVehicle,
    NotConfiguredImageryProvider,
    NotConfiguredPlaceProvider,
    NotConfiguredViewDirectory,
    ObservationKind,
    Place,
    ProviderState,
    PublicView,
    Rights,
    VehicleSource,
    environment_snapshot,
    expire_events,
    find_public_views,
    haversine_m,
    nearby_vehicles,
    plan_route,
    provider_summary,
    record_breach,
    request_imagery,
    search_places,
)
from .location import (
    FixSource,
    FollowSession,
    FollowState,
    LocationFix,
    LocationRefusal,
    LocationShare,
    LocationWatch,
    PermissionState,
    PlaceCandidate,
    PlaceContext,
    RelativePositioning,
    Trajectory,
    TrajectoryGap,
    disambiguate,
    export_map_evidence,
    indoor_positioning,
    normalize_fix,
    request_fix,
    reverse_geocode,
)
from .maplayers import (
    Attribution,
    CatalogueProduct,
    LayerKind,
    LayerState,
    MapLayer,
    check_layer_budget,
    compare_scenes,
    default_layers,
    inspect_product,
    layer_set,
    live_overlay,
    query_catalogue,
    terrain_and_3d,
)

# ``ImageryState`` already names the geospatial contract's state above; the map
# layer module defines a *different* enum for the same concept at tile
# granularity. Importing both under one name made the second silently shadow the
# first (F-74) — a caller reading ``devices.ImageryState`` could not tell which
# one it had, and ``__all__`` listed the name twice. Both are kept (nothing was
# removed); the map-layer one is aliased so the ambiguity cannot come back.
from .maplayers import ImageryState as MapImageryState
from .manifest import (
    AspirationalWorkflow,
    Authority,
    Capability,
    CapabilityState,
    Certification,
    CommandSpec,
    DeviceClass,
    MotionSafetyRecord,
    ParamSpec,
    ReadingSpec,
    capability_state,
    summarise,
    validate_parameters,
)
from .motion import (
    VEHICLE_SEND_DESTINATION,
    MotionEnvelope,
    default_aspirations,
    vehicle_retrieval_workflow,
)
from .motion import refusal_for as motion_refusal_for
from .registry import ConnectorLifecycle, ConnectorStatus, PlatformRegistry, empty_registry
from .telemetry import Delivery, Freshness, Measurement, Reading, TelemetryStore

__all__ = [
    # manifest
    "AspirationalWorkflow",
    "Authority",
    "Capability",
    "CapabilityState",
    "Certification",
    "CommandSpec",
    "DeviceClass",
    "MotionSafetyRecord",
    "ParamSpec",
    "ReadingSpec",
    "capability_state",
    "summarise",
    "validate_parameters",
    # authority
    "Enrollment",
    "EnrollmentError",
    "Grant",
    "ScopeVerdict",
    "default_expiry",
    "fingerprints_equal",
    "scope_verdict",
    # registry
    "PlatformRegistry",
    "empty_registry",
    "default_registry",
    # gateway
    "Gateway",
    "GatewayHealth",
    "GatewayRegistry",
    "health_summary",
    # telemetry
    "Delivery",
    "Freshness",
    "Measurement",
    "Reading",
    "TelemetryStore",
    # dispatch
    "ActionRecord",
    "ActionState",
    "DispatchContext",
    "Dispatcher",
    "ExpectedEffect",
    "Refusal",
    "outcome_statement",
    "summarise_actions",
    # automation
    "Automation",
    "AutomationEngine",
    "AutomationState",
    "RunLog",
    "RunOutcome",
    "blocked_after_restart_summary",
    # credentials
    "CredentialError",
    "CredentialRef",
    "RevokedCredentialError",
    "ScopeViolation",
    "audit_row",
    "leaked_secrets",
    "redact",
    "rotation_due",
    # motion
    "VEHICLE_SEND_DESTINATION",
    "MotionEnvelope",
    "default_aspirations",
    "vehicle_retrieval_workflow",
    "motion_refusal_for",
    # location and map layers
    "Attribution",
    "CatalogueProduct",
    "MapImageryState",
    "LayerKind",
    "LayerState",
    "MapLayer",
    "check_layer_budget",
    "compare_scenes",
    "default_layers",
    "inspect_product",
    "layer_set",
    "live_overlay",
    "query_catalogue",
    "terrain_and_3d",
    "FixSource",
    "FollowSession",
    "FollowState",
    "LocationFix",
    "LocationRefusal",
    "LocationShare",
    "LocationWatch",
    "PermissionState",
    "PlaceCandidate",
    "PlaceContext",
    "RelativePositioning",
    "Trajectory",
    "TrajectoryGap",
    "disambiguate",
    "export_map_evidence",
    "indoor_positioning",
    "normalize_fix",
    "request_fix",
    "reverse_geocode",
    "ConnectorLifecycle",
    "ConnectorStatus",
    # geospatial
    "AccessClass",
    "EnvironmentItem",
    "Geofence",
    "GeospatialError",
    "ImageryResult",
    "ImageryState",
    "NearbyVehicle",
    "NotConfiguredImageryProvider",
    "NotConfiguredPlaceProvider",
    "NotConfiguredViewDirectory",
    "ObservationKind",
    "Place",
    "ProviderState",
    "PublicView",
    "Rights",
    "VehicleSource",
    "environment_snapshot",
    "expire_events",
    "find_public_views",
    "haversine_m",
    "nearby_vehicles",
    "plan_route",
    "provider_summary",
    "record_breach",
    "request_imagery",
    "search_places",
    # platform
    "describe_platform",
]


def describe_platform() -> dict[str, Any]:
    """The one-screen answer to "what can this platform do with devices?".

    Assembled from the registry rather than written by hand, so it cannot drift
    away from what the code will actually dispatch. With nothing configured it
    still answers — with the shape of the work and the state of every part of it.
    """
    registry = default_registry()
    providers = provider_summary(
        {
            "places": NotConfiguredPlaceProvider(),
            "public_views": NotConfiguredViewDirectory(),
            "imagery": NotConfiguredImageryProvider(),
        }
    )
    return {
        "headline": registry.headline(),
        "providers": providers,
        "aspirational_workflows": [wf.as_dict() for wf in registry.aspirations.values()],
        "statement": (
            "The framework is complete and the adapters are not. Nothing here controls a device today: the "
            "catalog lists documented interfaces plus an in-process simulator, and every operation carries the "
            "state it has actually earned. Hardware evidence is what moves a row out of 'unproven'."
        ),
    }
