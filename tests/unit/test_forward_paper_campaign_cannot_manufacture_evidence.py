# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A forward campaign must not be satisfiable by a fast loop.

The 82 committed trades are historical replay: the bars were known when the run
started. Prospective forward paper trading is a different object — it can only
accumulate by real time passing and real bars arriving. The whole value of the
distinction is destroyed if the prospective runner can be pointed at a file and
run to completion in seconds.

These tests pin the refusals that make that impossible:

* a bar that is not newer than the last one seen is refused (no double-counting);
* a bar dated in the future is refused (a bar that has not closed is not an
  observation);
* a bar predating the campaign start is refused (that is history);
* with no live feed, the campaign records NOTHING rather than borrowing the
  frozen CSV;
* the report's day count comes from wall-clock time, not from bar count.
"""

from __future__ import annotations

import importlib.util
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "run_forward_paper_campaign.py"


def _module():
    spec = importlib.util.spec_from_file_location("forward_campaign", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules["forward_campaign"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def campaign():
    return _module()


NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)


def test_a_fresh_campaign_reports_zero_and_says_so(campaign, tmp_path):
    state = campaign.load_state(tmp_path / "does-not-exist.json")
    report = campaign.report(state, NOW)

    assert report["trades_recorded"] == 0
    assert report["qualifies_release"] is False
    assert report["trades_short_by"] == campaign.REQUIRED_TRADES
    assert report["days_short_by"] == campaign.REQUIRED_DAYS
    assert "No bar has been observed" in state["note"]


def test_the_same_bar_cannot_be_counted_twice(campaign):
    state = {
        "started_at": (NOW - timedelta(days=5)).isoformat(),
        "last_bar_at": (NOW - timedelta(days=1)).isoformat(),
    }
    ok, why = campaign.accept_bar(state, NOW - timedelta(days=1), NOW)
    assert not ok
    assert "twice" in why


def test_a_future_bar_is_refused(campaign):
    state = {"started_at": (NOW - timedelta(days=5)).isoformat()}
    ok, why = campaign.accept_bar(state, NOW + timedelta(hours=6), NOW)
    assert not ok
    assert "future" in why


def test_a_bar_predating_the_campaign_is_refused(campaign):
    """The distinction the whole script exists for: history is not a forward observation."""
    state = {"started_at": NOW.isoformat()}
    ok, why = campaign.accept_bar(state, NOW - timedelta(days=400), NOW)
    assert not ok
    # Assert the REASON, not the word. The message was reworded to say how old the
    # bar is and what the limit is, which is strictly more useful than "predates";
    # a test on the old word fails against better code.
    assert "days old" in why and "limit" in why, why


def test_a_genuinely_new_bar_is_accepted(campaign):
    state = {
        "started_at": (NOW - timedelta(days=3)).isoformat(),
        "last_bar_at": (NOW - timedelta(days=2)).isoformat(),
    }
    ok, why = campaign.accept_bar(state, NOW - timedelta(days=1), NOW)
    assert ok, why


def test_days_observed_comes_from_the_clock_not_the_bar_count(campaign):
    """Bar counts cannot stand in for elapsed time."""
    state = {
        "started_at": (NOW - timedelta(days=2)).isoformat(),
        "bars_observed": 5000,
        "trades": [{}] * 700,
    }
    report = campaign.report(state, NOW)
    assert report["wall_clock_days_observed"] == pytest.approx(2.0, abs=0.01)
    assert report["days_short_by"] == pytest.approx(campaign.REQUIRED_DAYS - 2.0, abs=0.01)
    assert report["qualifies_release"] is False, "700 trades in 2 days must not pass a 30-day bar"


def test_no_live_feed_means_no_observation_rather_than_a_csv_fallback(campaign):
    """A forward campaign fed from a historical file is a replay wearing a new name."""
    import ast
    import inspect

    # Strip the docstring first. It explains that the function does NOT fall back
    # to the frozen CSV, and a raw source search matches that prose — the same
    # trap this register has recorded twice already. A probe that reads the
    # rationale instead of the code reports the opposite of the truth.
    # The tick path (`fetch_last_closed_bar`) was deleted by F269; the live read is
    # `fetch_recent_bars`. The requirement is unchanged — this function must not
    # reach for the frozen file — so the check follows the function.
    full = inspect.getsource(campaign.fetch_recent_bars)
    node = ast.parse(full).body[0]
    # `get_docstring` DEDENTS, so a plain replace misses the indented source.
    # Blank the docstring's declaration lines by span instead.
    if (
        node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(getattr(node.body[0], "value", None), ast.Constant)
    ):
        lines = full.splitlines()
        first = node.body[0].lineno - node.lineno
        last = node.body[0].end_lineno - node.lineno
        src = "\n".join(lines[:first] + ['""""""'] + lines[last + 1 :])
    else:
        src = full

    assert "frozen" not in src.lower(), "the forward feed falls back to the frozen CSV"
    assert "XAUUSD_40Y" not in src, "the forward feed reads a historical file"
    # And it must be able to report the absence honestly.
    assert "return []" in src or "return None" in src
