# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The C++ shim / latency optimisation gate refuses until every condition is met.

`execution/execution.py::_check_latency_opt_gate` is the only thing standing
between an unproven low-latency path and live orders. Injected on a copied
tree, each of these mutants passed all 188 execution tests: the unlock flag
ignored, the 500-fill paper threshold removed, and a failure to read the paper
gate state falling through to the live check. These tests pin each refusal.
"""

from __future__ import annotations

import pytest

import execution.execution as ex

pytestmark = pytest.mark.unit


class _Gate:
    """Stands in for PaperTradingGate with a chosen fill count."""

    def __init__(self, fill_count: int) -> None:
        self._state = {"fill_count": fill_count}


def _unlocked(monkeypatch: pytest.MonkeyPatch, *, live: int, paper_fills: int | None) -> None:
    monkeypatch.setattr(ex, "_LATENCY_OPT_UNLOCKED", True)
    monkeypatch.setattr(ex, "_LATENCY_OPT_MIN_LIVE_FILLS", 100)
    monkeypatch.setenv("LIVE_FILL_COUNT", str(live))
    import research.pipeline.paper_trading_gate as ptg

    if paper_fills is None:
        monkeypatch.setattr(ptg, "PaperTradingGate", _Broken)
    else:
        monkeypatch.setattr(ptg, "PaperTradingGate", lambda: _Gate(paper_fills))


class _Broken:
    def __init__(self, *args, **kwargs) -> None:
        raise OSError("paper gate state unreadable")


def test_the_flag_off_refuses_even_when_every_count_is_met(monkeypatch):
    # Every count is met, so only the flag can refuse. Without the paper gate
    # patched, a mutant that ignores the flag would be refused by the real state
    # file and the test would pass for the wrong reason.
    _unlocked(monkeypatch, live=10_000, paper_fills=10_000)
    monkeypatch.setattr(ex, "_LATENCY_OPT_UNLOCKED", False)
    assert ex._check_latency_opt_gate() is False


def test_fewer_than_500_paper_fills_refuses(monkeypatch):
    _unlocked(monkeypatch, live=1000, paper_fills=499)
    assert ex._check_latency_opt_gate() is False


def test_fewer_than_the_live_minimum_refuses(monkeypatch):
    _unlocked(monkeypatch, live=99, paper_fills=500)
    assert ex._check_latency_opt_gate() is False


def test_every_condition_met_unlocks(monkeypatch):
    _unlocked(monkeypatch, live=100, paper_fills=500)
    assert ex._check_latency_opt_gate() is True


def test_an_unreadable_paper_gate_refuses_rather_than_falling_through(monkeypatch):
    # The live count is high enough to pass. The gate must still refuse,
    # because the paper condition could not be checked at all.
    _unlocked(monkeypatch, live=10_000, paper_fills=None)
    assert ex._check_latency_opt_gate() is False
