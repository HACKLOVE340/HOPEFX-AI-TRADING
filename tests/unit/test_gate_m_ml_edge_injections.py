# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Gate M — the guard that notices when the ML edge disappears.

It runs an A/B against a rule baseline on a leakage-safe out-of-sample split and
fails when the model stops winning. It had no test.

## A skip is not a pass — the defect this file exists for

The gate exited **0** when its dataset was missing:

    $ AB_CSV=data/does_not_exist.csv python scripts/ci/gate_m_ml_edge.py
    Gate M SKIPPED — dataset not found: data/does_not_exist.csv
    $ echo $?
    0

That was deliberate, to avoid flakiness, and it was the wrong trade. The dataset
is **committed to this repository** — 478 KB, tracked — so it is present in every
checkout, and its absence means a rename, a deletion or a mis-set `AB_CSV`, not
an environmental quirk. A gate that measures nothing and reports success is the
exact shape of control this codebase has now found eight times.

It fails closed now, with `AB_ALLOW_SKIP=1` as an explicit local opt-out. Rule 2:
an unmeasured value is absent, never zero — and "the ML edge is intact" must not
look identical to "nobody checked".

## Thresholds are proven live, not assumed

Setting an impossible floor must fail. Otherwise the comparison is decorative and
a real regression would pass just as quietly.
"""

from __future__ import annotations

import os
import subprocess  # nosec B404 — runs the gate under test, fixed argument list
import sys
from pathlib import Path

import pytest

pytestmark = [pytest.mark.unit]

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "ci"))

import gate_m_ml_edge as gate_m

REPO = Path(__file__).resolve().parents[2]
GATE = REPO / "scripts" / "ci" / "gate_m_ml_edge.py"
DATASET = REPO / "data" / "XAUUSD_40Y.csv"


def _run(**env: str) -> subprocess.CompletedProcess[str]:
    import tempfile

    environment = os.environ.copy()
    # Never append a test run to the COMMITTED trial ledger.
    environment["AB_TRIAL_LEDGER"] = str(Path(tempfile.mkdtemp()) / "trials.jsonl")
    environment.update(env)
    return subprocess.run(  # nosec B603 — fixed argument list, no shell
        [sys.executable, str(GATE)],
        cwd=str(REPO),
        capture_output=True,
        text=True,
        env=environment,
        check=False,
    )


class TestTheDatasetIsCommittedSoAbsenceIsADefect:
    """The premise the fail-closed decision rests on. If the dataset stops being
    tracked, that decision needs revisiting and this test is the trigger."""

    def test_the_dataset_is_present(self) -> None:
        assert DATASET.exists(), f"{DATASET.relative_to(REPO)} is missing"

    def test_the_dataset_is_tracked_by_git(self) -> None:
        result = subprocess.run(  # nosec B603 — fixed argument list, no shell
            ["git", "ls-files", "--error-unmatch", str(DATASET.relative_to(REPO))],
            cwd=str(REPO),
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, (
            "the A/B dataset is no longer tracked by git. Gate M fails closed on a missing "
            "dataset because it is committed; if that changed, revisit AB_ALLOW_SKIP."
        )


class TestAnUnmeasuredRunIsNotAPass:
    def test_a_missing_dataset_fails_the_gate(self) -> None:
        result = _run(AB_CSV="data/does_not_exist.csv", AB_ALLOW_SKIP="")
        assert result.returncode != 0, "a missing dataset exited 0 — the ML edge guard is off and CI is green"
        assert "could not measure" in result.stdout

    def test_the_documented_opt_out_still_skips(self) -> None:
        # The other half: the escape hatch has to work, or people delete the
        # check instead of setting the variable.
        result = _run(AB_CSV="data/does_not_exist.csv", AB_ALLOW_SKIP="1")
        assert result.returncode == 0
        assert "SKIPPED" in result.stdout

    @pytest.mark.parametrize("value", ["1", "true", "TRUE", "yes"])
    def test_the_opt_out_accepts_the_obvious_spellings(self, value: str) -> None:
        assert _run(AB_CSV="data/nope.csv", AB_ALLOW_SKIP=value).returncode == 0

    @pytest.mark.parametrize("value", ["0", "false", "no", ""])
    def test_anything_else_does_not_open_the_hatch(self, value: str) -> None:
        assert _run(AB_CSV="data/nope.csv", AB_ALLOW_SKIP=value).returncode != 0


class TestMalformedThresholdsAreRefused:
    @pytest.mark.parametrize(
        ("env", "value"),
        [("AB_MIN_ML_ACC", "not-a-number"), ("AB_MIN_LIFT", "nan"), ("AB_MIN_ML_ACC", "1.5")],
    )
    def test_a_threshold_that_cannot_be_honoured_fails_fast(self, env: str, value: str) -> None:
        result = _run(**{env: value})
        assert result.returncode != 0, f"{env}={value} was accepted"


@pytest.mark.slow
class TestTheThresholdComparisonIsLive:
    """Runs the real A/B, so it is marked slow. Without this the fast tests above
    prove only that the gate refuses bad input — not that it ever compares
    anything, which is the thing it exists to do."""

    def test_an_unreachable_accuracy_floor_fails(self) -> None:
        result = _run(AB_MIN_ML_ACC="0.99")
        assert result.returncode != 0, "an impossible accuracy floor passed — the threshold is decorative"

    def test_the_committed_model_gets_the_combined_verdict(self, tmp_path: Path) -> None:
        """The verdict on the committed data, development bars only (owner, 2026-11-30).

        Scored on bars before ml.benchmark.data.FROZEN_TEST_START, the
        calibrated output was 99.7% "up". The calibration guard (7b8d8fd6f) now
        refuses it with prediction health's own criteria and falls back to the
        raw output, which is healthy (measured 2026-11-30: up_share 0.665, 756
        distinct). That honest classifier scores 0.503, below the 0.52 coin
        floor, so the gate refuses on accuracy. Economics never rescues a coin.
        If this starts passing, find out why before changing it.
        """
        from ml.benchmark.data import FROZEN_TEST_START

        result = _run(AB_END_DATE="2024-07-09", AB_TRIAL_LEDGER=str(tmp_path / "runs.jsonl"))
        assert result.returncode != 0, result.stdout[-800:]
        assert "predictions are unusable" not in result.stdout, result.stdout[-800:]
        assert "< floor 0.520" in result.stdout, result.stdout[-800:]
        import json

        report = json.loads((REPO / "ml" / "saved_models" / "ab_baseline_report.json").read_text())
        assert report["dev_only"] is True
        assert report["last_bar_read"] < FROZEN_TEST_START.isoformat(), report["last_bar_read"]

    def test_a_window_reaching_the_frozen_split_is_refused(self) -> None:
        result = _run(AB_END_DATE="2024-07-10")
        assert result.returncode != 0
        assert "frozen test split" in result.stdout, result.stdout[-800:]


class TestTheRescopedVerdict:
    """ADR 0058's decision table, tested against crafted reports so the whole
    matrix is covered without an XGBoost run per case."""

    @staticmethod
    def _report(
        lift: float,
        ml_sharpe: float,
        base_sharpe: float,
        ml_mr: float,
        base_mr: float,
        ml_acc: float = 0.60,
    ) -> dict[str, object]:
        return {
            # A health block is now REQUIRED: a model whose output does not depend
            # on its input cannot earn a verdict in either direction, and a
            # missing measurement is not a pass. These tests are about the
            # economics logic, so the fixture declares a healthy classifier —
            # `TestPredictionHealthDecidesTheVerdict` covers the other case.
            "prediction_health": {"healthy": True, "up_share": 0.55, "distinct": 40},
            # An economics pass now needs a measured luck-check (owner,
            # 2026-11-30); `TestTheLuckCheck` covers its failures.
            "luck_check": {"passed": True, "failures": [], "psr": 0.99, "dsr": 0.99, "n_trials": 10},
            "ml_accuracy_lift": lift,
            "ml": {"accuracy": ml_acc, "sharpe": ml_sharpe, "mean_return": ml_mr},
            "baseline": {"accuracy": 0.58, "sharpe": base_sharpe, "mean_return": base_mr},
        }

    def test_accuracy_lift_passes_on_its_own(self) -> None:
        failures, carried = gate_m._evaluate(self._report(0.02, 2.0, 3.0, 0.001, 0.002), 0.0, 0.52)
        assert failures == []
        assert carried == "accuracy"

    def test_accuracy_miss_with_both_economics_wins_is_carried(self) -> None:
        # The live 2026-11-05 numbers: accuracy -1.2pp, both economics better.
        failures, carried = gate_m._evaluate(self._report(-0.0119, 3.03, 2.86, 0.00553, 0.00523), 0.0, 0.52)
        assert failures == []
        assert carried == "economics"

    def test_one_flattering_metric_is_not_an_edge(self) -> None:
        failures, carried = gate_m._evaluate(self._report(-0.0119, 3.03, 2.86, 0.001, 0.00523), 0.0, 0.52)
        assert failures, "a single better metric must not carry the verdict"
        assert "mean_return" in failures[0]
        assert carried == ""

    def test_neither_dimension_wins_fails(self) -> None:
        failures, _ = gate_m._evaluate(self._report(-0.0119, 2.0, 2.86, 0.001, 0.00523), 0.0, 0.52)
        assert len(failures) == 1
        assert "do not carry it" in failures[0]

    def test_the_coin_floor_is_absolute(self) -> None:
        # Economics never rescues a coin: the floor fires even with both
        # economics measures winning.
        failures, carried = gate_m._evaluate(self._report(0.02, 9.0, 1.0, 0.9, 0.001, ml_acc=0.40), 0.0, 0.52)
        assert failures and "floor" in failures[0]
        assert carried == ""

    def test_a_report_without_economics_fails_closed(self) -> None:
        report: dict[str, object] = {
            "ml_accuracy_lift": 0.03,
            "ml": {"accuracy": 0.60},
            "baseline": {"accuracy": 0.58},
        }
        failures, carried = gate_m._evaluate(report, 0.0, 0.52)
        assert failures and "failing closed" in failures[0]
        assert carried == ""

    def test_non_finite_metrics_fail(self) -> None:
        failures, _ = gate_m._evaluate(self._report(float("nan"), 2.0, 3.0, 0.001, 0.002), 0.0, 0.52)
        assert failures and "finite" in failures[0]


class TestTheLiftFloorStandsAlone:
    """The accuracy-lift floor must fail BY ITSELF when economics cannot carry.

    A live run cannot show this on the committed data today: prediction health
    refuses first. So the floor is proven on a crafted healthy report whose
    economics are forced to fail (the luck-check refuses)."""

    @staticmethod
    def _report(lift: float) -> dict[str, object]:
        return {
            "prediction_health": {"healthy": True},
            "luck_check": {"passed": False, "failures": ["probabilistic Sharpe 0.5 < required 1.0"]},
            "ml_accuracy_lift": lift,
            "ml": {"accuracy": 0.60, "sharpe": 3.0, "mean_return": 0.005},
            "baseline": {"accuracy": 0.60 - lift, "sharpe": 2.0, "mean_return": 0.004},
        }

    def test_an_impossible_lift_floor_fails_with_economics_forced_to_fail(self) -> None:
        failures, carried = gate_m._evaluate(self._report(0.02), 0.99, 0.52)
        assert carried == ""
        assert failures and "ML lift +0.020 < required +0.990" in failures[0]

    def test_the_same_report_passes_on_accuracy_when_the_floor_is_met(self) -> None:
        failures, carried = gate_m._evaluate(self._report(0.02), 0.01, 0.52)
        assert failures == [] and carried == "accuracy"


class TestTheLuckCheck:
    """Owner decision 2026-11-30, "Profit + luck-check": a pass carried by
    economics must also clear PSR, a trial-count DSR and the purged split.
    Anything Unmeasured refuses."""

    @staticmethod
    def _econ_report(luck: object) -> dict[str, object]:
        report: dict[str, object] = {
            "prediction_health": {"healthy": True},
            "ml_accuracy_lift": -0.005,
            "ml": {"accuracy": 0.58, "sharpe": 3.0, "mean_return": 0.005},
            "baseline": {"accuracy": 0.586, "sharpe": 2.5, "mean_return": 0.004},
        }
        if luck is not None:
            report["luck_check"] = luck
        return report

    def test_economics_without_a_luck_check_fails_closed(self) -> None:
        failures, carried = gate_m._evaluate(self._econ_report(None), 0.0, 0.52)
        assert failures and "luck-check" in failures[0]
        assert carried == ""

    def test_a_failed_luck_check_refuses_the_economics_pass(self) -> None:
        luck = {"passed": False, "failures": ["deflated Sharpe is Unmeasured: 1 finished run(s)"]}
        failures, carried = gate_m._evaluate(self._econ_report(luck), 0.0, 0.52)
        assert failures and "Unmeasured" in failures[0]
        assert carried == ""

    def test_an_accuracy_pass_does_not_need_the_luck_check(self) -> None:
        report = self._econ_report(None)
        report["ml_accuracy_lift"] = 0.02
        failures, carried = gate_m._evaluate(report, 0.0, 0.52)
        assert failures == [] and carried == "accuracy"

    @staticmethod
    def _returns(n: int = 756, mean: float = 0.0012, seed: int = 3) -> list[float]:
        import random

        rng = random.Random(seed)
        return [rng.gauss(mean, 0.01) for _ in range(n)]

    @staticmethod
    def _store(path: Path, sharpes: list[float], best_moments: tuple[int, float, float]) -> None:
        from ml.validation import trial_ledger

        best = max(sharpes)
        for i, sr in enumerate(sharpes):
            n, sk, ku = best_moments if sr == best else (300, 0.0, 3.0)
            trial_ledger.append(path, {"trial": i}, {"sharpe": sr, "n_obs": n, "skew": sk, "kurtosis": ku})

    def _purged(self) -> dict[str, object]:
        return {"purged": True, "purge_bars": 5, "horizon": 5}

    def test_a_lucky_single_run_sharpe_with_high_n_fails_the_dsr(self, tmp_path: Path) -> None:
        """The injection: the same returns pass PSR, but the best of 500 recorded
        trials is what a skill-less search produces, and the DSR refuses it."""
        import random

        rets = self._returns()
        m = sum(rets) / len(rets)
        sd = (sum((r - m) ** 2 for r in rets) / len(rets)) ** 0.5
        best = m / sd
        rng = random.Random(9)
        trials = [rng.gauss(0.0, 0.04) for _ in range(499)] + [best]
        self._store(tmp_path / "runs.jsonl", trials, (len(rets), 0.0, 3.0))
        report = {"ml": {"trade_returns": rets}, "leakage": self._purged()}
        luck = gate_m._luck_check(report, tmp_path / "runs.jsonl", min_psr=0.95, min_dsr=0.95)
        assert luck["psr"] >= 0.95, luck
        assert luck["n_trials"] == 500
        assert luck["passed"] is False
        assert any("deflated Sharpe" in f for f in luck["failures"]), luck

    def test_the_same_run_with_few_similar_trials_passes(self, tmp_path: Path) -> None:
        rets = self._returns()
        m = sum(rets) / len(rets)
        sd = (sum((r - m) ** 2 for r in rets) / len(rets)) ** 0.5
        self._store(tmp_path / "runs.jsonl", [m / sd, m / sd - 0.001], (len(rets), 0.0, 3.0))
        report = {"ml": {"trade_returns": rets}, "leakage": self._purged()}
        luck = gate_m._luck_check(report, tmp_path / "runs.jsonl", min_psr=0.95, min_dsr=0.95)
        assert luck["passed"] is True, luck

    def test_an_empty_trial_store_is_unmeasured_and_refuses(self, tmp_path: Path) -> None:
        report = {"ml": {"trade_returns": self._returns()}, "leakage": self._purged()}
        luck = gate_m._luck_check(report, tmp_path / "none.jsonl", min_psr=0.95, min_dsr=0.95)
        assert luck["passed"] is False
        assert luck["dsr"] is None
        assert any("deflated Sharpe is Unmeasured" in f for f in luck["failures"])

    def test_missing_returns_make_psr_unmeasured(self, tmp_path: Path) -> None:
        luck = gate_m._luck_check(
            {"ml": {}, "leakage": self._purged()}, tmp_path / "x.jsonl", min_psr=0.95, min_dsr=0.95
        )
        assert luck["passed"] is False and luck["psr"] is None
        assert any("probabilistic Sharpe is Unmeasured" in f for f in luck["failures"])

    @pytest.mark.parametrize(
        "leak",
        [None, {"purged": False, "purge_bars": 0, "horizon": 5}, {"purged": True, "purge_bars": 2, "horizon": 5}],
    )
    def test_an_unpurged_or_unrecorded_split_refuses(self, tmp_path: Path, leak: object) -> None:
        report: dict[str, object] = {"ml": {"trade_returns": self._returns()}}
        if leak is not None:
            report["leakage"] = leak
        luck = gate_m._luck_check(report, tmp_path / "x.jsonl", min_psr=0.95, min_dsr=0.95)
        assert luck["passed"] is False
        assert any("purged" in f for f in luck["failures"]), luck
