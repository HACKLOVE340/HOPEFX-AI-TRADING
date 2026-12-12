# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Regime labels must be computable before the bar they label, or they are hindsight.

This is the test that decides whether the regime analysis means anything. A regime
label that peeks at bar t (or any bar after it) will always look predictive,
because it carries the outcome. The failure is silent: the numbers just come out
better.

The method used here is causal perturbation. Change a FUTURE bar and assert the
label at an earlier time is unchanged; change a PAST bar and assert it moves. A
label that fails the second half is constant and proves nothing either way.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

pytestmark = pytest.mark.unit


def _frame(n=400, seed=7):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2019-01-01", periods=n)
    close = 1500 * np.exp(np.cumsum(rng.normal(0, 0.01, n)))
    high = close * (1 + np.abs(rng.normal(0, 0.004, n)))
    low = close * (1 - np.abs(rng.normal(0, 0.004, n)))
    return pd.DataFrame({"open": close, "high": high, "low": low, "close": close, "volume": 1000}, index=idx)


def test_the_very_next_bar_cannot_change_the_current_label():
    """The decisive test, and it must perturb t+1 — not some bar far away.

    An earlier version of this test moved bars 50 ahead of the label time and
    passed even when the `.shift(1)` guard was removed, because a rolling window
    ending at t never reached t+50 either way. The mutation that matters is the
    one the guard actually blocks: the label at t must not see bar t, nor t+1.

    This is the difference between the regime analysis meaning something and
    being a well-formatted look at the answer.
    """
    from scripts.regime_analysis import regime_features

    df = _frame()
    base = regime_features(df)

    for offset in (1, 2, 3):
        for cut in (150, 250, 350):
            mutated = df.copy()
            for col, mult in (("close", 1.40), ("high", 1.45), ("low", 1.35)):
                mutated.iloc[cut + offset, mutated.columns.get_loc(col)] *= mult

            after = regime_features(mutated)

            # Exactly one label is invariant, and it took three attempts to state
            # this correctly. The label at the bar that MOVED must not change: it
            # is computed from bars strictly before itself. Labels AFTER that bar
            # may legitimately change, because moving close at t also changes the
            # return at t+1, which is prior information for t+2 onward. Checking a
            # full prefix therefore fails the correct implementation -- and, as it
            # turned out, also passed the broken one.
            for col in ("prior_vol", "prior_efficiency", "prior_compression"):
                a = base[col].iloc[: cut + offset + 1].to_numpy(dtype=float)
                b = after[col].iloc[: cut + offset + 1].to_numpy(dtype=float)
                # NaN-safe equality: an all-NaN warm-up region is "unchanged".
                same = (a == b) | (np.isnan(a) & np.isnan(b))
                assert same.all(), (
                    f"{col} changed at or before the bar that moved (t={cut + offset}); "
                    f"first differing index {int(np.argmin(same))}"
                )


def test_the_label_at_t_is_not_computed_from_bar_t_itself():
    """Same guard, stated directly: perturb only bar t, check label t."""
    from scripts.regime_analysis import regime_features

    df = _frame()
    base = regime_features(df)
    cut = 200
    mutated = df.copy()
    for col in ("close", "high", "low"):
        mutated.iloc[cut, mutated.columns.get_loc(col)] *= 1.5

    after = regime_features(mutated)
    for col in ("prior_vol", "prior_efficiency", "prior_compression"):
        assert base[col].iloc[cut] == after[col].iloc[cut], (
            f"{col} at bar {cut} changed when bar {cut} itself moved — the label "
            "is being computed from the bar it labels"
        )


def test_a_past_bar_does_change_a_later_label():
    """The negative control. A constant label would pass the test above trivially."""
    from scripts.regime_analysis import regime_features

    df = _frame()
    base = regime_features(df)
    mutated = df.copy()
    mutated.iloc[100:150, mutated.columns.get_loc("close")] *= 1.20

    after = regime_features(mutated)
    tail = slice(160, 200)
    assert not base["prior_vol"].iloc[tail].equals(after["prior_vol"].iloc[tail]), (
        "mutating past bars did not move the label; the label may be constant"
    )


def test_labels_are_finite_where_enough_history_exists():
    from scripts.regime_analysis import regime_features

    out = regime_features(_frame(), lookback=60)
    assert out["prior_vol"].iloc[70:].notna().all()
    assert out["prior_efficiency"].iloc[70:].notna().all()


def test_efficiency_is_bounded_and_ordering_is_sane():
    """|net| / sum|net| is at most 1 by construction; a value above it is a bug."""
    from scripts.regime_analysis import regime_features

    out = regime_features(_frame())
    eff = out["prior_efficiency"].dropna()
    assert (eff >= 0).all() and (eff <= 1.0 + 1e-9).all(), (eff.min(), eff.max())


# ── the verdict logic ──────────────────────────────────────────────────────────


class _F:
    def __init__(self, acc, regime):
        self.selective_accuracy = acc
        self.regimes = {"trend": regime}


def test_an_effect_size_alone_cannot_claim_a_separation():
    """The specific misreading this module must not produce.

    Three folds at ~0.63 and four at ~0.50 is a 0.13 gap and a p of about 0.14.
    Reporting that as "separates" while the same report says p = 0.14 is exactly
    the inflation the programme forbids.
    """
    from scripts.regime_analysis import _separation

    folds = [
        _F(0.61, "high"),
        _F(0.55, "high"),
        _F(0.72, "high"),
        _F(0.40, "mid"),
        _F(0.51, "mid"),
        _F(0.61, "mid"),
        _F(0.47, "mid"),
    ]
    result = _separation(folds, "trend")

    assert result["spread"] >= 0.10, "fixture no longer exceeds the effect bar"
    assert result["significance"]["significant"] is False
    assert "not significant" in result["verdict"].lower(), (
        f"a 0.13 gap on 3-vs-4 folds was reported as {result['verdict']!r} despite p = "
        f"{result['significance']['p_value']}"
    )


def test_the_permutation_test_enumerates_every_split():
    from scripts.regime_analysis import _separation

    folds = [
        _F(0.61, "high"),
        _F(0.55, "high"),
        _F(0.72, "high"),
        _F(0.40, "mid"),
        _F(0.51, "mid"),
        _F(0.61, "mid"),
        _F(0.47, "mid"),
    ]
    result = _separation(folds, "trend")
    assert result["significance"]["splits_enumerated"] == 35  # C(7,3)


def test_a_perfect_separation_on_seven_folds_is_reported_AS_UNDERPOWERED():
    """The study's own power ceiling, which no arrangement of folds can escape.

    Seven folds admit C(7,3) = 35 splits, so the smallest p-value this design can
    ever produce is 1/35 = 0.0286. The Bonferroni bar for three tested dimensions
    is 0.0167. A design whose best possible p-value exceeds its own threshold
    cannot establish the effect, no matter how clean the separation looks -- and
    a 0.34 gap between groups here does look decisive.

    This test exists because that gap was, briefly, reported as "separates". The
    correct statement is that the DATA are consistent with a regime effect but the
    STUDY is too small to demonstrate one.
    """
    from scripts.regime_analysis import _separation

    folds = [
        _F(0.80, "high"),
        _F(0.82, "high"),
        _F(0.78, "high"),
        _F(0.45, "mid"),
        _F(0.47, "mid"),
        _F(0.44, "mid"),
        _F(0.46, "mid"),
    ]
    result = _separation(folds, "trend")
    sig = result["significance"]

    assert sig["p_value"] == pytest.approx(1 / 35, abs=1e-4)  # most extreme split, reported at 4dp
    assert sig["min_attainable_p"] > sig["bonferroni_alpha"]
    assert sig["underpowered"] is True
    assert sig["significant"] is False
    assert result["verdict"] == "candidate, not significant"


def test_the_design_CAN_say_yes_when_it_has_enough_folds():
    """The guard must not be pessimism in disguise: power is the only obstacle."""
    from scripts.regime_analysis import _separation

    # 20 folds, perfectly separated 10/10 -> C(20,10) = 184,756 splits, min p ~ 5e-6.
    folds = [_F(0.80 + 0.01 * (i % 3), "high") for i in range(10)]
    folds += [_F(0.45 + 0.01 * (i % 3), "mid") for i in range(10)]
    result = _separation(folds, "trend")
    sig = result["significance"]

    assert sig["min_attainable_p"] < sig["bonferroni_alpha"], "design still underpowered"
    assert sig["underpowered"] is False
    assert result["verdict"] == "separates"


def test_a_thin_group_does_not_veto_a_real_comparison():
    """Two groups of 3 with one stray 1-fold group is still a comparison."""
    from scripts.regime_analysis import _separation

    folds = [
        _F(0.80, "high"),
        _F(0.82, "high"),
        _F(0.79, "high"),
        _F(0.45, "mid"),
        _F(0.47, "mid"),
        _F(0.46, "mid"),
        _F(0.50, "low"),
    ]
    result = _separation(folds, "trend")
    assert result["compared"] == ["high", "mid"]
    assert result["spread"] > 0, "compared pair must be oriented best-mean first"
    assert "thin group" in result["why"]


def test_the_reported_gap_is_always_positive_when_oriented_best_first():
    """A signed gap whose sign depends on group SIZE is unreadable.

    Sorting the candidate groups by size made `spread` negative for a clearly
    positive difference; a reader comparing -0.13 against a 0.10 bar concludes the
    opposite of the truth.
    """
    from scripts.regime_analysis import _separation

    # The 'high' group is SMALLER than 'mid' but scores much better.
    folds = [
        _F(0.80, "high"),
        _F(0.82, "high"),
        _F(0.45, "mid"),
        _F(0.47, "mid"),
        _F(0.44, "mid"),
        _F(0.46, "mid"),
    ]
    result = _separation(folds, "trend")
    assert result["compared"][0] == "high"
    assert result["spread"] == pytest.approx(0.35, abs=0.02)
    assert result["spread"] > 0


def test_bonferroni_is_reported_because_three_dimensions_are_tested():
    from scripts.regime_analysis import _separation

    folds = [_F(0.6, "a"), _F(0.6, "a"), _F(0.5, "b"), _F(0.5, "b")]
    sig = _separation(folds, "trend")["significance"]
    assert sig["dimensions_tested"] == 3
    assert sig["bonferroni_alpha"] == pytest.approx(0.05 / 3, abs=1e-4)
