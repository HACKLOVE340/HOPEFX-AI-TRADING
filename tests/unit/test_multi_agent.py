"""§V — Multi-agent intelligence tests."""

from __future__ import annotations

import pytest

from ai.agent.agents import (
    AgentExecutor,
    AgentRole,
    AgentStatus,
    AgentTeam,
    AgentToolBridge,
    CollaborationLog,
    MissionOrchestrator,
    MissionPlan,
    ROLE_TO_DEPARTMENT,
    create_default_agents,
    department_for,
    departments_bound,
)


class TestAgentDefinitions:
    def test_eight_agents_created(self):
        agents = create_default_agents()
        assert len(agents) == 8
        assert set(agents.keys()) == set(AgentRole)

    def test_every_agent_has_identity(self):
        for role, agent in create_default_agents().items():
            assert agent.role == role
            assert agent.name
            assert agent.description
            assert agent.capabilities

    def test_only_orchestrator_can_execute(self):
        agents = create_default_agents()
        for role, agent in agents.items():
            if role == AgentRole.ORCHESTRATOR:
                assert agent.can_execute is True
            else:
                assert agent.can_execute is False, f"{role} must not execute"

    def test_verification_agent_has_no_execution(self):
        agents = create_default_agents()
        verifier = agents[AgentRole.VERIFICATION]
        assert verifier.can_execute is False
        assert verifier.permitted_tools == ["get_operational_context"]

    def test_trading_agent_cannot_execute_trades(self):
        trading = create_default_agents()[AgentRole.TRADING]
        assert trading.can_execute is False
        assert "place_order" not in trading.permitted_tools

    def test_security_agent_cannot_execute(self):
        security = create_default_agents()[AgentRole.SECURITY]
        assert security.can_execute is False

    def test_agent_to_dict(self):
        agent = create_default_agents()[AgentRole.RESEARCH]
        d = agent.to_dict()
        assert d["role"] == "research"
        assert isinstance(d["capabilities"], list)
        assert d["can_execute"] is False

    def test_agent_is_available(self):
        agent = create_default_agents()[AgentRole.RESEARCH]
        assert agent.is_available is True
        agent.status = AgentStatus.BLOCKED
        assert agent.is_available is False


class TestDepartmentBinding:
    def test_all_roles_bound(self):
        bound = departments_bound()
        assert set(bound.keys()) == {r.value for r in AgentRole}

    def test_bound_departments_exist(self):
        from ai.departments import DEPARTMENTS

        for role, dept in ROLE_TO_DEPARTMENT.items():
            if dept is not None:
                assert dept in DEPARTMENTS, f"{role} bound to missing {dept}"

    def test_orchestrator_and_verification_unbound(self):
        assert department_for(AgentRole.ORCHESTRATOR) is None
        assert department_for(AgentRole.VERIFICATION) is None

    def test_security_maps_to_redteam(self):
        assert department_for(AgentRole.SECURITY) == "redteam"


class TestAgentTeam:
    def test_team_assign_and_result(self):
        from ai.agent.agents import AgentResult

        team = AgentTeam("m1", create_default_agents())
        team.assign_task("do research", AgentRole.RESEARCH)
        team.record_result(
            AgentResult(
                agent_role="research",
                task="do research",
                findings=["f1", "f2"],
                recommendations=["r1"],
            )
        )
        assert team.get_aggregated_findings() == ["f1", "f2"]
        assert team.get_aggregated_recommendations() == ["r1"]
        assert team.mission_id == "m1"

    def test_assign_unknown_role_raises(self):
        team = AgentTeam("m", {AgentRole.RESEARCH: create_default_agents()[AgentRole.RESEARCH]})
        with pytest.raises(ValueError):
            team.assign_task("x", AgentRole.TRADING)

    def test_team_to_dict(self):
        team = AgentTeam("m", create_default_agents())
        d = team.to_dict()
        assert d["mission"] == "m"
        assert d["results"] == []


class TestCollaboration:
    def test_send_and_retrieve(self):
        log = CollaborationLog()
        log.send(AgentRole.RESEARCH, AgentRole.ORCHESTRATOR, "finding", "found X", {"confidence": 0.8})
        assert len(log.messages) == 1
        assert len(log.get_messages_from(AgentRole.RESEARCH)) == 1
        assert len(log.get_messages_to(AgentRole.ORCHESTRATOR)) == 1
        assert len(log.get_findings()) == 1

    def test_message_timestamped(self):
        log = CollaborationLog()
        msg = log.send(AgentRole.MEMORY, AgentRole.ORCHESTRATOR, "evidence", "e")
        assert msg.timestamp > 0

    def test_challenge_and_evidence_filters(self):
        log = CollaborationLog()
        log.send(AgentRole.VERIFICATION, AgentRole.ORCHESTRATOR, "challenge", "c")
        log.send(AgentRole.RESEARCH, AgentRole.ORCHESTRATOR, "evidence", "e")
        assert len(log.get_challenges()) == 1
        assert len(log.get_evidence()) == 1


class TestAgentToolBridge:
    def test_blocks_tool_not_permitted_for_role(self):
        bridge = AgentToolBridge(create_default_agents())
        result = bridge.invoke(AgentRole.RESEARCH, "place_order", operator="dev")
        assert result["allowed"] is False
        assert result["boundary"] == "agent"
        assert "may not request" in result["reason"]

    def test_reports_missing_bus(self):
        bridge = AgentToolBridge(create_default_agents())
        result = bridge.invoke(AgentRole.RESEARCH, "get_price", operator="dev")
        assert result["allowed"] is False
        assert result["boundary"] == "bus_missing"

    def test_allowed_for_role(self):
        bridge = AgentToolBridge(create_default_agents())
        assert "get_price" in bridge.allowed_for(AgentRole.TRADING)
        assert "place_order" not in bridge.allowed_for(AgentRole.TRADING)

    def test_bus_denial_is_structured_not_raised(self):
        class DenyingBus:
            def invoke(self, tool, **kw):
                raise PermissionError("denied by policy")

        bridge = AgentToolBridge(create_default_agents(), bus=DenyingBus())
        result = bridge.invoke(AgentRole.TRADING, "get_price", operator="dev")
        assert result["allowed"] is False
        assert result["boundary"] == "bus"
        assert "denied" in result["reason"]

    def test_bus_allowance_passes_through(self):
        class AllowingBus:
            def invoke(self, tool, **kw):
                class R:
                    allowed = True
                    value = 2650.0
                    reason_codes = ()

                return R()

        bridge = AgentToolBridge(create_default_agents(), bus=AllowingBus())
        result = bridge.invoke(AgentRole.TRADING, "get_price", operator="dev")
        assert result["allowed"] is True
        assert result["value"] == 2650.0


class TestAgentExecutor:
    def test_execute_task_without_generate_fn(self):
        ex = AgentExecutor(create_default_agents())
        result = ex.execute_task(AgentRole.RESEARCH, "investigate gold")
        assert result.agent_role == "research"
        assert result.status == "completed"
        assert result.findings
        assert result.duration_ms >= 0

    def test_execute_with_generate_fn(self):
        ex = AgentExecutor(create_default_agents())
        ex.set_generate_fn(lambda p: "- finding one\n- finding two\n- finding three")
        result = ex.execute_task(AgentRole.SECURITY, "assess")
        assert len(result.findings) >= 3

    def test_unknown_role_returns_error(self):
        ex = AgentExecutor({})
        result = ex.execute_task(AgentRole.RESEARCH, "x")
        assert result.status == "error"

    def test_blocked_agent_returns_blocked(self):
        agents = create_default_agents()
        agents[AgentRole.RESEARCH].status = AgentStatus.BLOCKED
        ex = AgentExecutor(agents)
        result = ex.execute_task(AgentRole.RESEARCH, "x")
        assert result.status == "blocked"

    def test_generate_fn_exception_captured(self):
        ex = AgentExecutor(create_default_agents())

        def boom(p):
            raise RuntimeError("model down")

        ex.set_generate_fn(boom)
        result = ex.execute_task(AgentRole.RESEARCH, "x")
        assert result.status == "error"
        assert "model down" in result.errors[0]

    def test_confidence_lower_with_uncertainty(self):
        ex = AgentExecutor(create_default_agents())
        ex.set_generate_fn(lambda p: "The answer is possibly unclear and uncertain.")
        low = ex.execute_task(AgentRole.RESEARCH, "x")
        ex.set_generate_fn(lambda p: "- clear finding one about the market structure here\n- clear finding two")
        high = ex.execute_task(AgentRole.RESEARCH, "x")
        assert high.confidence >= low.confidence

    def test_semantic_retriever_used(self):
        class Retriever:
            def __init__(self):
                self.called = False

            def retrieve(self, q, max_results=3):
                self.called = True

                class R:
                    text = "relevant knowledge"

                return [R()]

        r = Retriever()
        ex = AgentExecutor(create_default_agents())
        ex.set_semantic_retriever(r)
        ex.execute_task(AgentRole.RESEARCH, "x")
        assert r.called is True


class TestMissionOrchestrator:
    def test_plan_creates_steps(self):
        orch = MissionOrchestrator()
        plan = orch.plan_mission("research gold markets", "understand the trend")
        assert plan.mission == "research gold markets"
        assert len(plan.steps) >= 2

    def test_plan_always_ends_with_verification(self):
        orch = MissionOrchestrator()
        plan = orch.plan_mission("do something", "objective")
        assert plan.steps[-1]["agent_role"] == AgentRole.VERIFICATION.value

    def test_mission_analysis_selects_relevant_agents(self):
        orch = MissionOrchestrator()
        plan = orch.plan_mission("assess security vulnerabilities", "find issues")
        roles = {s["agent_role"] for s in plan.steps}
        assert AgentRole.SECURITY.value in roles

    def test_trading_keywords_select_trading_agent(self):
        orch = MissionOrchestrator()
        plan = orch.plan_mission("analyse market risk for XAUUSD position", "objective")
        roles = {s["agent_role"] for s in plan.steps}
        assert AgentRole.TRADING.value in roles

    def test_memory_always_included(self):
        orch = MissionOrchestrator()
        plan = orch.plan_mission("something unrelated entirely", "objective")
        roles = {s["agent_role"] for s in plan.steps}
        assert AgentRole.MEMORY.value in roles

    def test_execute_mission_records_results(self):
        orch = MissionOrchestrator()
        plan = orch.plan_mission("research the market", "understand it")
        team = orch.execute_mission(plan)
        assert len(team.results) == len(plan.steps)
        assert plan.status == "completed"
        assert plan.completed_at > 0

    def test_verification_runs_once(self):
        orch = MissionOrchestrator()
        plan = orch.plan_mission("research the market", "objective")
        team = orch.execute_mission(plan)
        verifier_results = [r for r in team.results if r.agent_role == AgentRole.VERIFICATION.value]
        assert len(verifier_results) == 1

    def test_collaboration_log_created(self):
        orch = MissionOrchestrator()
        plan = orch.plan_mission("research", "objective")
        orch.execute_mission(plan)
        log = orch.get_mission_collaboration(plan.mission)
        assert log is not None
        assert len(log.messages) > 0
        assert len(log.get_challenges()) == 1

    def test_mission_retrievable_after_run(self):
        orch = MissionOrchestrator()
        plan = orch.plan_mission("research", "objective")
        orch.execute_mission(plan)
        team = orch.get_mission_team(plan.mission)
        assert team is not None
        assert orch.get_all_missions() == [plan]

    def test_constraints_recorded_on_plan(self):
        orch = MissionOrchestrator()
        plan = orch.plan_mission("x", "y", constraints=["no live trading"])
        assert plan.constraints == ["no live trading"]


class TestMissionPlan:
    def test_add_step_and_dict(self):
        plan = MissionPlan(mission="m", objective="o")
        plan.add_step("1", "research it", "research")
        assert plan.steps[0]["agent_role"] == "research"
        d = plan.to_dict()
        assert d["mission"] == "m"
        assert len(d["steps"]) == 1


class TestGroundingHonesty:
    """An agent must never present structural output as model reasoning."""

    def test_offline_response_is_marked_ungrounded(self):
        ex = AgentExecutor(create_default_agents())
        result = ex.execute_task(AgentRole.RESEARCH, "investigate gold")
        assert result.grounded is False

    def test_model_response_is_marked_grounded(self):
        ex = AgentExecutor(create_default_agents())
        ex.set_generate_fn(lambda p: "- a real model finding")
        assert ex.execute_task(AgentRole.RESEARCH, "x").grounded is True

    def test_offline_findings_state_no_model_attached(self):
        ex = AgentExecutor(create_default_agents())
        result = ex.execute_task(AgentRole.RESEARCH, "investigate gold")
        joined = " ".join(result.findings).lower()
        assert "no model attached" in joined

    def test_offline_findings_include_retrieved_knowledge(self):
        class R:
            def retrieve(self, q, max_results=3):
                class Hit:
                    text = "risk limits are 2 percent per trade"

                return [Hit()]

        ex = AgentExecutor(create_default_agents())
        ex.set_semantic_retriever(R())
        result = ex.execute_task(AgentRole.TRADING, "risk limits")
        joined = " ".join(result.findings)
        assert "2 percent per trade" in joined
        assert "INSTITUTIONAL KNOWLEDGE" in joined

    def test_offline_findings_say_when_nothing_retrieved(self):
        ex = AgentExecutor(create_default_agents())
        result = ex.execute_task(AgentRole.RESEARCH, "obscure topic")
        assert any("No relevant institutional knowledge" in f for f in result.findings)
