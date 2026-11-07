# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""
tests/unit/test_geospatial_contracts.py
=======================================

GEO-001 to GEO-008, and the four conflations the spec forbids:

    a place is not a camera; a public webpage is not a grant; a map is not a
    controller; a geolocation fix is not a fact about the world; and satellite
    imagery is not live perception.

With nothing configured, every surface must answer ``provider_not_configured``
and show nothing — inventing a restaurant or a camera to fill a panel is the
failure mode. The fixture providers below are labelled as fixtures in their own
``state``, and the imagery helper refuses a "live" request outright rather than
quietly serving an archive image under a live heading.

The tests that carry the most weight:

* a place listing never implies a viewpoint exists there;
* a feed that needs a grant this account does not hold is refused with that
  reason, and its URL is not treated as permission;
* compatibility must be *observed*, not assumed — an unverified feed cannot open;
* an "any private car" lookup is refused by the absence of such a source, not by
  a permission rule that could be relaxed;
* imagery always arrives labelled historical, with acquisition time, resolution,
  coverage and cloud where the provider states them, and ``not measured`` where
  it does not;
* a geofence's events expire, a revoked fence records nothing, and a fence only
  covers the devices it names.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from devices.geospatial import (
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

NOW = datetime(2026, 10, 13, 12, 0, tzinfo=timezone.utc)
ABUJA = (9.0579, 7.4951)


# ── Fixture providers: labelled as fixtures, never as live ───────────────────


class FixturePlaceProvider:
    """A test double. Its state says so, and the UI would render that label."""

    name = "fixture-directory"
    state = ProviderState.FIXTURE

    def search(self, query: str, *, near=None, limit: int = 10):
        if query.lower() not in {"millennium park", "park"}:
            return ()
        return (
            Place(
                place_id="p-1",
                name="Millennium Park",
                kind="public_park",
                latitude=9.0595,
                longitude=7.4893,
                source=self.name,
                source_link="https://example.invalid/millennium-park",
                last_verified=NOW - timedelta(days=20),
                access_class=AccessClass.PUBLIC,
                rights=Rights.VIEWING,
                has_public_view=None,
            ),
        )


class FixtureViewDirectory:
    name = "fixture-directory"
    state = ProviderState.FIXTURE

    def find(self, place_id: str, *, limit: int = 10):
        if place_id != "p-1":
            return ()
        return (
            PublicView(
                view_id="v-open",
                place_id=place_id,
                label="Published park camera",
                url="https://example.invalid/view.m3u8",
                provider=self.name,
                media_format="hls",
                requires_auth=False,
                access_class=AccessClass.PUBLIC,
                rights=Rights.VIEWING,
                compatible=True,
            ),
            PublicView(
                view_id="v-granted",
                place_id=place_id,
                label="Publisher camera needing a grant",
                url="https://example.invalid/private.mjpg",
                provider=self.name,
                media_format="mjpeg",
                requires_auth=True,
                access_class=AccessClass.PERMISSION_REQUIRED,
                rights=Rights.RESTRICTED,
                compatible=True,
            ),
            PublicView(
                view_id="v-unverified",
                place_id=place_id,
                label="Feed whose format nobody has tried",
                url="https://example.invalid/unknown.weird",
                provider=self.name,
                media_format="unknown",
                requires_auth=False,
                access_class=AccessClass.PUBLIC,
                rights=Rights.UNKNOWN,
                compatible=None,
            ),
        )


class FixtureImageryProvider:
    name = "fixture-imagery"
    state = ProviderState.FIXTURE

    def request(self, *, bbox, window, max_resolution_m):
        return ImageryResult(
            provider=self.name,
            provider_state=self.state,
            state=ImageryState.METADATA_ONLY,
            product_id="FIXTURE-S2-L2A-20261010",
            acquisition_time=window[0] + timedelta(hours=6),
            resolution_m=10.0,
            coverage_pct=98.4,
            cloud_cover_pct=12.0,
            no_data_pct=1.6,
            rights=Rights.VIEWING,
            source_link="https://example.invalid/product",
            note="final answer is not measured",
        )


# ── The default state of the world ───────────────────────────────────────────


@pytest.mark.unit
def test_with_nothing_configured_every_surface_says_so_and_shows_nothing() -> None:
    places = search_places(NotConfiguredPlaceProvider(), "restaurant", near=ABUJA)
    assert places["refusal"] == "provider_not_configured"
    assert places["results"] == []
    assert "none will be invented" in places["statement"]

    views = find_public_views(NotConfiguredViewDirectory(), "p-1")
    assert views["refusal"] == "provider_not_configured"
    assert views["views"] == []
    assert "Nothing is scanned" in views["statement"]

    imagery = request_imagery(
        NotConfiguredImageryProvider(),
        bbox=(7.4, 9.0, 7.6, 9.1),
        window=(NOW - timedelta(days=10), NOW),
        max_resolution_m=10.0,
    )
    assert imagery["state"] == ImageryState.PROVIDER_NOT_CONFIGURED.value
    assert imagery["provider_label"] == "no provider configured"
    assert "will not render a placeholder" in imagery["note"]


@pytest.mark.unit
def test_a_fixture_provider_is_labelled_a_fixture_everywhere_it_appears() -> None:
    places = search_places(FixturePlaceProvider(), "park", near=ABUJA)
    assert places["provider_state"] == ProviderState.FIXTURE.value
    assert places["provider_label"] == "supplied fixture — not a live service"
    assert ProviderState.FIXTURE.is_live is False

    summary = provider_summary({"places": FixturePlaceProvider(), "imagery": NotConfiguredImageryProvider()})
    assert summary["live_count"] == 0, "a fixture must never be counted as a live provider"


# ── GEO-001, GEO-002, GEO-003: places and published views ────────────────────


@pytest.mark.unit
def test_a_place_listing_never_implies_a_camera_exists_there() -> None:
    result = search_places(FixturePlaceProvider(), "park", near=ABUJA)
    row = result["results"][0]
    assert row["has_public_view"] is None, "unknown, not 'yes', and not 'no'"
    assert "never assumed" in result["statement"]
    assert row["access_class"] == AccessClass.PUBLIC.value
    assert row["rights"] == Rights.VIEWING.value, "viewing and recording are separate rights"
    assert row["freshness"] == "current"
    assert row["last_verified"] is not None
    assert result["provenance_note"].startswith("These results came from a supplied fixture")


@pytest.mark.unit
def test_a_stale_listing_is_labelled_stale_rather_than_dropped() -> None:
    place = Place(
        place_id="p-old",
        name="Old cafe",
        kind="cafe",
        latitude=9.0,
        longitude=7.4,
        source="fixture-directory",
        last_verified=NOW - timedelta(days=400),
    )
    row = place.as_dict(NOW)
    assert row["freshness"] == "stale"
    assert row["listing_age_days"] == 400


@pytest.mark.unit
def test_a_feed_that_needs_a_grant_is_refused_with_that_reason() -> None:
    views = find_public_views(FixtureViewDirectory(), "p-1")["views"]
    by_id = {v["view_id"]: v for v in views}
    assert by_id["v-open"]["openable"] is True
    assert by_id["v-granted"]["openable"] is False
    assert "not permission to view" in by_id["v-granted"]["openable_reason"]


@pytest.mark.unit
def test_compatibility_must_be_proven_before_a_feed_can_open() -> None:
    views = find_public_views(FixtureViewDirectory(), "p-1")["views"]
    unverified = next(v for v in views if v["view_id"] == "v-unverified")
    assert unverified["compatible"] is None
    assert unverified["openable"] is False
    assert "actual attempt" in unverified["openable_reason"]


@pytest.mark.unit
def test_a_withdrawn_feed_stays_visible_as_unavailable() -> None:
    view = PublicView(
        view_id="v-gone",
        place_id="p-1",
        label="Withdrawn",
        url="https://example.invalid/old",
        provider="fixture-directory",
        media_format="hls",
        requires_auth=False,
        access_class=AccessClass.UNAVAILABLE,
        rights=Rights.UNKNOWN,
        compatible=True,
    )
    ok, why = view.open_check()
    assert ok is False
    assert "withdrawn" in why


# ── GEO-004: routes ──────────────────────────────────────────────────────────


@pytest.mark.unit
def test_a_refused_location_fix_refuses_the_route_explicitly() -> None:
    result = plan_route(origin=None, destination=(9.1, 7.5), fix_accuracy_m=None, location_denied=True)
    assert result["state"] == "location_denied"
    assert "no origin" in result["refusal"]
    assert result["alternatives"] == []


@pytest.mark.unit
def test_route_alternatives_say_they_are_guidance_and_not_control() -> None:
    from devices.geospatial import RouteLeg

    result = plan_route(
        origin=ABUJA,
        destination=(9.1, 7.5),
        fix_accuracy_m=12.0,
        legs=(RouteLeg("via A234", 8200.0, 900, "fixture-router", NOW),),
    )
    assert result["state"] == "routes_available"
    assert result["origin_accuracy_m"] == 12.0
    assert "about 12 m" in result["accuracy_note"]
    assert "not vehicle control" in result["statement"]
    assert result["alternatives"][0]["distance_km"] == 8.2


@pytest.mark.unit
def test_a_missing_accuracy_is_not_measured_rather_than_zero() -> None:
    result = plan_route(origin=ABUJA, destination=(9.1, 7.5), fix_accuracy_m=None, legs=())
    assert result["origin_accuracy_m"] is None
    assert result["accuracy_note"] == "not measured"


# ── GEO-005: nearby vehicles ─────────────────────────────────────────────────


@pytest.mark.unit
def test_an_arbitrary_private_car_lookup_has_no_code_path_at_all() -> None:
    result = nearby_vehicles([], requested_source="any_private_car")
    assert result["refusal"] == "unsupported_vehicle_source"
    assert result["vehicles"] == []
    assert "does not identify, locate or track anybody else's car" in result["statement"]


@pytest.mark.unit
def test_only_the_requested_authorized_source_is_returned() -> None:
    vehicles = [
        NearbyVehicle("fleet-1", VehicleSource.AUTHORIZED_FLEET_SERVICE, "rental-co", 9.06, 7.49, NOW),
        NearbyVehicle("mine-1", VehicleSource.ENROLLED_OWNER_DEVICE, "self", 9.07, 7.50, NOW),
    ]
    fleet = nearby_vehicles(vehicles, requested_source=VehicleSource.AUTHORIZED_FLEET_SERVICE, now=NOW)
    assert [v["vehicle_id"] for v in fleet["vehicles"]] == ["fleet-1"]
    assert fleet["vehicles"][0]["staleness"] == "fresh"

    owned = nearby_vehicles(vehicles, requested_source=VehicleSource.ENROLLED_OWNER_DEVICE, now=NOW)
    assert [v["vehicle_id"] for v in owned["vehicles"]] == ["mine-1"]


@pytest.mark.unit
def test_an_empty_vehicle_list_distinguishes_none_published_from_none_existing() -> None:
    result = nearby_vehicles([], requested_source=VehicleSource.AUTHORIZED_FLEET_SERVICE, now=NOW)
    assert result["unmeasured"] is True
    assert "not 'none nearby'" in result["statement"]


@pytest.mark.unit
def test_a_stale_position_is_flagged_stale_not_hidden() -> None:
    old = NearbyVehicle(
        "fleet-1", VehicleSource.AUTHORIZED_FLEET_SERVICE, "rental-co", 9.06, 7.49, NOW - timedelta(hours=2)
    )
    row = nearby_vehicles([old], requested_source=VehicleSource.AUTHORIZED_FLEET_SERVICE, now=NOW)["vehicles"][0]
    assert row["staleness"] == "stale"
    assert row["position_age_seconds"] == 7200


# ── GEO-006: environment observation ─────────────────────────────────────────


@pytest.mark.unit
def test_observed_and_inferred_are_kept_apart_and_coverage_is_denied() -> None:
    items = [
        EnvironmentItem(ObservationKind.OBSERVED, "vehicle at gate", "camera-1", NOW, detail="plate unreadable"),
        EnvironmentItem(ObservationKind.INFERRED, "likely delivery van", "model-v3", NOW, confidence=0.62),
        EnvironmentItem(ObservationKind.REPORTED, "roadworks nearby", "news-feed", NOW - timedelta(hours=3)),
    ]
    snapshot = environment_snapshot(items, sensors=["camera-1", "weather-station"], missing_sensors=["gate-contact"])
    kinds = [i["kind"] for i in snapshot["items"]]
    assert kinds == ["observed", "inferred", "reported"]
    assert snapshot["items"][0]["confidence_state"] == "not measured"
    assert snapshot["items"][1]["confidence_state"] == "0.62"
    assert "not complete coverage" in snapshot["coverage_statement"]
    assert "gate-contact" in snapshot["blind_spots"]


# ── GEO-007: imagery ─────────────────────────────────────────────────────────


@pytest.mark.unit
def test_a_live_imagery_request_is_refused_rather_than_quietly_served() -> None:
    result = request_imagery(
        FixtureImageryProvider(),
        bbox=(7.4, 9.0, 7.6, 9.1),
        window=(NOW - timedelta(days=10), NOW),
        max_resolution_m=10.0,
        want_live=True,
    )
    assert result["state"] == ImageryState.REFUSED_AS_LIVE.value
    assert result["is_live"] is False
    assert "cannot be requested" in result["note"]
    assert "device-local sensors" in result["note"]


@pytest.mark.unit
def test_archived_imagery_carries_acquisition_time_and_quality_metadata() -> None:
    result = request_imagery(
        FixtureImageryProvider(),
        bbox=(7.4, 9.0, 7.6, 9.1),
        window=(NOW - timedelta(days=10), NOW),
        max_resolution_m=10.0,
    )
    assert result["state"] == ImageryState.METADATA_ONLY.value
    assert result["acquisition_time"] is not None
    assert result["age_hours"] is not None and result["age_hours"] > 0
    assert result["resolution_label"] == "10.0 m per pixel"
    assert result["cloud_cover_pct"] == 12.0
    assert result["no_data_pct"] == 1.6
    assert result["rights"] == Rights.VIEWING.value
    assert result["is_live"] is False
    assert "Archive imagery" in result["labelling"]


@pytest.mark.unit
def test_imagery_metadata_the_provider_did_not_state_is_not_measured() -> None:
    result = ImageryResult(
        provider="fixture-imagery",
        provider_state=ProviderState.FIXTURE,
        state=ImageryState.METADATA_ONLY,
        product_id="P-1",
    ).as_dict(NOW)
    assert result["resolution_m"] is None
    assert result["resolution_label"] == "not stated by provider"
    assert result["cloud_cover_pct"] is None
    assert result["coverage_pct"] is None


@pytest.mark.unit
def test_a_nonsense_window_or_resolution_is_refused() -> None:
    with pytest.raises(GeospatialError):
        request_imagery(
            FixtureImageryProvider(),
            bbox=(0, 0, 1, 1),
            window=(NOW, NOW - timedelta(days=1)),
            max_resolution_m=10.0,
        )
    with pytest.raises(GeospatialError):
        request_imagery(
            FixtureImageryProvider(), bbox=(0, 0, 1, 1), window=(NOW - timedelta(days=1), NOW), max_resolution_m=0
        )


# ── GEO-008: boundaries ──────────────────────────────────────────────────────


def _fence(**overrides) -> Geofence:
    base = dict(
        fence_id="f-1",
        owner="alice",
        label="Home",
        device_ids=("mine-1",),
        centre=ABUJA,
        radius_m=500.0,
        created_at=NOW - timedelta(days=5),
        retention=timedelta(days=30),
    )
    base.update(overrides)
    return Geofence(**base)


@pytest.mark.unit
def test_haversine_is_sane_at_small_and_large_distances() -> None:
    assert haversine_m(ABUJA, ABUJA) == pytest.approx(0.0, abs=1e-6)
    assert 100 < haversine_m(ABUJA, (9.0588, 7.4951)) < 200
    assert 8_000_000 < haversine_m(ABUJA, (-33.9, 151.2)) < 17_000_000


@pytest.mark.unit
def test_a_fence_only_covers_the_devices_it_names() -> None:
    fence, result = record_breach(_fence(), point=(9.06, 7.5), device_id="someone-elses-car", at=NOW)
    assert result["refusal"] == "device_outside_fence_scope"
    assert fence.events == ()


@pytest.mark.unit
def test_a_revoked_fence_records_nothing_and_says_so() -> None:
    fence, result = record_breach(_fence(revoked_at=NOW - timedelta(days=1)), point=ABUJA, device_id="mine-1", at=NOW)
    assert result["refusal"] == "fence_revoked"
    assert fence.events == ()


@pytest.mark.unit
def test_an_expired_fence_refuses_even_though_it_was_granted() -> None:
    fence, result = record_breach(_fence(expires_at=NOW - timedelta(hours=1)), point=ABUJA, device_id="mine-1", at=NOW)
    assert result["refusal"] == "fence_expired"
    assert fence.expired(NOW) is True


@pytest.mark.unit
def test_a_crossing_is_recorded_with_its_inside_state_and_time() -> None:
    # (9.06, 7.50) is ~590 m from the fence centre at a 500 m radius — outside it.
    # The earlier version of this test asserted "inside" for a point that is not.
    fence, event = record_breach(_fence(), point=(9.0585, 7.4955), device_id="mine-1", at=NOW)
    assert event["inside"] is True
    assert event["at"] == NOW.isoformat()
    assert fence.as_dict(NOW)["events"][0]["device_id"] == "mine-1"


@pytest.mark.unit
def test_events_expire_and_the_retention_rule_follows_the_data() -> None:
    fence, _ = record_breach(
        _fence(retention=timedelta(days=1)), point=ABUJA, device_id="mine-1", at=NOW - timedelta(days=3)
    )
    assert len(fence.events) == 1
    trimmed = expire_events(fence, now=NOW)
    assert trimmed.events == ()
    assert "events older than 1 day are dropped" in trimmed.as_dict(NOW)["retention_note"]
    assert "1 days" not in trimmed.as_dict(NOW)["retention_note"]
