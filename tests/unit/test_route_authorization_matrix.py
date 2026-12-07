# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Every route the real app mounts, who may call it, and requests that prove the rest are refused.

``docs/ROUTE_AUTH_MATRIX.json`` records each mounted route's requirement
(``scripts/route_auth_matrix.py`` measures and writes it). This file holds the
application to that record with REAL requests to each route's own handler:

* every route recorded ``token`` answers 401 to a caller with no credentials,
  and 401 to a superadmin token signed with the wrong key;
* the caller one role below the recorded ``min_role`` gets 403, a token without
  a proved second factor gets 403 where one is recorded, and a free-plan caller
  gets 403 where a plan is recorded;
* a route the matrix does not list fails here, so a new route cannot land
  unclassified; a new route that asks nobody to sign in is recorded UNDECIDED,
  and the ceiling below then fails until somebody decides;
* every webhook refuses an event carrying a forged signature.

The probes are the gate, because they are what fails when an auth dependency is
deleted or downgraded. ``measure()`` (dependencies only, endpoint never run) is
a second, cheaper reading that also catches a downgrade the probe ladder does
not reach — for example a route recorded ``admin`` that now accepts ``user``.

The synthetic tests at the bottom prove the machinery itself can fail: an
unguarded route recorded as guarded, an admin gate downgraded to a plain user
gate, and an unlisted route are each built in a scratch app and must be caught.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts import route_auth_matrix as matrix_tool

# Building the real app (~10 s) and sending ~7,000 probes (~60 s) do not fit the
# suite's 120 s default per item on a loaded machine.
pytestmark = [pytest.mark.unit, pytest.mark.timeout(900)]

REPO = Path(__file__).resolve().parents[2]

#: Routes served without a token whose openness no code, test or owner decision
#: records. May only fall: when one is decided (or gated), lower this number in
#: the same commit. 69 routes plus their 54 mirrors under /api/v1 until
#: 2026-11-27, when owner decision T0-02 (option B, DIR 30) moved 86 market-data,
#: analysis and diagnostic routes behind a token and recorded the 10 /api/health
#: summaries as public. The 27 left: 21 the owner has not decided by name, plus 6
#: a real caller uses without a token (/metrics, /health/invariants, the API docs),
#: each recorded "needs owner decision" with the caller named.
#: 2026-12-07: 25. GET /api/nuclear/snapshot and its /api/v1 alias now require
#: `trader` (recovered from arena/340fc2bc 76be82371, docs/audit/ARENA_RECOVERY_2026-12-07.md).
UNDECIDED_CEILING = 25


@pytest.fixture(scope="module")
def app():
    return matrix_tool.load_app()


@pytest.fixture(scope="module")
def recorded() -> dict:
    return matrix_tool.load_matrix()["routes"]


@pytest.fixture(scope="module")
def routes(app) -> list:
    return matrix_tool.mounted_routes(app)


@pytest.fixture(scope="module")
def probe(app):
    prober = matrix_tool.RouteProber(app)
    with matrix_tool.probe_environment(app):
        yield prober


def _token_routes(routes, recorded):
    return [r for r in routes if recorded.get(r.key, {}).get("auth") == "token"]


# ── the record covers the app ────────────────────────────────────────────────


def test_every_mounted_route_is_in_the_matrix(routes, recorded):
    unclassified = sorted(r.key for r in routes if r.key not in recorded)
    assert not unclassified, (
        f"{len(unclassified)} mounted route(s) have no entry in docs/ROUTE_AUTH_MATRIX.json. Record them with "
        "`python scripts/route_auth_matrix.py --add-new` and review the lines it adds:\n  " + "\n  ".join(unclassified)
    )


def test_the_real_app_is_enumerated_not_a_handful(routes):
    """`app.routes` hides included routers behind wrappers; a naive walk sees almost nothing."""
    assert len(routes) > 2000, f"only {len(routes)} routes enumerated"
    keys = {r.key for r in routes}
    for expected in (
        "POST /api/trading/orders",
        "GET /api/trading/positions",
        "POST /api/superadmin/nuclear/halt",
        "GET /api/billing/balance",
    ):
        assert expected in keys, f"{expected} is not in the enumerated route set"


def test_every_route_that_asks_nobody_to_sign_in_says_why(recorded):
    missing = sorted(k for k, v in recorded.items() if v.get("auth") != "token" and not v.get("reason"))
    assert not missing, "entries without a reason:\n  " + "\n  ".join(missing)


def test_undecided_unauthenticated_routes_only_ever_fall(recorded):
    undecided = sorted(k for k, v in recorded.items() if str(v.get("reason", "")).startswith(matrix_tool.UNDECIDED))
    assert len(undecided) <= UNDECIDED_CEILING, (
        f"{len(undecided)} routes are served without a token and with no decision recorded (ceiling "
        f"{UNDECIDED_CEILING}). A new unauthenticated route needs a decision, or a dependency."
    )
    assert len(undecided) == UNDECIDED_CEILING, (
        f"{UNDECIDED_CEILING - len(undecided)} undecided route(s) were resolved — lower UNDECIDED_CEILING to "
        f"{len(undecided)} so the ratchet holds the gain."
    )


def test_cited_tests_exist(recorded):
    import re

    cited = {m for v in recorded.values() for m in re.findall(r"tests/unit/[\w/]+\.py", v.get("reason", ""))}
    assert cited, "no reason cites a test; the citation check would be vacuous"
    missing = sorted(c for c in cited if not (REPO / c).exists())
    assert not missing, f"reasons cite tests that do not exist: {missing}"


# ── real requests: the callers who must be refused are refused ───────────────


def test_every_token_route_refuses_a_caller_with_no_credentials(routes, recorded, probe):
    targets = _token_routes(routes, recorded)
    assert len(targets) > 2000
    failures = [(r.key, s) for r in targets if (s := probe.status(r)) != 401]
    assert not failures, f"{len(failures)} route(s) did not answer 401 to an anonymous caller:\n  " + "\n  ".join(
        f"{k} -> {s}" for k, s in failures
    )


def test_every_token_route_refuses_a_token_signed_with_the_wrong_key(routes, recorded, probe):
    forged = matrix_tool.forged_bearer("superadmin")
    failures = [(r.key, s) for r in _token_routes(routes, recorded) if (s := probe.status(r, forged)) != 401]
    assert not failures, f"{len(failures)} route(s) accepted or mishandled a forged superadmin token:\n  " + (
        "\n  ".join(f"{k} -> {s}" for k, s in failures)
    )


def test_callers_below_the_recorded_requirement_get_403(routes, recorded, probe):
    failures = []
    probed = 0
    for route in _token_routes(routes, recorded):
        for label, headers, plan in matrix_tool.refusing_personas(recorded[route.key]):
            with matrix_tool.plan_of_record(plan):
                status = probe.status(route, headers)
            probed += 1
            if status != 403:
                failures.append(f"{route.key} [{label}] -> {status}")
    assert probed > 1500, f"only {probed} wrong-role probes were built; the ladder is not reaching the routes"
    assert not failures, f"{len(failures)} route(s) let a caller below the requirement through:\n  " + "\n  ".join(
        failures
    )


def test_closed_routes_refuse_an_anonymous_caller(routes, recorded, probe):
    closed = [r for r in routes if recorded.get(r.key, {}).get("auth") == "closed" and r.method not in ("WS", "MOUNT")]
    assert closed
    # 422 is the mobile API's answer to a missing required Authorization header.
    failures = [(r.key, s) for r in closed if (s := probe.status(r)) not in (401, 403, 422)]
    assert not failures, f"routes recorded closed answered an anonymous caller: {failures}"


def test_webhooks_refuse_a_forged_signature(routes, recorded, probe):
    """No webhook may accept an event whose signature nobody computed.

    The process has no provider secret configured, so this holds the fail-closed
    behaviour of an unconfigured deployment (finding S6-03's class: an unset
    secret must disable the webhook, not make it publicly signable).
    """
    webhooks = [r for r in routes if recorded.get(r.key, {}).get("auth") == "webhook" and "/api/v1/" not in r.key]
    assert len(webhooks) >= 8
    forged_headers = {
        "Content-Type": "application/json",
        "Stripe-Signature": "t=1700000000,v1=" + "0" * 64,
        "X-Signature": "0" * 64,
        "X-Webhook-Signature": "0" * 64,
        "X-Hub-Signature-256": "sha256=" + "0" * 64,
        "X-Payload-Digest": "0" * 64,
        "X-Twilio-Email-Event-Webhook-Signature": "AAAA",
        "X-Twilio-Email-Event-Webhook-Timestamp": "1700000000",
        "X-Webhook-Secret": "forged",  # pragma: allowlist secret — a deliberately wrong value
        "Authorization": "Bearer forged",
    }
    body = b'{"type":"payment_intent.succeeded","event":"forged","data":{"object":{"amount":100000}}}'
    accepted = []
    for route in webhooks:
        status = probe.status(route, forged_headers, content=body)
        # 422 would mean a body model refused before the signature check ran:
        # that webhook's verification would be unmeasured, not proven.
        if status not in (400, 401, 403, 503):
            accepted.append(f"{route.key} -> {status}")
    assert not accepted, "webhooks did not refuse a forged event at the signature/config check:\n  " + "\n  ".join(
        accepted
    )


def test_the_dependency_tree_is_not_weaker_than_recorded(app, routes, recorded):
    """The second reading: run each route's dependencies (never its endpoint) as every persona."""
    measured = matrix_tool.measure_all(app, routes)
    weaker = {k: matrix_tool.weaker_than_recorded(recorded[k], m) for k, m in measured.items() if k in recorded}
    weaker = {k: v for k, v in weaker.items() if v}
    assert not weaker, f"{len(weaker)} route(s) enforce less than the matrix records:\n  " + "\n  ".join(
        f"{k}: {'; '.join(v)}" for k, v in sorted(weaker.items())
    )


# ── the machinery can fail (synthetic routes, scratch app) ──────────────────


def _scratch_app(build):
    from fastapi import FastAPI

    app = FastAPI()
    build(app)
    return app


def _only(app, key):
    return next(r for r in matrix_tool.mounted_routes(app) if r.key == key)


def test_a_route_whose_auth_dependency_was_deleted_fails_the_anonymous_probe():
    def build(app):
        @app.get("/api/scratch/positions")
        def positions():  # the dependency that should be here was removed
            return {"positions": ["everyone's"]}

    app = _scratch_app(build)
    route = _only(app, "GET /api/scratch/positions")
    prober = matrix_tool.RouteProber(app)
    with matrix_tool.probe_environment(app):
        assert prober.status(route) == 200, "control: the unguarded route answers"
        measured = matrix_tool.measure(app, route)
    recorded = {"auth": "token", "min_role": "starter", "two_factor": False, "plan": None, "kyc": False}
    assert matrix_tool.weaker_than_recorded(recorded, measured) == ["no token required"]


def test_an_admin_gate_downgraded_to_any_user_fails_the_wrong_role_probe():
    from fastapi import Depends

    from api.auth import get_current_user, require_role

    def build(app):
        @app.post("/api/scratch/guarded")
        def guarded(user=Depends(require_role("admin"))):
            return {"ok": True}

        @app.post("/api/scratch/downgraded")
        def downgraded(user=Depends(get_current_user)):
            return {"ok": True}

    app = _scratch_app(build)
    recorded = {"auth": "token", "min_role": "admin", "two_factor": False, "plan": None, "kyc": False}
    prober = matrix_tool.RouteProber(app)
    with matrix_tool.probe_environment(app):
        for key, expected in (("POST /api/scratch/guarded", 403), ("POST /api/scratch/downgraded", 200)):
            route = _only(app, key)
            (label, headers, plan) = matrix_tool.refusing_personas(recorded)[0]
            assert label == "role trader below admin"
            assert prober.status(route, headers) == expected, key
        measured = matrix_tool.measure(app, _only(app, "POST /api/scratch/downgraded"))
    assert matrix_tool.weaker_than_recorded(recorded, measured) == ["min_role starter < admin"]


def test_a_second_factor_requirement_that_was_dropped_is_caught():
    from fastapi import Depends

    from api.auth import require_role
    from api.superadmin._shared import require_superadmin_2fa

    def build(app):
        @app.post("/api/scratch/halt")
        def halt(user=Depends(require_superadmin_2fa)):
            return {"halted": True}

        @app.post("/api/scratch/halt-no-2fa")
        def halt_no_2fa(user=Depends(require_role("superadmin"))):
            return {"halted": True}

    app = _scratch_app(build)
    with matrix_tool.probe_environment(app):
        strict = matrix_tool.measure(app, _only(app, "POST /api/scratch/halt"))
        loose = matrix_tool.measure(app, _only(app, "POST /api/scratch/halt-no-2fa"))
    assert (strict["min_role"], strict["two_factor"]) == ("superadmin", True)
    assert matrix_tool.weaker_than_recorded(strict, loose) == ["second factor not required"]


def test_an_unlisted_route_is_reported_as_unclassified():
    def build(app):
        @app.get("/api/scratch/brand-new")
        def brand_new():
            return {}

    app = _scratch_app(build)
    keys = {r.key for r in matrix_tool.mounted_routes(app)}
    assert "GET /api/scratch/brand-new" in keys
    assert "GET /api/scratch/brand-new" not in matrix_tool.load_matrix()["routes"]
    entry = matrix_tool.entry_from_measurement("GET /api/scratch/brand-new", {"auth": "anonymous"})
    assert entry["reason"].startswith(matrix_tool.UNDECIDED), "a new open route must arrive undecided"
