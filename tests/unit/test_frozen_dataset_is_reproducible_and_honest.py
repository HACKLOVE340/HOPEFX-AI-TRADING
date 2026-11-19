# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The frozen dataset must be reproducible byte-for-byte, and honestly described.

Two distinct obligations, and a freeze that gets either wrong is worse than no
freeze at all:

* **Reproducible.** If re-running the cleaning on the same source does not produce
  the same bytes, then no experiment measured on the artifact can be replicated,
  and the digest in the manifest is decoration.
* **Honest.** A cleaning step that silently changes more than it says is the
  original problem wearing a lab coat. Every step must report how many bars it
  touched, and the repairs must not quietly move the direction target.
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

pytestmark = pytest.mark.unit

REPO = __import__("pathlib").Path(__file__).resolve().parents[2]
SOURCE = REPO / "data" / "XAUUSD_40Y.csv"
FROZEN = REPO / "data" / "frozen" / "XAUUSD_40Y_frozen.csv"
MANIFEST = REPO / "data" / "frozen" / "XAUUSD_40Y_frozen.manifest.json"


def _frame(n=200, seed=3):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2021-01-04", periods=n)
    close = 1800 + np.cumsum(rng.normal(0, 4, n))
    open_ = close + rng.normal(0, 1, n)
    high = np.maximum(open_, close) + np.abs(rng.normal(0, 2, n))
    low = np.minimum(open_, close) - np.abs(rng.normal(0, 2, n))
    return pd.DataFrame(
        {"open": open_, "high": high, "low": low, "close": close,
         "volume": rng.integers(10, 500, n)},
        index=idx,
    )


# ── reproducibility ────────────────────────────────────────────────────────────

def test_cleaning_is_pure_and_idempotent():
    """Running the cleaner twice must not compound its own repairs."""
    from scripts.freeze_market_dataset import clean

    df = _frame()
    once, _ = clean(df)
    twice, _ = clean(once)
    pd.testing.assert_frame_equal(once, twice)


def test_cleaning_does_not_mutate_its_input():
    """A cleaner that edits the caller's frame makes the 'before' unmeasurable."""
    from scripts.freeze_market_dataset import clean

    df = _frame()
    df.iloc[3, df.columns.get_loc("high")] = df.iloc[3]["close"] - 5
    before = df.copy()
    clean(df)
    pd.testing.assert_frame_equal(df, before)


def test_the_frozen_file_reproduces_from_its_source():
    """The committed artifact must be regenerable, not merely present."""
    from scripts.freeze_market_dataset import verify

    ok, message = verify(SOURCE)
    assert ok, message


def test_two_freezes_of_the_same_source_agree_byte_for_byte(tmp_path):
    import hashlib

    from scripts.freeze_market_dataset import freeze

    a = freeze(SOURCE, tmp_path / "a")
    b = freeze(SOURCE, tmp_path / "b")
    assert a.output_sha256 == b.output_sha256
    da = hashlib.sha256((tmp_path / "a" / "XAUUSD_40Y_frozen.csv").read_bytes()).hexdigest()
    db = hashlib.sha256((tmp_path / "b" / "XAUUSD_40Y_frozen.csv").read_bytes()).hexdigest()
    assert da == db


def test_verify_fails_when_the_committed_csv_is_tampered_with(tmp_path):
    """The digest comparison must actually compare digests."""
    from scripts.freeze_market_dataset import freeze, verify

    a = freeze(SOURCE, tmp_path)
    path = tmp_path / "XAUUSD_40Y_frozen.csv"
    lines = path.read_text().splitlines()
    # A one-cent change deep in the file: row counts and column names unchanged.
    parts = lines[500].split(",")
    parts[1] = f"{float(parts[1]) + 0.01:.6f}"
    lines[500] = ",".join(parts)
    path.write_text("\n".join(lines) + "\n")

    ok, message = verify(SOURCE, tmp_path)
    assert not ok, "a tampered frozen file passed verification"
    assert "digest" in message.lower() or "reproduce" in message.lower()
    assert a.output_sha256  # the original was non-empty, so this is a real comparison


# ── honesty of the repairs ─────────────────────────────────────────────────────

def test_widening_never_alters_open_or_close():
    """open and close build the direction target. If they move, the target moves."""
    from scripts.freeze_market_dataset import clean

    df = _frame()
    df.iloc[5, df.columns.get_loc("high")] = df.iloc[5]["close"] - 10
    df.iloc[9, df.columns.get_loc("low")] = df.iloc[9]["close"] + 10
    out, _ = clean(df)

    shared = out.index.intersection(df.index)
    np.testing.assert_allclose(out.loc[shared, "open"], df.loc[shared, "open"])
    np.testing.assert_allclose(out.loc[shared, "close"], df.loc[shared, "close"])


def test_widening_repairs_the_violation_instead_of_dropping_the_bar():
    """Dropping the 463 bad bars would remove them non-randomly."""
    from scripts.freeze_market_dataset import clean

    df = _frame()
    for i in (5, 9, 11):
        df.iloc[i, df.columns.get_loc("high")] = df.iloc[i]["close"] - 10
    out, steps = clean(df)

    assert len(out) == len(df), "widening must not remove rows"
    assert (out["high"] >= out[["open", "close"]].max(axis=1)).all()
    assert (out["low"] <= out[["open", "close"]].min(axis=1)).all()
    widen = next(s for s in steps if s.name == "widen_impossible_ohlc")
    assert widen.bars_touched == 3
    assert widen.rows_removed == 0


def test_weekend_bars_are_removed_and_counted():
    from scripts.freeze_market_dataset import clean

    df = _frame()
    sat = df.iloc[[7]].copy()
    sat.index = pd.DatetimeIndex(["2021-02-06"])
    out, steps = clean(pd.concat([df, sat]))

    assert len(out) == len(df)
    assert not (out.index.day_of_week >= 5).any()
    step = next(s for s in steps if s.name == "drop_weekend_bars")
    assert step.bars_touched == 1


def test_flat_bars_are_kept_because_removing_them_moves_the_base_rate():
    from scripts.freeze_market_dataset import clean

    df = _frame()
    for i in (10, 11):
        px = df.iloc[i]["close"]
        for col in ("open", "high", "low", "close"):
            df.iloc[i, df.columns.get_loc(col)] = px
    out, steps = clean(df)

    assert len(out) == len(df), "flat bars are a modelling choice, not a data defect"
    step = next(s for s in steps if s.name == "keep_flat_bars")
    assert step.bars_touched >= 2
    assert step.rows_removed == 0


# ── the committed artifact ─────────────────────────────────────────────────────

def test_the_manifest_records_every_step_with_its_own_count():
    manifest = json.loads(MANIFEST.read_text())
    names = {s["name"] for s in manifest["steps"]}
    assert names == {"drop_weekend_bars", "widen_impossible_ohlc", "keep_flat_bars"}
    for step in manifest["steps"]:
        assert "rows_in" in step and "rows_out" in step and "bars_touched" in step


def test_the_manifest_digest_matches_the_committed_csv():
    import hashlib

    manifest = json.loads(MANIFEST.read_text())
    actual = hashlib.sha256(FROZEN.read_bytes()).hexdigest()
    assert actual == manifest["sha256"]


def test_the_frozen_file_has_no_blocking_defects():
    """The whole point: downstream experiments read a file that passes the audit."""
    from scripts.audit_market_dataset import audit

    result = audit(FROZEN)
    assert result.blocking_failures == [], [c.name for c in result.blocking_failures]


def test_the_freeze_documents_that_widening_can_create_a_flat_bar():
    """A repair with a visible side effect must not hide it.

    `data/XAUUSD_40Y.csv` row 2009-11-23 has open == close == low with an
    impossible high BELOW them. Widening raises high to the close, which turns
    the bar flat. That is correct — the source bar carried no range — but it
    means the frozen file has 813 flat bars against the source's 812, and a
    reader comparing the two counts deserves to find this written down rather
    than conclude the cleaner invented a bar.
    """
    manifest = json.loads(MANIFEST.read_text())
    steps = {s["name"]: s for s in manifest["steps"]}
    assert steps["keep_flat_bars"]["bars_touched"] == 813
    # And the source really does have one fewer, with one of them collapsing.
    source = pd.read_csv(SOURCE, parse_dates=["Date"]).set_index("Date")
    src_flat = (
        (source["open"] == source["high"])
        & (source["high"] == source["low"])
        & (source["low"] == source["close"])
    )
    assert int(src_flat.sum()) == 812
