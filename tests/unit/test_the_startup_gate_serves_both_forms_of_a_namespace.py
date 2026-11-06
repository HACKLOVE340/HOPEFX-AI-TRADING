# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
tests/unit/test_the_startup_gate_serves_both_forms_of_a_namespace.py
====================================================================

A namespace has two spellings and the startup gate must treat them alike.

`/api/billing` and `/api/v1/billing` are one namespace served twice — the alias
loop in `core.router_registry` registers the second. `StartupGateMiddleware`
holds data-dependent endpoints at **503** until `app_state.initialized`, and lets
a list of namespaces through regardless:

    _STARTUP_GATE_ALWAYS_ALLOW = (..., "/api/billing", "/api/superadmin", ...)

Every entry is written in the v0 form, and the check is a plain
`path.startswith(prefix)`, so the v1 spelling was gated. Measured live during
warm-up, same token, same second:

    /api/superadmin/alerting/rules      -> 200
    /api/v1/superadmin/alerting/rules   -> 503 {"detail": "Server is starting up..."}

The entries that lose the most are the ones whose own comments say why they are
pre-initialisation: *"billing/plans must be readable before startup completes"*,
*"the public plan catalogue — the landing + /pricing pages need it pre-init"*. A
client using the versioned form is answered as if the server were down for the
whole warm-up — the 50-second window this file's own comment records as measured
cold — on exactly the surfaces that were exempted so a page could render.

`_with_v1_aliases` derives the v1 spelling from the list, so the two forms cannot
drift, and nothing opens that was not already open in the v0 form: the floor in
`_STARTUP_GATE_FLOOR` still holds every other `/api` path closed, which the
last test here asserts rather than assumes.

TestClient is used directly (not as a context manager) so no lifespan runs: the
gate is the thing under test, and `initialized` is set to whatever the test
needs.
"""

from __future__ import annotations

import types

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core.middleware import (
    _STARTUP_GATE_ALLOW_EFFECTIVE,
    _STARTUP_GATE_ALWAYS_ALLOW,
    StartupGateMiddleware,
    _with_v1_aliases,
)

pytestmark = pytest.mark.unit


ALLOWED_V0 = "/api/billing"
ALLOWED_V1 = "/api/v1/billing"
GATED_V0 = "/api/trading/positions"
GATED_V1 = "/api/v1/trading/positions"


def _app(*paths: str, initialized: bool, monkeypatch=None) -> TestClient:
    """A minimal app carrying the real middleware and the given routes.

    `STARTUP_GATE` is forced **on**: this suite's environment sets it to `false`
    for every other test (the gate would otherwise 503 the fixtures), and a gate
    that is switched off cannot be asserted about. Every test that means to
    exercise the gate passes `monkeypatch`; without it the assertion would be
    about a middleware that returned early — which is exactly how the first draft
    of this file passed a path it should have failed.
    """
    if monkeypatch is not None:
        monkeypatch.setenv("STARTUP_GATE", "true")
    app = FastAPI()
    app.add_middleware(StartupGateMiddleware)
    app.state.app_state = types.SimpleNamespace(initialized=initialized)

    for path in paths:
        def handler(_path: str = path) -> dict:
            return {"served": _path}

        app.get(path, name=f"route{path.replace('/', '_')}")(handler)
    return TestClient(app)


class TestTheTwoFormsAgree:
    def test_the_v1_form_of_an_allowed_namespace_is_allowed(self):
        path = ALLOWED_V1
        assert any(path.startswith(p) for p in _STARTUP_GATE_ALLOW_EFFECTIVE), (
            f"{path} is not matched by the effective allow-list {_STARTUP_GATE_ALLOW_EFFECTIVE}"
        )

    def test_a_request_before_initialisation_is_served_in_the_v0_form(self, monkeypatch):
        client = _app(ALLOWED_V0, initialized=False, monkeypatch=monkeypatch)
        response = client.get(ALLOWED_V0)
        assert response.status_code == 200
        assert response.json() == {"served": ALLOWED_V0}

    def test_a_request_before_initialisation_is_served_in_the_v1_form(self, monkeypatch):
        client = _app(ALLOWED_V1, initialized=False, monkeypatch=monkeypatch)
        response = client.get(ALLOWED_V1)
        assert response.status_code == 200, (
            f"{ALLOWED_V1} answered {response.status_code} {response.text} before "
            f"initialisation while {ALLOWED_V0} was exempt"
        )
        assert response.json() == {"served": ALLOWED_V1}

    def test_after_initialisation_both_forms_are_served(self, monkeypatch):
        client = _app(ALLOWED_V0, ALLOWED_V1, GATED_V0, GATED_V1, initialized=True, monkeypatch=monkeypatch)
        for path in (ALLOWED_V0, ALLOWED_V1, GATED_V0, GATED_V1):
            assert client.get(path).status_code == 200, path


class TestNothingElseOpened:
    def test_a_v1_path_whose_v0_form_is_gated_is_still_gated(self, monkeypatch):
        # The security property: the change widens the allow-list, not the gate.
        client = _app(GATED_V1, initialized=False, monkeypatch=monkeypatch)
        response = client.get(GATED_V1)
        assert response.status_code == 503
        assert response.json()["status"] == "starting"

    def test_a_v0_path_that_was_already_gated_stays_gated(self, monkeypatch):
        client = _app(GATED_V0, initialized=False, monkeypatch=monkeypatch)
        assert client.get(GATED_V0).status_code == 503

    def test_the_v1_expansion_is_only_for_api_entries(self):
        # "/docs", "/health", "/static", "/ws" and friends are not rewritten.
        expanded = set(_with_v1_aliases(_STARTUP_GATE_ALWAYS_ALLOW)) - set(
            _STARTUP_GATE_ALWAYS_ALLOW
        )
        assert expanded, "the expansion produced nothing — the entries all vanished?"
        for prefix in expanded:
            assert prefix.startswith("/api/v1/"), prefix

    def test_the_expansion_does_not_add_a_v1_of_a_v1(self):
        once = _with_v1_aliases(_STARTUP_GATE_ALWAYS_ALLOW)
        twice = _with_v1_aliases(once)
        assert set(twice) == set(once)

    def test_both_spellings_of_every_exempt_namespace_are_covered(self):
        # No entry left behind: whatever is exempt in v0 is exempt in v1.
        for prefix in _STARTUP_GATE_ALWAYS_ALLOW:
            if prefix.startswith("/api/") and not prefix.startswith("/api/v1/"):
                v1 = "/api/v1/" + prefix[len("/api/") :]
                assert v1 in _STARTUP_GATE_ALLOW_EFFECTIVE, f"{prefix} has no v1 alias"


class TestTheControlCanFail:
    """With the pre-fix allow-list restored, the v1 form is gated again.

    This is what makes the fix a control rather than a change: the property is
    asserted above, and here the same request is shown failing under the list the
    code used before it.
    """

    def test_the_v1_request_is_gated_by_the_original_list(self, monkeypatch):
        import core.middleware as middleware

        monkeypatch.setenv("STARTUP_GATE", "true")
        monkeypatch.setattr(
            middleware, "_STARTUP_GATE_ALLOW_EFFECTIVE", _STARTUP_GATE_ALWAYS_ALLOW
        )
        assert not any(
            ALLOWED_V1.startswith(p) for p in _STARTUP_GATE_ALWAYS_ALLOW
        ), "the v1 path already matched the v0 list — this test proves nothing"

        client = _app(ALLOWED_V1, initialized=False, monkeypatch=monkeypatch)
        response = client.get(ALLOWED_V1)
        assert response.status_code == 503
        assert "starting up" in response.json()["detail"]
