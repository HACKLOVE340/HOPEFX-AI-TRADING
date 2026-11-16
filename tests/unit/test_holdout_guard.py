#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Tests for the prospective untouched holdout.

The load-bearing test is `test_reading_sealed_rows_without_declaring_fails`:
a boundary that nothing enforces is a comment, not a control. The rest pin the
honest reporting of an empty sealed set and the append-only ledger.
"""

from __future__ import annotations

import json

import pandas as pd
import pytest

from ml.holdout_guard import (
    SEALED_FROM,
    HoldoutBoundary,
    HoldoutLedger,
    HoldoutViolation,
    holdout_status,
    read_prices,
)


def _frame(rows: int, start: str = "2026-10-01") -> pd.DataFrame:
    idx = pd.date_range(start, periods=rows, freq="D")
    return pd.DataFrame({"close": range(rows)}, index=idx)


def test_boundary_splits_strictly_at_the_boundary():
    """A row exactly on the boundary is sealed, not permitted."""
    boundary = HoldoutBoundary()
    frame = pd.DataFrame(
        {"close": [1.0, 2.0, 3.0]},
        index=pd.to_datetime(["2026-10-30", SEALED_FROM, "2026-11-02"]),
    )
    permitted, held = boundary.split(frame)
    assert list(permitted.index) == [pd.Timestamp("2026-10-30")]
    assert len(held) == 2


def test_reading_sealed_rows_without_declaring_fails(tmp_path):
    """The guard must raise, not silently truncate, on an accidental read."""
    path = tmp_path / "prices.csv"
    frame = pd.DataFrame(
        {"close": [1.0, 2.0, 3.0, 4.0]},
        index=pd.to_datetime(["2026-10-29", "2026-10-30", "2026-11-02", "2026-11-03"]),
    )
    frame.to_csv(path)

    with pytest.raises(HoldoutViolation) as excinfo:
        read_prices(path=path)
    assert "sealed" in str(excinfo.value)

    # Declaring intent returns everything, including the sealed rows.
    full = read_prices(path=path, sealed=True)
    assert len(full) == 4


def test_reading_a_frame_entirely_before_the_boundary_is_allowed(tmp_path):
    path = tmp_path / "prices.csv"
    pd.DataFrame(
        {"close": [1.0, 2.0]},
        index=pd.to_datetime(["2026-10-28", "2026-10-29"]),
    ).to_csv(path)
    permitted = read_prices(path=path)
    assert len(permitted) == 2


def test_rows_before_clean_since_are_excluded(tmp_path):
    """Pre-2020 prices are a clamped reconstruction, never research data."""
    path = tmp_path / "prices.csv"
    pd.DataFrame(
        {"close": [1.0, 2.0, 3.0]},
        index=pd.to_datetime(["2015-01-02", "2020-01-02", "2020-01-03"]),
    ).to_csv(path)
    permitted = read_prices(path=path, sealed=True)
    assert permitted.index.min() >= pd.Timestamp("2020-01-01")
    assert len(permitted) == 2


def test_the_sealed_set_is_empty_at_the_current_data_boundary(tmp_path):
    """Reported honestly: no bars exist past the boundary, so no evidence."""
    path = tmp_path / "prices.csv"
    pd.DataFrame(
        {"close": [1.0, 2.0]},
        index=pd.to_datetime(["2026-10-29", "2026-10-30"]),
    ).to_csv(path)
    status = holdout_status(path=path)
    assert status["status"] == "empty"
    assert status["sealed_bars"] == 0
    assert status["has_evidence"] is False
    assert "false" in status["note"]


def test_a_populated_sealed_set_reports_accumulating(tmp_path):
    path = tmp_path / "prices.csv"
    pd.DataFrame(
        {"close": [1.0, 2.0, 3.0]},
        index=pd.to_datetime(["2026-10-30", "2026-11-02", "2026-11-03"]),
    ).to_csv(path)
    status = holdout_status(path=path)
    assert status["status"] == "accumulating"
    assert status["sealed_bars"] == 2
    assert status["has_evidence"] is True
    assert status["sealed_range"] == ["2026-11-02", "2026-11-03"]


def test_the_real_price_file_reports_an_empty_holdout():
    """Against the committed data: the boundary is at its final bar."""
    status = holdout_status()
    assert status["status"] == "empty", status
    assert status["boundary"]["sealed_from"] == SEALED_FROM
    assert status["has_evidence"] is False


def test_ledger_records_and_counts_repeated_looks(tmp_path):
    ledger = HoldoutLedger(path=tmp_path / "ledger.json")
    assert ledger.as_dict()["total_looks"] == 0

    ledger.record(
        model_id="xgb_macro",
        sealed_bars=20,
        window="2026-11-02 → 2026-11-30",
        outcome={"accuracy": 0.55},
        recorded_by="pytest",
    )
    ledger.record(
        model_id="xgb_macro",
        sealed_bars=40,
        window="2026-11-02 → 2026-12-31",
        outcome={"accuracy": 0.51},
        recorded_by="pytest",
    )
    ledger.record(
        model_id="lstm_signal",
        sealed_bars=40,
        window="2026-11-02 → 2026-12-31",
        outcome={"accuracy": 0.49},
        recorded_by="pytest",
    )

    summary = ledger.as_dict()
    assert summary["total_looks"] == 3
    assert summary["looks_per_model"] == {"xgb_macro": 2, "lstm_signal": 1}
    assert summary["repeated_look_models"] == ["xgb_macro"]


def test_ledger_survives_a_reload(tmp_path):
    path = tmp_path / "ledger.json"
    HoldoutLedger(path=path).record(
        model_id="rf_macro",
        sealed_bars=10,
        window="2026-11-02 → 2026-11-16",
        outcome={"accuracy": 0.5},
        recorded_by="pytest",
    )
    reloaded = HoldoutLedger(path=path)
    assert reloaded.look_count("rf_macro") == 1
    assert json.loads(path.read_text())["schema"] == "hopefx.holdout_ledger/1"


def test_ledger_is_append_only_on_disk(tmp_path):
    """Recording a look never discards an earlier one."""
    path = tmp_path / "ledger.json"
    for model in ("a", "b", "c"):
        HoldoutLedger(path=path).record(
            model_id=model,
            sealed_bars=5,
            window="w",
            outcome={},
            recorded_by="pytest",
        )
    assert HoldoutLedger(path=path).as_dict()["total_looks"] == 3


def test_a_corrupt_ledger_does_not_lose_the_process(tmp_path):
    path = tmp_path / "ledger.json"
    path.write_text("{not json")
    ledger = HoldoutLedger(path=path)
    assert ledger.as_dict()["total_looks"] == 0


def test_recording_a_look_does_not_promote_a_model():
    """Standing constraint: nothing in the holdout path can promote."""
    import inspect

    from ml import holdout_guard

    source = inspect.getsource(holdout_guard)
    for forbidden in ("promote(", "set_active_version", "enable_live_trading", "serving.promoted ="):
        assert forbidden not in source
