"""§XI–XII — Capability evolution and unified intelligence engine tests."""

from __future__ import annotations

import pytest

from ai.agent.agents import AgentRole
from ai.core.unified_intelligence import UnifiedIntelligenceEngine
from ai.learning.capability_evolution import (
    CapabilityEvolution,
    CapabilityMaturity,
    GapSeverity,
)


class TestCapabilityRegistry:
    def test_register(self):
        evo = CapabilityEvolution()
        cap = evo.register("read_market", "read prices")
        assert cap.maturity == CapabilityMaturity.PROPOSED
        assert cap.available is False

    def test_only_established_is_available(self):
        evo = CapabilityEvolution()
        evo.register("x", "d", maturity=CapabilityMaturity.TRIALLED)
        assert evo.capability("x").available is False
        evo.register("y", "d", maturity=CapabilityMaturity.ESTABLISHED)
        assert evo.capability("y").available is True

    def test_available_list(self):
        evo = CapabilityEvolution()
        evo.register("a", "d", maturity=CapabilityMaturity.ESTABLISHED)
        evo.register("b", "d", maturity=CapabilityMaturity.PROPOSED)
        assert [c.name for c in evo.available()] == ["a"]

    def test_record_use(self):
        evo = CapabilityEvolution()
        evo.register("a", "d")
        assert evo.record_use("a", True) is True
        assert evo.capability("a").success_count == 1
        assert evo.record_use("missing", True) is False

    def test_reliability(self):
        evo = CapabilityEvolution()
        evo.register("a", "d")
        evo.record_use("a", True)
        evo.record_use("a", True)
        evo.record_use("a", False)
        assert evo.capability("a").reliability == pytest.approx(2 / 3)

    def test_reliability_no_uses(self):
        evo = CapabilityEvolution()
        evo.register("a", "d")
        assert evo.capability("a").reliability == 0.0


class TestGaps:
    def test_note_gap(self):
        evo = CapabilityEvolution()
        g = evo.note_gap("arbitrage scan", "no data source", GapSeverity.BLOCKING)
        assert g.severity == GapSeverity.BLOCKING
        assert len(evo.gaps()) == 1

    def test_gap_coalesces_on_recurrence(self):
        evo = CapabilityEvolution()
        evo.note_gap("x", "y")
        evo.note_gap("x", "y")
        assert len(evo.gaps()) == 1
        assert evo.gaps()[0].occurrences == 2

    def test_different_gaps_kept_separate(self):
        evo = CapabilityEvolution()
        evo.note_gap("x", "y")
        evo.note_gap("x", "z")
        assert len(evo.gaps()) == 2

    def test_blocking_gaps(self):
        evo = CapabilityEvolution()
        evo.note_gap("a", "r", GapSeverity.BLOCKING)
        evo.note_gap("b", "r", GapSeverity.MINOR)
        assert len(evo.blocking_gaps()) == 1

    def test_gaps_sorted_by_occurrences(self):
        evo = CapabilityEvolution()
        evo.note_gap("rare", "r")
        evo.note_gap("common", "r")
        evo.note_gap("common", "r")
        evo.note_gap("common", "r")
        assert evo.gaps()[0].wanted == "common"


class TestProposals:
    def test_propose_grants_nothing(self):
        evo = CapabilityEvolution()
        p = evo.propose("new_cap", "needed")
        assert p.state == "proposed"
        assert evo.capability("new_cap") is None  # NOT registered

    def test_approve(self):
        evo = CapabilityEvolution()
        p = evo.propose("c", "r")
        assert evo.approve(p.proposal_id, "owner") is True
        assert p.state == "approved"

    def test_cannot_approve_twice(self):
        evo = CapabilityEvolution()
        p = evo.propose("c", "r")
        evo.approve(p.proposal_id)
        assert evo.approve(p.proposal_id) is False

    def test_reject(self):
        evo = CapabilityEvolution()
        p = evo.propose("c", "r")
        assert evo.reject(p.proposal_id, "not needed") is True
        assert p.state == "rejected"

    def test_cannot_build_unapproved(self):
        evo = CapabilityEvolution()
        p = evo.propose("c", "r")
        assert evo.mark_built(p.proposal_id) is False

    def test_build_registers_at_prototyped_not_established(self):
        evo = CapabilityEvolution()
        p = evo.propose("new_cap", "r")
        evo.approve(p.proposal_id)
        assert evo.mark_built(p.proposal_id) is True
        cap = evo.capability("new_cap")
        assert cap is not None
        assert cap.maturity == CapabilityMaturity.PROTOTYPED
        assert cap.available is False  # crucially NOT available

    def test_rollback_deprecates(self):
        evo = CapabilityEvolution()
        p = evo.propose("c", "r")
        evo.approve(p.proposal_id)
        evo.mark_built(p.proposal_id)
        assert evo.rollback(p.proposal_id, "broke things") is True
        assert evo.capability("c").maturity == CapabilityMaturity.DEPRECATED

    def test_proposals_by_state(self):
        evo = CapabilityEvolution()
        evo.propose("a", "r")
        p2 = evo.propose("b", "r")
        evo.approve(p2.proposal_id)
        assert len(evo.proposals("proposed")) == 1
        assert len(evo.proposals("approved")) == 1


class TestMaturityAdvancement:
    def test_advance_one_step(self):
        evo = CapabilityEvolution()
        evo.register("c", "d")
        assert evo.advance("c") is True
        assert evo.capability("c").maturity == CapabilityMaturity.PROTOTYPED

    def test_advance_chain(self):
        evo = CapabilityEvolution()
        evo.register("c", "d")
        evo.advance("c")
        evo.advance("c")
        assert evo.capability("c").maturity == CapabilityMaturity.TRIALLED

    def test_cannot_establish_without_use(self):
        evo = CapabilityEvolution()
        evo.register("c", "d", maturity=CapabilityMaturity.TRIALLED)
        assert evo.advance("c") is False
        assert evo.capability("c").maturity == CapabilityMaturity.TRIALLED

    def test_cannot_establish_with_low_reliability(self):
        evo = CapabilityEvolution()
        evo.register("c", "d", maturity=CapabilityMaturity.TRIALLED)
        evo.record_use("c", True)
        evo.record_use("c", False)
        evo.record_use("c", False)
        assert evo.advance("c") is False

    def test_can_establish_with_evidence(self):
        evo = CapabilityEvolution()
        evo.register("c", "d", maturity=CapabilityMaturity.TRIALLED)
        for _ in range(5):
            evo.record_use("c", True)
        assert evo.advance("c", evidence="5 clean runs") is True
        assert evo.capability("c").available is True
        assert evo.capability("c").promoted_at > 0

    def test_advance_unknown_false(self):
        assert CapabilityEvolution().advance("missing") is False

    def test_cannot_advance_past_established(self):
        evo = CapabilityEvolution()
        evo.register("c", "d", maturity=CapabilityMaturity.ESTABLISHED)
        assert evo.advance("c") is False

    def test_deprecate(self):
        evo = CapabilityEvolution()
        evo.register("c", "d")
        assert evo.deprecate("c", "replaced") is True
        assert evo.capability("c").maturity == CapabilityMaturity.DEPRECATED
        assert "deprecated" in evo.capability("c").constraints[-1]


class TestEvolutionReport:
    def test_report_shape(self):
        evo = CapabilityEvolution()
        evo.register("a", "d", maturity=CapabilityMaturity.ESTABLISHED)
        evo.register("b", "d")
        evo.note_gap("g", "r", GapSeverity.BLOCKING)
        evo.propose("p", "r")
        report = evo.report()
        assert report["capabilities"] == 2
        assert report["available"] == ["a"]
        assert report["blocking_gaps"] == 1
        assert report["open_proposals"] == 1

    def test_to_dict(self):
        d = CapabilityEvolution().to_dict()
        assert "report" in d
        assert "capabilities" in d


class TestUnifiedEngineConstruction:
    def test_constructs_with_no_dependencies(self):
        engine = UnifiedIntelligenceEngine()
        assert engine.has_tool_bus is False
        assert len(engine.list_agents()) == 8

    def test_seeds_baseline_capabilities(self):
        engine = UnifiedIntelligenceEngine()
        caps = engine.evolution.report()["capabilities"]
        assert caps >= 8

    def test_baseline_capabilities_are_not_available(self):
        """Nothing is 'established' just because the engine booted."""
        engine = UnifiedIntelligenceEngine()
        assert engine.evolution.available() == []

    def test_live_trading_disabled_at_boot(self):
        engine = UnifiedIntelligenceEngine()
        assert engine.world.can("live_trading") is False

    def test_model_training_disabled_at_boot(self):
        engine = UnifiedIntelligenceEngine()
        assert engine.world.can("model_training") is False

    def test_trading_mode_is_paper(self):
        engine = UnifiedIntelligenceEngine()
        assert engine.world.belief("trading_mode").value == "paper"

    def test_agents_carry_department_binding(self):
        engine = UnifiedIntelligenceEngine()
        by_role = {a["role"]: a["department"] for a in engine.list_agents()}
        assert by_role["security"] == "redteam"
        assert by_role["research"] == "research_intelligence"
        assert by_role["verification"] is None


class TestUnifiedEngineMissions:
    def test_run_mission_returns_result(self):
        engine = UnifiedIntelligenceEngine()
        result = engine.run_mission("research gold market structure",
                                    "produce findings")
        assert result.mission == "research gold market structure"
        assert result.team.results
        assert result.duration_ms > 0

    def test_mission_runs_verification(self):
        engine = UnifiedIntelligenceEngine()
        result = engine.run_mission("research gold", "findings")
        assert result.verification["status"] == "completed"

    def test_mission_persists_knowledge(self):
        engine = UnifiedIntelligenceEngine()
        before = engine.knowledge.node_count
        result = engine.run_mission("research gold", "findings")
        assert result.knowledge_added
        assert engine.knowledge.node_count > before

    def test_mission_records_experience(self):
        engine = UnifiedIntelligenceEngine()
        engine.run_mission("research gold", "findings")
        assert engine.experience.outcome_count == 1

    def test_mission_notes_missing_tool_bus_gap(self):
        engine = UnifiedIntelligenceEngine()
        result = engine.run_mission("research gold", "findings")
        assert result.gaps_noted

    def test_mission_history_accumulates(self):
        engine = UnifiedIntelligenceEngine()
        engine.run_mission("a", "b")
        engine.run_mission("c", "d")
        assert len(engine.missions()) == 2

    def test_trading_mission_does_not_trade(self):
        engine = UnifiedIntelligenceEngine()
        result = engine.run_mission("analyse XAUUSD market risk and position limits",
                                    "assess risk")
        # Agents produced analysis; the engine still cannot trade
        assert result.findings
        assert engine.world.can("live_trading") is False

    def test_recommendation_to_trade_becomes_approval_request(self):
        engine = UnifiedIntelligenceEngine()
        engine.set_generate_fn(
            lambda p: "- we recommend you enable live trading now\n- other finding"
        )
        result = engine.run_mission("assess trading strategy", "review")
        assert any("owner approval" in a for a in result.approval_required)

    def test_mission_result_to_dict(self):
        engine = UnifiedIntelligenceEngine()
        result = engine.run_mission("research", "obj")
        d = result.to_dict()
        assert d["mission"] == "research"
        assert isinstance(d["findings"], list)
        assert isinstance(d["agents_used"], list)


class TestUnifiedEngineAsk:
    def test_ask_returns_findings(self):
        engine = UnifiedIntelligenceEngine()
        answer = engine.ask("what are the risk limits?")
        assert answer["question"] == "what are the risk limits?"
        assert isinstance(answer["findings"], list)
        assert "caveats" in answer

    def test_ask_confidence_in_range(self):
        engine = UnifiedIntelligenceEngine()
        answer = engine.ask("what do we know?")
        assert 0.0 <= answer["confidence"] <= 1.0


class TestUnifiedEngineToolAccess:
    def test_agent_tool_without_bus_denied(self):
        engine = UnifiedIntelligenceEngine()
        out = engine.agent_tool(AgentRole.RESEARCH, "get_price", operator="dev")
        assert out["allowed"] is False

    def test_agent_tool_boundary_enforced(self):
        engine = UnifiedIntelligenceEngine()
        out = engine.agent_tool(AgentRole.RESEARCH, "place_order", operator="dev")
        assert out["allowed"] is False
        assert out["boundary"] == "agent"

    def test_attach_tool_bus(self):
        class Bus:
            def invoke(self, tool, **kw):
                class R:
                    allowed = True
                    value = 42
                    reason_codes = ()
                return R()

        engine = UnifiedIntelligenceEngine()
        engine.attach_tool_bus(Bus())
        assert engine.has_tool_bus is True
        out = engine.agent_tool(AgentRole.TRADING, "get_price", operator="dev")
        assert out["allowed"] is True
        assert out["value"] == 42


class TestUnifiedEngineIntrospection:
    def test_summary_shape(self):
        engine = UnifiedIntelligenceEngine()
        s = engine.summary()
        for key in ("agents", "tool_bus_attached", "knowledge", "experience",
                    "world", "capabilities", "blue_team", "missions_run"):
            assert key in s

    def test_to_dict_shape(self):
        engine = UnifiedIntelligenceEngine()
        d = engine.to_dict()
        for key in ("summary", "agents", "world", "capabilities",
                    "blue_team", "missions"):
            assert key in d

    def test_knowledge_survives_across_missions(self):
        engine = UnifiedIntelligenceEngine()
        engine.run_mission("first mission about risk", "obj")
        engine.run_mission("second mission about risk", "obj")
        assert engine.knowledge.node_count > 0
