# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A candidate is scored at its market's break-even, not only at 0.5.

The promotion gate asks one question at one threshold. Three arms were measured
at 0.5 and at the cost threshold, and the two answers disagreed in opposite
directions — the ensemble gained 2.1 points by moving off 0.5 and still sat under
the baseline. A report that carries only one number cannot say that, so the
walk-forward report now carries both, and the scores it was computed from.

These cases pin the arithmetic on synthetic rows, the honesty of the label
(pooled and per symbol both report whether each threshold *beat* the baseline
rather than only how far it moved), and the two refusals — a row set without the
cost ratio, and a ratio that is not a ratio.
"""

from __future__ import annotations

import pathlib
import sys

import numpy as np
import pandas as pd
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.train_multisymbol_adaptive import _cost_threshold_view, _fold_costs  # noqa: E402


def _rows(ratio: float, probs: list[float], labels: list[int], symbol: str = "XAUUSD") -> pd.DataFrame:
    return pd.DataFrame(
        {
            "symbol": symbol,
            "y": labels,
            "prob_up": probs,
            "cost_false_long": ratio,
        }
    )


# ── the arithmetic ────────────────────────────────────────────────────────────


def test_a_symmetric_market_puts_both_thresholds_in_the_same_place():
    rows = _rows(1.0, [0.60, 0.40, 0.55, 0.45], [1, 0, 1, 0])
    pooled = _cost_threshold_view(rows)["pooled"]
    assert pooled["threshold_mean"] == pytest.approx(0.5)
    assert pooled["accuracy_at_0_5"] == pooled["accuracy_at_cost_threshold"] == pytest.approx(1.0)


def test_a_cheaper_false_long_lowers_the_bar_for_going_long():
    """BTCUSD measured at 0.77: a long is cheaper to be wrong in, so the bar falls."""
    rows = _rows(0.77, [0.44, 0.40, 0.43, 0.46], [1, 0, 1, 0])
    pooled = _cost_threshold_view(rows)["pooled"]
    assert pooled["threshold_mean"] == pytest.approx(0.77 / 1.77, abs=1e-12)
    assert pooled["threshold_mean"] < 0.5
    # At 0.5 nothing was called up; at the cost threshold two of four were.
    assert pooled["predicted_up_rate_at_0_5"] == 0.0
    assert pooled["predicted_up_rate_at_cost_threshold"] == pytest.approx(0.5)


def test_a_dearer_false_long_raises_it():
    rows = _rows(1.3, [0.52, 0.48, 0.57, 0.51], [1, 0, 1, 0])
    pooled = _cost_threshold_view(rows)["pooled"]
    assert pooled["threshold_mean"] == pytest.approx(1.3 / 2.3, abs=1e-12)
    assert pooled["threshold_mean"] > 0.5
    assert pooled["predicted_up_rate_at_cost_threshold"] == pytest.approx(0.25)


def test_the_two_thresholds_can_disagree_about_whether_the_model_is_worth_anything():
    """The finding, as an inequality: better at the cost threshold, still behind.

    Ten rows, seven of them up, so always-up scores 0.70. At 0.5 the model calls
    nothing up and gets 0.30; at the 0.435 break-even it calls four up — the ones
    it was merely unsure about rather than the ones it disbelieved — and reaches
    0.70. That is a gain of forty points and still not a pass, which is the whole
    shape of the result this report was added to record.
    """
    probs = [0.20, 0.25, 0.30, 0.44, 0.45, 0.46, 0.47, 0.30, 0.33, 0.36]
    labels = [0, 0, 0, 1, 1, 1, 1, 1, 1, 1]
    rows = _rows(0.77, probs, labels)  # break-even 0.435
    pooled = _cost_threshold_view(rows)["pooled"]
    assert pooled["accuracy_at_0_5"] == pytest.approx(0.3)
    assert pooled["accuracy_at_cost_threshold"] == pytest.approx(0.7)
    assert pooled["majority_baseline_accuracy"] == pytest.approx(0.7)
    assert pooled["beats_majority_at_0_5"] is False
    assert pooled["beats_majority_at_cost_threshold"] is False, "equal to the baseline is not above it"
    assert pooled["delta_at_cost_threshold"] == pytest.approx(0.0)
    assert pooled["delta_at_cost_threshold"] > pooled["delta_at_0_5"]


def test_an_always_up_model_stops_being_able_to_act():
    """The observed failure mode: predictions UP with a confidence under the bar."""
    rows = _rows(2.5, [0.60] * 50, [1] * 30 + [0] * 20)
    pooled = _cost_threshold_view(rows)["pooled"]
    assert pooled["threshold_mean"] == pytest.approx(2.5 / 3.5)
    assert pooled["predicted_up_rate_at_0_5"] == 1.0
    assert pooled["predicted_up_rate_at_cost_threshold"] == 0.0


# ── the view is per symbol, not just pooled ──────────────────────────────────


def test_each_symbol_is_scored_at_its_own_threshold():
    frames = [
        _rows(0.77, [0.44, 0.40, 0.43, 0.46], [1, 0, 1, 0], symbol="BTCUSD"),
        _rows(1.30, [0.52, 0.48, 0.57, 0.51], [1, 0, 1, 0], symbol="XAUUSD"),
    ]
    view = _cost_threshold_view(pd.concat(frames, ignore_index=True))
    assert set(view["per_symbol"]) == {"BTCUSD", "XAUUSD"}
    assert view["per_symbol"]["BTCUSD"]["threshold_mean"] < 0.5 < view["per_symbol"]["XAUUSD"]["threshold_mean"]
    assert view["per_symbol"]["BTCUSD"]["n"] == view["per_symbol"]["XAUUSD"]["n"] == 4


def test_the_basis_string_says_where_the_costs_came_from():
    """A threshold quoted without its window is unreadable, so the window is named."""
    basis = _cost_threshold_view(_rows(1.0, [0.6, 0.4], [1, 0]))["basis"]
    assert "fit window" in basis
    assert "ratio / (ratio + 1)" in basis


# ── refusals ─────────────────────────────────────────────────────────────────


def test_a_frame_without_the_cost_ratio_is_refused_by_name():
    rows = _rows(1.0, [0.6, 0.4], [1, 0]).drop(columns=["cost_false_long"])
    with pytest.raises(ValueError, match="cost_false_long"):
        _cost_threshold_view(rows)


@pytest.mark.parametrize("bad", [0.0, -1.0, float("nan")])
def test_a_ratio_that_is_not_a_ratio_is_refused(bad):
    rows = _rows(bad, [0.6, 0.4], [1, 0])
    with pytest.raises(ValueError):
        _cost_threshold_view(rows)


def test_costs_are_measured_on_the_fit_window_and_not_pooled_across_symbols():
    panel = pd.DataFrame(
        {
            "symbol": ["XAUUSD"] * 6 + ["BTCUSD"] * 6,
            "timestamp": list(pd.date_range("2026-01-01", periods=6, freq="D", tz="UTC")) * 2,
            "close": [100, 101, 100.5, 101.5, 100.8, 101.9] + [100, 90, 95, 85, 92, 88],
        }
    )
    costs = _fold_costs(panel, panel.index)
    assert set(costs) == {"BTCUSD", "XAUUSD"}
    # Gold drifts up gently; bitcoin falls hard, so its false long is dearer.
    assert costs["BTCUSD"]["false_long"] > costs["XAUUSD"]["false_long"]
    assert "mean up-move" in costs["XAUUSD"]["rationale"]
    assert costs["XAUUSD"]["false_short"] == 1.0


def test_a_one_directional_symbol_says_so_rather_than_inventing_the_side():
    panel = pd.DataFrame(
        {
            "symbol": ["ETHUSD"] * 6,
            "timestamp": pd.date_range("2026-01-01", periods=6, freq="D", tz="UTC"),
            "close": [100, 101, 102, 103, 104, 105],
        }
    )
    measured = _fold_costs(panel, panel.index)["ETHUSD"]
    assert "copied" in measured["rationale"]
    assert measured["false_long"] == pytest.approx(1.0)
