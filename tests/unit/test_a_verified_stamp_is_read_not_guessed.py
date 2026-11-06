# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The already-running branch of the paper clock read a name that does not exist.

`maybe_start` decides whether a stamp is already a running clock by reading the
stamp. The "already running" branch logged the stored account from a variable
called `stored_account`, which is not defined in that scope: the branch raised
`NameError` instead of returning `False`.

The consequence is narrow but real, and it is the kind of narrow that hides: the
path is reachable only when a **verified** stamp exists for the same environment
that is not a PENDING placeholder — exactly the state after a restart of a
qualified deployment. On that path the clock did not preserve the run; it raised,
and whatever called `maybe_start` decided what to do with an exception in a
trading-adjacent guard.

What the assertion is about: the returned value and the fact that the stamp was
left alone. The log line is checked too, because the reason this branch exists is
to say *why* nothing was overwritten.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from brokers.oanda_paper_clock import OandaPaperClock

pytestmark = pytest.mark.unit


def _verified_stamp(path: Path, *, days_running: int = 4) -> dict:
    """A stamp as a qualified deployment leaves it: connected, running, masked id."""
    started = datetime.now(UTC) - timedelta(days=days_running)
    stamp = {
        "started_utc": started.isoformat(),
        "target_days": 30,
        "broker": "oanda",
        "account_id": "001-004-1234567-001…",
        "environment": "practice",
        "live_gate_opens": (started + timedelta(days=30)).isoformat(),
        "verified_by_connection": True,
        "requires_real_account": False,
        "note": "oanda paper trading clock running",
    }
    path.write_text(json.dumps(stamp, indent=2), encoding="utf-8")
    return stamp


def test_a_running_stamp_is_preserved_rather_than_rewritten(tmp_path, caplog) -> None:
    stamp_path = tmp_path / "oanda_paper_start.json"
    before = _verified_stamp(stamp_path)

    clock = OandaPaperClock(stamp_path=stamp_path)
    with caplog.at_level("DEBUG"):
        started = clock.maybe_start(account_id="001-004-1234567-001", environment="practice")

    assert started is False, "a running clock is not restarted by a later connection"
    after = json.loads(stamp_path.read_text(encoding="utf-8"))
    assert after["started_utc"] == before["started_utc"], "the 30-day clock must not be reset"

    # And it says which account it preserved — from the stamp, masked as stored,
    # never lengthened by this log line.
    assert "already running" in caplog.text
    assert "001-004-" in caplog.text
    assert "001-004-1234567-001" not in caplog.text


def test_the_hash_masked_id_is_not_unmasked_in_the_log(tmp_path, caplog) -> None:
    """The stamp stores the id masked; a log must not print more than it holds."""
    stamp_path = tmp_path / "oanda_paper_start.json"
    _verified_stamp(stamp_path)

    clock = OandaPaperClock(stamp_path=stamp_path)
    with caplog.at_level("DEBUG"):
        clock.maybe_start(account_id="999-999-9999999-999", environment="practice")
    assert "999-999-9999999-999" not in caplog.text
