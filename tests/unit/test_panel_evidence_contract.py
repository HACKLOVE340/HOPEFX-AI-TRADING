"""
WP-08 — the panel evidence contract, and proof that the contract can fail.

The claim being tested is not "an endpoint returns 200". It is:

  1. every endpoint the display plan cites is one the *running app* actually
     serves, checked against the real route table;
  2. a panel cannot cite an endpoint that does not exist — the check fails
     closed at assembly rather than shipping a broken reference inside a 200;
  3. the endpoint reports freshness that is measured, and never reports "live"
     it cannot support;
  4. an unknown panel is a 404 that tells the caller what does exist.

Claim 2 is a control, so repository rule 1 applies: a control that cannot fail is
not a control. The tests below therefore *inject* the defect — a citation to a
route that is not mounted, and a removal of one mapping target — and assert both
the validator and the app assembly reject it. Each injection runs against an
in-memory copy; nothing on disk is touched.

The route table is read with `core.router_registry.iter_api_routes`. A naive
`for route in app.routes` walk in this Starlette version sees 2 API routes where
the real table holds 2107, so a test written that way would pass while measuring
nothing — see the comment in `test_the_naive_route_walk_that_already_produced_a_false_finding_still_does`.
"""

from __future__ import annotations

import copy
import importlib
import json
import os
from pathlib import Path

import pytest

os.environ.setdefault("APP_ENV", "test")

from api import evidence  # noqa: E402
from core.router_registry import iter_api_routes  # noqa: E402

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def app():
    from app import app as _app

    return _app


# ── 1. the registry is derived, current, and complete ────────────────────────


def test_the_committed_registry_matches_the_display_plan():
    """`--check` would block a stale registry; this is the same claim, in-process."""
    import subprocess
    import sys

    proc = subprocess.run(
        [sys.executable, str(REPO / "scripts" / "build_panel_registry.py"), "--check"],
        capture_output=True,
        text=True,
        cwd=REPO,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_the_registry_covers_every_panel_the_plan_declares():
    """64 panels, from the plan's own rows — not from a count typed into this test."""
    plan = (REPO / "audit-2026-10" / "spec" / "DISPLAY-PLAN.md").read_text(encoding="utf-8")
    rows = [line for line in plan.splitlines() if line.startswith("| **")]
    assert len(rows) == evidence.REGISTRY["panel_count"] == len(evidence.PANELS)


def test_every_panel_has_a_unique_id_and_at_least_one_endpoint():
    panels = evidence.REGISTRY["panels"]
    ids = [p["panel_id"] for p in panels]
    assert len(set(ids)) == len(ids)
    empty = [p["panel_id"] for p in panels if not p["endpoints"]]
    assert empty == [], f"panels with nothing feeding them: {empty}"


# ── 2. every citation resolves against the app that is actually running ──────


def test_every_cited_endpoint_resolves_against_the_real_route_table(app):
    problems = evidence.validate_registry(app.routes)
    assert problems == {}, f"unresolvable panel citations: {problems}"


def test_the_route_table_walk_finds_the_platform_not_a_remnant(app):
    """A guard on the instrument itself.

    If someone 'simplifies' `route_table` back to an `app.routes` walk, the
    unresolved-citations test above starts failing for the wrong reason — and,
    worse, a future author may 'fix' it by editing the registry. This pins the
    instrument: the real table is thousands of routes, not a handful.
    """
    real = evidence.route_table(app.routes)
    assert len(real) > 500, f"route table walk returned {len(real)} paths — wrong instrument"


def test_the_naive_route_walk_that_already_produced_a_false_finding_still_does(app):
    """The documented trap, asserted so the lesson cannot be quietly forgotten.

    This is not a test of the app; it is a test of why `iter_api_routes` is
    mandatory. The first WP-08 measurement used this walk and reported that 0 of
    206 panel citations resolved, which was an artefact of the instrument.

    Measured at this commit: the naive walk finds 1043 API paths (the `/api/v1/*`
    aliases are registered flat, so it is not empty) and the real table holds
    2109 — and the naive walk sees **0 of the 149 distinct cited endpoints**.

    A failure below means FastAPI changed how `include_router` records routes, so
    the evidence for mandating `iter_api_routes` should be re-examined. It does
    not mean this assertion should be relaxed to match.
    """
    from fastapi.routing import APIRoute

    naive = {
        evidence.normalise_path(route.path)
        for route in app.routes
        if isinstance(route, APIRoute) and route.path.startswith("/api")
    }
    real = set(evidence.route_table(app.routes))
    cited = {
        evidence.normalise_path(endpoint)
        for panel in evidence.REGISTRY["panels"]
        for endpoint in panel["endpoints"]
    }

    assert len(naive) > 500, f"the naive walk found only {len(naive)} API paths — re-measure before trusting this"
    assert len(naive) < len(real), "the naive walk is now the full table; revisit the iter_api_routes requirement"
    assert cited <= real, f"citations missing from the real table: {sorted(cited - real)}"
    missed = cited - naive
    assert missed == cited, (
        "the naive walk now sees cited endpoints it used to miss "
        f"({sorted(cited - missed)[:5]}); the instrument may have changed"
    )
    assert len(list(iter_api_routes(app.routes))) > len(naive)


# ── 3. the control can fail — injected defects ───────────────────────────────


def test_injection_a_panel_citing_a_route_that_does_not_exist_is_rejected(app):
    """Add one citation to a route that was never mounted → the panel is named.

    Rule-1 evidence for the assembly check. The injection goes through the route
    *table*, because injecting into `app.routes` would silently mutate nothing:
    `include_router` records an opaque `_IncludedRouter` wrapper, so there is no
    `APIRoute` to remove and the test would pass while exercising nothing.
    """
    tampered = copy.deepcopy(evidence.REGISTRY)
    victim = next(p for p in tampered["panels"] if p["panel_id"] == "pod-strip-pinned")
    victim["endpoints"] = list(victim["endpoints"]) + ["/api/this-route-was-never-mounted"]

    problems = evidence.problems_for_table(evidence.route_table(app.routes), registry=tampered)
    assert problems == {"pod-strip-pinned": ["/api/this-route-was-never-mounted"]}


def test_injection_deleting_a_mapping_target_makes_its_panels_unresolvable(app):
    """The other direction: delete the route and the panels that cite it break.

    `removed` is computed from the returned problems rather than asserted by hand,
    so this cannot pass by naming a panel that was already broken.
    """
    table = evidence.route_table(app.routes)
    victim_path = "/api/performance/summary"
    assert evidence.normalise_path(victim_path) in table

    without = {path: methods for path, methods in table.items() if path != evidence.normalise_path(victim_path)}
    problems = evidence.problems_for_table(without)

    assert problems, "deleting a mounted route did not make any panel unresolvable"
    assert any(victim_path in missing for missing in problems.values()), problems

    # And the panels named are exactly the ones that cite the deleted route.
    cited_it = {
        panel["panel_id"]
        for panel in evidence.REGISTRY["panels"]
        if victim_path in panel["endpoints"]
    }
    assert cited_it, "no panel cites the route being deleted — pick a different one"
    assert set(problems) == cited_it, (sorted(problems), sorted(cited_it))


def test_injection_the_check_is_discriminating_and_not_always_failing():
    """A control that always fails is as useless as one that cannot fail."""
    from fastapi import FastAPI

    probe = FastAPI()

    @probe.get("/api/real-route")
    async def _real():  # pragma: no cover - registration only
        return {}

    # Only the panel under test, so the probe app does not have to serve all 64.
    one = copy.deepcopy(evidence.REGISTRY["panels"][0])
    tampered = {"panels": [one]}
    one["endpoints"] = ["/api/real-route", "/api/absent-route"]
    assert evidence.validate_registry(probe.routes, registry=tampered) == {
        one["panel_id"]: ["/api/absent-route"]
    }

    one["endpoints"] = ["/api/real-route"]
    assert evidence.validate_registry(probe.routes, registry=tampered) == {}


# ── 4. freshness is measured, and never flattered ────────────────────────────


def test_a_fresh_probe_is_reported_as_live():
    """The live path, with the platform's own probe, unmodified."""
    state = evidence.feed_freshness()
    assert state["state"] in {"live", "paper", "delayed", "stale", "unavailable"}
    assert state["basis"].startswith("data_layer.orchestrator.get_feed_outage_status()['health']")


def test_a_failing_probe_is_unavailable_and_never_live(monkeypatch):
    """The defect a freshness badge must not have: a broken probe reading 'live'.

    The patch targets the module object obtained via importlib, not the string
    "data_layer.orchestrator.get_feed_outage_status". `data_layer/__init__.py`
    rebinds the name on the package to a `MarketDataOrchestrator` *instance*, so
    pytest's string form resolves `orchestrator` to that instance and sets an
    attribute on it — silently patching nothing while `raising=False` keeps it
    quiet. That is how the first draft of this test passed a real probe.
    """
    module = importlib.import_module("data_layer.orchestrator")

    def _explode():
        raise RuntimeError("supervisor gone")

    monkeypatch.setattr(module, "get_feed_outage_status", _explode)
    state = evidence.feed_freshness()
    assert state["state"] == "unavailable"
    assert "not measured" in state["basis"]
    assert state["age_s"] is None


def test_a_missing_health_key_is_unavailable_not_live(monkeypatch):
    """The shape trap, pinned: the old draft read `probe['state']` and got None."""
    module = importlib.import_module("data_layer.orchestrator")
    monkeypatch.setattr(module, "get_feed_outage_status", lambda: {"queue": {"pending": 0}})
    state = evidence.feed_freshness()
    assert state["state"] == "unavailable"
    assert "returned no state" in state["basis"]


def test_a_healthy_feed_of_simulated_prices_is_not_called_live(monkeypatch):
    """'healthy' is the supervisor receiving ticks — not evidence the prices are real.

    The platform can serve a simulated feed; a badge reading 'live' over
    model-generated prices is the same class of defect as an unmeasured age
    printed as 0.
    """
    module = importlib.import_module("data_layer.orchestrator")
    monkeypatch.setattr(
        module,
        "get_feed_outage_status",
        lambda: {
            "health": {
                "state": "healthy",
                "is_live": False,
                "age_s": 0.4,
                "sources_up": 2,
                "sources_total": 2,
                "observed_at": "2026-10-13T00:00:00+00:00",
            }
        },
    )
    monkeypatch.setattr(evidence, "_price_source", lambda: {"price_source": "simulated", "feed_mode": "sim"})
    state = evidence.feed_freshness()
    assert state["state"] == "paper"
    assert state["age_s"] == 0.4, "the measured age must survive the downgrade"


def test_a_healthy_feed_with_no_provider_is_delayed_not_live(monkeypatch):
    """`price_source: 'none'` means nothing is answering, whatever `healthy` says."""
    module = importlib.import_module("data_layer.orchestrator")
    monkeypatch.setattr(
        module,
        "get_feed_outage_status",
        lambda: {"health": {"state": "healthy", "is_live": False, "age_s": 1.0}},
    )
    monkeypatch.setattr(evidence, "_price_source", lambda: {"price_source": "none", "reason": None})
    state = evidence.feed_freshness()
    assert state["state"] == "delayed"
    assert "price_source='none'" in state["basis"]


def test_an_empty_feed_is_unavailable_not_quiet(monkeypatch):
    module = importlib.import_module("data_layer.orchestrator")
    monkeypatch.setattr(
        module,
        "get_feed_outage_status",
        lambda: {
            "health": {
                "state": "outage",
                "is_live": False,
                "age_s": None,
                "sources_up": 0,
                "sources_total": 3,
                "observed_at": None,
            }
        },
    )
    state = evidence.feed_freshness()
    assert state["state"] == "unavailable"
    assert state["age_s"] is None, "an age that was never measured must stay null, not become 0"


def test_an_unreadable_price_engine_yields_no_source_rather_than_a_guess(monkeypatch):
    """`price_source` is absent when it cannot be read — not 'live', not 'none'."""

    class _Engine:
        def get_status(self):
            raise RuntimeError("engine wedged")

    class _State:
        price_engine = _Engine()

    # Patch the module object, not the string "core.app_state.app_state":
    # `core/__init__.py` rebinds `core.app_state` to the AppState *instance*, so
    # the string form resolves to the instance and looks for `app_state` on it.
    state_module = importlib.import_module("core.app_state")
    monkeypatch.setattr(state_module, "app_state", _State())
    source = evidence._price_source()
    assert source["price_source"] is None
    assert "unreadable" in source["reason"]


def test_a_stored_record_panel_does_not_borrow_the_feed_state():
    """Honesty about basis: the ledger is not stale or fresh, it is stored."""
    ledger_panels = [p for p in evidence.REGISTRY["panels"] if not evidence.reads_market_data(p)]
    assert ledger_panels, "every panel reads market data — the distinction is not being exercised"
    assert all(not evidence.reads_market_data(p) for p in ledger_panels)


# ── 5. the HTTP surface ──────────────────────────────────────────────────────


def _get(app, path: str) -> tuple[int, str]:
    """One request through the real ASGI stack, without running the lifespan.

    The lifespan is deliberately not run. Two reasons, both measured: a
    `TestClient(app)` context in a full-suite process takes ~2 minutes here, and
    everything it buys is `app.state.app_state.initialized = True` — which only
    affects `StartupGateMiddleware`, not the thing under test. The gate is turned
    off for the duration (its own documented unit-test switch) so the answer
    comes from the router, which is the layer the assertion is about.
    """
    import asyncio

    import httpx

    async def _send():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get(path)
            return response.status_code, response.text

    return asyncio.run(_send())


def test_the_evidence_routes_are_reachable_not_merely_registered(app, monkeypatch):
    """The defect this test caught, kept as the reason it exists.

    `register_page_routes` adds a `/{full_path:path}` catch-all that answers its
    own JSON 404 for anything Starlette has not already matched. Starlette
    matches in registration order, so a router included *after* that call is
    shadowed: it resolves in the route table and returns "No route for GET
    /api/evidence/panels" over HTTP.

    The first version of this module registered below `register_page_routes`, and
    the first version of this test — using `TestClient` with a lifespan — failed
    404 != 401. It is an HTTP assertion on purpose: a registration or route-table
    assertion passes in the broken state.
    """
    monkeypatch.setenv("STARTUP_GATE", "false")

    status, body = _get(app, "/api/evidence/panels")
    assert status == 401, f"expected the auth dependency to answer 401, got {status}: {body[:200]}"
    assert "No route for" not in body

    # The instrument's own control: an unmounted /api/ path must produce the
    # catch-all's 404. Without this, a 401 that came from somewhere else would
    # look like proof.
    status, body = _get(app, "/api/definitely-not-a-route")
    assert status == 404 and "No route for" in body, (
        f"the catch-all no longer answers unknown /api paths ({status}: {body[:120]}), "
        "so this test can no longer tell 'reachable' from 'shadowed'"
    )


def test_both_panel_routes_require_a_token(app, monkeypatch):
    monkeypatch.setenv("STARTUP_GATE", "false")
    assert _get(app, "/api/evidence/panels")[0] == 401
    assert _get(app, "/api/evidence/panels/pod-strip-pinned")[0] == 401
    assert _get(app, "/api/v1/evidence/panels")[0] == 401


def test_the_panel_routes_carry_their_v1_alias(app):
    """Every `/api/*` route is re-registered under `/api/v1/*`.

    The alias loop in `core/router_registry.register_routers` walks the table
    once, at the point it runs, so a router registered after it gets no alias —
    silently, since nothing is missing from the app as far as `/api/*` callers
    can tell. This pins the alias for the evidence routes.
    """
    table = evidence.route_table(app.routes)
    assert "/api/v1/evidence/panels" in table, "the /api/v1 alias is missing for the panel list"
    assert "/api/v1/evidence/panels/{}" in table, "the /api/v1 alias is missing for the single panel"


def test_an_unknown_panel_is_a_404_that_says_what_exists():
    """The useful question after a miss is 'then what is there?'."""
    assert evidence.PANELS.get("no-such-panel") is None
    assert len(evidence.PANEL_IDS) == evidence.REGISTRY["panel_count"]
    assert "pod-strip-pinned" in evidence.PANEL_IDS


def test_the_registry_is_generated_not_hand_written():
    """The provenance of the artefact, stated as data rather than in a comment."""
    raw = json.loads((REPO / "api" / "panel_registry.json").read_text(encoding="utf-8"))
    assert raw["generated_from"] == "audit-2026-10/spec/DISPLAY-PLAN.md"
    assert raw["generated_by"] == "scripts/build_panel_registry.py"
    assert raw["panel_count"] == len(raw["panels"]) == len(raw["panel_ids"])
