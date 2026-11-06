# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""devices/maplayers.py — basemaps, imagery catalogues and live layers.

Owner contracts EXT-131, 132, 133, 134, 135, 138, 142.

A map looks authoritative in a way a table does not. Every pixel on it belongs
to somebody, arrived at some time, and carries terms of use — and a platform
that renders a layer without its attribution, its acquisition time or its
licence has quietly made a claim it cannot support. This module keeps those
three attached:

* **Attribution is mandatory.** A layer without an attribution, or whose provider
  is not configured, does not render (EXT-131). No tile URL is invented.
* **Imagery is a catalogue, not a live feed.** A catalogue query returns scene
  metadata — acquisition time, cloud cover, resolution, product id — for a
  stated area and window, and refuses a "live" request rather than serving an
  archive under a live heading (EXT-132, and GEO-007 behind it).
* **Comparison compares metadata, not pictures.** Two scenes can be compared
  when the platform holds both products; without them it says so instead of
  describing a difference it never measured (EXT-134).
* **A live layer costs money and quota.** Layer budgets are enforced before a
  subscription is opened, and the refusal names the budget (EXT-142).
* **Terrain and 3D are optional and unconfigured here.** A 3D view that implies
  live data is worse than no 3D view (EXT-135).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Iterable, Sequence


class LayerKind(str, Enum):
    BASEMAP = "basemap"
    RASTER_OVERLAY = "raster_overlay"
    VECTOR_OVERLAY = "vector_overlay"
    WEATHER = "weather"
    TRAFFIC = "traffic"
    HAZARD = "hazard"
    TERRAIN = "terrain"


class LayerState(str, Enum):
    NOT_CONFIGURED = "not_configured"
    READY = "ready"
    MISSING_ATTRIBUTION = "missing_attribution"
    NO_TERMS = "no_terms"
    NEEDS_CREDENTIAL = "needs_credential"
    OVER_BUDGET = "over_budget"
    PROVIDER_OUTAGE = "provider_outage"


class ImageryState(str, Enum):
    NOT_CONFIGURED = "provider_not_configured"
    RESULTS = "results"
    NO_RESULTS = "no_results_in_window"
    CLOUD_OBSTRUCTED = "cloud_obstructed"
    OUTAGE = "provider_outage"
    REFUSED_AS_LIVE = "refused_historical_is_not_live"


@dataclass(frozen=True)
class Attribution:
    """Who to credit, and under what terms. Both are required to render."""

    credit: str
    terms: str
    terms_url: str = ""
    licence: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {"credit": self.credit, "terms": self.terms, "terms_url": self.terms_url, "licence": self.licence}


@dataclass(frozen=True)
class MapLayer:
    """One layer the map could draw, and everything it must carry to be allowed to."""

    layer_id: str
    title: str
    kind: LayerKind
    provider: str
    attribution: Attribution | None = None
    url_template: str = ""
    min_zoom: int = 0
    max_zoom: int = 19
    requires_credential: bool = False
    configured: bool = False
    live: bool = False
    cost_per_1k_requests: float | None = None

    def check(self, *, credential_present: bool = False) -> tuple[bool, LayerState, str]:
        """Whether this layer may render, and the specific reason it may not."""
        if not self.configured:
            return (
                False,
                LayerState.NOT_CONFIGURED,
                (f"no provider is configured for {self.title!r}; no tile URL is invented to stand in for one"),
            )
        if self.attribution is None or not self.attribution.credit.strip():
            return (
                False,
                LayerState.MISSING_ATTRIBUTION,
                (f"{self.title!r} has no attribution. A layer whose source cannot be credited does not render."),
            )
        if not self.attribution.terms.strip():
            return (
                False,
                LayerState.NO_TERMS,
                f"{self.title!r} states no terms of use; rendering it would guess at a licence",
            )
        if self.requires_credential and not credential_present:
            return (
                False,
                LayerState.NEEDS_CREDENTIAL,
                f"{self.title!r} needs a credential this deployment does not hold",
            )
        return True, LayerState.READY, f"ready; credit {self.attribution.credit!r}"

    def as_dict(self, *, credential_present: bool = False) -> dict[str, Any]:
        ok, state, why = self.check(credential_present=credential_present)
        return {
            "layer_id": self.layer_id,
            "title": self.title,
            "kind": self.kind.value,
            "provider": self.provider,
            "state": state.value,
            "renderable": ok,
            "reason": why,
            "attribution": self.attribution.as_dict() if self.attribution else None,
            "min_zoom": self.min_zoom,
            "max_zoom": self.max_zoom,
            "live": self.live,
            "cost_per_1k_requests": self.cost_per_1k_requests,
        }


def layer_set(layers: Iterable[MapLayer], *, credential_present: bool = False) -> dict[str, Any]:
    """Every layer with its state — including the ones that cannot render, and why."""
    rows = [layer.as_dict(credential_present=credential_present) for layer in layers]
    renderable = [r for r in rows if r["renderable"]]
    return {
        "layers": rows,
        "renderable_count": len(renderable),
        "total_count": len(rows),
        "not_renderable": [
            {"layer_id": r["layer_id"], "state": r["state"], "reason": r["reason"]} for r in rows if not r["renderable"]
        ],
        "statement": (
            "A layer renders only when its source is configured, credited and licensed. "
            "Nothing here is a placeholder tile."
        ),
    }


class CostState(str, Enum):
    """How much of a cost total is actually known."""

    NO_LIVE_LAYERS = "no_live_layers"  # nothing metered, so nothing to cost
    MEASURED = "measured"  # every contributing layer has a stated price
    INCOMPLETE = "incomplete"  # some prices are missing, so there is no total
    NOT_MEASURED = "not_measured"  # no price is known for any contributing layer


def check_layer_budget(
    layers: Sequence[MapLayer], *, monthly_request_budget: int, projected_requests: dict[str, int]
) -> dict[str, Any]:
    """Enforce a live-layer budget before a subscription is opened (EXT-142).

    A live map layer is a metered subscription. Discovering the cost after the
    fact is how a feature becomes an incident, so the projection is checked first
    and the refusal names which layer and by how much.

    **A cost that is not known is not a zero.** The first version summed with
    ``cost_per_1k_requests or 0.0``, so an unpriced layer contributed nothing and
    the total silently understated the spend; worse, a *mixed* projection — one
    priced layer and one unpriced — produced a partial number labelled
    ``estimated``, which reads as a whole cost. Now: a total is returned only when
    every contributing layer has a price, and otherwise the total is ``None``
    with the unpriced layers named. ``projected_requests`` is always a real count,
    because request counts come from the platform's own accounting rather than
    from a provider's price list.
    """
    live = [layer for layer in layers if layer.live]
    priced = [layer for layer in live if layer.cost_per_1k_requests is not None]
    unpriced = [layer for layer in live if layer.cost_per_1k_requests is None]
    requests_total = sum(projected_requests.get(layer.layer_id, 0) for layer in live)

    if not live:
        cost_state = CostState.NO_LIVE_LAYERS
        projected_cost: float | None = 0.0
        cost_note = "No live layers are configured, so there is nothing metered to cost."
    elif unpriced and priced:
        cost_state = CostState.INCOMPLETE
        projected_cost = None
        cost_note = (
            f"{len(unpriced)} of {len(live)} live layers state no price, so no total is given: a partial sum "
            "would understate the spend and read as complete."
        )
    elif unpriced:
        cost_state = CostState.NOT_MEASURED
        projected_cost = None
        cost_note = "No live layer states a price, so the cost is not measured rather than zero."
    else:
        cost_state = CostState.MEASURED
        projected_cost = round(
            sum(
                (projected_requests.get(layer.layer_id, 0) / 1000.0) * (layer.cost_per_1k_requests or 0.0)
                for layer in live
            ),
            4,
        )
        cost_note = f"Every one of the {len(live)} live layers states a price."

    over = [
        {
            "layer_id": layer.layer_id,
            "projected_requests": projected_requests.get(layer.layer_id, 0),
        }
        for layer in live
        if projected_requests.get(layer.layer_id, 0) > monthly_request_budget
    ]
    return {
        "live_layer_count": len(live),
        "projected_requests": requests_total,
        "monthly_request_budget": monthly_request_budget,
        "projected_cost": projected_cost,
        "cost_state": cost_state.value,
        "cost_note": cost_note,
        "cost_known_layers": [layer.layer_id for layer in priced],
        "cost_unknown_layers": [layer.layer_id for layer in unpriced],
        "state": LayerState.OVER_BUDGET.value
        if over or requests_total > monthly_request_budget * max(1, len(live))
        else LayerState.READY.value,
        "over_budget_layers": over,
        "statement": (
            "Live layers are metered. The projection is checked before the subscription is opened, and a cost "
            "that is not known is reported as unknown rather than as zero."
        ),
    }


# ── Earth-observation catalogue (EXT-132, EXT-133, EXT-134) ──────────────────


@dataclass(frozen=True)
class CatalogueProduct:
    """One scene a provider says exists, with the metadata that makes it usable."""

    product_id: str
    provider: str
    acquired_at: datetime
    cloud_cover_pct: float | None = None
    resolution_m: float | None = None
    coverage_pct: float | None = None
    bands: tuple[str, ...] = ()
    rights: str = "unknown"
    source_link: str = ""

    def as_dict(self, now: datetime | None = None) -> dict[str, Any]:
        now = now or datetime.now(timezone.utc)
        return {
            "product_id": self.product_id,
            "provider": self.provider,
            "acquired_at": self.acquired_at.isoformat(),
            "age_hours": round((now - self.acquired_at).total_seconds() / 3600, 1),
            "cloud_cover_pct": self.cloud_cover_pct,
            "cloud_state": "not stated by provider" if self.cloud_cover_pct is None else "stated",
            "resolution_m": self.resolution_m,
            "coverage_pct": self.coverage_pct,
            "bands": list(self.bands),
            "rights": self.rights,
            "source_link": self.source_link or None,
            "is_live": False,
        }


def query_catalogue(
    *,
    provider_name: str,
    configured: bool,
    bbox: tuple[float, float, float, float],
    window: tuple[datetime, datetime],
    products: Sequence[CatalogueProduct] = (),
    want_live: bool = False,
    max_cloud_pct: float | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Search an imagery catalogue for a stated area and window."""
    if want_live:
        return {
            "state": ImageryState.REFUSED_AS_LIVE.value,
            "provider": provider_name,
            "results": [],
            "statement": (
                "Catalogues are archives. Acquisition windows are chosen by the operator of the satellite, "
                "not by this platform, so no request here can produce a live view. Tasking would be a separate "
                "contract with a provider that offers it."
            ),
        }
    if not configured:
        return {
            "state": ImageryState.NOT_CONFIGURED.value,
            "provider": provider_name,
            "results": [],
            "statement": "No imagery catalogue provider is configured, so there is nothing to search and nothing is invented.",
        }
    if window[1] <= window[0]:
        raise ValueError("the acquisition window ends before it starts")

    # Ages are computed against the caller's clock, not this process's: a catalogue
    # whose "age" changes between two calls with the same inputs is not reproducible,
    # and a scene's age is exactly the kind of number a reviewer will check twice.
    now = now or datetime.now(timezone.utc)
    rows = [p.as_dict(now) for p in products if window[0] <= p.acquired_at <= window[1]]
    if max_cloud_pct is not None:
        rows = [r for r in rows if r["cloud_cover_pct"] is None or r["cloud_cover_pct"] <= max_cloud_pct]
    if not rows:
        return {
            "state": ImageryState.NO_RESULTS.value,
            "provider": provider_name,
            "results": [],
            "bbox": list(bbox),
            "statement": (
                "No scene in the catalogue covers this area in this window at the stated quality. "
                "An empty result means the archive has nothing here, not that the area is empty."
            ),
        }
    return {
        "state": ImageryState.RESULTS.value,
        "provider": provider_name,
        "bbox": list(bbox),
        "results": rows,
        "result_count": len(rows),
        "statement": "Every scene carries its acquisition time, cloud cover and rights. None of them is live.",
    }


def inspect_product(product: CatalogueProduct, *, requested_bands: Sequence[str]) -> dict[str, Any]:
    """Describe what a multispectral product contains — without pretending to analyse it (EXT-133)."""
    available = set(product.bands)
    missing = [b for b in requested_bands if b not in available]
    return {
        "product_id": product.product_id,
        "provider": product.provider,
        "requested_bands": list(requested_bands),
        "available_bands": list(product.bands),
        "missing_bands": missing,
        "state": "bands_unavailable" if missing else "bands_available",
        "statement": (
            "This reports which bands a product holds and what the provider published about it. "
            "No spectral index is computed here: an index is a calculation over pixels this platform does not hold, "
            "and reporting one without the pixels would be an invention."
        ),
    }


def compare_scenes(
    before: CatalogueProduct | None,
    after: CatalogueProduct | None,
    *,
    hold_both_products: bool = False,
) -> dict[str, Any]:
    """Compare two acquisitions — metadata now, pixels only when both are held (EXT-134)."""
    if before is None or after is None:
        return {
            "state": "missing_scene",
            "statement": "A comparison needs two dated acquisitions. One is missing, so nothing is compared.",
        }
    if after.acquired_at <= before.acquired_at:
        return {
            "state": "order_invalid",
            "statement": "The 'after' acquisition is not later than the 'before' acquisition.",
        }
    delta = after.acquired_at - before.acquired_at
    checks = {
        "resolution_m": (before.resolution_m, after.resolution_m),
        "cloud_cover_pct": (before.cloud_cover_pct, after.cloud_cover_pct),
        "coverage_pct": (before.coverage_pct, after.coverage_pct),
        "bands": (list(before.bands), list(after.bands)),
        "rights": (before.rights, after.rights),
    }
    differences = {k: {"before": v[0], "after": v[1]} for k, v in checks.items() if v[0] != v[1]}
    return {
        "state": "metadata_compared",
        "before": before.as_dict(),
        "after": after.as_dict(),
        "interval_hours": round(delta.total_seconds() / 3600, 1),
        "changed_metadata": differences,
        "pixel_analysis": "available" if hold_both_products else "not available",
        "statement": (
            "Metadata differences are reported. A statement about what changed on the ground is a claim about "
            "pixels, which requires both products to be held and analysed — so it is not made here."
            if not hold_both_products
            else "Both products are held; pixel comparison may proceed under the provider's terms."
        ),
    }


def terrain_and_3d(*, configured: bool = False) -> dict[str, Any]:
    """EXT-135, stated plainly rather than drawn optimistically."""
    if configured:
        return {"capability": "terrain_3d", "state": "configured", "statement": "A terrain provider is configured."}
    return {
        "capability": "terrain_3d",
        "state": "not_configured",
        "statement": (
            "No terrain or 3D provider is configured, so the map is 2D. A 3D view assembled from a 2D basemap "
            "would imply elevation data that does not exist here, and an operator planning against imaginary "
            "terrain is worse off than one planning against none."
        ),
        "would_require": (
            "a terrain/elevation provider with stated vertical accuracy",
            "building footprint data if extrusions are wanted",
        ),
    }


def live_overlay(
    *, layer: MapLayer, observed_at: datetime | None, source_value: Any, now: datetime | None = None
) -> dict[str, Any]:
    """A weather, traffic or hazard reading for the map — with its timestamp or nothing."""
    now = now or datetime.now(timezone.utc)
    if observed_at is None:
        return {
            "layer_id": layer.layer_id,
            "state": "unmeasured",
            "value": None,
            "statement": f"{layer.title}: the provider returned no observation time, so the value cannot be dated or shown.",
        }
    return {
        "layer_id": layer.layer_id,
        "state": "measured",
        "value": source_value,
        "observed_at": observed_at.isoformat(),
        "age_seconds": int((now - observed_at).total_seconds()),
        "freshness": "fresh" if now - observed_at <= timedelta(minutes=30) else "stale",
        "attribution": layer.attribution.as_dict() if layer.attribution else None,
        "statement": (
            "A hazard or weather layer is a forecast or an observation from a named source, at a stated time. "
            "It is not a statement about everywhere, and it is not live unless its age says so."
        ),
    }


def default_layers() -> list[MapLayer]:
    """What this deployment actually has: nothing, described honestly.

    Deliberately empty of tiles. The surfaces above it render the *reason* each
    layer is absent, which is a more useful thing to show an operator than a grey
    rectangle.
    """
    return [
        MapLayer(
            layer_id="basemap.vector",
            title="Vector basemap",
            kind=LayerKind.BASEMAP,
            provider="none",
            configured=False,
            live=False,
        ),
        MapLayer(
            layer_id="basemap.satellite",
            title="Satellite basemap",
            kind=LayerKind.BASEMAP,
            provider="none",
            configured=False,
            live=False,
        ),
        MapLayer(
            layer_id="overlay.weather",
            title="Weather",
            kind=LayerKind.WEATHER,
            provider="none",
            configured=False,
            live=True,
        ),
        MapLayer(
            layer_id="overlay.traffic",
            title="Traffic",
            kind=LayerKind.TRAFFIC,
            provider="none",
            configured=False,
            live=True,
        ),
    ]
