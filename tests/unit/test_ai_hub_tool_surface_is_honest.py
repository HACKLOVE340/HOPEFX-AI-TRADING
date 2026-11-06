# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
tests/unit/test_ai_hub_tool_surface_is_honest.py
================================================
F-76 — the AI Hub's tool surface reported a denial as a success.

`POST /api/ai-core/tools/{tool_name}` caught every exception and returned
``200`` with ``allowed: false`` and, in ``reason_codes``, the exception's *class
name* — ``ToolDenied``. So a call the permission registry refused and a call that
ran were the same HTTP outcome, and the registry's own codes
(``tool_disabled``, ``human_approval_required``, ``tool_not_registered``) were
replaced by a word that says nothing about why. This is the same family as the
owner-reported "rejected `play()` caught without display": a refusal the caller
cannot see is a refusal the caller cannot act on.

Two properties, each with the failure it prevents:

1. **A refusal is a refusal.** The registry's reason codes reach the caller, on a
   status that says the call did not happen. A tool the allowlist offers and the
   bus cannot run is its own gate (``tool_not_invokable``, 503) — a configuration
   fault reported as an ordinary denial is how it stays unnoticed.
2. **The boundary is discoverable, not learned by being refused.** `GET
   /api/ai-core/tools` lists the read-only allowlist, what is withheld and why,
   and any disagreement between the allowlist and the assembled bus.

The read-only property itself is not weakened anywhere: the route still takes no
caller-supplied arguments, still runs with ``live_mode=False``, and the tests
below assert both.
"""

from __future__ import annotations

import inspect

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import ai_core_actions as actions
from api.auth import TokenPayload, get_current_user

pytestmark = pytest.mark.unit


def _client(role: str = "admin") -> TestClient:
    app = FastAPI()
    app.include_router(actions.router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="op-admin", role=role)
    return TestClient(app)


class _DenyingBus:
    """A bus whose registry refuses: the shape the swallowed exception hid."""

    def __init__(self, reason_codes: tuple[str, ...]) -> None:
        self.reason_codes = reason_codes

    def invoke(self, *args, **kwargs):
        from ai.tools.bus import ToolDenied

        raise ToolDenied(self.reason_codes, "refused by the registry")


class _BrokenBus:
    def invoke(self, *args, **kwargs):
        raise KeyError("no handler is registered for this name")


# ── Control 1: a refusal is a refusal ────────────────────────────────────────


def test_a_denied_tool_is_a_refusal_carrying_the_registry_reason(monkeypatch):
    monkeypatch.setattr(actions, "build_tool_bus", lambda live_mode=False: _DenyingBus(("tool_disabled",)))
    response = _client().post("/api/ai-core/tools/assistant.platform_status")

    assert response.status_code == 403, f"a denied call must not be a 200: {response.status_code} {response.text}"
    detail = response.json()["detail"]
    assert detail["reason_codes"] == ["tool_disabled"], (
        f"the registry's own code must reach the caller, got {detail['reason_codes']}"
    )
    assert detail["gate"] == "tool_permission_registry"


def test_the_reason_is_never_the_exception_class_name(monkeypatch):
    """The specific regression: `reason_codes: [type(exc).__name__]`."""
    monkeypatch.setattr(actions, "build_tool_bus", lambda live_mode=False: _DenyingBus(("human_approval_required",)))
    body = _client().post("/api/ai-core/tools/assistant.platform_status").json()
    rendered = str(body)
    assert "ToolDenied" not in rendered, (
        "the exception's class name is not a reason — it says nothing about what would make the "
        f"call allowed: {rendered}"
    )
    assert "human_approval_required" in rendered


def test_an_unregistered_tool_is_a_configuration_fault_not_a_denial(monkeypatch):
    monkeypatch.setattr(actions, "build_tool_bus", lambda live_mode=False: _BrokenBus())
    response = _client().post("/api/ai-core/tools/assistant.platform_status")

    assert response.status_code == 503, response.text
    detail = response.json()["detail"]
    assert detail["gate"] == "tool_not_invokable"
    assert detail["remedy"], "a configuration fault must say what to do about it"


def test_a_tool_outside_the_allowlist_is_refused_by_the_allowlist_gate():
    response = _client().post("/api/ai-core/tools/shell")
    assert response.status_code == 403
    detail = response.json()["detail"]
    assert detail["gate"] == "read_only_allowlist"
    assert detail["reason_codes"] == ["not_in_read_only_allowlist"]
    assert "GET /api/ai-core/tools" in detail["note"], "the refusal points at the catalog"


def test_an_allowed_call_still_returns_its_value():
    response = _client().post("/api/ai-core/tools/assistant.platform_status")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["allowed"] is True
    assert body["tool"] == "assistant.platform_status"
    assert body["boundary"] == "read-only ToolBus"


# ── Control 2: the boundary is discoverable ─────────────────────────────────


def test_the_catalog_lists_the_allowlist_and_says_what_each_needs():
    body = _client().get("/api/ai-core/tools").json()
    assert body["offered_count"] == len(actions._SAFE_TOOLS)
    assert {entry["tool"] for entry in body["offered"]} == set(actions._SAFE_TOOLS)
    for entry in body["offered"]:
        assert entry["callable_now"] is True, entry
        assert entry["reason"] is None, entry


def test_the_catalog_withholds_the_rest_and_says_why():
    body = _client().get("/api/ai-core/tools").json()
    assert body["withheld_count"] > 0
    for entry in body["withheld"]:
        assert entry["offered_here"] is False
        assert entry["reason"], f"a withheld tool must carry a reason: {entry}"
    gated = [e for e in body["withheld"] if e["requires_approval"]]
    assert gated, "the declared table has approval-gated tools; the catalog must show them withheld"
    assert all("approval" in e["reason"] for e in gated), (
        f"an approval-gated tool withheld for the wrong reason would mislead: {[e['reason'] for e in gated]}"
    )


def test_the_catalog_reports_a_disagreement_between_allowlist_and_bus(monkeypatch):
    """A tool the allowlist offers and the bus cannot run must be named, not denied quietly."""
    monkeypatch.setattr("ai.departments.implemented_actions", lambda: ())
    body = _client().get("/api/ai-core/tools").json()

    assert body["disagreements"], body
    assert {d["kind"] for d in body["disagreements"]} == {"allowlisted_but_not_implemented"}
    assert all(entry["callable_now"] is False for entry in body["offered"]), body["offered"]


# ── The read-only property is unchanged ─────────────────────────────────────


def test_the_invocation_takes_no_caller_supplied_arguments():
    """No parameters, no path beyond the tool name: nothing to inject."""
    signature = inspect.signature(actions.execute_safe_tool)
    assert set(signature.parameters) == {"tool_name", "user"}, (
        f"the tool route grew an argument a caller could control: {list(signature.parameters)}"
    )


def test_the_bus_is_built_in_read_only_mode():
    """`live_mode=True` would remove a refusal standing in front of live trading."""
    source = inspect.getsource(actions.execute_safe_tool)
    assert "build_tool_bus(live_mode=False)" in source, "the read-only surface must not build a live-mode bus"
    assert "approved=False" in source, "the surface must not claim an approval it does not have"
