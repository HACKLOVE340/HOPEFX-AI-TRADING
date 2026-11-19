# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""P1-6: the validation gate must be fed measurements, not assumptions.

`ml/research_validation_gate.py` refuses to activate a candidate unless five
booleans hold. Before this module, nothing computed them — every call site and
every test passed literal ``True``, which is how a fail-closed gate can have
full coverage and never have prevented anything.

These tests pin the property that matters: **absent evidence must not read as
passing evidence.** The gate maps ``unmeasured`` to ``False``, and the report
keeps the distinction between "failed" and "nobody measured it" so an operator
can tell them apart.
"""

from __future__ import annotations

import pytest

from ml.measured_validation_evidence import (
    MAX_SHARPE_SE,
    MIN_TRADES,
    assess_candidate,
    cost_check,
    family_correction_summary,
    leakage_check,
    quality_check,
    replay_check,
    walk_forward_check,
)


def _complete_good_evidence() -> dict:
    """Every measurement supplied and genuinely clearing its bar."""
    return {
        "replay": {"deterministic": True, "matches_reported": True},
        "walk_forward": {"n_folds": 5, "n_oos_folds": 5, "oos_positive": True},
        "leakage": {"checked": True, "contaminated": False},
        "costs": {"net_expectancy_bps": 1.2, "n_trades": MIN_TRADES + 50},
        "quality": {
            "sharpe_se": 0.04,
            "family": {"surviving_benjamini_hochberg": ["candidate"]},
        },
    }


# ─────────────────────────────────────────────────────────────────────────────
# The central property: absent evidence is not passing evidence
# ─────────────────────────────────────────────────────────────────────────────


def test_a_candidate_with_no_evidence_at_all_cannot_pass():
    """The old failure mode: booleans defaulted to True somewhere upstream."""
    assessment = assess_candidate()

    assert assessment.passed is False
    assert set(assessment.unmeasured) == {
        "replay",
        "walk_forward",
        "leakage_check",
        "slippage_costs",
        "model_quality",
    }
    assert assessment.failed == (), "nothing was measured, so nothing 'failed' either"


def test_every_check_is_false_when_unmeasured_but_reported_as_unmeasured():
    """Fail-closed, with the reason visible rather than indistinguishable from failure."""
    for check in (
        replay_check(None),
        walk_forward_check(None),
        leakage_check(None),
        cost_check(None),
        quality_check(None),
    ):
        assert check.passed is False, f"{check.name} passed with no measurement"
        assert check.outcome == "unmeasured"
        assert "not supplied" in check.detail


def test_fully_measured_good_evidence_passes_the_gate():
    """And the machinery is capable of a positive result."""
    assessment = assess_candidate(**_complete_good_evidence())

    assert assessment.passed is True, [c.as_dict() for c in assessment.checks]
    assert assessment.unmeasured == ()
    assert assessment.failed == ()


# ─────────────────────────────────────────────────────────────────────────────
# Each check rejects the thing it is supposed to reject
# ─────────────────────────────────────────────────────────────────────────────


def test_a_profitable_candidate_with_too_few_trades_fails_the_cost_check():
    """Statistical claims need sample size; 40 trades cannot support one."""
    check = cost_check({"net_expectancy_bps": 5.0, "n_trades": 40})

    assert check.passed is False
    assert "did not clear the bar" in check.detail


def test_a_candidate_with_negative_net_expectancy_fails_even_with_many_trades():
    check = cost_check({"net_expectancy_bps": -0.5, "n_trades": 5000})
    assert check.passed is False


def test_bar_accuracy_is_not_accepted_as_cost_evidence():
    """The specific confusion the old gate could not catch.

    Evidence carrying only accuracy has no ``net_expectancy_bps``, so it cannot
    clear a cost check — which is correct, because accuracy does not know what a
    round trip costs.
    """
    check = cost_check({"oos_accuracy": 0.58, "n_trades": 5000})
    assert check.passed is False
    assert check.outcome == "failed"


def test_missing_sharpe_standard_error_fails_the_quality_check():
    check = quality_check({"sharpe_se": None, "family": {"surviving_benjamini_hochberg": ["x"]}})
    assert check.passed is False


def test_a_wide_sharpe_standard_error_fails_the_quality_check():
    check = quality_check(
        {"sharpe_se": MAX_SHARPE_SE + 0.01, "family": {"surviving_benjamini_hochberg": ["x"]}}
    )
    assert check.passed is False
    assert "did not clear the bar" in check.detail


def test_quality_requires_survival_of_a_family_correction():
    """A good Sharpe measured in isolation cannot clear a family-level bar.

    This is the P1-6 rule in one check: significance claimed without a family is
    significance presumed.
    """
    no_family = quality_check({"sharpe_se": 0.02})
    assert no_family.passed is False

    empty_family = quality_check(
        {"sharpe_se": 0.02, "family": {"surviving_benjamini_hochberg": []}}
    )
    assert empty_family.passed is False

    survived = quality_check(
        {"sharpe_se": 0.02, "family": {"surviving_benjamini_hochberg": ["candidate"]}}
    )
    assert survived.passed is True


def test_a_deterministic_replay_that_disagrees_with_the_report_fails():
    check = replay_check({"deterministic": True, "matches_reported": False})
    assert check.passed is False


def test_walk_forward_with_no_positive_out_of_sample_fold_fails():
    check = walk_forward_check({"n_folds": 5, "n_oos_folds": 5, "oos_positive": False})
    assert check.passed is False

    single = walk_forward_check({"n_folds": 1, "n_oos_folds": 1, "oos_positive": True})
    assert single.passed is False, "one fold is not a walk-forward"


def test_a_known_contamination_fails_the_leakage_check():
    check = leakage_check({"checked": True, "contaminated": True})
    assert check.passed is False


def test_a_leakage_check_that_never_ran_is_not_a_pass():
    """`contaminated: False` without `checked: True` is an absence, not a result."""
    check = leakage_check({"contaminated": False})
    assert check.passed is False


def test_a_broken_predicate_fails_closed_rather_than_raising():
    """A malformed measurement must reject, not crash the gate."""
    check = cost_check({"net_expectancy_bps": "not a number", "n_trades": 5000})
    assert check.passed is False
    assert check.outcome == "failed"


# ─────────────────────────────────────────────────────────────────────────────
# The real roster, through the gate
# ─────────────────────────────────────────────────────────────────────────────


def test_the_committed_roster_cannot_supply_quality_evidence():
    """No committed model survives a family correction, so none clears quality.

    This is the honest end-to-end state: even if every other check were supplied
    for the best committed model, the quality check fails, because USD_JPY XGB's
    adjusted p-value is above 0.6 across a family of 18.
    """
    import glob
    import json

    records = []
    for path in sorted(glob.glob("ml/saved_models/*/*_meta.json")):
        with open(path, encoding="utf-8") as handle:
            record = json.load(handle)
        record["model"] = f"{record.get('symbol')}_{record.get('model_type')}"
        records.append(record)

    if len(records) < 2:  # pragma: no cover
        pytest.skip("no committed per-symbol sidecars")

    from ml.multiple_testing import assess_model_family

    family = assess_model_family(records, alpha=0.05)
    check = quality_check({"sharpe_se": 0.01, "family": family})

    assert check.passed is False, (
        "a committed model cleared the quality gate. That would mean the family "
        "correction now finds a survivor — re-measure before trusting it."
    )


def test_family_correction_summary_refuses_an_empty_family():
    summary = family_correction_summary([])
    assert summary["status"] == "insufficient_data"
    assert "not a clean one" in summary["reason"]


def test_family_correction_summary_reports_both_corrections_together():
    """A caller must not be able to quote the permissive one alone."""
    summary = family_correction_summary([0.001, 0.2, 0.4, 0.9], alpha=0.05)

    assert summary["status"] == "measured"
    assert "benjamini_hochberg" in summary
    assert "holm_bonferroni" in summary
    assert summary["surviving_holm_bonferroni"] <= summary["surviving_benjamini_hochberg"]
