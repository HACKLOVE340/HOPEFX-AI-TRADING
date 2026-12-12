# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""P1-6: multiple-testing controls, and what they say about the real roster.

The repository evaluates its models one at a time and reports one p-value each.
Nothing in the codebase corrected for the size of the family. That is an error in
the *favourable* direction: with 18 tests at alpha=0.05 you expect 0.9 false
positives when nothing has edge, and the smallest p-value in a pure-noise family
is around 1/(n+1) = 0.053 — which is almost exactly the number the project has
been quoting as its best result.

These tests pin three things:

1. The corrections themselves agree with the published algorithms, verified
   against an independent implementation rather than against themselves.
2. The implementation refuses to produce a number it cannot measure, in the
   places where guessing would manufacture a result.
3. What the corrections say about the actual committed roster, so that the
   finding cannot quietly disappear when models are retrained.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from ml.multiple_testing import (
    assess_model_family,
    benjamini_hochberg,
    deflated_sharpe_ratio,
    expected_false_positives,
    expected_max_sharpe,
    holm_bonferroni,
    probability_of_backtest_overfitting,
)

REPO = Path(__file__).resolve().parents[2]


# ─────────────────────────────────────────────────────────────────────────────
# The algorithms match the published procedures
# ─────────────────────────────────────────────────────────────────────────────


def test_benjamini_hochberg_matches_statsmodels():
    """Verified against an independent implementation, not against itself."""
    multipletests = pytest.importorskip("statsmodels.stats.multitest").multipletests

    rng = np.random.default_rng(7)
    raw = rng.uniform(0.0, 1.0, 30)
    raw[:3] = [0.001, 0.004, 0.02]

    mine = benjamini_hochberg(raw, alpha=0.05)
    _rejected, reference, _a, _b = multipletests(list(raw), alpha=0.05, method="fdr_bh")

    assert np.max(np.abs(np.array(mine.adjusted) - reference)) < 1e-12


def test_holm_bonferroni_matches_statsmodels():
    multipletests = pytest.importorskip("statsmodels.stats.multitest").multipletests

    rng = np.random.default_rng(11)
    raw = rng.uniform(0.0, 1.0, 25)
    raw[:2] = [0.0005, 0.008]

    mine = holm_bonferroni(raw, alpha=0.05)
    _rejected, reference, _a, _b = multipletests(list(raw), alpha=0.05, method="holm")

    assert np.max(np.abs(np.array(mine.adjusted) - reference)) < 1e-12


def test_adjusted_pvalues_are_bounded_and_never_below_the_raw_value():
    """A correction may only ever make a result look worse, never better."""
    rng = np.random.default_rng(3)
    raw = rng.uniform(0.0, 1.0, 40)

    for correction in (benjamini_hochberg, holm_bonferroni):
        result = correction(raw, alpha=0.05)
        for adjusted, original in zip(result.adjusted, raw, strict=True):
            assert 0.0 <= adjusted <= 1.0
            assert adjusted >= original - 1e-12, (
                f"{correction.__name__} lowered a p-value; a multiplicity correction cannot create significance"
            )


def test_a_family_of_pure_noise_is_reported_as_having_no_edge():
    """The whole point: 18 null tests must not produce a discovery."""
    rng = np.random.default_rng(42)
    # Uniform p-values are exactly what the null produces.
    raw = rng.uniform(0.0, 1.0, 18)

    bh = benjamini_hochberg(raw, alpha=0.05)
    holm = holm_bonferroni(raw, alpha=0.05)

    assert bh.n_adjusted_significant == 0, (
        f"false-discovery control found {bh.n_adjusted_significant} discoveries in pure noise: {raw}"
    )
    assert holm.n_adjusted_significant == 0


def test_holm_is_stricter_than_benjamini_hochberg_on_the_same_family():
    """FWER cannot reject more than FDR, by construction."""
    rng = np.random.default_rng(5)
    raw = list(rng.uniform(0.0, 1.0, 20)) + [0.004, 0.011]

    bh = benjamini_hochberg(raw, alpha=0.05)
    holm = holm_bonferroni(raw, alpha=0.05)

    assert holm.n_adjusted_significant <= bh.n_adjusted_significant
    assert all(h >= b - 1e-12 for h, b in zip(holm.adjusted, bh.adjusted, strict=True))


# ─────────────────────────────────────────────────────────────────────────────
# Refusals: no number is better than a fabricated one
# ─────────────────────────────────────────────────────────────────────────────


def test_an_empty_family_is_insufficient_data_not_clean():
    result = benjamini_hochberg([], alpha=0.05)

    assert result.status == "insufficient_data"
    assert result.n_adjusted_significant == 0
    assert "not evidence" in result.note


def test_a_single_test_family_is_reported_as_unmeasured():
    """One model cannot be multiple-tested; calling it corrected is a fiction."""
    family = assess_model_family([{"model": "only", "oos_p_value_binomial": 0.01}])

    assert family["status"] == "insufficient_data"
    assert family["verdict"] == "unmeasured"


def test_invalid_pvalues_are_refused_rather_than_coerced():
    for bad in ([-0.01], [1.5], [float("nan")], [float("inf")], ["not a number"]):
        with pytest.raises(ValueError):
            benjamini_hochberg(bad, alpha=0.05)


def test_expected_max_sharpe_matches_the_textbook_value():
    """Bailey-López de Prado: N=1000 standard normal trials peak near 3.26."""
    assert expected_max_sharpe(1000, 1.0) == pytest.approx(3.26, abs=0.02)
    assert expected_max_sharpe(1, 1.0) == 0.0, "one trial is not a search; no deflation"


def test_deflated_sharpe_refuses_without_a_measured_trial_dispersion():
    """The correction IS the search. Assuming the search fabricates the answer."""
    rng = np.random.default_rng(1)
    returns = rng.normal(0.0005, 0.01, 500)

    result = deflated_sharpe_ratio(returns)

    assert result["status"] == "unmeasured"
    assert result["dsr"] is None
    assert "fabricate" in result["reason"]


def test_deflated_sharpe_deflates_a_sharpe_produced_by_searching():
    """The same returns are less impressive when they were the best of many."""
    rng = np.random.default_rng(2)
    returns = rng.normal(0.0004, 0.01, 400)

    # A wide spread of trial Sharpes means the search could easily have thrown
    # up this result by luck.
    wide = deflated_sharpe_ratio(returns, trial_sharpes=rng.normal(0.0, 0.05, 60))
    # A narrow spread means the trials were all similar, so less luck is implied.
    narrow = deflated_sharpe_ratio(returns, trial_sharpes=rng.normal(0.0, 0.005, 60))

    assert wide["status"] == narrow["status"] == "measured"
    assert wide["sharpe_hurdle"] > narrow["sharpe_hurdle"]
    assert wide["dsr"] < narrow["dsr"], (
        "a wider search produced a HIGHER deflated Sharpe; the correction is not deflating for the number of trials"
    )


def test_deflated_sharpe_requires_per_period_units():
    """Mixing an annualised Sharpe with a per-bar T inflates the statistic ~16x.

    The function takes returns and derives the Sharpe itself, so this test pins
    that it returns a per-bar Sharpe rather than annualising silently.
    """
    rng = np.random.default_rng(9)
    returns = rng.normal(0.0003, 0.01, 300)
    result = deflated_sharpe_ratio(returns, trial_sharpes=rng.normal(0, 0.02, 20))

    assert result["status"] == "measured"
    # A per-bar Sharpe of a 0.0003/0.01 series is about 0.03, not 0.03*sqrt(252)=0.48.
    assert 0.0 < result["sharpe"] < 0.15, f"sharpe={result['sharpe']} looks annualised; DSR requires per-period units"


def test_negative_sharpe_cannot_pass_the_deflation_bar():
    rng = np.random.default_rng(4)
    returns = rng.normal(-0.002, 0.01, 400)
    result = deflated_sharpe_ratio(returns, trial_sharpes=rng.normal(0, 0.02, 30))

    assert result["status"] == "measured"
    assert result["passes_95"] is False
    assert result["dsr"] < 0.5


# ─────────────────────────────────────────────────────────────────────────────
# Probability of backtest overfitting
# ─────────────────────────────────────────────────────────────────────────────


def test_pbo_flags_selection_on_noise_and_accepts_real_skill():
    rng = np.random.default_rng(13)

    noise = probability_of_backtest_overfitting(rng.normal(0, 1, (400, 12)), n_splits=10)
    assert noise.status == "measured"
    assert 0.2 < noise.pbo < 0.8, f"PBO={noise.pbo} on pure noise; selection should carry no information (~0.5)"

    skilled = rng.normal(0, 1, (400, 12))
    skilled[:, 3] += 0.9  # configuration 3 is reliably better out-of-sample
    real = probability_of_backtest_overfitting(skilled, n_splits=10)
    assert real.status == "measured"
    assert real.pbo < 0.2, (
        f"PBO={real.pbo} even though one configuration genuinely dominates; the in-sample winner should keep winning"
    )
    assert real.pbo < noise.pbo


def test_pbo_refuses_configurations_it_cannot_select_between():
    one = probability_of_backtest_overfitting(np.zeros((100, 1)))
    assert one.status == "insufficient_data"
    assert "at least 2 configurations" in one.note

    short = probability_of_backtest_overfitting(np.zeros((5, 4)), n_splits=10)
    assert short.status == "insufficient_data"


# ─────────────────────────────────────────────────────────────────────────────
# What the corrections say about the committed roster
# ─────────────────────────────────────────────────────────────────────────────


def _committed_family() -> list[dict]:
    records = []
    for meta in sorted((REPO / "ml" / "saved_models").glob("*/*_meta.json")):
        try:
            record = json.loads(meta.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):  # pragma: no cover
            continue
        record["model"] = f"{record.get('symbol')}_{record.get('model_type')}"
        records.append(record)
    return records


def test_the_committed_roster_has_no_edge_after_correction():
    """The measured verdict on the 18 per-symbol models.

    Recording it here is deliberate. The project's best headline number was
    USD_JPY XGB at p=0.0539; corrected across a family of 18 that becomes an
    adjusted p above 0.6, and the smallest p-value a pure-noise family of 18
    produces is 1/19 = 0.0526 — so the headline was indistinguishable from luck
    before any correction was applied.

    If a future model genuinely has edge, this test goes red and that is the
    intended signal: re-measure, then update the assertion deliberately.
    """
    records = _committed_family()
    if len(records) < 2:  # pragma: no cover - artifacts are committed
        pytest.skip("no committed per-symbol model sidecars to assess")

    family = assess_model_family(records, alpha=0.05)

    assert family["status"] == "measured"
    assert family["n_models"] == 18, f"family size changed to {family['n_models']}"

    assert family["verdict"] == "no_edge_in_family", (
        f"verdict is now {family['verdict']!r}. If a model has acquired real edge, "
        "verify it survived correction against a *fresh* sample, then update this "
        f"test rather than deleting it. Surviving Holm: "
        f"{family['surviving_holm_bonferroni']}"
    )
    assert family["surviving_holm_bonferroni"] == []
    assert family["surviving_benjamini_hochberg"] == []


def test_the_headline_result_does_not_survive_correction():
    """USD_JPY XGB, quoted for months as the near-miss, corrected.

    Raw p = 0.0539. BH-adjusted over 18 tests, it rises above 0.6. This is the
    concrete demonstration that a raw p-value from a family this size is not
    evidence of anything.
    """
    records = _committed_family()
    target = [r for r in records if r["model"] == "USD_JPY_xgb"]
    if not target:  # pragma: no cover
        pytest.skip("USD_JPY_xgb sidecar not present")

    family = assess_model_family(records, alpha=0.05)
    position = family["models"].index("USD_JPY_xgb")

    raw = family["benjamini_hochberg"]["raw_pvalues"][position]
    adjusted = family["benjamini_hochberg"]["adjusted"][position]

    assert raw == pytest.approx(0.0539, abs=1e-3), (
        f"the recorded raw p-value changed to {raw}; re-measure before trusting this test"
    )
    assert adjusted > 0.6, (
        f"adjusted p is {adjusted:.4f}. If a genuine correction over 18 tests leaves "
        "this below 0.1, the correction is not being applied."
    )


def test_the_family_arithmetic_shows_the_headline_was_ordinary():
    """In a pure-noise family of 18, the smallest p is about 1/19 = 0.0526.

    The project's best raw p was 0.0539. That is the number this arithmetic
    predicts from noise alone, which is why no model in the family survives.
    """
    arithmetic = expected_false_positives(18, alpha=0.05)

    assert arithmetic["expected_smallest_pvalue_under_null"] == pytest.approx(0.0526, abs=1e-4)
    assert arithmetic["expected_false_positives"] == pytest.approx(0.9)
    assert arithmetic["probability_at_least_one_false_positive"] > 0.5, (
        "with 18 tests, a family of pure noise is MORE likely than not to produce "
        "at least one p<=0.05 — which is why a lone low p-value means nothing here"
    )


def test_most_models_in_the_roster_lose_to_the_majority_baseline():
    """The owner's rule, measured: passing the 50% null is not beating the base rate."""
    family = assess_model_family(_committed_family(), alpha=0.05)

    beating = family["beating_majority_baseline"]
    losing = family["losing_to_majority_baseline"]

    assert len(beating) + len(losing) == 18
    assert len(losing) >= len(beating), (
        f"{len(beating)} models beat the majority baseline and {len(losing)} lost to it; "
        "the roster's health claim changed and needs re-examination"
    )
    # And every model that loses to the majority must NOT be reported as significant.
    assert family["surviving_benjamini_hochberg"] == []


def test_a_family_with_one_real_signal_is_reported_as_such():
    """The correction must not be so blunt that it cannot ever find anything.

    Synthetic: 12 null tests plus one with a genuinely tiny p-value. Holm over 13
    tests still rejects the real one, which proves the machinery is capable of a
    positive result and is not simply returning "no edge" by construction.
    """
    rng = np.random.default_rng(21)
    null_pvalues = rng.uniform(0.2, 1.0, 12)
    raw = list(null_pvalues) + [1e-8]

    holm = holm_bonferroni(raw, alpha=0.05)
    assert holm.n_adjusted_significant == 1
    assert holm.rejected[-1] is True
    assert all(not r for r in holm.rejected[:-1])


# ─────────────────────────────────────────────────────────────────────────────
# The gold family: the one place a result survives correction
# ─────────────────────────────────────────────────────────────────────────────


def _gold_family() -> list[dict]:
    """Committed gold-model sidecars that record a binomial p-value."""
    records = []
    for meta in sorted((REPO / "ml" / "saved_models").glob("*_meta.json")):
        try:
            record = json.loads(meta.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):  # pragma: no cover
            continue
        if record.get("oos_p_value_binomial") is None:
            continue
        record["model"] = meta.name.replace("_meta.json", "")
        record["oos_majority_baseline"] = record.get("oos_majority_baseline_accuracy") or record.get("oos_base_rate")
        records.append(record)
    return records


def test_the_gold_family_has_two_models_that_survive_correction():
    """The 58-year LBMA gold models, corrected as a family.

    This is the one genuinely positive result in the project, and it is worth
    stating precisely because the per-symbol roster is the opposite case.

    Four gold sidecars record a binomial p-value. Three are raw-significant at
    alpha=0.05. After correcting across the family of four:

        xgb_macro        raw 0.0025 -> BH 0.0064  Holm 0.0100   SURVIVES
        hybrid_ensemble  raw 0.0032 -> BH 0.0064  Holm 0.0100   SURVIVES
        rf_macro         raw 0.0437 -> BH 0.0583  Holm 0.0874   drops out
        lstm_signal      raw 0.1224 -> not significant either way

    So the family survives — but the number of survivors drops from three to
    two, which is exactly what correction is for. `rf_macro` was reported as
    significant and is not significant once its siblings are counted.

    Note what surviving does NOT mean: it says accuracy is unlikely to be a
    chance result at this sample size. It does not say the models beat the
    majority baseline on tradeable terms, and the base-rate promotion gate still
    refuses them. See `test_surviving_correction_is_not_a_promotion` below.
    """
    records = _gold_family()
    if len(records) < 2:  # pragma: no cover
        pytest.skip("no gold model sidecars with a recorded p-value")

    family = assess_model_family(records, alpha=0.05)

    assert family["status"] == "measured"
    assert family["n_models"] == 4, (
        f"gold family size changed to {family['n_models']}; re-measure before trusting the surviving set"
    )
    assert family["verdict"] == "family_significant"

    survivors = set(family["surviving_holm_bonferroni"])
    assert survivors == {"xgb_macro", "hybrid_ensemble"}, (
        f"surviving set changed to {sorted(survivors)}. If a model gained or lost "
        "significance, verify against a fresh sample before updating this test."
    )
    # The stricter and looser corrections should agree here; if they diverge,
    # the family has moved and the numbers need re-examination.
    assert set(family["surviving_benjamini_hochberg"]) == survivors


def test_correction_demotes_rf_macro_which_was_reported_significant():
    """Three raw-significant models become two. That drop is the correction working."""
    records = _gold_family()
    # Retired sidecars mean there may be no assessable family. Assert that the
    # correction refuses honestly instead of skipping (which would leave this
    # regression unobserved) or indexing the absent `models` field.
    family = assess_model_family(records, alpha=0.05)
    if len(records) < 2:
        assert family["status"] == "insufficient_data"
        assert family["verdict"] == "unmeasured"
        assert "models" not in family
        return
    models = family.get("models", [])
    if family.get("status") != "measured" or "rf_macro" not in models:
        pytest.skip("rf_macro is not present in a measurable model family; no correction verdict can be asserted")
    index = models.index("rf_macro")

    raw = family["benjamini_hochberg"]["raw_pvalues"][index]
    adjusted = family["benjamini_hochberg"]["adjusted"][index]

    assert raw < 0.05, f"rf_macro raw p changed to {raw}"
    assert adjusted > 0.05, (
        f"rf_macro adjusted p is {adjusted:.4f}. It was reported significant at "
        "p=0.0437 in isolation; if it now survives correction, the family changed."
    )


def test_surviving_correction_is_not_a_promotion():
    """Significance is not edge, and this test exists so the two stay separated.

    Every surviving gold model still fails the base-rate promotion gate: they
    beat a 50% coin flip, and the promotion gate asks a different question —
    whether they beat the majority class on clean data. `serving.promoted` is
    null in the registry, and that must stay true.
    """
    registry_path = REPO / "ml" / "saved_models" / "registry.json"
    if not registry_path.exists():  # pragma: no cover
        pytest.skip("registry.json not present")

    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    serving = registry.get("serving") or {}

    assert serving.get("promoted") is None, (
        "a model has been promoted. Model promotion was disabled by owner "
        "decision; a statistical result must not silently re-enable it."
    )
