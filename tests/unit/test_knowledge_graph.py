"""§VI — Knowledge fabric tests."""

from __future__ import annotations

import json
import os
import tempfile

import pytest

from ai.memory.knowledge_graph import (
    KnowledgeEdge,
    KnowledgeGraph,
    KnowledgeNode,
)


@pytest.fixture
def kg():
    return KnowledgeGraph()


class TestNodes:
    def test_add_node(self, kg):
        node = kg.add_node("n1", "knowledge", "Gold trends", "Gold is trending up")
        assert node.node_id == "n1"
        assert kg.node_count == 1

    def test_add_node_with_metadata(self, kg):
        node = kg.add_node("n1", "decision", "Use paper mode", "safer",
                           metadata={"approver": "owner"}, confidence=0.9)
        assert node.metadata["approver"] == "owner"
        assert node.confidence == 0.9

    def test_get_node(self, kg):
        kg.add_node("n1", "knowledge", "label", "content")
        assert kg.get_node("n1").label == "label"
        assert kg.get_node("missing") is None

    def test_node_types(self, kg):
        kg.add_node("a", "knowledge", "k", "c")
        kg.add_node("b", "decision", "d", "c")
        assert set(kg.types) == {"knowledge", "decision"}

    def test_verify_node(self, kg):
        kg.add_node("n1", "knowledge", "l", "c", verified=False)
        assert kg.verify_node("n1") is True
        assert kg.get_node("n1").verified is True
        assert kg.verify_node("missing") is False

    def test_update_confidence(self, kg):
        kg.add_node("n1", "knowledge", "l", "c", confidence=0.5)
        assert kg.update_confidence("n1", 0.95) is True
        assert kg.get_node("n1").confidence == 0.95

    def test_confidence_clamped(self, kg):
        kg.add_node("n1", "knowledge", "l", "c", confidence=0.5)
        kg.update_confidence("n1", 5.0)
        assert kg.get_node("n1").confidence == 1.0
        kg.update_confidence("n1", -3.0)
        assert kg.get_node("n1").confidence == 0.0


class TestEdges:
    def test_add_edge(self, kg):
        kg.add_node("a", "knowledge", "A", "c")
        kg.add_node("b", "knowledge", "B", "c")
        edge = kg.add_edge("a", "b", "depends_on")
        assert edge.relation == "depends_on"
        assert kg.edge_count == 1

    def test_edge_requires_both_nodes(self, kg):
        kg.add_node("a", "knowledge", "A", "c")
        with pytest.raises(ValueError):
            kg.add_edge("a", "missing", "depends_on")

    def test_get_related(self, kg):
        kg.add_node("a", "knowledge", "A", "c")
        kg.add_node("b", "knowledge", "B", "c")
        kg.add_edge("a", "b", "supports")
        related = kg.get_related("a")
        assert any(r[2] == "supports" for r in related)

    def test_contradiction_tracking(self, kg):
        kg.add_node("a", "knowledge", "A", "c")
        kg.add_node("b", "knowledge", "B", "c")
        kg.mark_contradiction("a", "b", "conflicting prices")
        contradictions = kg.get_contradictions()
        assert len(contradictions) == 1
        assert contradictions[0][2] == "conflicting prices"


class TestRecords:
    def test_record_decision(self, kg):
        node = kg.record_decision("d1", "Use Langfuse", "observability", approver="owner")
        assert node.node_type == "decision"
        assert node.verified is True
        assert node.metadata["approver"] == "owner"

    def test_pending_decision_not_verified(self, kg):
        node = kg.record_decision("d1", "Try X", "reason", status="proposed")
        assert node.verified is False

    def test_get_decisions_by_status(self, kg):
        kg.record_decision("d1", "A", "r", status="approved")
        kg.record_decision("d2", "B", "r", status="proposed")
        assert len(kg.get_decisions("approved")) == 1
        assert len(kg.get_decisions()) == 2

    def test_record_lesson(self, kg):
        node = kg.record_lesson("l1", "Always check synthetic data", severity="warning")
        assert node.node_type == "lesson"
        assert node.metadata["severity"] == "warning"

    def test_record_mission_outcome_with_lessons(self, kg):
        kg.record_mission_outcome(
            "o1", "mission one", "went well", success=True,
            lessons=["lesson a", "lesson b"],
        )
        assert len(kg.query_by_type("lesson")) == 2
        assert len(kg.query_by_type("mission")) == 1
        # Lessons linked to the outcome
        related = kg.get_related("o1_lesson_0")
        assert any(r[1] == "o1" for r in related)


class TestQueries:
    def test_query_by_type(self, kg):
        kg.add_node("a", "knowledge", "k", "c")
        kg.add_node("b", "decision", "d", "c")
        assert len(kg.query_by_type("knowledge")) == 1

    def test_query_by_label(self, kg):
        kg.add_node("a", "knowledge", "Gold price dynamics", "c")
        assert len(kg.query_by_label("gold")) == 1
        assert len(kg.query_by_label("GOLD", case_sensitive=True)) == 0

    def test_search_ranks_by_confidence(self, kg):
        kg.add_node("low", "knowledge", "risk limits low", "c", confidence=0.3)
        kg.add_node("high", "knowledge", "risk limits high", "c", confidence=0.9)
        results = kg.search("risk limits")
        assert results[0].node_id == "high"

    def test_search_limit(self, kg):
        for i in range(20):
            kg.add_node(f"n{i}", "knowledge", "match", "c")
        assert len(kg.search("match", limit=5)) == 5

    def test_get_lessons_by_severity(self, kg):
        kg.record_lesson("l1", "a", severity="warning")
        kg.record_lesson("l2", "b", severity="info")
        assert len(kg.get_lessons("warning")) == 1


class TestStats:
    def test_stats_counts(self, kg):
        kg.add_node("a", "knowledge", "k", "c", verified=True)
        kg.add_node("b", "decision", "d", "c", verified=False, confidence=0.5)
        stats = kg.get_stats()
        assert stats["node_count"] == 2
        assert stats["verified_count"] == 1
        assert stats["verified_percentage"] == 50.0
        assert stats["type_counts"]["knowledge"] == 1

    def test_empty_stats(self, kg):
        stats = kg.get_stats()
        assert stats["node_count"] == 0
        assert stats["avg_confidence"] == 0.0


class TestPersistence:
    def test_export_json_valid(self, kg):
        kg.add_node("a", "knowledge", "k", "c")
        data = json.loads(kg.export_json())
        assert len(data["nodes"]) == 1
        assert "stats" in data

    def test_persist_and_reload(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "kg.json")
            kg1 = KnowledgeGraph(persist_path=path)
            kg1.add_node("a", "knowledge", "label a", "content a", confidence=0.7)
            kg1.add_node("b", "decision", "label b", "content b")
            kg1.add_edge("a", "b", "supports")
            assert os.path.exists(path)

            kg2 = KnowledgeGraph(persist_path=path)
            assert kg2.node_count == 2
            assert kg2.edge_count == 1
            assert kg2.get_node("a").confidence == 0.7
            assert kg2.get_node("a").label == "label a"

    def test_no_persist_path_is_fine(self, kg):
        kg.add_node("a", "knowledge", "k", "c")
        assert kg.node_count == 1


class TestDataclasses:
    def test_node_to_dict(self):
        node = KnowledgeNode("n", "knowledge", "l", "c", confidence=0.5)
        d = node.to_dict()
        assert d["node_id"] == "n"
        assert d["confidence"] == 0.5
        assert d["created_at"] > 0

    def test_edge_timestamped(self):
        edge = KnowledgeEdge("a", "b", "rel")
        assert edge.created_at > 0


class TestKnowledgeRetriever:
    def test_retrieve_returns_text_for_agents(self):
        from ai.memory.knowledge_graph import KnowledgeRetriever
        kg = KnowledgeGraph()
        kg.add_node("a", "knowledge", "risk limits", "two percent per trade",
                    confidence=0.9)
        hits = KnowledgeRetriever(kg).retrieve("risk limits")
        assert len(hits) == 1
        assert "two percent per trade" in hits[0].text
        assert hits[0].node_type == "knowledge"

    def test_retrieve_respects_max_results(self):
        from ai.memory.knowledge_graph import KnowledgeRetriever
        kg = KnowledgeGraph()
        for i in range(10):
            kg.add_node(f"n{i}", "knowledge", "risk limits", "c", confidence=0.9)
        assert len(KnowledgeRetriever(kg).retrieve("risk limits", max_results=3)) == 3

    def test_verified_only_filter(self):
        from ai.memory.knowledge_graph import KnowledgeRetriever
        kg = KnowledgeGraph()
        kg.add_node("v", "knowledge", "risk", "c", verified=True, confidence=0.9)
        kg.add_node("u", "knowledge", "risk", "c", verified=False, confidence=0.9)
        hits = KnowledgeRetriever(kg, verified_only=True).retrieve("risk")
        assert len(hits) == 1
        assert hits[0].node_id == "v"

    def test_min_confidence_filter(self):
        from ai.memory.knowledge_graph import KnowledgeRetriever
        kg = KnowledgeGraph()
        kg.add_node("a", "knowledge", "risk", "c", confidence=0.9)
        kg.add_node("b", "knowledge", "risk", "c", confidence=0.2)
        hits = KnowledgeRetriever(kg, min_confidence=0.5).retrieve("risk")
        assert [h.node_id for h in hits] == ["a"]

    def test_empty_graph_returns_nothing(self):
        from ai.memory.knowledge_graph import KnowledgeRetriever
        assert KnowledgeRetriever(KnowledgeGraph()).retrieve("anything") == []
