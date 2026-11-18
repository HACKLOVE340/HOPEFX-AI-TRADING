"""No accuracy figure may be computed from bars that fail their own audit.

Measured 2026-11-14: every Gate M verdict in this repository up to that date was
produced from `data/XAUUSD_40Y.csv`, which fails two of its own blocking checks —

    [FAIL] ohlc_is_internally_consistent: 236 bar(s) with high < max(open, close);
           227 bar(s) with low > min(open, close); 463 of 6602 (7.01%)
    [FAIL] no_weekend_bars: 31 bar(s) on Saturday/Sunday (0.47%)

— because `ml/ab_baseline.py` validated nothing about its input and Gate M simply
defaulted to that path. An impossible bar does not produce a slightly wrong ATR;
it produces a meaningless one, and every range, breakout and volatility feature
built on it inherits the error. So the accuracy, Sharpe and lift on the other
side of that pipeline were measurements of a contaminated input presented as
measurements of a model.

`data/frozen/XAUUSD_40Y_frozen.csv` is the cleaned artifact: same source, weekend
bars dropped, high/low widened to contain open and close. Open and close are
never altered, so the direction target is unchanged and no label moved. It passes
every blocking check.

The precondition is deliberately not a flag. A `--force` switch is how the
contaminated number stayed quotable for as long as it did: the fix has to be
"there is no way to ask for the bad measurement", not "there is a way to avoid
it".

Re-running on the clean file (measured): lift moves -0.012 -> -0.0079 and the ML
arm is STILL degenerate at 97.4% up-share. That is the point of separating the
two findings — cleaning the data did not rescue the model, because the collapse
is a calibration defect, not a data defect. Neither figure is promotable.

`--id AB-MEASURED-ON-INVALID-BARS`
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
AB = REPO / "ml" / "ab_baseline.py"
GATE_M = REPO / "scripts" / "ci" / "gate_m_ml_edge.py"
FROZEN = REPO / "data" / "frozen" / "XAUUSD_40Y_frozen.csv"
RAW = REPO / "data" / "XAUUSD_40Y.csv"


def _ab_source() -> str:
    return AB.read_text()


def test_ab_baseline_validates_its_dataset_before_reading_it() -> None:
    """The call must exist, and it must precede `_load_csv` in `main`."""
    source = _ab_source()
    tree = ast.parse(source)
    main = next(
        (n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main"),
        None,
    )
    assert main is not None, "ab_baseline.main no longer exists"
    text = ast.get_source_segment(source, main) or ""
    guard = text.find("_refuse_invalid_dataset(args.csv)")
    load = text.find("_load_csv(args.csv)")
    assert guard != -1, (
        "ab_baseline no longer audits its dataset; every metric after this point is computed "
        "on however invalid the input happens to be"
    )
    assert load != -1
    assert guard < load, (
        "the audit runs AFTER the CSV is loaded — an invalid file would already have been parsed "
        "and the refusal would be cosmetic"
    )


def test_the_precondition_has_no_bypass_flag() -> None:
    """A --force-style escape hatch defeats the purpose.

    The defect is not that the bad measurement existed; it is that it looked like
    a good one and was quotable. A flag keeps it quotable.
    """
    source = _ab_source()
    for flag in ("--force", "--allow-invalid", "--skip-audit", "--no-audit"):
        assert flag not in source, (
            f"{flag} would let the invalid measurement be requested again; the refusal must be "
            "unconditional"
        )


def test_the_refusal_names_the_cleaned_artifact() -> None:
    """A refusal that does not say what to run instead is a dead end."""
    source = _ab_source()
    assert "data/frozen/XAUUSD_40Y_frozen.csv" in source, (
        "the refusal does not name the cleaned artifact, so the operator is told the input is "
        "bad without being told what to use"
    )


def test_gate_m_defaults_to_the_validated_artifact() -> None:
    """The gate's default input must be one that passes the audit."""
    source = GATE_M.read_text()
    match = re.search(r'os\.getenv\(\s*"AB_CSV"\s*,\s*"([^"]+)"\s*\)', source)
    assert match, "gate_m_ml_edge no longer reads AB_CSV with a default"
    default = match.group(1)
    assert "frozen" in default, (
        f"Gate M defaults to {default!r}, which is the raw source; the whole point is that the "
        "gate measures on the cleaned artifact"
    )


def test_the_frozen_artifact_is_the_one_that_passes() -> None:
    """Both files must still be in the state the finding describes.

    If the raw file is ever cleaned in place, this test should be rewritten, not
    deleted: the reason the freeze exists is that re-running the freeze has to
    reproduce the same cleaned bytes from the same source, which a cleaned-in-place
    source cannot.
    """
    if not FROZEN.exists() or not RAW.exists():
        pytest.skip("dataset artifacts not present")
    from scripts.audit_market_dataset import audit

    frozen = audit(FROZEN)
    assert not frozen.blocking_failures, (
        f"the frozen artifact now fails {[c.name for c in frozen.blocking_failures]} — the "
        "cleaned input is no longer clean and every downstream figure is void"
    )
    raw = audit(RAW)
    assert raw.blocking_failures, (
        "data/XAUUSD_40Y.csv now passes its audit. If it was cleaned in place, the freeze step "
        "no longer reproduces from the same source — check scripts/freeze_market_dataset.py "
        "before deleting this test"
    )


def test_the_freezing_did_not_move_any_label() -> None:
    """Cleaning may only touch high/low and drop weekend rows.

    The direction target is built from open and close. If freezing altered
    either, the "cleaned dataset" would be a different problem than the one the
    model was evaluated on, and comparing the two runs would be meaningless.
    """
    if not FROZEN.exists() or not RAW.exists():
        pytest.skip("dataset artifacts not present")
    import pandas as pd

    raw = pd.read_csv(RAW, index_col=0, parse_dates=True)
    frozen = pd.read_csv(FROZEN, index_col=0, parse_dates=True)
    common = raw.index.intersection(frozen.index)
    assert len(common) > 5000, "the two files barely overlap; this comparison is vacuous"
    for column in ("open", "close"):
        a = raw.loc[common, column].to_numpy()
        b = frozen.loc[common, column].to_numpy()
        # The frozen file is written at 6dp; compare at that precision.
        assert (abs(a - b) < 1e-5).all(), (
            f"freezing changed {column}; the direction target is derived from open/close, so "
            "this is not a cleaning step, it is a different dataset"
        )
