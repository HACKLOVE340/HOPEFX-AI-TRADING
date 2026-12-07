# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Training must use the frozen dataset, and must not score a model that cannot classify.

Two defects this pins, both found by whole-platform review:

1. `ml/train_advanced.py` defaulted to the RAW `data/XAUUSD_40Y.csv`, which carries
   463 bars with impossible OHLC geometry and 31 weekend bars. Results measured
   against it are not comparable with results measured against the frozen file, and
   because the raw file can be repaired between runs, a number that moved may have
   moved because the BARS moved.

2. Prediction health was computed and then merely logged. A run whose model emitted
   one class printed "DEGENERATE", then printed accuracy, AUC and a binomial p-value
   for it — producing the most confident-looking output in the sweep from the one
   object that could not classify at all.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]


# ── 1. the frozen dataset is preferred ────────────────────────────────────────


def test_the_frozen_dataset_exists_and_training_can_see_it():
    frozen = REPO / "data" / "frozen" / "XAUUSD_40Y_frozen.csv"
    assert frozen.exists(), "the frozen dataset is missing; training will silently fall back to the raw CSV"
    assert (REPO / "data" / "frozen" / "XAUUSD_40Y_frozen.manifest.json").exists()


def test_training_prefers_the_frozen_file_over_the_raw_csv():
    """Source-level, because the loader logs its choice rather than returning it.

    A behavioural test would have to run a real load; this asserts the branch that
    decides, and the warning that fires if the frozen file disappears — which is
    the failure mode worth catching, since the fallback is silent otherwise.
    """
    import inspect

    from ml import train_advanced

    src = inspect.getsource(train_advanced.fetch_gold_ohlcv)
    assert 'data" / "frozen" / "XAUUSD_40Y_frozen.csv"' in src, "the loader no longer prefers the frozen dataset"
    assert "frozen dataset absent" in src, "the raw-CSV fallback no longer warns; it would be silent"


def test_an_explicit_cached_csv_still_wins():
    """An operator override must not be silently overridden by our preference."""
    import inspect

    from ml import train_advanced

    src = inspect.getsource(train_advanced.fetch_gold_ohlcv)
    # `if cached_csv:` must be checked before the frozen default.
    assert src.index("if cached_csv:") < src.index("elif _frozen.exists()")


# ── 2. a degenerate model is refused ──────────────────────────────────────────


def _degenerate_payload():
    return [0.93] * 50 + [0.07] * 50  # two classes, but 93/7 split


def test_assert_usable_raises_on_a_collapsed_distribution():
    from ml.prediction_health import assert_usable

    collapsed = [0.9999] * 100
    with pytest.raises(ValueError, match="degenerate"):
        assert_usable(collapsed, context="test model")


def test_assert_usable_passes_a_healthy_distribution():
    """The guard must not reject everything, or it is just an outage."""
    from ml.prediction_health import assert_usable

    healthy = [0.2, 0.35, 0.5, 0.65, 0.8, 0.45, 0.55, 0.3, 0.7, 0.6] * 10
    health = assert_usable(healthy, context="test model")
    assert health.healthy


def test_training_marks_a_degenerate_run_ineligible_for_promotion():
    """The run is recorded, not crashed — but it cannot be promoted.

    `main()` is not callable in isolation, so this asserts the contract the code
    establishes: a degenerate result carries `promotion_eligible = False` and a
    stated blocker. Without this a sweep would rank it alongside real models.
    """
    import inspect

    from ml import train_advanced

    src = inspect.getsource(train_advanced.main)
    assert 'oos_metrics["promotion_eligible"] = False' in src
    assert "degenerate prediction distribution" in src
    assert "REFUSING to report this configuration's metrics" in src


def test_a_degenerate_run_does_not_return_early_from_main():
    """`main()` must not abort over one bad configuration.

    An earlier edit put `return oos_metrics` inside `main()` to skip the metric
    print. That would have exited the whole CLI run — losing the summaries and the
    exit status — for one unclassifiable model. Regression test for that.
    """
    import inspect
    import re

    from ml import train_advanced

    src = inspect.getsource(train_advanced.main)
    # Locate the degenerate branch and assert it sets a flag rather than returning.
    idx = src.index("REFUSING to report this configuration")
    window = src[idx : idx + 2000]
    assert "_skip_metric_report = True" in window
    assert not re.search(r"^\s*return\s+oos_metrics\s*$", window, re.MULTILINE), (
        "the degenerate branch returns out of main(), aborting the CLI run"
    )


def test_a_degenerate_model_does_not_get_reported_as_skilful():
    """End to end on the pieces that are callable: the metrics must be withheld."""
    from ml.oos_skill import skill_over_base_rate_check
    from ml.prediction_health import check_probabilities

    collapsed = check_probabilities([0.9999] * 200)
    assert not collapsed.healthy

    # A model that predicts one class scores the base rate exactly. The promotion
    # gate must refuse it — and it does, through the missing AUC bound.
    ok, reason = skill_over_base_rate_check({"oos_accuracy": 0.5734, "oos_auc": 0.5})
    assert ok is False
    assert reason


# ── the register's source-reading probes ──────────────────────────────────────
#
# These probes answer structural questions by reading source text rather than
# importing modules, because `package_register.toml` forbids `scripts` importing
# `finance` and the ownership gate enforces it. Reading text is the right call;
# the extractor that makes it work had a defect that produced a FALSE NEGATIVE
# and reported a swallowed ledger failure as FIXED.


def test_the_function_extractor_reads_a_multiline_signature_body():
    """The bug: parameter lines sit at the def's own indent.

    A naive "stop when indentation drops to the def's level" rule stops at the
    second parameter, returns a bodyless fragment, and every `in` test against it
    is vacuously false. The probe then reports the opposite of the truth.
    """
    from scripts.correction_register import _extract_function

    src = '''    def target(
        self,
        *,
        alpha: int,
        beta: str,
    ) -> None:
        """Docstring."""
        try:
            work()
        except Exception as exc:
            logger.error("swallowed: %s", exc)

    def next_function(self) -> None:
        pass
'''
    fn = _extract_function(src, "target")
    assert fn is not None
    assert "Docstring" in fn, "the extractor stopped before the body"
    assert "except Exception" in fn
    assert "swallowed" in fn
    assert "next_function" not in fn, "the extractor ran past the end of the function"


def test_the_ledger_probes_report_the_repairs():
    """Pinned to the real files: both ledger defects this test recorded are repaired.

    It used to assert OPEN for both and said "if either is repaired, this fails and says
    so". Both were repaired: the chart of accounts (965fe6367) and a visible ledger failure
    (92b7b12fa). The probes read source text, so the first repair is also checked on the
    signature, which a text probe cannot fake.
    """
    import inspect

    from finance.ledger import LedgerService
    from scripts.correction_register import _p_ledger_best_effort, _p_ledger_shape

    shape_status, shape_detail = _p_ledger_shape()
    assert shape_status == "FIXED", shape_detail
    assert "ledger_account" in inspect.signature(LedgerService.get_account_balance).parameters

    effort_status, effort_detail = _p_ledger_best_effort()
    assert effort_status == "FIXED", (
        f"the ledger post is best-effort again — a failed write is swallowed. Probe said: {effort_detail}"
    )
