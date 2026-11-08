# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Graph intelligence (domains 26/27): hand-computed scores, no look-ahead, no write-back, measured AUC."""

from __future__ import annotations

import math
import pathlib
import random
from datetime import UTC, datetime, timedelta

import pytest

from ai.graph import (
    TypedGraph,
    adamic_adar,
    common_neighbours,
    evaluate_scorers,
    from_memory,
    jaccard,
    label_propagation,
    normalise,
    preferential_attachment,
    propose_merges,
    suggest_links,
)
from ai.memory import graph as memory_graph

T0 = datetime(2026, 1, 1, tzinfo=UTC)


def _small() -> TypedGraph:
    # a-c a-d b-c b-d b-e d-f on days 0..5; d has degree 3 (a, b, f), c has degree 2
    g = TypedGraph()
    for i, (x, y) in enumerate([("a", "c"), ("a", "d"), ("b", "c"), ("b", "d"), ("b", "e"), ("d", "f")]):
        g.add_edge(x, "relates_to", y, T0 + timedelta(days=i))
    return g


def test_scores_match_hand_computation():
    adj = _small().adjacency()
    # N(a)={c,d}, N(b)={c,d,e}: shared {c,d}, union {c,d,e}
    assert common_neighbours(adj, "a", "b") == 2
    assert jaccard(adj, "a", "b") == pytest.approx(2 / 3)
    assert adamic_adar(adj, "a", "b") == pytest.approx(1 / math.log(2) + 1 / math.log(3))
    assert preferential_attachment(adj, "a", "b") == 6  # 2 * 3
    # a vs f: shared {d}, union {c,d}
    assert common_neighbours(adj, "a", "f") == 1
    assert jaccard(adj, "a", "f") == pytest.approx(0.5)
    assert adamic_adar(adj, "a", "f") == pytest.approx(1 / math.log(3))


def test_suggest_links_returns_score_and_explanation():
    out = suggest_links(_small(), "a", k=5, scorer="adamic_adar")
    assert [s.candidate for s in out] == ["b", "f"]
    assert out[0].score == pytest.approx(1 / math.log(2) + 1 / math.log(3))
    assert out[0].shared_neighbours == ("c", "d")
    assert out[1].shared_neighbours == ("d",)
    assert all(s.proposal_only for s in out)
    assert len(suggest_links(_small(), "a", k=1)) == 1
    with pytest.raises(ValueError):
        suggest_links(_small(), "a", scorer="nope")


def test_temporal_filter_uses_no_future_edges():
    g = _small()
    cut = T0 + timedelta(days=2)  # includes a-c, a-d, b-c only
    view = g.as_of(cut)
    assert len(view.edges) == 3 and "e" not in view and "f" not in view
    got = suggest_links(g, "a", k=5, scorer="common_neighbours", as_of=cut)
    # with b-d still in the future, a and b share only c
    assert [(s.candidate, s.score, s.shared_neighbours) for s in got] == [("b", 1.0, ("c",))]
    # without the filter the future edge changes the answer
    full = suggest_links(g, "a", k=5, scorer="common_neighbours")
    assert full[0].score == 2.0
    # boundary is inclusive; the source graph is untouched by filtering
    assert len(g.as_of(T0).edges) == 1
    assert len(g.edges) == 6


def test_memory_adapter_is_read_only(monkeypatch):
    memory_graph.reset_for_testing()
    memory_graph.link("job1", "produced", "report1", operator="op", source="t")
    memory_graph.link("job2", "produced", "report1", operator="op", source="t")
    memory_graph.link("job2", "produced", "report2", operator="op", source="t")
    before = [e.digest for e in memory_graph.evidence(operator="op")]
    # any write-back attempt from here on fails loudly
    monkeypatch.setattr(memory_graph, "link", lambda *a, **k: pytest.fail("write-back to memory"))
    g = from_memory("op", node_types={"report1": "report", "report2": "report", "job1": "job"})
    assert g.node_type("report1") == "report" and g.node_type("job2") == "entity"
    out = suggest_links(g, "job1", k=3)
    assert [s.candidate for s in out] == ["job2"]
    propose_merges(g)
    label_propagation(g)
    evaluate_scorers(g, seed=1)
    assert memory_graph.edge_count("op") == 3
    assert [e.digest for e in memory_graph.evidence(operator="op")] == before
    memory_graph.reset_for_testing()


def test_graph_modules_do_not_reference_the_memory_writer():
    root = pathlib.Path(__file__).resolve().parents[2] / "ai" / "graph"
    for path in root.glob("*.py"):
        text = path.read_text()
        assert "memory_graph.link(" not in text and "import link" not in text, path.name


def test_entity_resolution_proposes_but_does_not_apply():
    g = TypedGraph()
    for a, b in [("Acme Corp.", "x"), ("ACME Corporation", "x"), ("Acme Corp.", "y"), ("Globex", "x")]:
        g.add_edge(a, "relates_to", b, T0)
    g.add_node("Acme", "symbol")  # same normalised name, different type: never merged
    before = (g.nodes(), len(g.edges))
    assert normalise("  ACMÉ, Inc. ") == "acme"
    props = propose_merges(g, threshold=0.9)
    assert [(p.keep, p.drop) for p in props] == [("Acme Corp.", "ACME Corporation")]
    assert props[0].similarity == 1.0 and props[0].applied is False
    assert (g.nodes(), len(g.edges)) == before
    with pytest.raises(ValueError):
        propose_merges(g, threshold=0)


def _clustered(seed: int = 7, clusters: int = 4, size: int = 15, p_in: float = 0.5, p_out: float = 0.02) -> TypedGraph:
    rng = random.Random(seed)
    g = TypedGraph()
    nodes = [(f"n{c}_{i:02d}", c) for c in range(clusters) for i in range(size)]
    for name, _ in nodes:
        g.add_node(name)
    for i, (a, ca) in enumerate(nodes):
        for b, cb in nodes[i + 1 :]:
            if rng.random() < (p_in if ca == cb else p_out):
                g.add_edge(a, "relates_to", b, T0)
    return g


def test_label_propagation_is_deterministic_and_finds_clusters():
    g = _clustered()
    assert label_propagation(g, seed=3) == label_propagation(g, seed=3)
    comms = label_propagation(g, seed=3)
    assert all(len({m.split("_")[0] for m in c}) == 1 for c in comms)  # no community mixes clusters
    assert len(comms) <= 6
    assert label_propagation(TypedGraph()) == []


def test_seeded_auc_beats_random_on_clustered_graph():
    g = _clustered()
    a = evaluate_scorers(g, holdout=0.2, seed=11)
    assert a == evaluate_scorers(g, holdout=0.2, seed=11)  # reproducible
    assert set(a) == {"common_neighbours", "jaccard", "adamic_adar", "preferential_attachment"}
    for name in ("common_neighbours", "jaccard", "adamic_adar"):
        assert a[name] > 0.75, (name, a)
    # PA sees only degree; no quality claim, just a valid probability
    assert 0.0 <= a["preferential_attachment"] <= 1.0


def test_evaluation_respects_as_of():
    g = _clustered()
    late = TypedGraph()
    for e in g.edges:
        late.add_edge(e.src, e.relation, e.dst, T0 + timedelta(days=400))
    for e in g.edges[:40]:
        late.add_edge(e.src, e.relation, e.dst, T0)
    assert len(late.as_of(T0).pairs()) == 40
    assert evaluate_scorers(late, holdout=0.25, seed=2, as_of=T0)
