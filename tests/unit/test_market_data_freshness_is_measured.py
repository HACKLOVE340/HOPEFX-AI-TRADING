# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The data's age is measured from its last bar, not from the file's timestamp.

Retraining on 2026-11-04 produced a candidate that `promote()` refuses, and the
refusal is not about the fit: `ml/model_registry.py` requires a `data_end` within
`MODEL_MAX_AGE_DAYS`, and the newest cached bar is 2026-03-25. A file copied
yesterday from a seven-month-old export is a seven-month-old file, so the probe
reads the last line rather than `stat().st_mtime` — the same mistake
MODEL-AGE-IS-MTIME already made once with the model artifact.

The two limits are deliberately the same env var in both places. If the registry
gate and this probe could disagree, a refreshed history would turn one green and
leave the other red, and the discrepancy would be blamed on the model.
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import os
import pathlib
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]


def _register_module():
    name = "correction_register_under_test"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / "correction_register.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def register():
    return _register_module()


def _history(root: pathlib.Path, name: str, last_bar: str, rows: int = 3) -> pathlib.Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["Date,close,high,low,open,volume"]
    for offset in range(rows - 1, 0, -1):
        day = (dt.date.fromisoformat(last_bar) - dt.timedelta(days=offset)).isoformat()
        lines.append(f"{day},100,101,99,100,0")
    lines.append(f"{last_bar},100,101,99,100,0")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


# --------------------------------------------------------------------------
# The last bar, not the timestamp
# --------------------------------------------------------------------------


def test_the_newest_bar_comes_from_the_file_contents(register, tmp_path):
    _history(tmp_path, "data/XAUUSD_40Y.csv", "2026-03-25")
    _history(tmp_path, "data/XAUUSD_40Y_clamped.csv", "2026-03-20")

    newest, source = register._newest_cached_bar(root=tmp_path)

    assert newest == dt.date(2026, 3, 25)
    assert source == "data/XAUUSD_40Y.csv"


def test_a_fresh_mtime_does_not_make_an_old_file_fresh(register, tmp_path):
    """The failure this probe exists to avoid: copy a file, keep the stale bars."""
    path = _history(tmp_path, "data/XAUUSD_40Y.csv", "2026-01-05")
    future = (dt.datetime.now() + dt.timedelta(days=1)).timestamp()
    os.utime(path, (future, future))

    newest, _ = register._newest_cached_bar(root=tmp_path)

    assert newest == dt.date(2026, 1, 5)


def test_the_datetime_form_is_read_as_a_date(register, tmp_path):
    """`XAUUSD_40Y_clamped.csv` stamps its rows with a full ISO datetime."""
    path = tmp_path / "data/XAUUSD_40Y_clamped.csv"
    path.parent.mkdir(parents=True)
    path.write_text(
        "Date,close,high,low,open,volume\n2026-03-24 00:00:00+00:00,100,101,99,100,0\n",
        encoding="utf-8",
    )

    newest, _ = register._newest_cached_bar(root=tmp_path)

    assert path.exists()
    assert newest == dt.date(2026, 3, 24)


def test_no_readable_history_is_unknown_rather_than_zero(register, tmp_path):
    newest, source = register._newest_cached_bar(root=tmp_path)

    assert newest is None
    assert source == ""


# --------------------------------------------------------------------------
# The probe
# --------------------------------------------------------------------------


def _fake(register, monkeypatch, newest, source="data/XAUUSD_40Y.csv"):
    monkeypatch.setattr(register, "_newest_cached_bar", lambda root=None: (newest, source))


def test_a_stale_history_is_owner_work_with_the_age_in_the_message(register, monkeypatch):
    _fake(register, monkeypatch, dt.date.today() - dt.timedelta(days=224))
    monkeypatch.setenv("MODEL_MAX_AGE_DAYS", "30")

    status, measured = register._p_stale_market_data()

    assert status == register.OWNER
    assert "224 days old" in measured
    assert "no model trained on it can be promoted" in measured


def test_a_fresh_history_closes_it(register, monkeypatch):
    _fake(register, monkeypatch, dt.date.today() - dt.timedelta(days=2))
    monkeypatch.setenv("MODEL_MAX_AGE_DAYS", "30")

    status, measured = register._p_stale_market_data()

    assert status == register.FIXED
    assert "2 days old" in measured


def test_the_probe_and_the_registry_gate_read_the_same_limit(register, monkeypatch):
    """224 days is stale at 30 and fine at 365 — the env var is the only input."""
    _fake(register, monkeypatch, dt.date.today() - dt.timedelta(days=224))

    monkeypatch.setenv("MODEL_MAX_AGE_DAYS", "30")
    assert register._p_stale_market_data()[0] == register.OWNER

    monkeypatch.setenv("MODEL_MAX_AGE_DAYS", "365")
    assert register._p_stale_market_data()[0] == register.FIXED


def test_a_disabled_limit_is_unverified_rather_than_green(register, monkeypatch):
    _fake(register, monkeypatch, dt.date.today() - dt.timedelta(days=224))
    monkeypatch.setenv("MODEL_MAX_AGE_DAYS", "0")

    status, measured = register._p_stale_market_data()

    assert status == register.UNVERIFIED
    assert "gate is off" in measured


def test_a_future_bar_is_unverified_rather_than_fresh(register, monkeypatch):
    _fake(register, monkeypatch, dt.date.today() + dt.timedelta(days=3))
    monkeypatch.setenv("MODEL_MAX_AGE_DAYS", "30")

    status, measured = register._p_stale_market_data()

    assert status == register.UNVERIFIED
    assert "in the future" in measured


def test_no_history_at_all_is_unverified_and_names_the_files(register, monkeypatch):
    _fake(register, monkeypatch, None, source="")

    status, measured = register._p_stale_market_data()

    assert status == register.UNVERIFIED
    assert "XAUUSD_40Y.csv" in measured


def test_the_registry_gate_measures_the_same_thing(register):
    """`promote()` compares `data_end` to the same variable, in the same units."""
    source = (REPO / "ml" / "model_registry.py").read_text(encoding="utf-8")

    assert "MODEL_MAX_AGE_DAYS" in source
    assert "data_end" in source
