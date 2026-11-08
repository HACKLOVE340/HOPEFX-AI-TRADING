"""Tree search, thoughts, self-correction and exact arithmetic (crosswalk 3.4.x)."""

from __future__ import annotations

import ast
from fractions import Fraction
from pathlib import Path

import pytest

from ai.deliberation import ThoughtGraph, mcts, self_correct, tree_of_thoughts
from ai.reasoning.arithmetic import ArithmeticError_, check_claim, evaluate

ROOT = Path(__file__).resolve().parents[2]


class Nim:
    """Take 1-3 from a pile; whoever takes the last stone wins. State=(pile, player)."""

    def actions(self, s):
        return [a for a in (1, 2, 3) if a <= s[0]]

    def step(self, s, a):
        return (s[0] - a, 1 - s[1])

    def is_terminal(self, s):
        return s[0] == 0

    def reward(self, s):
        # player 0 is the searcher; the player who just moved (1 - s[1]) took the last stone
        return 1.0 if (1 - s[1]) == 0 else 0.0


def test_mcts_finds_the_winning_nim_move():
    # From 10, the winning move leaves a multiple of 4: take 2.
    res = mcts(Nim(), (10, 0), iterations=3000, seed=1)
    assert res.best_action == 2
    assert sum(res.visits.values()) == 3000
    assert res.kind == "estimate"


def test_mcts_is_seeded():
    a = mcts(Nim(), (7, 0), iterations=500, seed=3)
    b = mcts(Nim(), (7, 0), iterations=500, seed=3)
    assert a.visits == b.visits


def test_mcts_refuses_terminal_root():
    with pytest.raises(ValueError):
        mcts(Nim(), (0, 0))


def test_tree_of_thoughts_reaches_target_and_records_pruning():
    target = 24

    def propose(path):
        cur = int(path[-1])
        return [str(cur + 3), str(cur * 2), str(cur - 1)]

    def score(path):
        return -abs(target - int(path[-1]))

    res = tree_of_thoughts("3", propose, score, lambda p: int(p[-1]) == target, beam_width=2, max_depth=6)
    assert res.solution is not None and res.solution[-1] == "24"
    assert any(not kept for _, _, kept in res.trace), "pruned branches must be recorded"


def test_tree_of_thoughts_returns_none_when_unsolved():
    res = tree_of_thoughts("x", lambda p: ["y"], lambda p: 0.0, lambda p: False, max_depth=2)
    assert res.solution is None


def test_thought_graph_aggregates_and_refuses_unknown_parent():
    g = ThoughtGraph()
    g.add("a", "gold rises on lower real yields")
    g.add("b", "dollar weakens")
    g.aggregate("c", ["a", "b"], lambda xs: " AND ".join(xs))
    assert g.parents("c") == ("a", "b")
    assert g.ancestors("c") == {"a", "b"}
    g.refine("c", lambda s: s + " (both macro)")
    assert g.revisions("c")
    g.score(len)
    assert g.best()[0] == "c"
    with pytest.raises(KeyError):
        g.add("d", "x", ["missing"])
    with pytest.raises(ValueError):
        g.aggregate("e", ["a"], "".join)


def test_self_correct_only_accepts_verified_answer():
    drafts = iter(["5", "6", "7"])
    res = self_correct("2+4", lambda t, f: next(drafts), lambda t, a: (a == str(evaluate(t)), "recompute"))
    assert res.accepted and res.answer == "6" and len(res.attempts) == 2


def test_self_correct_never_returns_a_failing_draft():
    res = self_correct("q", lambda t, f: "wrong", lambda t, a: (False, "no"), max_attempts=2)
    assert not res.accepted and res.answer is None and len(res.attempts) == 2


def test_arithmetic_is_exact():
    assert evaluate("0.1 + 0.2") == Fraction(3, 10)
    assert evaluate("2^10 - max(1, 3) * abs(-2)") == 1018
    assert check_claim("2350.5 * 0.01 = 23.505").correct
    assert not check_claim("1/3 * 3 = 0.99").correct
    assert check_claim("1/3 * 3 = 0.99", abs_tolerance="0.01").correct


@pytest.mark.parametrize("bad", ["__import__('os')", "a + 1", "2 ** 100000", "open('x')", "[1,2]"])
def test_arithmetic_refuses_unsafe(bad):
    with pytest.raises(ArithmeticError_):
        evaluate(bad)


def test_deliberation_is_not_wired_into_trading():
    banned = ("risk", "execution", "brokers", "backtesting", "core.decision", "strategies")
    for f in [*(ROOT / "ai/deliberation").glob("*.py"), ROOT / "ai/reasoning/arithmetic.py"]:
        for node in ast.walk(ast.parse(f.read_text())):
            mods = []
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                mods = [node.module or ""]
            for m in mods:
                assert not m.startswith(banned), f"{f.name} imports {m}"
