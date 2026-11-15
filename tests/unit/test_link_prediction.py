"""Link-prediction scorers and link suggestions over a TypedGraph.

Covers the four scorers (common_neighbours, jaccard, adamic_adar,
preferential_attachment), the SCORERS registry, suggest_links ordering and
filtering, candidate_type filtering, as_of snapshots, and proposal-only
semantics.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime

import pytest

from ai.graph.link_prediction import (
    SCORERS,
    LinkSuggestion,
    adamic_adar,
    common_neighbours,
    jaccard,
    preferential_attachment,
    suggest_links,
)
from ai.graph.view import TypedGraph

TS = "2026-01-01"


def _add(g: TypedGraph, src: str, dst: str, ts: str = TS, *, dst_type: str = "entity") -> None:
    g.add_edge(src, "rel", dst, ts, dst_type=dst_type)


def _graph() -> TypedGraph:
    """A small graph: 1–2–3–4. Nodes 1 and 3 share neighbour 2; 1 and 4
    share nothing."""
    g = TypedGraph()
    for n in ("1", "2", "3", "4"):
        g.add_node(n)
    _add(g, "1", "2")
    _add(g, "2", "3")
    _add(g, "3", "4")
    return g


def _adj() -> dict[str, frozenset[str]]:
    return {
        "1": frozenset({"2"}),
        "2": frozenset({"1", "3"}),
        "3": frozenset({"2", "4"}),
        "4": frozenset({"3"}),
    }


# ── scorers ────────────────────────────────────────────────────────────


class TestScorers:
    def test_common_neighbours(self) -> None:
        adj = _adj()
        assert common_neighbours(adj, "1", "3") == 1.0  # share node 2
        assert common_neighbours(adj, "1", "4") == 0.0  # share nothing

    def test_jaccard(self) -> None:
        adj = _adj()
        # N(1)={2}, N(3)={2,4}: intersection=1, union=2 → 0.5
        assert jaccard(adj, "1", "3") == pytest.approx(0.5)
        # No shared neighbours → 0.0 (union is non-empty, intersection empty)
        assert jaccard(adj, "1", "4") == 0.0

    def test_jaccard_empty_union(self) -> None:
        # Two isolated nodes: union is empty → 0.0 (not a division error).
        adj = {"a": frozenset(), "b": frozenset()}
        assert jaccard(adj, "a", "b") == 0.0

    def test_adamic_adar(self) -> None:
        adj = _adj()
        # Shared neighbour is 2, degree 2 → 1/ln(2)
        expected = 1.0 / math.log(2)
        assert adamic_adar(adj, "1", "3") == pytest.approx(expected)
        assert adamic_adar(adj, "1", "4") == 0.0

    def test_preferential_attachment(self) -> None:
        adj = _adj()
        # deg(1)=1, deg(3)=2 → 1*2 = 2
        assert preferential_attachment(adj, "1", "3") == pytest.approx(2.0)

    def test_scorers_registry_is_complete(self) -> None:
        assert set(SCORERS) == {
            "common_neighbours",
            "jaccard",
            "adamic_adar",
            "preferential_attachment",
        }
        for fn in SCORERS.values():
            assert callable(fn)


# ── suggest_links ─────────────────────────────────────────────────────


class TestSuggestLinks:
    def test_returns_proposals_sorted_by_score(self) -> None:
        g = _graph()
        suggestions = suggest_links(g, "1", k=5, scorer="common_neighbours")
        # Node 1's only non-neighbour with a shared neighbour is 3.
        assert len(suggestions) == 1
        s = suggestions[0]
        assert isinstance(s, LinkSuggestion)
        assert s.node == "1"
        assert s.candidate == "3"
        assert s.score == pytest.approx(1.0)
        assert s.shared_neighbours == ("2",)

    def test_skips_existing_neighbours_and_self(self) -> None:
        g = _graph()
        # Node 2's neighbours are 1 and 3; only 4 is a candidate.
        suggestions = suggest_links(g, "2", k=10)
        candidates = {s.candidate for s in suggestions}
        assert "1" not in candidates  # existing neighbour
        assert "2" not in candidates  # self
        assert "4" in candidates  # shares neighbour 3

    def test_skips_candidates_with_no_shared_neighbour(self) -> None:
        g = _graph()
        # Node 1 and node 4 share no neighbours; node 4 should not appear.
        suggestions = suggest_links(g, "1", k=10, scorer="common_neighbours")
        candidates = {s.candidate for s in suggestions}
        assert "4" not in candidates

    def test_unknown_node_returns_empty(self) -> None:
        g = _graph()
        assert suggest_links(g, "nonexistent") == []

    def test_unknown_scorer_raises(self) -> None:
        g = _graph()
        with pytest.raises(ValueError, match="unknown scorer"):
            suggest_links(g, "1", scorer="nope")

    def test_k_caps_results(self) -> None:
        # Hub h connected to x and to n0..n5. x's only neighbour is h; every
        # n_i shares h with x, so they are all candidates.
        g = TypedGraph()
        g.add_node("h")
        g.add_node("x")
        for i in range(6):
            g.add_node(f"n{i}")
            _add(g, "h", f"n{i}")
        _add(g, "h", "x")
        suggestions = suggest_links(g, "x", k=3, scorer="common_neighbours")
        assert len(suggestions) == 3

    def test_candidate_type_filter(self) -> None:
        # Hub h connected to x, a, b. x's only neighbour is h; a and b are
        # non-neighbours of x that share h.
        g = TypedGraph()
        g.add_node("h", node_type="hub")
        g.add_node("x", node_type="entity")
        g.add_node("a", node_type="entity")
        g.add_node("b", node_type="entity")
        _add(g, "h", "a", dst_type="entity")
        _add(g, "h", "b", dst_type="entity")
        _add(g, "h", "x", dst_type="entity")
        # Only entity-typed candidates.
        suggestions = suggest_links(
            g, "x", k=10, candidate_type="entity"
        )
        assert {s.candidate for s in suggestions} == {"a", "b"}

    def test_proposals_are_not_applied(self) -> None:
        g = _graph()
        before = len(g.edges)
        suggest_links(g, "1", k=10)
        # Suggestions are proposals only; no edge was written.
        assert len(g.edges) == before

    def test_proposal_only_flag(self) -> None:
        g = _graph()
        for s in suggest_links(g, "1", k=10):
            assert s.proposal_only is True

    def test_as_of_uses_snapshot(self) -> None:
        g = TypedGraph()
        for n in ("1", "2", "3"):
            g.add_node(n)
        _add(g, "1", "2", ts="2026-01-01")
        _add(g, "2", "3", ts="2026-06-01")
        # At 2026-01-01, edge 2–3 does not exist yet, so 3 is not a candidate.
        t1 = datetime(2026, 1, 1, tzinfo=UTC)
        early = suggest_links(g, "1", k=10, as_of=t1)
        assert {s.candidate for s in early} == set()
        # At 2026-06-01, edge 2–3 exists, so 3 shares neighbour 2 with 1.
        t2 = datetime(2026, 6, 1, tzinfo=UTC)
        late = suggest_links(g, "1", k=10, as_of=t2)
        assert {s.candidate for s in late} == {"3"}

    def test_ties_break_by_candidate_id(self) -> None:
        # Hub h connected to x, zeta, alpha. x's only neighbour is h; zeta and
        # alpha are non-neighbours of x that share h (identical scores).
        g = TypedGraph()
        g.add_node("h")
        g.add_node("x")
        g.add_node("zeta")
        g.add_node("alpha")
        _add(g, "h", "zeta")
        _add(g, "h", "alpha")
        _add(g, "h", "x")
        suggestions = suggest_links(
            g, "x", k=2, scorer="preferential_attachment"
        )
        assert [s.candidate for s in suggestions] == ["alpha", "zeta"]
