# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The history importer refuses more than it writes, and the trainers still validate.

`DATA-STALE-HISTORY` cannot close without newer bars, and the bar file is the input
to every model the platform ships. So the importer is written the way the trainers
are: it validates rather than sanitises, it refuses rather than repairs, and it
records where every appended row came from.

The cases below are the ways a merge could go wrong and stay quiet:

* a malformed bar appended because "the venue exported it" — the trainers would
  then refuse to start, which reads like a training problem rather than an import;
* a duplicated day, where one of two bars is silently chosen and a return doubles;
* an overlapping export, where two versions of the same day are interleaved and
  nobody notices until a backtest is unreproducible;
* a successful-looking run that appended nothing, or wrote without a backup and a
  provenance record.
"""

from __future__ import annotations

import importlib.util
import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import import_price_history as imp  # noqa: E402

HEADER = "Date,close,high,low,open,volume\n"


def _csv(*rows: str) -> str:
    return HEADER + "".join(r + "\n" for r in rows)


def _write(tmp_path: pathlib.Path, content: str, name: str = "new.csv") -> pathlib.Path:
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    return path


def _cached(tmp_path: pathlib.Path, last: str = "2026-03-25") -> pathlib.Path:
    path = tmp_path / "cache.csv"
    path.write_text(_csv(f"{last},2000,2001,1999,2000,10"), encoding="utf-8")
    return path


# --------------------------------------------------------------------------
# Parsing refuses bad input
# --------------------------------------------------------------------------


def test_a_clean_file_parses():
    parsed = imp.parse(_csv("2026-04-01,2100,2110,2090,2095,12"))

    assert parsed.rows_seen == 1
    assert parsed.first.isoformat() == "2026-04-01"
    assert parsed.rows[0][1]["volume"] == 12


@pytest.mark.parametrize(
    ("row", "expected"),
    [
        ("2026-04-01,2100,2090,2110,2100,1", "high 2090.0 < low 2110.0"),
        ("2026-04-01,2100,2110,2090,2095,1", None),
        ("2026-04-01,2200,2110,2090,2095,1", "close 2200.0 outside"),
        ("not-a-date,2100,2110,2090,2095,1", "is not ISO"),
        ("2026-04-01,-5,2110,2090,2095,1", "is not a positive price"),
    ],
)
def test_each_malformed_bar_is_refused_with_its_reason(row, expected):
    if expected is None:
        imp.parse(_csv(row))  # the valid control
        return
    with pytest.raises(imp.Refused) as refused:
        imp.parse(_csv(row))
    assert expected in str(refused.value)


def test_a_duplicate_day_is_refused():
    with pytest.raises(imp.Refused) as refused:
        imp.parse(_csv("2026-04-01,2100,2110,2090,2095,1", "2026-04-01,2101,2111,2091,2096,1"))

    assert "appears more than once" in str(refused.value)


def test_a_missing_column_is_refused_and_named():
    with pytest.raises(imp.Refused) as refused:
        imp.parse("Date,close,high,low\n2026-04-01,2100,2110,2090\n")

    assert "open" in str(refused.value)


def test_an_empty_file_is_refused_rather_than_imported_as_zero_rows():
    with pytest.raises(imp.Refused):
        imp.parse(HEADER)


# --------------------------------------------------------------------------
# Merging refuses overlaps
# --------------------------------------------------------------------------


def test_only_bars_after_the_cached_history_are_appended():
    parsed = imp.parse(_csv("2026-04-01,2100,2110,2090,2095,1", "2026-04-02,2101,2111,2091,2096,1"))

    rows, why = imp.merge(parsed, last_cached=imp.date(2026, 3, 25))

    assert len(rows) == 2
    assert "2 bar(s)" in why


def test_a_file_that_starts_before_the_cache_ends_is_refused():
    """Two versions of one day is a manual decision, not a merge rule."""
    parsed = imp.parse(_csv("2026-03-24,2100,2110,2090,2095,1", "2026-04-01,2101,2111,2091,2096,1"))

    with pytest.raises(imp.Refused) as refused:
        imp.merge(parsed, last_cached=imp.date(2026, 3, 25))

    assert "manual decision" in str(refused.value)


def test_a_file_that_repeats_the_cached_last_day_keeps_the_cached_row():
    """Real exports start a bar or two early. Nothing is restated; nothing is lost."""
    parsed = imp.parse(_csv("2026-03-25,9999,9999,9999,9999,1", "2026-04-01,2101,2111,2091,2096,1"))

    rows, why = imp.merge(parsed, last_cached=imp.date(2026, 3, 25))

    assert [r[0].isoformat() for r in rows] == ["2026-04-01"]
    assert "repeats that day and is not appended" in why


def test_a_file_with_nothing_newer_is_reported_as_nothing_newer():
    parsed = imp.parse(_csv("2026-04-01,2100,2110,2090,2095,1"))

    rows, why = imp.merge(parsed, last_cached=imp.date(2026, 4, 1))

    assert rows == []
    assert "nothing newer" in why


def test_the_cached_files_last_bar_is_read_from_the_file(tmp_path):
    path = _cached(tmp_path, "2026-03-25")

    assert imp.cached_last_bar(path) == imp.date(2026, 3, 25)
    assert imp.cached_last_bar(tmp_path / "absent.csv") is None


# --------------------------------------------------------------------------
# Writing
# --------------------------------------------------------------------------


def _merge_target(tmp_path, rows_csv: str, last: str = "2026-03-25"):
    target = _cached(tmp_path, last)
    parsed = imp.parse(rows_csv)
    rows, _why = imp.merge(parsed, last_cached=imp.cached_last_bar(target))
    return target, rows


def test_an_import_appends_a_backup_and_a_provenance_record(tmp_path):
    target, rows = _merge_target(
        tmp_path,
        _csv("2026-04-01,2100,2110,2090,2095,1", "2026-04-02,2101,2111,2091,2096,1"),
    )
    source = _write(tmp_path, _csv("2026-04-01,2100,2110,2090,2095,1", "2026-04-02,2101,2111,2091,2096,1"))

    entry = imp.apply_import(rows, source, "deadbeef", target=target, provenance=tmp_path / "prov.json")

    appended = target.read_text(encoding="utf-8").strip().splitlines()
    assert appended[-1].startswith("2026-04-02,")
    assert pathlib.Path(entry["backup"]).exists(), "no backup was kept"
    record = json.loads((tmp_path / "prov.json").read_text(encoding="utf-8"))
    assert record[0]["bars_added"] == 2
    assert record[0]["source_sha256"] == "deadbeef"
    assert record[0]["range"] == {"from": "2026-04-01", "to": "2026-04-02"}


def test_provenance_accumulates_rather_than_overwriting(tmp_path):
    target, rows = _merge_target(tmp_path, _csv("2026-04-01,2100,2110,2090,2095,1"))
    source = _write(tmp_path, _csv("2026-04-01,2100,2110,2090,2095,1"))
    prov = tmp_path / "prov.json"

    imp.apply_import(rows, source, "a", target=target, provenance=prov)
    target2, rows2 = _merge_target(tmp_path, _csv("2026-04-03,2102,2112,2092,2097,1"), last="2026-04-01")
    imp.apply_import(rows2, source, "b", target=target2, provenance=prov)

    record = json.loads(prov.read_text(encoding="utf-8"))
    assert [r["source_sha256"] for r in record] == ["a", "b"], "an import erased the earlier provenance"


def test_a_dry_run_writes_nothing(tmp_path, monkeypatch):
    target, _rows = _merge_target(tmp_path, _csv("2026-04-01,2100,2110,2090,2095,1"))
    source = _write(tmp_path, _csv("2026-04-01,2100,2110,2090,2095,1"))
    before = target.read_text(encoding="utf-8")

    code = imp.main([str(source), "--target", str(target)])

    assert code == 0
    assert target.read_text(encoding="utf-8") == before


def test_the_cli_refuses_a_bad_file_and_writes_nothing(tmp_path):
    target = _cached(tmp_path)
    before = target.read_text(encoding="utf-8")
    source = _write(tmp_path, _csv("2026-04-01,2100,2090,2110,2095,1"))

    assert imp.main([str(source), "--apply", "--target", str(target)]) == 2
    assert target.read_text(encoding="utf-8") == before


def test_the_cli_reports_nothing_newer_rather_than_succeeding_quietly(tmp_path, capsys):
    target = _cached(tmp_path, "2026-04-05")
    source = _write(tmp_path, _csv("2026-04-05,2100,2110,2090,2095,1"))

    assert imp.main([str(source), "--target", str(target)]) == 0

    assert "nothing to import" in capsys.readouterr().out


# --------------------------------------------------------------------------
# The import does not weaken the trainers' own check
# --------------------------------------------------------------------------


def test_the_importer_does_not_touch_the_trainers_validation():
    """The importer validates its own input; it must not relax anyone else's."""
    trainer = (ROOT / "ml" / "train_advanced.py").read_text(encoding="utf-8")
    importer = (ROOT / "scripts" / "import_price_history.py").read_text(encoding="utf-8")

    assert "TRAIN_ALLOW_CORRUPT_HISTORY" not in importer
    assert "_assert_ohlc_integrity_for_training" in trainer, "the trainer's own integrity check is gone"
