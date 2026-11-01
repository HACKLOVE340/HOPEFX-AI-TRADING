"""A staged macro history file is authoritative, so every defect must refuse."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import pytest

from ml.macro_history_staging import MacroStagingError, load_staged_macro_history

UTC = timezone.utc
START = datetime(2024, 1, 1, tzinfo=UTC)
END = datetime(2024, 6, 1, tzinfo=UTC)
SERIES = ("dxy", "yield_10y", "yield_5y", "gold", "silver")


def _write(path: Path, *, days: range, base: datetime = START - timedelta(days=3), columns=SERIES, index=None) -> Path:
    stamps = [base + timedelta(days=d) for d in days]
    frame = pd.DataFrame({c: [100.0 + i for i in range(len(stamps))] for c in columns}, index=stamps)
    frame.index.name = "date"
    if index is not None:
        frame.index = index
    frame.to_csv(path)
    return path


def _covering(tmp_path: Path) -> Path:
    return _write(tmp_path / "macro.csv", days=range(0, 200))


def test_missing_file_refuses_instead_of_falling_back(tmp_path: Path) -> None:
    with pytest.raises(MacroStagingError, match="not found"):
        load_staged_macro_history(tmp_path / "absent.csv", start=START, end=END)


def test_valid_covering_file_loads_sorted_utc_index(tmp_path: Path) -> None:
    frame = load_staged_macro_history(_covering(tmp_path), start=START, end=END)
    assert set(SERIES) <= set(frame.columns)
    assert isinstance(frame.index, pd.DatetimeIndex)
    assert frame.index.tz is not None
    assert frame.index.is_monotonic_increasing


def test_naive_dates_are_taken_as_utc(tmp_path: Path) -> None:
    frame = load_staged_macro_history(
        _covering(tmp_path), start=START.replace(tzinfo=None), end=END.replace(tzinfo=None)
    )
    assert isinstance(frame.index, pd.DatetimeIndex)
    assert str(frame.index.tz) == "UTC"


def test_non_date_index_refuses(tmp_path: Path) -> None:
    path = tmp_path / "bad.csv"
    frame = pd.DataFrame({c: [1.0, 2.0] for c in SERIES}, index=["not-a-date", "also-not"])
    frame.index.name = "date"
    frame.to_csv(path)
    with pytest.raises(MacroStagingError, match="not a date"):
        load_staged_macro_history(path, start=START, end=END)


def test_duplicate_dates_refuse(tmp_path: Path) -> None:
    stamps = [START, START]
    frame = pd.DataFrame({c: [1.0, 2.0] for c in SERIES}, index=stamps)
    frame.index.name = "date"
    path = tmp_path / "dup.csv"
    frame.to_csv(path)
    with pytest.raises(MacroStagingError, match="duplicate"):
        load_staged_macro_history(path, start=START, end=START + timedelta(days=1))


def test_missing_required_series_refuses(tmp_path: Path) -> None:
    path = _write(tmp_path / "short.csv", days=range(0, 200), columns=("dxy", "gold"))
    with pytest.raises(MacroStagingError, match="missing required series"):
        load_staged_macro_history(path, start=START, end=END)


def test_no_finite_observations_refuses(tmp_path: Path) -> None:
    frame = pd.DataFrame({c: [float("nan"), float("inf")] for c in SERIES}, index=[START, START + timedelta(days=1)])
    frame.index.name = "date"
    path = tmp_path / "empty.csv"
    frame.to_csv(path)
    with pytest.raises(MacroStagingError, match="no finite"):
        load_staged_macro_history(path, start=START, end=START + timedelta(days=1))


def test_file_that_stops_early_refuses_instead_of_forward_filling(tmp_path: Path) -> None:
    path = _write(tmp_path / "early.csv", days=range(0, 30))  # ends about a month into a five-month window
    with pytest.raises(MacroStagingError, match="covers"):
        load_staged_macro_history(path, start=START, end=END)


def test_file_that_starts_late_refuses(tmp_path: Path) -> None:
    path = _write(tmp_path / "late.csv", days=range(120, 320))
    with pytest.raises(MacroStagingError, match="covers"):
        load_staged_macro_history(path, start=START, end=END)


def test_weekend_slack_is_tolerated(tmp_path: Path) -> None:
    # Ends three days before the window end, which is inside the one-week slack.
    path = _write(tmp_path / "slack.csv", days=range(-3, 151))
    frame = load_staged_macro_history(path, start=START, end=END)
    assert len(frame) > 0
