"""The filter measurement must be able to say "no", and must never promote.

The reading it re-measures (`ml_as_filter`, 61.7% and Sharpe 3.89) is the most
flattering number the model line has produced, and it came from one split. A tool
that exists to check a flattering number is only worth having if its verdict is
allowed to be unflattering, so most of this file is about the summary's negative
cases: one winning window, none, and the pooled-average trap where five good
windows hide a collapse in the sixth.

The last group pins the committed artefact: whatever the numbers are, the report
must still declare that it promotes nothing.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "ml" / "saved_models" / "ab_filter_walkforward.json"
SCRIPT = ROOT / "scripts" / "measure_ml_filter_walkforward.py"


def _module():
    spec = importlib.util.spec_from_file_location("measure_ml_filter_walkforward", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(spec.name, module)
    spec.loader.exec_module(module)
    return module


def _fold(module, *, baseline_sharpe, filter_sharpe, baseline_ret=None, filter_ret=None, ml_acc=0.5, base_acc=0.5):
    fold = module.Fold(end_fraction=0.5, bars=1000, oos_bars=252)
    fold.baseline = {
        "accuracy": base_acc,
        "sharpe": baseline_sharpe,
        "mean_return": baseline_ret if baseline_ret is not None else baseline_sharpe / 1000,
        "trades": 252,
    }
    fold.ml = {"accuracy": ml_acc, "sharpe": 0.0, "mean_return": 0.0, "trades": 252, "mean_confidence": 0.1}
    fold.ml_filter = {
        "accuracy": 0.6,
        "sharpe": filter_sharpe,
        "mean_return": filter_ret if filter_ret is not None else filter_sharpe / 1000,
        "trades": 100,
        "agreement_rate": 0.4,
    }
    return fold


def test_every_fold_winning_is_reported_as_consistent_not_proven():
    module = _module()
    folds = [_fold(module, baseline_sharpe=1.0, filter_sharpe=2.0) for _ in range(4)]
    summary = module.summarise(folds)
    assert summary["filter_beats_rule_sharpe"] == 4
    assert summary["folds_readable"] == 4
    assert "all 4 windows" in summary["verdict"]
    assert "still one series" in summary["verdict"], "a clean sweep must not read as a general result"


def test_a_majority_is_named_a_majority():
    module = _module()
    folds = [
        _fold(module, baseline_sharpe=1.0, filter_sharpe=2.0),
        _fold(module, baseline_sharpe=1.0, filter_sharpe=2.0),
        _fold(module, baseline_sharpe=2.0, filter_sharpe=1.0),
    ]
    summary = module.summarise(folds)
    assert summary["filter_beats_rule_sharpe"] == 2
    assert "a majority, not a property" in summary["verdict"]


def test_the_pooled_average_cannot_hide_a_collapse():
    """Five wins and one large loss must not average into "wins slightly"."""
    module = _module()
    folds = [_fold(module, baseline_sharpe=1.0, filter_sharpe=1.2) for _ in range(5)]
    folds.append(_fold(module, baseline_sharpe=-1.3, filter_sharpe=-9.0))
    summary = module.summarise(folds)
    assert summary["filter_beats_rule_sharpe"] == 5
    assert "5 of 6" in summary["verdict"]


def test_a_single_winning_window_is_called_out():
    module = _module()
    folds = [
        _fold(module, baseline_sharpe=2.0, filter_sharpe=2.5),
        _fold(module, baseline_sharpe=1.0, filter_sharpe=0.5),
        _fold(module, baseline_sharpe=1.5, filter_sharpe=1.0),
    ]
    summary = module.summarise(folds)
    assert "only 1 of 3" in summary["verdict"]
    assert "does not generalise" in summary["verdict"]


def test_never_winning_is_reported_plainly():
    module = _module()
    folds = [_fold(module, baseline_sharpe=2.0, filter_sharpe=1.0) for _ in range(3)]
    summary = module.summarise(folds)
    assert "never beat the rule" in summary["verdict"]


def test_unreadable_folds_are_absence_of_measurement_not_absence_of_effect():
    module = _module()
    broken = module.Fold(end_fraction=0.6, error="ValueError: Too few samples after feature build")
    summary = module.summarise([broken])
    assert summary["folds_readable"] == 0
    assert summary["folds_unreadable"] == 1
    assert "never measured" in summary["verdict"]
    assert "not the same as measuring that it is absent" in summary["verdict"]


def test_the_summary_counts_ml_alone_separately_from_the_filter():
    """The two questions are different and the report must not conflate them."""
    module = _module()
    folds = [
        _fold(module, baseline_sharpe=1.0, filter_sharpe=2.0, ml_acc=0.45, base_acc=0.55),
        _fold(module, baseline_sharpe=1.0, filter_sharpe=2.0, ml_acc=0.60, base_acc=0.55),
    ]
    summary = module.summarise(folds)
    assert summary["ml_beats_rule_accuracy"] == 1
    assert summary["filter_beats_rule_sharpe"] == 2


# ── the committed artefact ──────────────────────────────────────────────────


def test_the_committed_report_promotes_nothing():
    if not REPORT.exists():
        pytest.skip("walk-forward report not committed in this checkout")
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    assert report["promotion"].startswith("none")
    assert report["summary"]["folds_readable"] >= 1
    assert "promoted" not in report and "active_version" not in report


def test_the_committed_report_agrees_with_itself():
    """The verdict must be re-derivable from the folds it ships."""
    if not REPORT.exists():
        pytest.skip("walk-forward report not committed in this checkout")
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    summary = report["summary"]
    readable = [f for f in report["folds"] if f["error"] is None and f["baseline"]]
    assert summary["folds_readable"] == len(readable)
    wins = sum(1 for f in readable if f["ml_filter"]["sharpe"] > f["baseline"]["sharpe"])
    assert summary["filter_beats_rule_sharpe"] == wins
    if readable:
        assert f"{wins} of {len(readable)}" in summary["verdict"] or wins == len(readable)


def test_the_measurement_script_does_not_import_the_registry():
    """A measurement tool that can reach the registry can become a promotion tool."""
    source = SCRIPT.read_text(encoding="utf-8")
    assert "model_registry" not in source
    assert "current.pkl" not in source
