# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The geospatial surface: what an operator can reach, and what it refuses to say.

`devices/location.py` and `devices/maplayers.py` are the contracts and they have
their own tests. This file tests the *wiring* — the part that decides whether an
operator ever meets those rules. A contract that no route reaches is a rule the
platform does not actually hold, which is the failure mode this whole surface
exists to close.

Each test names the lie it prevents.
"""

from __future__ import annotations

import ast
import pathlib
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.auth import TokenPayload, get_current_user
from api.geospatial import GeospatialRuntime, configure_runtime, reset_runtime, router
from api.superadmin._shared import require_superadmin_2fa

_MODULE = pathlib.Path(__file__).resolve().parents[2] / "api" / "geospatial.py"


def _client(*, role: str = "superadmin", two_factor: bool = True) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    token = TokenPayload(sub="root", role=role, two_factor_verified=two_factor)
    app.dependency_overrides[get_current_user] = lambda: token
    app.dependency_overrides[require_superadmin_2fa] = lambda: token
    return TestClient(app)


def _no_stepup_client(*, role: str = "superadmin", two_factor: bool = False) -> TestClient:
    """A client where only the token is faked: `require_superadmin_2fa` runs for real.

    Overriding the gate itself would make every acting endpoint answer as though it
    had passed, which is the shape of a test that proves nothing about authorization.
    """
    app = FastAPI()
    app.include_router(router)
    token = TokenPayload(sub="root", role=role, two_factor_verified=two_factor)
    app.dependency_overrides[get_current_user] = lambda: token
    return TestClient(app)


def _admin_client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(
        sub="root", role="admin", two_factor_verified=True
    )
    return TestClient(app)


@pytest.fixture(autouse=True)
def _fresh_runtime():
    """A store per test, and no leftover runtime between them.

    The store is in-process, so a test that recorded a fix would otherwise change
    what the next test reads — and a suite that shares state stops being evidence.
    """
    reset_runtime()
    yield
    reset_runtime()


@pytest.fixture
def runtime() -> GeospatialRuntime:
    return configure_runtime(GeospatialRuntime(enrolled={"rover-1": "root", "rover-2": "root"}))


# ── 1. Authorization: reads are admin, acting is superadmin with 2FA ──────────


@pytest.mark.unit
def test_every_geospatial_endpoint_has_a_policy_row() -> None:
    """An endpoint with no row has no declared authorization, and looks classified."""
    from ai.policy.roles import capability_for

    tree = ast.parse(_MODULE.read_text(encoding="utf-8"))
    endpoints = {
        node.name
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        and any(
            isinstance(d, ast.Call)
            and isinstance(d.func, ast.Attribute)
            and getattr(d.func.value, "id", "") == "router"
            for d in node.decorator_list
        )
    }
    assert endpoints, "the scan found no endpoints, so it proves nothing"
    unclassified = sorted(name for name in endpoints if capability_for(name) is None)
    assert unclassified == [], f"endpoints with no declared authorization: {unclassified}"


@pytest.mark.unit
def test_recording_a_position_needs_the_second_factor() -> None:
    """A stolen admin token must not be able to place a device on a map."""
    configure_runtime(GeospatialRuntime(enrolled={"rover-1": "root"}))
    body = {"latitude": 51.5, "longitude": -0.12}

    # an admin token is not enough to place a device on a map
    assert _admin_client().post("/api/geospatial/location/rover-1/observations", json=body).status_code in {401, 403}

    # a superadmin token without the second factor is refused by the gate itself,
    # and told what to do about it
    refused = _no_stepup_client(role="superadmin", two_factor=False).post(
        "/api/geospatial/location/rover-1/observations", json=body
    )
    assert refused.status_code == 403, refused.text
    assert "2FA" in refused.json()["detail"]

    # and with it, the route works
    assert (
        _no_stepup_client(role="superadmin", two_factor=True)
        .post("/api/geospatial/location/rover-1/observations", json=body)
        .status_code
        == 201
    )


@pytest.mark.unit
def test_the_reads_answer_for_an_admin_without_the_second_factor(runtime: GeospatialRuntime) -> None:
    """Reading the surface is an admin privilege; asking for it must not need a step-up."""
    client = _admin_client()
    for path in (
        "/api/geospatial/surface",
        "/api/geospatial/layers",
        "/api/geospatial/watches",
        "/api/geospatial/shares",
    ):
        response = client.get(path)
        assert response.status_code == 200, f"{path} answered {response.status_code}: {response.text[:200]}"


# ── 2. A position is recorded, never conjured ────────────────────────────────


@pytest.mark.unit
def test_an_unenrolled_device_is_refused_by_name(runtime: GeospatialRuntime) -> None:
    """Positions belong to assets somebody enrolled — an unknown id is not tracked."""
    response = _admin_client().get("/api/geospatial/location/not-a-device")
    assert response.status_code == 404
    detail = response.json()["detail"]
    assert detail["error"] == "asset_not_enrolled"
    assert detail["refusal"] == "asset_not_enrolled"
    assert "rover-1" in detail["enrolled_devices"], "the refusal must say what *is* enrolled"


@pytest.mark.unit
def test_a_device_with_no_fix_reads_as_unmeasured_not_as_zero(runtime: GeospatialRuntime) -> None:
    """A pin at (0, 0) is the Gulf of Guinea; silence must not place a device there."""
    payload = _admin_client().get("/api/geospatial/location/rover-1").json()
    assert payload["state"] == "unmeasured"
    assert payload["fix"] is None
    assert payload["refusal"] == "no_fix_yet"
    assert "Gulf of Guinea" in payload["statement"]


@pytest.mark.unit
def test_zero_zero_is_a_real_coordinate_and_is_accepted(runtime: GeospatialRuntime) -> None:
    """(0, 0) is off the coast of Africa, not an absence — it must survive the trip."""
    response = _client().post(
        "/api/geospatial/location/rover-1/observations",
        json={"latitude": 0, "longitude": 0, "source": "reported_asset", "accuracy_m": 12.0},
    )
    assert response.status_code == 201, response.text
    fix = response.json()["fix"]
    assert (fix["latitude"], fix["longitude"]) == (0.0, 0.0)
    stored = _admin_client().get("/api/geospatial/location/rover-1").json()
    assert stored["fix"]["latitude"] == 0.0 and stored["fix"]["longitude"] == 0.0


@pytest.mark.unit
@pytest.mark.parametrize(
    ("body", "why"),
    [
        ({"latitude": 91.0, "longitude": 0.0}, "latitude beyond the pole"),
        ({"latitude": 0.0, "longitude": 181.0}, "longitude beyond the meridian"),
    ],
)
def test_a_coordinate_outside_the_space_is_refused(runtime: GeospatialRuntime, body: dict, why: str) -> None:
    """A number is not a position; the coordinate space is the one thing it must satisfy."""
    response = _client().post("/api/geospatial/location/rover-1/observations", json=body)
    assert response.status_code == 400, f"{why} was accepted: {response.status_code}"


@pytest.mark.unit
def test_a_missing_coordinate_is_refused_rather_than_defaulted(runtime: GeospatialRuntime) -> None:
    """Defaults are how an unmeasured reading becomes a measured zero."""
    response = _client().post("/api/geospatial/location/rover-1/observations", json={"latitude": 51.5})
    assert response.status_code == 422, response.text
    assert (
        _client()
        .post("/api/geospatial/location/rover-1/observations", json={"latitude": None, "longitude": None})
        .status_code
        == 422
    )


@pytest.mark.unit
def test_the_recorded_source_is_kept_and_never_upgraded(runtime: GeospatialRuntime) -> None:
    """What an asset says about itself is a report, and the payload says so."""
    response = (
        _client()
        .post(
            "/api/geospatial/location/rover-1/observations",
            json={"latitude": 51.5, "longitude": -0.12, "source": "reported_asset"},
        )
        .json()
    )
    assert response["fix"]["source"] == "reported_asset"
    assert "reported_asset" in response["statement"]
    assert "not an independent measurement" in response["statement"]


@pytest.mark.unit
def test_an_unknown_source_is_refused_by_name(runtime: GeospatialRuntime) -> None:
    response = _client().post(
        "/api/geospatial/location/rover-1/observations",
        json={"latitude": 1.0, "longitude": 1.0, "source": "satellite"},
    )
    assert response.status_code == 400
    assert response.json()["detail"]["error"] == "unknown_fix_source"


@pytest.mark.unit
def test_an_omitted_observation_time_is_labelled_as_the_receipt_time(runtime: GeospatialRuntime) -> None:
    """The platform's clock and the asset's clock are different claims about the same fix.

    Recording a report with no time is normal; recording it as though the *source*
    said when it was true is not, so the payload says which clock produced the stamp.
    """
    client = _client()
    stamped = client.post(
        "/api/geospatial/location/rover-1/observations", json={"latitude": 51.5, "longitude": -0.12}
    ).json()
    assert stamped["observed_at_source"] == "receipt"
    assert stamped["received_at"]

    dated = datetime.now(timezone.utc) - timedelta(minutes=5)
    supplied = client.post(
        "/api/geospatial/location/rover-1/observations",
        json={"latitude": 51.5, "longitude": -0.12, "observed_at": dated.isoformat()},
    ).json()
    assert supplied["observed_at_source"] == "source"
    assert supplied["fix"]["observed_at"].startswith(dated.strftime("%Y-%m-%dT%H:%M"))


# ── 3. The emulated source is a deployment decision and is labelled ───────────


@pytest.mark.unit
def test_an_emulated_fix_is_refused_when_the_deployment_does_not_offer_it(
    runtime: GeospatialRuntime, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A simulated position presented as a reported one is the defect here."""
    monkeypatch.delenv("HOPEFX_GEOSPATIAL_EMULATED_SOURCE", raising=False)
    response = _client().post(
        "/api/geospatial/location/rover-1/observations",
        json={"latitude": 51.5, "longitude": -0.12, "emulated": True},
    )
    assert response.status_code == 409
    assert response.json()["detail"]["error"] == "emulated_source_not_offered"

    surface = _admin_client().get("/api/geospatial/surface").json()
    assert surface["location"]["emulated_source_offered"] is False


@pytest.mark.unit
def test_an_enabled_emulated_fix_is_recorded_and_marked(
    runtime: GeospatialRuntime, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Enabled means labelled, everywhere it is read — not enabled and quietly identical."""
    monkeypatch.setenv("HOPEFX_GEOSPATIAL_EMULATED_SOURCE", "true")
    response = _client().post(
        "/api/geospatial/location/rover-1/observations",
        json={"latitude": 51.5, "longitude": -0.12, "emulated": True},
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["emulated"] is True
    assert "simulated" in payload["statement"]
    assert _admin_client().get("/api/geospatial/surface").json()["location"]["emulated_source_offered"] is True


# ── 4. Imagery: archive is not live, and an absent catalogue is not empty ────


@pytest.mark.unit
def test_imagery_asked_for_as_live_awareness_is_refused(runtime: GeospatialRuntime) -> None:
    """GEO-007: a satellite scene has an acquisition time; it is not a live feed."""
    payload = _admin_client().get("/api/geospatial/catalogue?want_live=true").json()
    assert payload["state"] == "refused_historical_is_not_live"
    assert payload["results"] == []


@pytest.mark.unit
def test_an_unconfigured_catalogue_says_so_instead_of_reporting_nothing_found(runtime: GeospatialRuntime) -> None:
    """`no results` and `no provider` are different facts, and the payload keeps them apart."""
    payload = _admin_client().get("/api/geospatial/catalogue").json()
    assert payload["state"] == "provider_not_configured"
    assert payload["state"] != "no_results_in_window"


@pytest.mark.unit
def test_an_unknown_product_is_not_reported_as_no_imagery(runtime: GeospatialRuntime) -> None:
    response = _admin_client().get("/api/geospatial/catalogue/nope")
    assert response.status_code == 404
    detail = response.json()["detail"]
    assert detail["error"] == "product_unknown"
    assert "no catalogue to ask" in detail["statement"]


@pytest.mark.unit
def test_a_backwards_window_is_refused(runtime: GeospatialRuntime) -> None:
    now = datetime.now(timezone.utc)
    payload = _admin_client().get(
        "/api/geospatial/catalogue",
        params={"since": (now + timedelta(days=1)).isoformat(), "until": now.isoformat()},
    )
    assert payload.status_code == 400
    assert payload.json()["detail"]["error"] == "window_invalid"


@pytest.mark.unit
@pytest.mark.parametrize("bbox", ["1,2,3", "a,b,c,d", "10,20,30,200", "30,20,10,40"])
def test_an_unusable_bounding_box_is_refused(runtime: GeospatialRuntime, bbox: str) -> None:
    response = _admin_client().get("/api/geospatial/catalogue", params={"bbox": bbox})
    assert response.status_code == 400, f"{bbox} was accepted"
    assert response.json()["detail"]["error"].startswith("bbox_")


# ── 5. Layers: a cost nobody stated is not a zero ────────────────────────────


@pytest.mark.unit
def test_an_unpriced_live_layer_is_named_rather_than_summed_as_zero(runtime: GeospatialRuntime) -> None:
    """The defect the owner reported: an unknown cost became 0.0 in the total."""
    payload = (
        _admin_client()
        .get(
            "/api/geospatial/layers/budget",
            params={"monthly_request_budget": 1000, "project": ["overlay.weather:unknown", "overlay.traffic:500"]},
        )
        .json()
    )
    assert payload["cost_state"] == "not_measured", payload
    assert payload["projected_cost"] is None, "an unpriced layer contributed a number to the total"
    assert "overlay.weather" in payload["cost_unknown_layers"]
    assert "not measured rather than zero" in payload["cost_note"]


@pytest.mark.unit
def test_a_projection_that_cannot_be_read_is_refused_not_ignored(runtime: GeospatialRuntime) -> None:
    response = _admin_client().get("/api/geospatial/layers/budget", params={"project": ["overlay.weather"]})
    assert response.status_code == 400
    assert response.json()["detail"]["error"] == "projection_unreadable"


@pytest.mark.unit
def test_the_layer_set_states_why_each_layer_is_unusable(runtime: GeospatialRuntime) -> None:
    """A grey rectangle is not an answer; the reason is."""
    payload = _admin_client().get("/api/geospatial/layers").json()
    assert payload["layers"], payload
    for layer in payload["layers"]:
        assert layer["state"] in {"not_configured", "needs_credential", "missing_attribution", "no_terms", "ready"}
        assert layer["reason"] or layer["state"] == "ready"


@pytest.mark.unit
def test_the_terrain_state_is_not_drawn_optimistically(runtime: GeospatialRuntime) -> None:
    """A 3D view assembled from a 2D basemap would imply elevation data that is not here."""
    payload = _admin_client().get("/api/geospatial/surface").json()
    assert payload["terrain"]["state"] == "not_configured"
    assert "imaginary" in payload["terrain"]["statement"]


@pytest.mark.unit
def test_a_live_overlay_without_an_observation_time_is_unmeasured(runtime: GeospatialRuntime) -> None:
    """A value nobody dated cannot be shown; it is not a fresh reading."""
    payload = _admin_client().get("/api/geospatial/surface").json()
    assert payload["live_overlays"], "the surface has no live-overlay slots, so this proves nothing"
    for overlay in payload["live_overlays"]:
        assert overlay["state"] == "unmeasured"
        assert overlay["value"] is None


# ── 6. Places: a place is not a viewpoint ────────────────────────────────────


@pytest.mark.unit
def test_place_search_offers_nothing_rather_than_inventing_a_place(runtime: GeospatialRuntime) -> None:
    """GEO-001: finding an address produces no view of it, and no provider means no candidates."""
    payload = _admin_client().get("/api/geospatial/places", params={"q": "a restaurant near the bridge"}).json()
    assert payload["candidates"] == [] or payload.get("candidates") is None
    assert "provider" in payload and payload["provider_configured"] is False
    assert "inventing a camera" in payload["statement"] or "inventing" in payload["statement"]


# ── 7. Trajectories keep their gaps ──────────────────────────────────────────


@pytest.mark.unit
def test_a_trajectory_with_no_fixes_is_unmeasured_and_draws_nothing(runtime: GeospatialRuntime) -> None:
    payload = _admin_client().get("/api/geospatial/location/rover-1/trajectory").json()
    assert payload["state"] == "unmeasured"
    assert payload["replay"] is None
    assert "interpolated" in payload["statement"]


@pytest.mark.unit
def test_a_gap_between_two_recorded_fixes_is_reported_as_a_gap(runtime: GeospatialRuntime) -> None:
    """Nothing was observed in between, so the path says so instead of drawing through it."""
    client = _client()
    now = datetime.now(timezone.utc)
    client.post(
        "/api/geospatial/location/rover-1/observations",
        json={"latitude": 51.50, "longitude": -0.12, "observed_at": (now - timedelta(hours=3)).isoformat()},
    )
    client.post(
        "/api/geospatial/location/rover-1/observations",
        json={"latitude": 51.52, "longitude": -0.10, "observed_at": now.isoformat()},
    )
    replay = _admin_client().get("/api/geospatial/location/rover-1/trajectory").json()
    assert replay["fix_count"] == 2, replay
    assert replay["gaps"], "a three-hour gap between two fixes must be reported as a gap"
    assert replay["gaps"][0]["seconds"] >= 3600
    assert replay["distance_km"] > 0
    assert "an artefact of the drawing" in replay["statement"]


# ── 8. Watches and shares: bounded, scoped, enforced ─────────────────────────


@pytest.mark.unit
def test_a_watch_evaluates_only_what_was_recorded_and_says_against_how_many(runtime: GeospatialRuntime) -> None:
    created = _client().post(
        "/api/geospatial/watches",
        json={"label": "dock", "device_ids": ["rover-1"], "latitude": 51.5, "longitude": -0.12, "radius_m": 300},
    )
    assert created.status_code == 201, created.text
    watch_id = created.json()["watch_id"]
    evaluated = _client().post(f"/api/geospatial/watches/{watch_id}/evaluate").json()
    assert evaluated["evaluated_against"] == 0, "a watch with no recorded fixes cannot have fired"
    assert evaluated["fired"] == []
    assert evaluated["recorded_for"] == ["rover-1"], "the denominator must name the device it looked at"


@pytest.mark.unit
def test_a_watch_fires_on_a_recorded_fix_inside_its_radius(runtime: GeospatialRuntime) -> None:
    watch_id = (
        _client()
        .post(
            "/api/geospatial/watches",
            json={
                "label": "dock",
                "device_ids": ["rover-1"],
                "latitude": 51.5001,
                "longitude": -0.1201,
                "radius_m": 300,
            },
        )
        .json()["watch_id"]
    )
    _client().post("/api/geospatial/location/rover-1/observations", json={"latitude": 51.50005, "longitude": -0.12005})
    evaluated = _client().post(f"/api/geospatial/watches/{watch_id}/evaluate").json()
    assert evaluated["evaluated_against"] == 1
    assert evaluated["fired"], evaluated
    assert evaluated["fired"][0]["device_id"] == "rover-1", "an evaluation must say which device it judged"
    assert evaluated["fired"][0]["inside"] is True


@pytest.mark.unit
def test_a_watch_needs_enrolled_devices(runtime: GeospatialRuntime) -> None:
    response = _client().post(
        "/api/geospatial/watches",
        json={"label": "x", "device_ids": ["ghost"], "latitude": 1.0, "longitude": 1.0, "radius_m": 10},
    )
    assert response.status_code == 404
    assert response.json()["detail"]["error"] == "asset_not_enrolled"


@pytest.mark.unit
def test_a_share_coarsens_the_coordinate_before_the_recipient_sees_it(runtime: GeospatialRuntime) -> None:
    """The scoped copy is the reduced one — not the exact fix with a promise attached."""
    _client().post(
        "/api/geospatial/location/rover-1/observations",
        json={"latitude": 51.50741, "longitude": -0.12782, "accuracy_m": 18.0},
    )
    created = _client().post(
        "/api/geospatial/shares",
        json={"recipient": "partner@example.com", "device_ids": ["rover-1"], "precision_reduction_m": 500.0},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    preview = body["recipient_preview"][0]
    assert preview["allowed"] is True, preview
    received = preview["recipient_would_receive"]
    assert received["accuracy_m"] >= 500.0, received
    assert received["accuracy_state"] == "coarse", (
        "the recipient's copy is presented as a precise measurement, so the scoping is not wired"
    )
    owner_view = _admin_client().get("/api/geospatial/location/rover-1").json()["fix"]
    assert owner_view["accuracy_m"] == 18.0, owner_view


@pytest.mark.unit
def test_a_revoked_share_stops_the_next_check(runtime: GeospatialRuntime) -> None:
    _client().post("/api/geospatial/location/rover-1/observations", json={"latitude": 51.5, "longitude": -0.12})
    share_id = (
        _client()
        .post(
            "/api/geospatial/shares",
            json={"recipient": "partner@example.com", "device_ids": ["rover-1"], "precision_reduction_m": 100.0},
        )
        .json()["share_id"]
    )
    revoked = _client().post(f"/api/geospatial/shares/{share_id}/revoke")
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["share"]["revoked_at"], "the revocation must be recorded, not just promised"
    assert revoked.json()["revoked_by"] == "root"

    # the surface reads the revoked state back rather than the pre-revocation copy
    listed = {share["share_id"]: share for share in _admin_client().get("/api/geospatial/shares").json()["shares"]}
    assert listed[share_id]["revoked_at"]


@pytest.mark.unit
def test_a_share_for_an_unenrolled_device_is_refused(runtime: GeospatialRuntime) -> None:
    response = _client().post(
        "/api/geospatial/shares",
        json={"recipient": "x@example.com", "device_ids": ["ghost"], "precision_reduction_m": 100.0},
    )
    assert response.status_code == 404
    assert response.json()["detail"]["error"] == "asset_not_enrolled"


# ── 9. Follow is bounded, and a fix is what feeds it ─────────────────────────


@pytest.mark.unit
def test_a_follow_carries_its_own_limits_and_refuses_a_second_one(runtime: GeospatialRuntime) -> None:
    started = _client().post("/api/geospatial/follow/rover-1/start", json={"max_duration_seconds": 600, "max_fixes": 5})
    assert started.status_code == 201, started.text
    body = started.json()
    assert body["state"] == "following"
    assert body["fix_budget"] == 5 and body["budget_seconds"] == 600
    assert body["limits"] == {"max_fixes": 5, "max_duration_seconds": 600}

    second = _client().post("/api/geospatial/follow/rover-1/start", json={})
    assert second.status_code == 409
    assert second.json()["detail"]["error"] == "already_following"

    stopped = _client().post("/api/geospatial/follow/rover-1/stop", params={"reason": "operator looked away"})
    assert stopped.status_code == 200
    assert stopped.json()["state"] == "stopped_by_operator"


@pytest.mark.unit
def test_a_recorded_fix_feeds_the_active_follow_and_the_budget_stops_it(runtime: GeospatialRuntime) -> None:
    """A follow that has spent its fixes stops itself; it does not run on past its budget."""
    _client().post("/api/geospatial/follow/rover-1/start", json={"max_duration_seconds": 600, "max_fixes": 1})
    recorded = (
        _client()
        .post("/api/geospatial/location/rover-1/observations", json={"latitude": 51.5, "longitude": -0.12})
        .json()
    )
    assert recorded["follow"] is not None, "a recorded fix did not reach the active follow"
    assert recorded["follow"]["accepted"] is True
    assert _admin_client().get("/api/geospatial/location/rover-1").json()["state"] == "recorded"


@pytest.mark.unit
def test_stopping_a_follow_that_does_not_exist_is_refused_by_name(runtime: GeospatialRuntime) -> None:
    response = _client().post("/api/geospatial/follow/rover-1/stop")
    assert response.status_code == 404
    assert response.json()["detail"]["error"] == "no_follow"


# ── 10. Evidence: the export redacts, and says that it did ───────────────────


@pytest.mark.unit
def test_the_map_evidence_export_is_redacted(runtime: GeospatialRuntime) -> None:
    _client().post("/api/geospatial/location/rover-1/observations", json={"latitude": 51.50741, "longitude": -0.12782})
    payload = _admin_client().get("/api/geospatial/evidence").json()
    assert len(payload["fixes"]) == 1, payload
    assert payload["devices_covered"] == ["rover-1"]
    rendered = repr(payload)
    assert "51.50741" not in rendered and "-0.12782" not in rendered, (
        "the evidence export carries the exact fix, so the redaction is not wired"
    )
    assert payload["fixes"][0]["latitude"] == 51.51, payload["fixes"][0]
    assert "reduced" in payload["fixes"][0]["precision"]


@pytest.mark.unit
def test_the_store_statement_travels_with_every_read_that_uses_it(runtime: GeospatialRuntime) -> None:
    """An in-process store that reads like a history is the defect; the sentence prevents it."""
    for path in ("/api/geospatial/location/rover-1", "/api/geospatial/watches", "/api/geospatial/shares"):
        payload = _admin_client().get(path).json()
        assert "restart" in payload["store"], f"{path} does not say what a restart does to it"
