# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Gate M must fail a model that has no real edge (ADR 0075, accepted by 0077).

## What was wrong

Gate M could pass a model that knows nothing:

* Its accuracy clause compared the ML only with the trend rule, at
  ``AB_MIN_LIFT = 0.0``. Beating a weak rule by one bar was a pass, while the
  strongest trivial predictor, *always predict the majority class*, was never
  consulted. On a window where gold rose on 55% of bars, always-up scores 0.55.
* Nothing asked whether the win was larger than noise. Labels are 5-bar forward
  returns, so neighbouring rows overlap and a one-bar win is not evidence.
* The cost it charged was the configured 2.5 bps. The paper broker's own fills
  measured 4.1 bps (ml/saved_models/paper_evidence.json, fill against mid).

## What these tests pin

``_edge_check`` recomputes the verdict from the per-bar out-of-sample series the
A/B now records, so the gate does not trust a precomputed boolean:

1. The ML must beat EVERY simple baseline (always-up, always-down, the trend
   rule) on accuracy, with the 95% lower bound of a paired moving-block
   bootstrap above zero. Requiring all of them to reject is an
   intersection-union test, so no multiple-comparison correction is needed.
2. Its AUC lower bound must be above 0.5 (the repo's base-rate rule).
3. After the measured cost is charged on every trade, the ML's mean return and
   Sharpe must be above zero and above always-long and the rule.

Every missing or unmeasurable input refuses. A test that a model with an edge
PASSES is here too: a gate that refuses everything is not a measurement.
"""

from __future__ import annotations

import json
import sys
import types
from pathlib import Path

import numpy as np
import pytest

pytestmark = [pytest.mark.unit]

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "ci"))

import gate_m_ml_edge as gate_m

N = 756  # three years of daily OOS bars, as the gate's A/B uses
BLOCK = 5  # the label horizon


def _series(
    *,
    ml_accuracy: float,
    rule_accuracy: float = 0.50,
    up_share: float = 0.55,
    move: float = 0.01,
    seed: int = 1,
    proba: np.ndarray | None = None,
) -> dict[str, list[float]]:
    """A synthetic OOS window: labels, ML probabilities, rule calls, forward returns.

    ``move`` is the size of every forward return; its sign follows the label,
    so a correct call earns ``move`` and a wrong one loses it, before costs.
    """
    rng = np.random.default_rng(seed)
    y = (rng.random(N) < up_share).astype(int)
    if proba is None:
        correct = rng.random(N) < ml_accuracy
        pred = np.where(correct, y, 1 - y)
        proba = np.where(pred == 1, 0.5 + 0.3 * rng.random(N) + 1e-6, 0.5 - 0.3 * rng.random(N) - 1e-6)
    rule_correct = rng.random(N) < rule_accuracy
    rule = np.where(rule_correct, y, 1 - y)
    fwd = np.where(y == 1, move, -move) * (0.5 + rng.random(N))
    return {
        "y": y.tolist(),
        "ml_proba": np.clip(proba, 0.0, 1.0).tolist(),
        "baseline_pred": rule.tolist(),
        "fwd_return": fwd.tolist(),
    }


def _report(series: dict[str, list[float]] | None) -> dict[str, object]:
    report: dict[str, object] = {"horizon": BLOCK}
    if series is not None:
        report["oos_series"] = series
    return report


def _edge(series: dict[str, list[float]] | None, cost_bps: float = 4.1) -> dict[str, object]:
    return gate_m._edge_check(_report(series), cost_bps, block=BLOCK)


# ─────────────────────────────────────────────────────────────────────────────
# The cost the gate charges is the one the paper broker measured
# ─────────────────────────────────────────────────────────────────────────────


class TestTheCostIsTheMeasuredOne:
    def test_the_committed_evidence_measures_more_than_the_configured_cost(self) -> None:
        measured = gate_m._measured_cost_bps()
        assert measured is not None, "paper_evidence.json no longer records a measured cost"
        assert measured > 2.5, f"measured {measured} bps — the 2.5 bps assumption is no longer the optimistic one"
        assert abs(measured - 4.106) < 0.01, measured

    def test_unset_means_the_measured_cost(self) -> None:
        cost, problem = gate_m._resolve_cost_bps("", 4.1)
        assert problem is None and cost == pytest.approx(4.1)

    @pytest.mark.parametrize("value", ["0", "2.5", "4.0"])
    def test_an_override_cannot_charge_less_than_was_measured(self, value: str) -> None:
        cost, problem = gate_m._resolve_cost_bps(value, 4.1)
        assert cost is None
        assert problem and "less than" in problem

    def test_an_override_may_charge_more(self) -> None:
        cost, problem = gate_m._resolve_cost_bps("6", 4.1)
        assert problem is None and cost == pytest.approx(6.0)

    @pytest.mark.parametrize("value", ["nan", "inf", "-1", "abc"])
    def test_a_malformed_override_is_refused(self, value: str) -> None:
        cost, problem = gate_m._resolve_cost_bps(value, 4.1)
        assert cost is None and problem

    def test_no_measured_cost_fails_closed_even_with_an_override(self) -> None:
        cost, problem = gate_m._resolve_cost_bps("10", None)
        assert cost is None
        assert problem and "measured" in problem

    @pytest.mark.parametrize(
        "content",
        [
            "not json",
            json.dumps({"summary": {}}),
            json.dumps({"summary": {"measured_cost_bps_per_trade": "4.1"}}),
            json.dumps({"summary": {"measured_cost_bps_per_trade": float("nan")}}),
            json.dumps({"summary": {"measured_cost_bps_per_trade": -1}}),
            json.dumps({"summary": {"measured_cost_bps_per_trade": True}}),
        ],
    )
    def test_unreadable_evidence_is_no_measurement(self, tmp_path: Path, content: str) -> None:
        path = tmp_path / "paper_evidence.json"
        path.write_text(content)
        assert gate_m._measured_cost_bps(path) is None

    def test_a_missing_evidence_file_is_no_measurement(self, tmp_path: Path) -> None:
        assert gate_m._measured_cost_bps(tmp_path / "absent.json") is None


# ─────────────────────────────────────────────────────────────────────────────
# A model with no edge fails
# ─────────────────────────────────────────────────────────────────────────────


class TestAModelWithNoEdgeFails:
    def test_a_model_that_guesses_fails(self) -> None:
        rng = np.random.default_rng(7)
        edge = _edge(_series(ml_accuracy=0.0, proba=rng.random(N)))
        assert edge["passed"] is False
        assert any("always_up" in f for f in edge["failures"]), edge["failures"]
        assert any("AUC" in f for f in edge["failures"]), edge["failures"]

    def test_a_model_that_copies_the_majority_fails(self) -> None:
        """Always says up. Its accuracy IS always-up's, so the paired win is zero."""
        rng = np.random.default_rng(8)
        edge = _edge(_series(ml_accuracy=0.0, proba=0.55 + 0.04 * rng.random(N)))
        assert edge["passed"] is False
        assert edge["accuracy"]["always_up"]["ci_low"] <= 0.0, edge["accuracy"]
        assert any("always_up" in f for f in edge["failures"]), edge["failures"]

    def test_beating_the_rule_alone_is_not_an_edge(self) -> None:
        """The old gate's accuracy clause: lift over the rule >= 0. Here the ML
        beats a coin-flip rule by a wide margin and still does not beat
        always-up, which scores the window's 65% up share."""
        edge = _edge(_series(ml_accuracy=0.60, rule_accuracy=0.50, up_share=0.65, seed=3))
        acc = edge["accuracy"]
        assert acc["ml"] > acc["rule"]["accuracy"], acc
        assert edge["passed"] is False
        assert any("always_up" in f for f in edge["failures"]), edge["failures"]

    def test_a_win_inside_the_noise_fails(self) -> None:
        """ML and rule are equally good; a small point-estimate win is not evidence."""
        edge = _edge(_series(ml_accuracy=0.70, rule_accuracy=0.69, seed=4))
        assert edge["passed"] is False
        assert any("rule" in f for f in edge["failures"]), edge["failures"]


class TestAnEdgeThatOnlyExistsWithoutCostsFails:
    def test_moves_smaller_than_the_cost_fail(self) -> None:
        """A real accuracy edge on moves of about 1 bp: profitable gross, a loss
        once 4.1 bps is charged per trade."""
        series = _series(ml_accuracy=0.70, move=0.0001, seed=5)
        edge = _edge(series, cost_bps=4.1)
        assert edge["passed"] is False
        assert edge["economics"]["ml"]["mean_return"] < 0.0, edge["economics"]
        assert any("after 4.1 bps" in f for f in edge["failures"]), edge["failures"]

    def test_the_same_model_passes_when_costs_are_ignored(self) -> None:
        """The control that shows the cost, and only the cost, refused it."""
        series = _series(ml_accuracy=0.70, move=0.0001, seed=5)
        assert _edge(series, cost_bps=0.0)["passed"] is True


class TestAModelWithAnEdgePasses:
    def test_a_strong_accurate_model_passes(self) -> None:
        edge = _edge(_series(ml_accuracy=0.70, seed=6))
        assert edge["passed"] is True, edge["failures"]
        assert edge["failures"] == []
        assert edge["cost_bps"] == pytest.approx(4.1)
        for name in ("always_up", "always_down", "rule"):
            assert edge["accuracy"][name]["ci_low"] > 0.0, edge["accuracy"]
        assert edge["auc_ci_low"] > 0.5


class TestAnUnmeasurableSeriesRefuses:
    def test_no_series_fails_closed(self) -> None:
        edge = _edge(None)
        assert edge["passed"] is False
        assert any("oos_series" in f for f in edge["failures"]), edge["failures"]

    def test_mismatched_lengths_fail_closed(self) -> None:
        series = _series(ml_accuracy=0.70, seed=6)
        series["fwd_return"] = series["fwd_return"][:-1]
        assert _edge(series)["passed"] is False

    @pytest.mark.parametrize("field", ["ml_proba", "fwd_return"])
    def test_a_non_finite_value_fails_closed(self, field: str) -> None:
        series = _series(ml_accuracy=0.70, seed=6)
        series[field][10] = float("nan")
        edge = _edge(series)
        assert edge["passed"] is False
        assert any("finite" in f for f in edge["failures"]), edge["failures"]

    def test_labels_that_are_not_binary_fail_closed(self) -> None:
        series = _series(ml_accuracy=0.70, seed=6)
        series["y"][0] = 2
        assert _edge(series)["passed"] is False

    def test_a_window_too_short_for_the_bootstrap_fails_closed(self) -> None:
        series = {k: v[: 2 * BLOCK - 1] for k, v in _series(ml_accuracy=0.70, seed=6).items()}
        edge = _edge(series)
        assert edge["passed"] is False


class TestTheLuckCheckIsAlwaysRequired:
    def test_an_edge_with_a_failed_luck_check_fails(self) -> None:
        edge = _edge(_series(ml_accuracy=0.70, seed=6))
        luck = {"passed": False, "failures": ["deflated Sharpe 0.40 < required 0.95 over N=12 recorded trials"]}
        failures = gate_m._real_edge_failures(edge, luck)
        assert failures and any("deflated Sharpe" in f for f in failures), failures

    def test_an_edge_with_a_passed_luck_check_has_no_failures(self) -> None:
        edge = _edge(_series(ml_accuracy=0.70, seed=6))
        assert gate_m._real_edge_failures(edge, {"passed": True, "failures": []}) == []

    def test_a_missing_luck_check_fails(self) -> None:
        edge = _edge(_series(ml_accuracy=0.70, seed=6))
        assert gate_m._real_edge_failures(edge, None)


# ─────────────────────────────────────────────────────────────────────────────
# The whole gate: main() with the A/B replaced by a crafted report
# ─────────────────────────────────────────────────────────────────────────────


def _ledger(path: Path, returns: list[float]) -> None:
    from ml.validation import trial_ledger

    m = float(np.mean(returns))
    sd = float(np.std(returns))
    for i, sr in enumerate([m / sd, m / sd - 0.001]):
        trial_ledger.append(path, {"trial": i}, {"sharpe": sr, "n_obs": len(returns), "skew": 0.0, "kurtosis": 3.0})


def _full_report(series: dict[str, list[float]], cost_bps: float) -> dict[str, object]:
    """A report shaped like ml.ab_baseline's, built from the series itself, that
    passes the OLD verdict (accuracy lift over the rule >= 0)."""
    y = np.asarray(series["y"])
    proba = np.asarray(series["ml_proba"])
    ml_pred = (proba >= 0.5).astype(int)
    rule = np.asarray(series["baseline_pred"])
    fwd = np.asarray(series["fwd_return"])
    ml_pnl = np.where(ml_pred == 1, 1.0, -1.0) * fwd - cost_bps / 10_000.0
    rule_pnl = np.where(rule == 1, 1.0, -1.0) * fwd - cost_bps / 10_000.0
    ml_acc = float(np.mean(ml_pred == y))
    rule_acc = float(np.mean(rule == y))
    return {
        "horizon": BLOCK,
        "dev_only": True,
        "last_bar_read": "2024-07-09",
        "window_end": "2024-07-09",
        "prediction_health": {"healthy": True, "up_share": float(ml_pred.mean()), "distinct": 700},
        "leakage": {"purged": True, "purge_bars": BLOCK, "horizon": BLOCK},
        "ml_accuracy_lift": round(ml_acc - rule_acc, 4),
        "ml": {
            "accuracy": round(ml_acc, 4),
            "sharpe": float(ml_pnl.mean() / ml_pnl.std(ddof=1) * np.sqrt(252)),
            "mean_return": float(ml_pnl.mean()),
            "trade_returns": ml_pnl.tolist(),
        },
        "baseline": {
            "accuracy": round(rule_acc, 4),
            "sharpe": float(rule_pnl.mean() / rule_pnl.std(ddof=1) * np.sqrt(252)),
            "mean_return": float(rule_pnl.mean()),
        },
        "oos_series": series,
    }


@pytest.fixture
def run_main(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Run gate_m.main() with ml.ab_baseline replaced by a writer of ``report``."""
    report_path = tmp_path / "ab_baseline_report.json"
    ledger = tmp_path / "trials.jsonl"
    monkeypatch.setattr(gate_m, "REPORT_PATH", report_path)
    monkeypatch.setitem(sys.modules, "xgboost", types.ModuleType("xgboost"))
    monkeypatch.setitem(sys.modules, "sklearn", types.ModuleType("sklearn"))
    for var in ("AB_COST_BPS", "AB_END_DATE", "AB_MIN_LIFT", "AB_MIN_ML_ACC", "AB_CSV"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("AB_TRIAL_LEDGER", str(ledger))
    calls: list[list[str]] = []

    def go(report: dict[str, object]) -> int:
        def fake_run(cmd, cwd=None, check=False):
            calls.append(list(cmd))
            report_path.write_text(json.dumps(report))
            return types.SimpleNamespace(returncode=0)

        monkeypatch.setattr(gate_m.subprocess, "run", fake_run)
        _ledger(ledger, report["ml"]["trade_returns"])  # type: ignore[index]
        return gate_m.main()

    go.calls = calls  # type: ignore[attr-defined]
    return go


class TestTheWholeGate:
    def test_a_no_edge_model_that_passed_the_old_verdict_now_fails(self, run_main, capsys) -> None:
        """Beats a coin-flip rule (so the old accuracy clause carried it) and
        loses to always-up on a 65%-up window."""
        cost = gate_m._measured_cost_bps()
        report = _full_report(_series(ml_accuracy=0.60, rule_accuracy=0.50, up_share=0.65, seed=3), cost)
        failures, carried = gate_m._evaluate(report, 0.0, 0.52)
        assert failures == [] and carried == "accuracy", "the fixture must pass the old verdict to prove anything"
        assert run_main(report) == 1
        out = capsys.readouterr().out
        assert "Gate M FAILED" in out
        assert "always_up" in out

    def test_a_cost_free_only_edge_fails(self, run_main, capsys) -> None:
        cost = gate_m._measured_cost_bps()
        report = _full_report(_series(ml_accuracy=0.70, move=0.0001, seed=5), cost)
        assert run_main(report) == 1
        assert "after" in capsys.readouterr().out

    def test_a_model_with_an_edge_passes(self, run_main, capsys) -> None:
        cost = gate_m._measured_cost_bps()
        report = _full_report(_series(ml_accuracy=0.70, seed=6), cost)
        code = run_main(report)
        out = capsys.readouterr().out
        assert code == 0, out
        assert "Gate M PASSED" in out

    def test_the_measured_cost_is_what_the_a_b_is_asked_to_charge(self, run_main) -> None:
        cost = gate_m._measured_cost_bps()
        run_main(_full_report(_series(ml_accuracy=0.70, seed=6), cost))
        cmd = run_main.calls[-1]
        charged = float(cmd[cmd.index("--cost-bps") + 1])
        assert charged == pytest.approx(cost)
        assert charged > 2.5

    def test_a_report_without_the_series_fails(self, run_main, capsys) -> None:
        cost = gate_m._measured_cost_bps()
        report = _full_report(_series(ml_accuracy=0.70, seed=6), cost)
        del report["oos_series"]
        assert run_main(report) == 1
        assert "oos_series" in capsys.readouterr().out


class TestTheABRecordsTheSeries:
    """ml.ab_baseline must write what the gate recomputes from. Needs XGBoost."""

    def test_run_ab_records_an_aligned_oos_series(self) -> None:
        pytest.importorskip("xgboost")
        pytest.importorskip("sklearn")
        from ml.ab_baseline import _synthetic_ohlcv, run_ab

        report = run_ab(_synthetic_ohlcv(1500), horizon=5, oos_years=1.0, n_estimators=20, cost_bps=4.1)
        series = report["oos_series"]
        n = report["oos_bars"]
        assert set(series) == {"y", "ml_proba", "baseline_pred", "fwd_return"}
        assert all(len(v) == n for v in series.values())
        assert set(series["y"]) <= {0, 1} and set(series["baseline_pred"]) <= {0, 1}
        assert all(np.isfinite(series["fwd_return"])) and all(0.0 <= p <= 1.0 for p in series["ml_proba"])
        ml_pred = (np.asarray(series["ml_proba"]) >= 0.5).astype(int)
        assert float(np.mean(ml_pred == np.asarray(series["y"]))) == pytest.approx(report["ml"]["accuracy"], abs=1e-4)


# ─────────────────────────────────────────────────────────────────────────────
# The cost stress (owner decision 2026-12-12): always reported, never gated
# ─────────────────────────────────────────────────────────────────────────────


class TestTheCostStressIsReportedNotGated:
    def test_the_stress_cost_is_six_bps(self) -> None:
        from ml.trade_costs import STRESS_COST_BPS

        assert STRESS_COST_BPS == 6.0

    def test_a_model_profitable_at_the_measured_cost_but_not_at_six_bps(self) -> None:
        """Moves sized so the edge survives 4.1 bps and not 6 bps."""
        series = _series(ml_accuracy=0.70, move=0.00145, seed=6)
        assert _edge(series, cost_bps=4.1)["passed"] is True
        stress = gate_m._cost_stress(_report(series), 4.1, block=BLOCK)
        assert stress["cost_bps"] == 6.0
        assert stress["profitable"] is False, stress
        assert "NOT profitable" in stress["line"] and "not gated" in stress["line"]

    def test_the_stress_never_charges_less_than_the_gate(self) -> None:
        stress = gate_m._cost_stress(_report(_series(ml_accuracy=0.70, seed=6)), 9.0, block=BLOCK)
        assert stress["cost_bps"] == 9.0

    def test_an_unmeasurable_series_reports_unmeasured(self) -> None:
        stress = gate_m._cost_stress(_report(None), 4.1, block=BLOCK)
        assert stress["profitable"] is None and "Unmeasured" in stress["line"]

    def test_the_whole_gate_prints_the_stress_and_still_passes(self, run_main, capsys) -> None:
        cost = gate_m._measured_cost_bps()
        report = _full_report(_series(ml_accuracy=0.70, move=0.00145, seed=6), cost)
        code = run_main(report)
        out = capsys.readouterr().out
        assert code == 0, out
        assert "cost stress at 6.00 bps" in out and "NOT profitable" in out
