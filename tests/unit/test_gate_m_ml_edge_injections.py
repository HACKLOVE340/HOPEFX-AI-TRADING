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
    environment = os.environ.copy()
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

    def test_the_lift_floor_is_still_not_live_decoration(self) -> None:
        """Was `xfail(strict=True)` for ADR 0058's economics clause.

        It now passes, but NOT because the lift floor started working — the gate
        fails earlier, on prediction health. Asserting the reason keeps this test
        honest: an xfail that starts passing because a different check fired is
        exactly the kind of green that means nothing.
        """
        result = _run(AB_MIN_LIFT="0.99")
        assert result.returncode != 0
        assert "predictions are unusable" in result.stdout or "lift" in result.stdout

    def test_the_committed_model_does_NOT_pass_and_that_is_the_finding(self) -> None:
        """This assertion is INVERTED from what it was, deliberately.

        It used to assert `returncode == 0` and `"carried by economics"` — that
        Gate M passed on the committed data. Measured 2026-11-14: it passed
        because the ML arm emits "up" for 97% of OOS bars. Its costed Sharpe of
        2.889 was the base rate traded long, and its -1.2pp accuracy "loss" was
        arithmetic. A regression guard that goes green on a model which cannot
        classify is the precise failure this gate exists to prevent.

        So Gate M now fails on the committed data, and that red is the correct
        signal: there is a real defect in the ML pipeline. See
        docs/audit/RETRAIN-COLLAPSE-ROOT-CAUSE.md.
        """
        result = _run()
        assert result.returncode != 0, (
            "Gate M passed on a model whose predictions are degenerate. Either the "
            "ML pipeline was genuinely fixed (then update this test and the root-cause "
            "document) or the health check was weakened."
        )
        assert "predictions are unusable" in result.stdout, result.stdout[-800:]
        assert "DEGENERATE" in result.stdout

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
