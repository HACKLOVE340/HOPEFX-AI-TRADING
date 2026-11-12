# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
tests/unit/test_action_journal_install_is_retried.py
====================================================
``api.devices.ensure_action_journal`` set ``_journal_installed = True`` after
its ``except`` block, so one transient failure (a volume not yet mounted, a
locked file) marked the journal "installed" for the life of the process and it
was never tried again. Device actions stayed refused (the journal seam is
fail-closed), but they stayed refused until somebody restarted the worker.

The repaired contract:

* the flag is set only after an install AND a writability health check pass;
* a failed attempt is retried on the next use of the operative runtime;
* while it is failing, device actions are still refused — never sent unrecorded.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from devices import action_journal

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    import api.devices as devices_api

    action_journal.set_durable_sink(None, store=None)
    action_journal._RECORDS.clear()
    monkeypatch.setattr(devices_api, "_journal_installed", False)
    monkeypatch.setattr(devices_api, "_runtime", None)
    if hasattr(devices_api, "_journal_last_error"):
        monkeypatch.setattr(devices_api, "_journal_last_error", None)
    yield
    action_journal.set_durable_sink(None, store=None)
    action_journal._RECORDS.clear()


def test_a_failed_install_is_retried_on_the_next_call(monkeypatch, tmp_path):
    import api.devices as devices_api

    monkeypatch.setenv("HOPEFX_OPERATIVE_ACTION_JOURNAL", str(tmp_path / "journal.sqlite3"))
    real_install = action_journal.install_durable_store
    calls = {"n": 0}

    def flaky_install(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("volume not mounted yet")
        return real_install(*args, **kwargs)

    monkeypatch.setattr(action_journal, "install_durable_store", flaky_install)

    devices_api.ensure_action_journal()
    assert calls["n"] == 1
    assert devices_api._journal_installed is False, (
        "a failed install must not be recorded as installed, or it is never retried"
    )

    devices_api.ensure_action_journal()
    assert calls["n"] == 2, "the second call must retry the install"
    assert devices_api._journal_installed is True
    assert action_journal.durable_sink_installed()


def test_an_unwritable_journal_path_is_not_marked_installed(monkeypatch, tmp_path):
    """Install itself does not open the file, so the health check must."""
    import api.devices as devices_api

    # A regular file where the parent directory should be: nothing can be created.
    not_a_dir = tmp_path / "not-a-directory"
    not_a_dir.write_text("x", encoding="utf-8")
    monkeypatch.setenv("HOPEFX_OPERATIVE_ACTION_JOURNAL", str(not_a_dir / "journal.sqlite3"))

    health = devices_api.ensure_action_journal()

    assert devices_api._journal_installed is False
    assert health["state"] != "healthy", health
    # Fail-closed meanwhile: a required durable record is refused.
    with pytest.raises(action_journal.ActionJournalUnavailable):
        action_journal.record({"op": "x"}, action_id="a-1", state="authorized")

    # Fix the path; the next use of the runtime retries and succeeds.
    good = tmp_path / "ok" / "journal.sqlite3"
    monkeypatch.setenv("HOPEFX_OPERATIVE_ACTION_JOURNAL", str(good))
    devices_api.get_runtime()
    assert devices_api._journal_installed is True
    event = action_journal.record({"op": "x"}, action_id="a-2", state="authorized")
    assert event["durability"] == "acknowledged_durable"
    assert Path(good).exists()


def test_get_runtime_retries_a_failed_journal_even_after_the_runtime_exists(monkeypatch, tmp_path):
    """The runtime is cached, so the retry cannot live only on the first build."""
    import api.devices as devices_api

    monkeypatch.setenv("HOPEFX_OPERATIVE_ACTION_JOURNAL", str(tmp_path / "j.sqlite3"))
    real_install = action_journal.install_durable_store
    calls = {"n": 0}

    def flaky_install(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("transient")
        return real_install(*args, **kwargs)

    monkeypatch.setattr(action_journal, "install_durable_store", flaky_install)

    first = devices_api.get_runtime()
    assert devices_api._journal_installed is False
    second = devices_api.get_runtime()
    assert second is first
    assert calls["n"] == 2
    assert devices_api._journal_installed is True
