"""Paths of the governed AI Core routes that need a model or a tool bus to reach.

These call the route functions directly with their dependencies stubbed. The
point is that each branch of the explanation and safe-tool routes is exercised
and that the refusals stay refusals: no provider means 503, a guardrail violation
means 400, and a tool outside the read-only allowlist means 403.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import api.ai_core_actions as actions
from api.auth import TokenPayload

OPERATOR = TokenPayload(sub="op-1", role="admin")


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture
def stub_evidence(monkeypatch):
    async def _evidence(_user):
        return {"status": "degraded"}

    monkeypatch.setattr(actions, "ai_core_defensive_intelligence", _evidence)
    monkeypatch.setattr(actions, "_projection", lambda evidence: {"status": evidence["status"]})


class _Client:
    """Stands in for GatewayClient. `outcome` is a response or an exception to raise."""

    outcome: object = None

    def __init__(self, providers):
        self.providers = providers

    def call_sync(self, request, operator):
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


class TestExplanation:
    def test_no_reachable_provider_is_a_503_not_a_guess(self, monkeypatch, stub_evidence):
        monkeypatch.setattr(actions, "build_providers", lambda: [])
        with pytest.raises(HTTPException) as exc:
            _run(actions.generate_explanation(actions.ExplanationRequest(), user=OPERATOR, _=OPERATOR))
        assert exc.value.status_code == 503

    def test_success_returns_the_text_with_its_evidence_digest_and_boundary(self, monkeypatch, stub_evidence):
        monkeypatch.setattr(actions, "build_providers", lambda: ["provider-a"])
        _Client.outcome = SimpleNamespace(
            text="Detectors are unmeasured.", provider="provider-a", model="m-1", cached=False
        )
        monkeypatch.setattr(actions, "GatewayClient", _Client)
        body = _run(
            actions.generate_explanation(actions.ExplanationRequest(focus="unknowns"), user=OPERATOR, _=OPERATOR)
        )
        assert body["text"] == "Detectors are unmeasured."
        assert body["generated"] is True
        assert body["focus"] == "unknowns"
        assert len(body["evidence_digest"]) == 64
        assert body["boundary"] == "defensive explanation only; no external execution"

    def test_a_guardrail_violation_is_a_400(self, monkeypatch, stub_evidence):
        monkeypatch.setattr(actions, "build_providers", lambda: ["provider-a"])
        _Client.outcome = actions.GuardrailViolation("output refused")
        monkeypatch.setattr(actions, "GatewayClient", _Client)
        with pytest.raises(HTTPException) as exc:
            _run(actions.generate_explanation(actions.ExplanationRequest(), user=OPERATOR, _=OPERATOR))
        assert exc.value.status_code == 400

    def test_an_exhausted_budget_is_a_429(self, monkeypatch, stub_evidence):
        monkeypatch.setattr(actions, "build_providers", lambda: ["provider-a"])
        _Client.outcome = actions.BudgetExceeded("daily ceiling reached")
        monkeypatch.setattr(actions, "GatewayClient", _Client)
        with pytest.raises(HTTPException) as exc:
            _run(actions.generate_explanation(actions.ExplanationRequest(), user=OPERATOR, _=OPERATOR))
        assert exc.value.status_code == 429

    def test_no_provider_at_dispatch_is_a_503(self, monkeypatch, stub_evidence):
        monkeypatch.setattr(actions, "build_providers", lambda: ["provider-a"])
        _Client.outcome = actions.NoProviderAvailable("every leg failed")
        monkeypatch.setattr(actions, "GatewayClient", _Client)
        with pytest.raises(HTTPException) as exc:
            _run(actions.generate_explanation(actions.ExplanationRequest(), user=OPERATOR, _=OPERATOR))
        assert exc.value.status_code == 503


class _Bus:
    def __init__(self, result=None, error=None):
        self._result = result
        self._error = error

    def invoke(self, tool, operator, allowed_actions, approved):
        assert approved is False  # the safe-tool route never asks for an approval it cannot grant
        if self._error is not None:
            raise self._error
        return self._result


class TestSafeTool:
    def test_a_tool_outside_the_allowlist_is_refused_before_the_bus(self, monkeypatch):
        def must_not_build(**kwargs):
            raise AssertionError("the bus was built for a tool that is not allowlisted")

        monkeypatch.setattr(actions, "build_tool_bus", must_not_build)
        with pytest.raises(HTTPException) as exc:
            _run(actions.execute_safe_tool("place_order", user=OPERATOR))
        assert exc.value.status_code == 403

    def test_an_allowlisted_tool_returns_the_bus_result_with_its_boundary(self, monkeypatch):
        tool = sorted(actions._SAFE_TOOLS)[0]
        result = SimpleNamespace(tool=tool, allowed=True, value={"ok": True}, reason_codes=["READ_ONLY"])
        monkeypatch.setattr(actions, "build_tool_bus", lambda **kwargs: _Bus(result=result))
        body = _run(actions.execute_safe_tool(tool, user=OPERATOR))
        assert body == {
            "tool": tool,
            "allowed": True,
            "value": {"ok": True},
            "reason_codes": ["READ_ONLY"],
            "boundary": "read-only ToolBus",
        }

    def test_a_bus_error_is_reported_as_a_refusal_with_its_type_only(self, monkeypatch):
        tool = sorted(actions._SAFE_TOOLS)[0]
        monkeypatch.setattr(actions, "build_tool_bus", lambda **kwargs: _Bus(error=PermissionError("secret path /etc")))
        with pytest.raises(HTTPException) as exc:
            _run(actions.execute_safe_tool(tool, user=OPERATOR))
        # A bus fault on an allowlisted tool is its own gate (503), typed by the
        # exception class only — the fault's message ("secret path …") is never
        # disclosed to the caller.
        assert exc.value.status_code == 503
        detail = exc.value.detail
        assert detail["gate"] == "tool_not_invokable"
        assert detail["reason_codes"] == ["PermissionError"]
        assert "secret" not in str(detail)
