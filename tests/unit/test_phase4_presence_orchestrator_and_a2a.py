"""Tests for Phase 4 loop credentials, signed A2A deliberation, and PresenceOrchestrator."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ai.agent import credentials as agent_creds
from ai.agent.a2a import MessageRefused
from ai.agent.credentials import CredentialAuthority
from ai.agent.deliberation_a2a import A2ADeliberationSession
from ai.agent.loop import LoopBudget, LoopContext, Plan, run_loop
from ai.agent.presence_brain import PresenceOrchestrator
from ai.agent.registry import AgentNotApproved, AgentRegistry, get_agent_registry, reset_agent_registry
from ai.agent.specs import PRESENCE_ORCHESTRATOR_ID, ensure_default_agents
from ai.council.session import Reading
from ai.debate.evidence import Evidence, EvidenceQuality
from ai.debate.session import Position
from ai.tools.bus import ToolResult


class _RecordingBus:
    def __init__(self, responses: dict[str, dict[str, Any]] | None = None) -> None:
        self.calls: list[str] = []
        self._responses = responses or {}

    def invoke(self, name: str, **_kwargs: Any) -> ToolResult:
        self.calls.append(name)
        payload = self._responses.get(name, {"available": True, "healthy": True, "ok": True})
        return ToolResult(name, True, payload)


@pytest.fixture(autouse=True)
def _isolated_agent_state(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(agent_creds, "_CONFIG_STORE_AVAILABLE", False)
    reset_agent_registry(None)
    yield
    reset_agent_registry(None)


def _test_key() -> bytes:
    return b"u" * 48


def _a2a_key() -> bytes:
    return b"m" * 48


def test_run_loop_enforces_credentials_pre_plan_and_mid_run_revocation() -> None:
    reg = AgentRegistry()
    ensure_default_agents(reg)
    authority = CredentialAuthority(reg, key=_test_key(), clock=lambda: 1_000.0)
    bus = _RecordingBus()

    planner_calls = 0

    def _never_called_planner(_ctx: LoopContext) -> Plan:
        nonlocal planner_calls
        planner_calls += 1
        return Plan(action="data_ops.feed_health", rationale="check feed")

    missing_cred = run_loop(
        department="data_ops",
        goal="check market feeds",
        bus=bus,
        operator="op-1",
        planner=_never_called_planner,
        agent_id="hopefx.agent.data_ops",
        registry=reg,
        credential="",
        credential_authority=authority,
    )
    assert missing_cred.stopped_reason == "agent_credential_invalid"
    assert missing_cred.completed is False
    assert planner_calls == 0

    wrong_presenter_tok = authority.issue("hopefx.agent.platform_ops", actor="op-1")
    wrong_presenter = run_loop(
        department="data_ops",
        goal="check market feeds",
        bus=bus,
        operator="op-1",
        planner=_never_called_planner,
        agent_id="hopefx.agent.data_ops",
        registry=reg,
        credential=wrong_presenter_tok,
        credential_authority=authority,
    )
    assert wrong_presenter.stopped_reason == "agent_credential_invalid"
    assert planner_calls == 0

    valid_tok = authority.issue("hopefx.agent.data_ops", actor="op-1")
    step_num = 0

    def _two_step_planner(_ctx: LoopContext) -> Plan:
        nonlocal step_num
        step_num += 1
        if step_num == 1:
            return Plan(action="data_ops.feed_health", rationale="first check")
        if step_num == 2:
            verified_cred = authority.verify(valid_tok, presenter="hopefx.agent.data_ops")
            authority.revoke(verified_cred.credential_id, actor="sec-op", reason="compromised")
            return Plan(action="data_ops.stale_sources", rationale="second check after revoke")
        return Plan(action=None, rationale="done")

    revoked_mid_run = run_loop(
        department="data_ops",
        goal="two-step feed check",
        bus=bus,
        operator="op-1",
        planner=_two_step_planner,
        budget=LoopBudget(max_steps=4, max_tool_calls=3),
        agent_id="hopefx.agent.data_ops",
        registry=reg,
        credential=valid_tok,
        credential_authority=authority,
    )
    assert revoked_mid_run.credential_id is not None
    assert revoked_mid_run.tool_calls == 1
    assert revoked_mid_run.tools_called == ["data_ops.feed_health"]
    assert revoked_mid_run.completed is False
    assert revoked_mid_run.stopped_reason == "agent_credential_invalid"


def test_a2a_deliberation_session_synthesizes_council_preserves_unresolved_and_blocks_tamper_replay() -> None:
    reg = AgentRegistry()
    ensure_default_agents(reg)
    now_s = 1_700_000_000.0
    now_dt = datetime.fromtimestamp(now_s, tz=UTC)
    authority = CredentialAuthority(reg, key=_test_key(), clock=lambda: now_s)

    participants = (
        PRESENCE_ORCHESTRATOR_ID,
        "hopefx.agent.risk_auditor",
        "hopefx.agent.research_scientist",
        "hopefx.agent.verifier",
    )
    session = A2ADeliberationSession(
        reg,
        authority,
        signing_key=_a2a_key(),
        participants=participants,
        clock=lambda: now_s,
    )
    risk_cred = session.issue_participant_credential("hopefx.agent.risk_auditor", actor="op-1")
    research_cred = session.issue_participant_credential("hopefx.agent.research_scientist", actor="op-1")

    delivered_risk = session.send_council_reading(
        "hopefx.agent.risk_auditor",
        PRESENCE_ORCHESTRATOR_ID,
        "conv-council-1",
        Reading("risk_compliance", "check_drawdown", "concern", "warning", "drawdown nearing ceiling", "portfolio"),
        credential=risk_cred,
    )
    session.send_council_reading(
        "hopefx.agent.research_scientist",
        PRESENCE_ORCHESTRATOR_ID,
        "conv-council-1",
        Reading("research_intelligence", "score_regime", "clear", "info", "regime stable", "portfolio"),
        credential=research_cred,
    )

    tampered = replace(delivered_risk.envelope, body={**dict(delivered_risk.envelope.body), "stance": "clear"})
    with pytest.raises(MessageRefused, match="bad_signature"):
        session.channel.deliver(tampered)
    with pytest.raises(MessageRefused, match="replay"):
        session.channel.deliver(delivered_risk.envelope)

    council_out = session.synthesize_council_mailbox(PRESENCE_ORCHESTRATOR_ID, subject="platform risk")
    assert council_out["verified_senders"] == ["hopefx.agent.risk_auditor", "hopefx.agent.research_scientist"]
    assert len(council_out["fenced_envelopes"]) == 2
    assert "UNTRUSTED DATA" in council_out["fenced_envelopes"][0]
    assert council_out["synthesis"]["disagreements"]

    session.send_debate_position(
        "hopefx.agent.risk_auditor",
        PRESENCE_ORCHESTRATOR_ID,
        "conv-debate-1",
        Position(
            agent="hopefx.agent.risk_auditor",
            stance="hold_risk",
            argument="Drawdown buffer is tight.",
            evidence=(Evidence("drawdown 4.1%", "risk_books", EvidenceQuality.MEASURED, now_dt),),
        ),
        credential=risk_cred,
    )
    session.send_debate_position(
        "hopefx.agent.research_scientist",
        PRESENCE_ORCHESTRATOR_ID,
        "conv-debate-1",
        Position(
            agent="hopefx.agent.research_scientist",
            stance="add_risk",
            argument="HAR regime shows low volatility.",
            evidence=(Evidence("HAR vol 11%", "research_eval", EvidenceQuality.MEASURED, now_dt),),
        ),
        credential=research_cred,
        challenge=True,
    )
    debate_out = session.resolve_debate_mailbox(
        PRESENCE_ORCHESTRATOR_ID,
        subject="portfolio sizing decision",
        now=now_dt,
    )
    assert debate_out["outcome"] == "unresolved"
    assert debate_out["resolved"] is False
    assert set(debate_out["weights"]) == {"hold_risk", "add_risk"}


def test_presence_orchestrator_plans_executes_routes_and_fails_closed_when_suspended() -> None:
    reg = AgentRegistry()
    brain = PresenceOrchestrator()
    assert brain.snapshot(reg)["status"] == "unregistered"

    brain.ensure_ready(reg)
    snap = brain.snapshot(reg)
    assert snap["status"] == "approved"
    assert snap["roster_total"] == 25
    assert snap["approved_count"] == 25
    assert snap["departments_count"] == 19
    assert len(snap["roles_covered"]) == 8

    assert len(brain.route_department("redteam")) == 4
    assert len(brain.route_role("security")) == 3
    route_info = brain.route_model("hopefx.agent.vision_analyst")
    assert route_info["model_route"] == "gateway:vision"
    assert "inference" in route_info

    custom_plan = brain.plan_mission("custom_check", departments=("data_ops", "missing_dept"))
    assert len(custom_plan.assignments) == 1
    assert len(custom_plan.unassignable) == 1
    assert custom_plan.unassignable[0][0] == "missing_dept.status"

    bus = _RecordingBus()
    mission_out = brain.run_mission(
        "market_risk_brief",
        bus=bus,
        operator="super-1",
        registry=reg,
        signing_key=_a2a_key(),
        credential_key=_test_key(),
    )
    assert mission_out["mission"] == "market_risk_brief"
    assert mission_out["presence_agent_id"] == PRESENCE_ORCHESTRATOR_ID
    assert len(mission_out["readings"]) == 6
    assert mission_out["a2a"]["enabled"] is True
    assert mission_out["a2a"]["routed_envelopes"] == 6
    assert mission_out["synthesis"] is not None

    reg.suspend(PRESENCE_ORCHESTRATOR_ID, "owner-1", "maintenance")
    with pytest.raises(AgentNotApproved):
        brain.run_mission("platform_audit", bus=bus, operator="super-1", registry=reg)


def test_presence_routes_expose_orchestrator_and_enforce_superadmin_auth(monkeypatch: pytest.MonkeyPatch) -> None:
    from api import ai_core as ai_core_api
    from api import ai_core_actions as ai_core_actions_api
    from api import auth as api_auth

    ensure_default_agents()
    app = FastAPI()
    app.include_router(ai_core_api.router)
    app.include_router(ai_core_actions_api.router)

    current_user = SimpleNamespace(sub="admin-1", role="admin")
    app.dependency_overrides[api_auth.get_current_user] = lambda: current_user
    app.dependency_overrides[ai_core_api._viewer] = lambda: current_user
    app.dependency_overrides[ai_core_actions_api._superadmin] = lambda: current_user

    with TestClient(app) as client:
        denied = client.post("/api/ai-core/presence/orchestrate", json={"mission": "platform_audit"})
        assert denied.status_code == 403

        super_user = SimpleNamespace(sub="super-1", role="superadmin")
        current_user = super_user
        app.dependency_overrides[api_auth.get_current_user] = lambda: super_user
        app.dependency_overrides[ai_core_api._viewer] = lambda: super_user
        app.dependency_overrides[ai_core_api._hub_operator] = lambda: super_user
        app.dependency_overrides[ai_core_actions_api._superadmin] = lambda: super_user

        monkeypatch.setattr(
            ai_core_actions_api,
            "build_tool_bus",
            lambda **_kwargs: _RecordingBus(),
        )
        pres = client.get("/api/ai-core/presence")
        assert pres.status_code == 200
        orch_block = pres.json()["orchestrator"]
        assert orch_block["status"] == "healthy"
        assert orch_block["value"]["presence_agent_id"] == PRESENCE_ORCHESTRATOR_ID
        assert orch_block["value"]["approved_count"] == 25

        orch_resp = client.post("/api/ai-core/presence/orchestrate", json={"mission": "platform_audit"})
        assert orch_resp.status_code == 200
        orch_data = orch_resp.json()
        assert orch_data["presence_agent_id"] == PRESENCE_ORCHESTRATOR_ID
        assert len(orch_data["readings"]) == 8

        get_agent_registry().suspend(PRESENCE_ORCHESTRATOR_ID, "sec-1", "halt")
        suspended_resp = client.post("/api/ai-core/presence/orchestrate", json={"mission": "platform_audit"})
        assert suspended_resp.status_code == 409
