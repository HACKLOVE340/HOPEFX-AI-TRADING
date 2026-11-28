"""The campaign stamped a tick with a timestamp for a bar that never existed.

`fetch_last_closed_bar` took the newest TICK — a point-in-time price with a real
timestamp — and returned:

    closed_at = (now - timedelta(days=1)).replace(hour=0, minute=0, second=0)

so a tick at 14:00 on Tuesday became "Monday 00:00". The timestamp was invented,
and the price attached to it was not Monday's close: it was Tuesday afternoon's
mid. Any observation recorded from that pair is a bar that never existed, at a
price that bar never traded.

It was also DEAD CODE — nothing called it; the live path goes through
`fetch_recent_bars`. That is why fixing the feed read (F260) did not surface it.
Dead code that fabricates a timestamp is still a trap: the next person to wire a
feed would have found a function that already returned a "closed bar" and used it.

It is deleted, and the guard is now on the path that actually runs: a bar must be
timezone-aware, not in the future, not duplicated, aligned to a UTC day boundary,
and not today's still-open bar.

`--id F269`
"""

from __future__ import annotations

import asyncio
import importlib.util
import os
import sys
from datetime import datetime, timedelta, timezone
from enum import StrEnum
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "run_forward_paper_campaign.py"


@pytest.fixture(scope="module")
def campaign():
    spec = importlib.util.spec_from_file_location("campaign_bar_timestamps", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules["campaign_bar_timestamps"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def feed(campaign, monkeypatch):
    """Install a fake GoldFeedManager whose bars the test controls."""
    from enum import StrEnum as _StrEnum

    class Source(_StrEnum):
        GOLDAPI = "goldapi"

    holder: dict[str, object] = {"bars": []}

    def make_bar(stamp, synthetic=False):
        class Bar:
            close_time = stamp
            open_time = stamp
            open = high = low = close = 2000.0
            volume = 1.0
            is_synthetic = synthetic

        return Bar()

    class FakeFeed:
        is_configured = True

        async def fetch_ohlcv(self, timeframe="1d", limit=400):
            return holder["bars"]

    class FakeManager:
        def __init__(self):
            self._feeds = {Source.GOLDAPI: FakeFeed()}

    import data_layer.feeds.gold.manager as manager_module

    monkeypatch.setenv("GOLDAPI_IO_KEY", "test-key")
    monkeypatch.setattr(manager_module, "GoldFeedManager", FakeManager)

    def install(bars):
        holder["bars"] = bars
        return holder

    install.make_bar = make_bar
    return install


def _yesterday_midnight() -> datetime:
    now = datetime.now(timezone.utc)
    return (now - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)


# ---------------------------------------------------------------------------
# The fabricated function is gone
# ---------------------------------------------------------------------------


def test_the_fabricating_function_is_deleted(campaign):
    assert not hasattr(campaign, "fetch_last_closed_bar"), (
        "fetch_last_closed_bar is back. It invents a bar timestamp from `now` instead of "
        "using the feed's own, and it is not called by anything."
    )


def test_nothing_labels_a_bar_from_the_campaign_clock():
    """The specific fabrication, as a source assertion."""
    source = SCRIPT.read_text()
    assert "closed_at = (now - timedelta(days=1))" not in source, (
        "a bar timestamp is being derived from the campaign clock rather than from the feed"
    )


# ---------------------------------------------------------------------------
# The live path enforces that a bar is really a closed, aligned bar
# ---------------------------------------------------------------------------


def test_a_genuine_closed_daily_bar_is_accepted(campaign, feed):
    feed([feed.make_bar(_yesterday_midnight())])
    bars = asyncio.run(campaign.fetch_recent_bars("XAUUSD"))
    assert len(bars) == 1
    assert bars[0]["time"] == _yesterday_midnight()


def test_an_intraday_bar_is_refused(campaign, feed):
    """Not aligned to a day boundary: 'hold 5 bars' would mean five hours."""
    feed([feed.make_bar(_yesterday_midnight() + timedelta(hours=14))])
    with pytest.raises(campaign.FeedUnavailable, match="not aligned to a UTC day boundary"):
        asyncio.run(campaign.fetch_recent_bars("XAUUSD"))


def test_a_future_bar_is_refused(campaign, feed):
    feed([feed.make_bar(datetime.now(timezone.utc) + timedelta(days=2))])
    with pytest.raises(campaign.FeedUnavailable, match="in the FUTURE"):
        asyncio.run(campaign.fetch_recent_bars("XAUUSD"))


def test_a_naive_timestamp_is_refused(campaign, feed):
    feed([feed.make_bar(_yesterday_midnight().replace(tzinfo=None))])
    with pytest.raises(campaign.FeedUnavailable, match="no timezone"):
        asyncio.run(campaign.fetch_recent_bars("XAUUSD"))


def test_todays_still_open_bar_is_refused(campaign, feed):
    today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    feed([feed.make_bar(today)])
    with pytest.raises(campaign.FeedUnavailable, match="has not closed yet"):
        asyncio.run(campaign.fetch_recent_bars("XAUUSD"))


def test_a_duplicated_bar_timestamp_is_refused(campaign, feed):
    stamp = _yesterday_midnight()
    feed([feed.make_bar(stamp), feed.make_bar(stamp)])
    with pytest.raises(campaign.FeedUnavailable, match="two bars stamped"):
        asyncio.run(campaign.fetch_recent_bars("XAUUSD"))


def test_a_bar_without_a_timestamp_is_refused(campaign, feed):
    feed([feed.make_bar(None)])
    with pytest.raises(campaign.FeedUnavailable, match="no datetime timestamp"):
        asyncio.run(campaign.fetch_recent_bars("XAUUSD"))


# ---------------------------------------------------------------------------
# The helper must work from inside a running loop
# ---------------------------------------------------------------------------


def test_fetching_works_from_within_an_event_loop(campaign, feed):
    """`asyncio.run` inside a running loop raises, and it surfaced as a feed error."""
    feed([feed.make_bar(_yesterday_midnight())])

    async def call_from_async():
        return await campaign.fetch_recent_bars("XAUUSD")

    bars = asyncio.run(asyncio.wait_for(call_from_async(), timeout=60))
    assert len(bars) == 1


def test_a_programming_error_is_not_reported_as_a_feed_error(campaign, feed):
    """The wrapper in fetch_recent_bars must not disguise a bug as 'feed failed'.

    The failure mode this guards: `asyncio.run()` raised RuntimeError inside a
    running loop, and the campaign reported it as
    "a gold feed key is set but reading bars failed" — blaming the feed for a
    programming error.
    """
    feed([feed.make_bar(_yesterday_midnight())])

    async def control():
        return await campaign.fetch_recent_bars("XAUUSD")

    # This must NOT raise: the loop case is handled.
    assert asyncio.run(asyncio.wait_for(control(), timeout=60))


# ---------------------------------------------------------------------------
# Regression: deleting the dead code removed a live guard with it
#
# `fetch_last_closed_bar` held the only `is_synthetic` check in the module. It was
# dead, so the check was dead too — but deleting the function deleted the check
# rather than moving it, and the live bar path had none. The F260 tripwire caught
# it on the next register run. These two tests are the targeted version.
# ---------------------------------------------------------------------------


def test_a_bar_marked_synthetic_is_refused(campaign, feed):
    feed([feed.make_bar(_yesterday_midnight(), synthetic=True)])
    with pytest.raises(campaign.FeedUnavailable, match="is_synthetic"):
        asyncio.run(campaign.fetch_recent_bars("XAUUSD"))


def test_a_bar_whose_source_is_synthetic_is_refused(campaign, feed):
    bar = feed.make_bar(_yesterday_midnight())
    bar.source = "synthetic"
    feed([bar])
    with pytest.raises(campaign.FeedUnavailable, match="synthetic"):
        asyncio.run(campaign.fetch_recent_bars("XAUUSD"))
