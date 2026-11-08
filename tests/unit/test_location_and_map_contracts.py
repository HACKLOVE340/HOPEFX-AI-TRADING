# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""
tests/unit/test_location_and_map_contracts.py
=============================================

The EXT-121–144 cluster's framework half: location that knows how little it
knows, and map layers that cannot render without a credit line.

The rules these tests hold, in the order they protect a person:

1. **A fix needs permission, and a refusal is specific.** ``denied``,
   ``not asked``, ``revoked`` and ``no provider`` are four different answers with
   four different remedies (EXT-122).
2. **Coordinates are validated, never repaired.** ``"9.05N"`` is not parsed, and
   ``0,0`` is refused *because* it is what a defaulted missing fix looks like.
3. **Following is bounded and stoppable.** It ends on its own budget, and a
   withdrawn permission stops it in the same call — surveillance needs no such
   guarantees, which is exactly why these are tested (EXT-123).
4. **A trajectory marks its gaps.** A line across a thirty-minute hole is a
   drawing artefact and the replay says so.
5. **Ambiguity is a question, not a coin toss.** Two matching places are
   returned as candidates for the operator to choose between (EXT-126).
6. **A share is a grant.** Another recipient cannot read it, expiry and
   revocation are different states, and reduced precision is applied to the fix
   itself rather than described in a comment (EXT-143).
7. **A watch does not back-fill.** A crossing missed during downtime is not
   reported later as if it had just happened (EXT-141).
8. **No layer without an attribution, and no live layer without a budget**
   (EXT-131, EXT-142).
9. **Indoor positioning and 3D terrain are answered as unsupported**, with what
   they would require — which is more useful than a blank panel (EXT-140, EXT-135).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from devices.location import (
    FixSource,
    LocationRefusal,
    FollowSession,
    FollowState,
    LocationFix,
    LocationShare,
    LocationWatch,
    PermissionState,
    PlaceCandidate,
    PlaceContext,
    Trajectory,
    disambiguate,
    export_map_evidence,
    indoor_positioning,
    normalize_fix,
    request_fix,
    reverse_geocode,
)
from devices.maplayers import (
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

NOW = datetime(2026, 10, 13, 12, 0, tzinfo=timezone.utc)
ABUJA = (9.0579, 7.4951)


def _fix(minutes_ago: float = 0.0, **overrides) -> LocationFix:
    base = dict(
        latitude=ABUJA[0],
        longitude=ABUJA[1],
        source=FixSource.HOST,
        observed_at=NOW - timedelta(minutes=minutes_ago),
        accuracy_m=25.0,
    )
    base.update(overrides)
    return LocationFix(**base)


# ── Permission (EXT-122) ─────────────────────────────────────────────────────


@pytest.mark.unit
@pytest.mark.parametrize(
    "permission,needle",
    [
        (PermissionState.DENIED, "was refused"),
        (PermissionState.PROMPT, "not been answered"),
        (PermissionState.REVOKED, "granted and then withdrawn"),
        (PermissionState.UNAVAILABLE, "No location provider"),
    ],
)
def test_each_permission_state_has_its_own_refusal_and_remedy(permission, needle) -> None:
    fix, reason = request_fix(permission)
    assert fix is None
    assert needle in reason


@pytest.mark.unit
def test_a_granted_permission_does_not_itself_invent_a_fix() -> None:
    fix, reason = request_fix(PermissionState.GRANTED)
    assert fix is None and reason == "", "permission gates the fix; it is not the fix"


# ── Normalisation (EXT-125) ──────────────────────────────────────────────────


@pytest.mark.unit
def test_coordinates_are_validated_rather_than_repaired() -> None:
    for bad, needle in (
        ((91.0, 7.4), "outside -90..90"),
        ((9.0, 181.0), "outside -180..180"),
        (("9.05N", 7.4), "text is refused rather than parsed"),
        ((True, 7.4), "not booleans"),
        ((float("nan"), 7.4), "finite numbers"),
    ):
        fix, why = normalize_fix(latitude=bad[0], longitude=bad[1], source=FixSource.HOST, observed_at=NOW)
        assert fix is None, bad
        assert needle in why, (bad, why)


@pytest.mark.unit
def test_zero_zero_is_a_valid_coordinate_and_is_accepted() -> None:
    """It is a real place in the Atlantic; rejecting it would reject a true fix.

    An earlier version refused (0, 0) as the "null island" sentinel. It errored on
    the side of discarding a genuine measurement to guard against a defaulted one,
    and the guard belonged somewhere else: absence is `None`.
    """
    fix, why = normalize_fix(latitude=0.0, longitude=0.0, source=FixSource.HOST, observed_at=NOW, accuracy_m=8.0)
    assert why == ""
    assert fix is not None
    assert (fix.latitude, fix.longitude) == (0.0, 0.0)
    assert fix.as_dict(NOW)["accuracy_state"] == "precise"


@pytest.mark.unit
def test_a_missing_fix_is_absent_and_named_absent_not_invalid() -> None:
    """Absence and position are different facts and must not share a representation."""
    for lat, lon in ((None, 7.4), (9.05, None), (None, None)):
        fix, why = normalize_fix(latitude=lat, longitude=lon, source=FixSource.HOST, observed_at=NOW)
        assert fix is None
        assert "no fix was supplied" in why
        assert "absence is represented by None" in why
        assert LocationRefusal.NO_COORDINATES_SUPPLIED.value == "no_coordinates_supplied"


@pytest.mark.unit
def test_the_follow_session_distinguishes_a_missing_fix_from_an_out_of_range_one() -> None:
    """The same distinction must survive into the refusal an operator reads."""
    missing, why_missing = normalize_fix(latitude=None, longitude=None, source=FixSource.HOST, observed_at=NOW)
    invalid, why_invalid = normalize_fix(latitude=120.0, longitude=7.4, source=FixSource.HOST, observed_at=NOW)
    assert missing is None and invalid is None
    assert "no fix was supplied" in why_missing
    assert "outside -90..90" in why_invalid
    assert why_missing != why_invalid


@pytest.mark.unit
def test_a_fix_without_an_accuracy_is_kept_and_labelled_unmeasured() -> None:
    fix, why = normalize_fix(latitude=9.0579, longitude=7.4951, source=FixSource.HOST, observed_at=NOW)
    assert why == ""
    row = fix.as_dict(NOW)
    assert row["accuracy_m"] is None
    assert row["accuracy_state"] == "unmeasured"
    assert row["note"].startswith("a measurement")


@pytest.mark.unit
def test_a_fix_with_no_time_is_refused() -> None:
    fix, why = normalize_fix(latitude=9.0, longitude=7.4, source=FixSource.HOST, observed_at=None)
    assert fix is None and "timeline" in why


@pytest.mark.unit
def test_a_pinned_place_says_it_is_a_drawing_not_a_measurement() -> None:
    pinned = LocationFix(9.0579, 7.4951, FixSource.DERIVED, NOW, beyond_accuracy=True)
    assert "drawing" in pinned.as_dict(NOW)["note"]


# ── Follow sessions (EXT-123) ────────────────────────────────────────────────


@pytest.mark.unit
def test_a_follow_stops_itself_at_its_window() -> None:
    session = FollowSession("s-1", "alice", "phone-1", NOW, max_duration=timedelta(minutes=5))
    ok, _ = session.add(_fix(minutes_ago=1), now=NOW)
    assert ok is True

    late = NOW + timedelta(minutes=6)
    ok, why = session.add(_fix(minutes_ago=-6), now=late)
    assert ok is False
    assert session.state is FollowState.STOPPED_BUDGET
    assert "5-minute follow window ended" in why


@pytest.mark.unit
def test_a_withdrawn_permission_stops_following_immediately() -> None:
    session = FollowSession("s-1", "alice", "phone-1", NOW)
    session.add(_fix(), now=NOW)
    session.on_permission_change(PermissionState.REVOKED, now=NOW + timedelta(seconds=30))
    assert session.active is False
    assert session.state is FollowState.STOPPED_PERMISSION
    assert "stopped immediately" in session.stop_reason
    ok, why = session.add(_fix(), now=NOW + timedelta(seconds=31))
    assert ok is False and "revoked" in why


@pytest.mark.unit
def test_stopping_is_recorded_with_a_reason_and_the_fix_count() -> None:
    session = FollowSession("s-1", "alice", "phone-1", NOW)
    session.add(_fix(), now=NOW)
    session.stop(FollowState.STOPPED_BY_OPERATOR, "the operator pressed stop", NOW + timedelta(seconds=5))
    row = session.as_dict(NOW + timedelta(seconds=6))
    assert row["state"] == FollowState.STOPPED_BY_OPERATOR.value
    assert row["stop_reason"] == "the operator pressed stop"
    assert row["fix_count"] == 1
    assert row["stop_reason"] != row["note"]


@pytest.mark.unit
def test_the_fix_budget_ends_the_session_before_it_becomes_a_feed() -> None:
    session = FollowSession("s-1", "alice", "phone-1", NOW, max_fixes=3)
    for i in range(3):
        ok, _ = session.add(_fix(minutes_ago=3 - i), now=NOW)
        assert ok is True
    ok, why = session.add(_fix(), now=NOW)
    assert ok is False
    assert "fix budget of 3" in why


# ── Trajectories (EXT-130) ───────────────────────────────────────────────────


@pytest.mark.unit
def test_a_trajectory_marks_its_gaps_and_does_not_draw_across_them() -> None:
    traj = Trajectory("phone-1", gap_after=timedelta(minutes=10))
    traj.add(_fix(minutes_ago=90))
    traj.add(_fix(minutes_ago=45))
    traj.add(_fix(minutes_ago=2))
    gaps = traj.gaps()
    assert len(gaps) == 2
    assert gaps[0].seconds == 45 * 60
    replay = traj.replay()
    assert replay["fix_count"] == 3
    assert "not a record of movement" in replay["statement"]
    assert replay["distance_km"] >= 0.0


@pytest.mark.unit
def test_a_trajectory_refuses_out_of_order_fixes_instead_of_reordering_silently() -> None:
    traj = Trajectory("phone-1")
    assert traj.add(_fix(minutes_ago=10)) == ""
    why = traj.add(_fix(minutes_ago=20))
    assert "older than the newest" in why
    assert len(traj.fixes) == 1


@pytest.mark.unit
def test_replay_honours_a_window() -> None:
    traj = Trajectory("phone-1")
    for m in (60, 40, 20, 5):
        traj.add(_fix(minutes_ago=m))
    window = traj.replay(start=NOW - timedelta(minutes=45), end=NOW - timedelta(minutes=10))
    assert window["fix_count"] == 2


# ── Disambiguation and reverse geocoding (EXT-126, EXT-127) ──────────────────


@pytest.mark.unit
def test_two_matching_places_are_returned_as_a_question() -> None:
    candidates = [
        PlaceCandidate("p-1", "Central Park (Abuja)", "park", 9.05, 7.49, "fixture"),
        PlaceCandidate("p-2", "Central Park (Lagos)", "park", 6.45, 3.39, "fixture", distance_km=640.0),
    ]
    result = disambiguate("central park", candidates)
    assert result["state"] == "ambiguous"
    assert result["chosen"] is None
    assert len(result["candidates"]) == 2
    assert "question for the operator" in result["statement"]


@pytest.mark.unit
def test_choosing_a_candidate_that_is_not_offered_is_refused() -> None:
    candidates = [PlaceCandidate("p-1", "A", "park", 9.0, 7.4, "fixture")]
    result = disambiguate("a", candidates, chosen="p-9")
    assert result["state"] == "unknown_choice"
    assert "nothing is guessed" in result["statement"]


@pytest.mark.unit
def test_no_match_is_not_invented_into_a_place() -> None:
    result = disambiguate("nowhere at all", [])
    assert result["state"] == "no_match"
    assert "No place was invented" in result["statement"]


@pytest.mark.unit
def test_reverse_geocoding_says_when_the_provider_knows_nothing() -> None:
    empty = reverse_geocode(ABUJA, [])
    assert empty["state"] == "unknown_here"
    assert "Nothing was inferred" in empty["statement"]

    filled = reverse_geocode(
        ABUJA,
        [
            PlaceContext(
                ABUJA[0],
                ABUJA[1],
                "Millennium Park",
                "public_park",
                "fixture",
                NOW,
                accuracy_m=50.0,
                admin_areas=("FCT",),
            )
        ],
    )
    row = filled["contexts"][0]
    assert row["label"] == "Millennium Park"
    assert row["accuracy_state"] == "measured"
    assert "not a survey" in row["statement"]


# ── Shares (EXT-143) and export (EXT-144) ────────────────────────────────────


@pytest.mark.unit
def test_a_share_is_scoped_to_one_recipient() -> None:
    share = LocationShare("sh-1", "alice", "bob", ("car-1",), NOW, expires_at=NOW + timedelta(days=1))
    ok, refusal, why = share.check(recipient="mallory", device_id="car-1", now=NOW)
    assert ok is False and refusal.value == "recipient_out_of_scope"
    assert "not a public feed" in why


@pytest.mark.unit
def test_revocation_and_expiry_are_different_states() -> None:
    revoked = LocationShare("sh-1", "alice", "bob", ("car-1",), NOW, revoked_at=NOW - timedelta(minutes=1))
    assert revoked.state(NOW) == "revoked"
    ok, refusal, _ = revoked.check(recipient="bob", device_id="car-1", now=NOW)
    assert ok is False and refusal.value == "share_revoked"

    expired = LocationShare(
        "sh-2", "alice", "bob", ("car-1",), NOW - timedelta(days=2), expires_at=NOW - timedelta(hours=1)
    )
    assert expired.state(NOW) == "expired"
    ok, refusal, _ = expired.check(recipient="bob", device_id="car-1", now=NOW)
    assert ok is False and refusal.value == "share_expired"


@pytest.mark.unit
def test_a_share_that_covers_another_device_refuses_it() -> None:
    share = LocationShare("sh-1", "alice", "bob", ("car-1",), NOW, expires_at=NOW + timedelta(days=1))
    ok, refusal, why = share.check(recipient="bob", device_id="car-2", now=NOW)
    assert ok is False and refusal.value == "asset_not_enrolled"
    assert "not among the devices" in why


@pytest.mark.unit
def test_reduced_precision_is_applied_to_the_fix_not_just_described() -> None:
    share = LocationShare(
        "sh-1", "alice", "bob", ("car-1",), NOW, expires_at=NOW + timedelta(days=1), precision_reduction_m=1000.0
    )
    reduced = share.apply(_fix(accuracy_m=5.0))
    assert reduced.latitude == round(ABUJA[0], 2)
    assert reduced.accuracy_m == 1000.0, "a coarse share must not carry a precise accuracy figure"


@pytest.mark.unit
def test_an_export_records_sources_and_excludes_pixels_it_has_no_right_to() -> None:
    export = export_map_evidence(
        fixes=[_fix()],
        layers=[{"layer_id": "basemap.vector", "attribution": "Example Maps", "terms": "CC-BY", "provider": "example"}],
        now=NOW,
    )
    assert export["fixes"][0]["precision"] == "reduced to 2 decimal places for export"
    assert export["layers"][0]["attribution"] == "Example Maps"
    assert "not included" in export["excluded"]
    assert "not a copy" in export["statement"]


# ── Watches (EXT-141) ────────────────────────────────────────────────────────


@pytest.mark.unit
def test_a_watch_does_not_back_fill_windows_it_slept_through() -> None:
    watch = LocationWatch("w-1", "alice", "Home", ("car-1",), ABUJA, 500.0, NOW)
    reason = watch.after_restart(now=NOW)
    assert "not replayed" in reason
    assert watch.blocked_after_restart is True
    assert watch.as_dict()["blocked_reason"] == reason


@pytest.mark.unit
def test_a_watch_reports_the_fix_time_not_the_alert_time() -> None:
    watch = LocationWatch("w-1", "alice", "Home", ("car-1",), ABUJA, 500.0, NOW)
    fired = watch.evaluate([_fix(minutes_ago=12)], now=NOW)
    assert len(fired) == 1
    assert fired[0]["inside"] is True
    assert fired[0]["fix_age_seconds"] == 720
    assert "not the alert time" in fired[0]["note"]


@pytest.mark.unit
def test_a_disabled_watch_fires_nothing() -> None:
    watch = LocationWatch("w-1", "alice", "Home", ("car-1",), ABUJA, 500.0, NOW, enabled=False)
    assert watch.evaluate([_fix()], now=NOW) == []


@pytest.mark.unit
def test_indoor_positioning_is_refused_with_what_it_would_require() -> None:
    answer = indoor_positioning()
    assert answer["state"] == "unsupported"
    assert "invented the most believable possible lie" in answer["statement"]
    assert len(answer["would_require"]) >= 3


# ── Layers (EXT-131, EXT-135, EXT-138, EXT-142) ──────────────────────────────


def _layer(**overrides) -> MapLayer:
    base = dict(
        layer_id="basemap.vector",
        title="Vector basemap",
        kind=LayerKind.BASEMAP,
        provider="example",
        attribution=Attribution("Example Maps", "CC-BY-4.0", "https://example.invalid/terms", "CC-BY-4.0"),
        configured=True,
    )
    base.update(overrides)
    return MapLayer(**base)


@pytest.mark.unit
def test_a_layer_without_an_attribution_does_not_render() -> None:
    ok, state, why = _layer(attribution=None).check()
    assert ok is False and state is LayerState.MISSING_ATTRIBUTION
    assert "does not render" in why


@pytest.mark.unit
def test_a_layer_without_terms_does_not_render() -> None:
    ok, state, why = _layer(attribution=Attribution("Example Maps", "")).check()
    assert ok is False and state is LayerState.NO_TERMS
    assert "guess at a licence" in why


@pytest.mark.unit
def test_an_unconfigured_layer_says_no_url_is_invented() -> None:
    ok, state, why = _layer(configured=False).check()
    assert ok is False and state is LayerState.NOT_CONFIGURED
    assert "no tile URL is invented" in why


@pytest.mark.unit
def test_the_default_layer_set_is_empty_and_explains_itself() -> None:
    result = layer_set(default_layers())
    assert result["renderable_count"] == 0
    assert result["total_count"] == 4
    assert len(result["not_renderable"]) == 4
    assert all(r["reason"] for r in result["not_renderable"])


@pytest.mark.unit
def test_a_live_layer_budget_is_checked_before_the_subscription_opens() -> None:
    layers = [
        _layer(layer_id="overlay.traffic", kind=LayerKind.TRAFFIC, live=True, cost_per_1k_requests=2.5, configured=True)
    ]
    result = check_layer_budget(layers, monthly_request_budget=1000, projected_requests={"overlay.traffic": 5000})
    assert result["state"] == LayerState.OVER_BUDGET.value
    assert result["over_budget_layers"][0]["layer_id"] == "overlay.traffic"
    assert result["projected_cost"] == pytest.approx(12.5)


@pytest.mark.unit
def test_an_unmeasured_layer_cost_is_none_and_never_zero() -> None:
    """The label said "not measured" while the number said 0.0 — the number was the lie."""
    layers = [_layer(layer_id="overlay.weather", kind=LayerKind.WEATHER, live=True, configured=True)]
    result = check_layer_budget(layers, monthly_request_budget=10000, projected_requests={"overlay.weather": 10})
    assert result["cost_state"] == "not_measured"
    assert result["projected_cost"] is None, "an unpriced layer must not contribute a numeric zero"
    assert result["cost_unknown_layers"] == ["overlay.weather"]
    assert result["cost_known_layers"] == []
    assert "not measured rather than zero" in result["cost_note"]
    assert result["projected_requests"] == 10, "the request count is the platform's own, so it stays real"


@pytest.mark.unit
def test_a_mixed_cost_projection_has_no_total_and_is_not_called_estimated() -> None:
    """One priced layer and one unpriced one used to produce a partial sum labelled "estimated"."""
    layers = [
        _layer(
            layer_id="overlay.traffic", kind=LayerKind.TRAFFIC, live=True, configured=True, cost_per_1k_requests=2.5
        ),
        _layer(
            layer_id="overlay.weather", kind=LayerKind.WEATHER, live=True, configured=True, cost_per_1k_requests=None
        ),
    ]
    result = check_layer_budget(
        layers,
        monthly_request_budget=10000,
        projected_requests={"overlay.traffic": 4000, "overlay.weather": 6000},
    )
    assert result["cost_state"] == "incomplete"
    assert result["projected_cost"] is None, "a total that omits an unpriced layer would understate the spend"
    assert result["cost_known_layers"] == ["overlay.traffic"]
    assert result["cost_unknown_layers"] == ["overlay.weather"]
    assert "would understate the spend and read as complete" in result["cost_note"]


@pytest.mark.unit
def test_a_fully_priced_projection_still_gives_a_measured_total() -> None:
    layers = [
        _layer(
            layer_id="overlay.traffic", kind=LayerKind.TRAFFIC, live=True, configured=True, cost_per_1k_requests=2.5
        ),
        _layer(
            layer_id="overlay.weather", kind=LayerKind.WEATHER, live=True, configured=True, cost_per_1k_requests=1.0
        ),
    ]
    result = check_layer_budget(
        layers, monthly_request_budget=10000, projected_requests={"overlay.traffic": 4000, "overlay.weather": 2000}
    )
    assert result["cost_state"] == "measured"
    assert result["projected_cost"] == pytest.approx(12.0)
    assert result["cost_unknown_layers"] == []


@pytest.mark.unit
def test_no_live_layers_is_a_measured_zero_and_says_why() -> None:
    result = check_layer_budget([], monthly_request_budget=1000, projected_requests={})
    assert result["cost_state"] == "no_live_layers"
    assert result["projected_cost"] == 0.0, "nothing metered is a real zero, unlike an unpriced layer"
    assert "nothing metered to cost" in result["cost_note"]


@pytest.mark.unit
def test_a_live_overlay_without_an_observation_time_shows_nothing() -> None:
    row = live_overlay(layer=_layer(kind=LayerKind.HAZARD), observed_at=None, source_value=42, now=NOW)
    assert row["state"] == "unmeasured"
    assert row["value"] is None
    assert "cannot be dated" in row["statement"]


@pytest.mark.unit
def test_a_live_overlay_age_decides_whether_it_calls_itself_live() -> None:
    fresh = live_overlay(
        layer=_layer(kind=LayerKind.TRAFFIC), observed_at=NOW - timedelta(minutes=5), source_value="slow", now=NOW
    )
    stale = live_overlay(
        layer=_layer(kind=LayerKind.TRAFFIC), observed_at=NOW - timedelta(hours=3), source_value="slow", now=NOW
    )
    assert fresh["freshness"] == "fresh"
    assert stale["freshness"] == "stale"
    assert "not live unless its age says so" in stale["statement"]


@pytest.mark.unit
def test_3d_and_terrain_are_answered_rather_than_drawn() -> None:
    answer = terrain_and_3d()
    assert answer["state"] == "not_configured"
    assert "imaginary" in answer["statement"]
    assert answer["would_require"]


# ── Catalogue, bands, comparison (EXT-132, 133, 134) ─────────────────────────


def _product(pid: str, hours_ago: float, **overrides) -> CatalogueProduct:
    base = dict(
        product_id=pid,
        provider="fixture-catalogue",
        acquired_at=NOW - timedelta(hours=hours_ago),
        cloud_cover_pct=8.0,
        resolution_m=10.0,
        coverage_pct=99.0,
        bands=("B02", "B03", "B04", "B08"),
        rights="open",
    )
    base.update(overrides)
    return CatalogueProduct(**base)


@pytest.mark.unit
def test_a_live_catalogue_query_is_refused_rather_than_served_from_the_archive() -> None:
    result = query_catalogue(
        provider_name="fixture-catalogue",
        configured=True,
        bbox=(7.4, 9.0, 7.6, 9.1),
        window=(NOW - timedelta(days=30), NOW),
        products=[_product("S1", 100)],
        want_live=True,
    )
    assert result["state"] == "refused_historical_is_not_live"
    assert result["results"] == []
    assert "Tasking would be a separate contract" in result["statement"]


@pytest.mark.unit
def test_an_unconfigured_catalogue_invents_nothing() -> None:
    result = query_catalogue(
        provider_name="none", configured=False, bbox=(0, 0, 1, 1), window=(NOW - timedelta(days=1), NOW)
    )
    assert result["state"] == "provider_not_configured"
    assert "nothing is invented" in result["statement"]


@pytest.mark.unit
def test_an_empty_window_says_the_archive_has_nothing_not_that_nothing_is_there() -> None:
    result = query_catalogue(
        provider_name="fixture-catalogue",
        configured=True,
        bbox=(0, 0, 1, 1),
        window=(NOW - timedelta(days=1), NOW),
        products=[_product("old", hours_ago=24 * 40)],
    )
    assert result["state"] == "no_results_in_window"
    assert "not that the area is empty" in result["statement"]


@pytest.mark.unit
def test_results_carry_acquisition_quality_and_rights_and_are_never_live() -> None:
    result = query_catalogue(
        provider_name="fixture-catalogue",
        configured=True,
        bbox=(7.4, 9.0, 7.6, 9.1),
        window=(NOW - timedelta(days=30), NOW),
        products=[_product("S1", 100)],
        now=NOW,
    )
    assert result["state"] == "results"
    row = result["results"][0]
    assert row["is_live"] is False
    assert row["cloud_state"] == "stated"
    assert row["age_hours"] == 100
    assert "None of them is live" in result["statement"]


@pytest.mark.unit
def test_a_cloud_filter_excludes_obstructed_scenes() -> None:
    result = query_catalogue(
        provider_name="fixture-catalogue",
        configured=True,
        bbox=(7.4, 9.0, 7.6, 9.1),
        window=(NOW - timedelta(days=30), NOW),
        products=[_product("clear", 50, cloud_cover_pct=4.0), _product("cloudy", 60, cloud_cover_pct=88.0)],
        max_cloud_pct=20.0,
    )
    assert [r["product_id"] for r in result["results"]] == ["clear"]


@pytest.mark.unit
def test_band_inspection_reports_what_exists_and_computes_nothing() -> None:
    product = _product("S1", 50)
    missing = inspect_product(product, requested_bands=("B08", "B11"))
    assert missing["state"] == "bands_unavailable"
    assert missing["missing_bands"] == ["B11"]
    assert "would be an invention" in missing["statement"]

    present = inspect_product(product, requested_bands=("B08",))
    assert present["state"] == "bands_available"


@pytest.mark.unit
def test_comparing_scenes_reports_metadata_and_declines_to_interpret_pixels() -> None:
    before, after = _product("a", 200, coverage_pct=99.0), _product("b", 20, coverage_pct=61.0)
    result = compare_scenes(before, after)
    assert result["state"] == "metadata_compared"
    assert result["interval_hours"] == 180.0
    assert "coverage_pct" in result["changed_metadata"]
    assert result["pixel_analysis"] == "not available"
    assert "not made here" in result["statement"]


@pytest.mark.unit
def test_a_comparison_with_one_scene_missing_compares_nothing() -> None:
    assert compare_scenes(None, _product("b", 20))["state"] == "missing_scene"
    assert compare_scenes(_product("a", 200), None)["state"] == "missing_scene"


@pytest.mark.unit
def test_a_reversed_comparison_is_refused() -> None:
    result = compare_scenes(_product("a", 20), _product("b", 200))
    assert result["state"] == "order_invalid"
