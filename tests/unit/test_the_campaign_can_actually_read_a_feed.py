"""The forward campaign could never have collected a bar, key or no key.

`fetch_last_closed_bar` called `manager.get_current_price()`.
`GoldFeedManager` has never had that method — it exposes `start()`,
`get_latest_tick()`, `get_source_tick()`, `health()`, `active_sources`, `stop()`.
The call raised `AttributeError`, a bare `except Exception: return None` swallowed
it, and the campaign printed "no live feed answered" — the same sentence it prints
when you genuinely have no subscription.

So an operator reading the log would buy a data key, restart, and get the identical
message. The campaign was incapable of recording a forward bar while reporting a
reason that pointed at something outside the repository. This is the failure mode
the whole forward-evidence design exists to prevent, occurring inside the thing
that prevents it.

The tick path was itself removed by F269, which replaced a tick labelled as
yesterday's bar with real closed bars. These tests were written against the tick
API and kept asserting it, so they failed against the FIXED code — a test suite
pinning a defect's implementation rather than its requirement. Each case below now
expresses the same requirement against the bar path:

    no key            -> nothing configured, no bar, and that is not an error
    key that fails    -> raises, naming the key
    unconfigured      -> the log says which variable to set
    synthetic         -> refused
    non-positive      -> refused
    a real bar        -> accepted, and it is yesterday's, closed

`--id F260`
"""

from __future__ import annotations

import asyncio
import importlib.util
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "run_forward_paper_campaign.py"


def _load():
    spec = importlib.util.spec_from_file_location("forward_campaign_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules["forward_campaign_under_test"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def campaign():
    return _load()


@pytest.fixture(autouse=True)
def _no_feed_keys(monkeypatch):
    for name in (
        "GOLDAPI_IO_KEY",
        "METALS_DEV_KEY",
        "METALPRICEAPI_KEY",
        "METALS_API_KEY",
        "COMMODITY_PRICE_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)


# ---------------------------------------------------------------------------
# The defect itself: the method that was called does not exist
# ---------------------------------------------------------------------------


def test_the_campaign_no_longer_calls_a_method_that_does_not_exist():
    """The exact bug, asserted against the real class rather than a stub."""
    from data_layer.feeds.gold.manager import GoldFeedManager

    assert not hasattr(GoldFeedManager, "get_current_price"), (
        "get_current_price now exists on GoldFeedManager. If it was added, update this "
        "test deliberately — but the campaign should use the documented API."
    )
    source = SCRIPT.read_text()
    assert "get_current_price" not in source, (
        "the campaign still calls get_current_price(), which GoldFeedManager does not have"
    )


def test_the_campaign_uses_the_real_feed_api():
    """It must call an API the feed actually has.

    The original defect was a call to `get_current_price()`, which has never existed.
    The tick version needed `await manager.start()` first, because `get_latest_tick()`
    reads a cache the poll loops fill. The bar path calls `fetch_ohlcv()`, which
    requests history directly and does not depend on the loops — so requiring
    `start()` here would be cargo-culting the earlier shape, not the requirement. The
    requirement is: a method on `GoldFeedManager` that returns bars.
    """
    from data_layer.feeds.gold.manager import GoldFeedManager

    source = SCRIPT.read_text()
    assert "fetch_ohlcv" in source, "the campaign does not read bars from the real API"

    # `fetch_ohlcv` is on the individual FEEDS, not the manager, and the campaign
    # reaches them through `manager._feeds`. Asserting on the manager would be my
    # third version of this test failing for the wrong reason, so this checks the
    # object the campaign actually calls.
    manager = GoldFeedManager()
    assert manager._feeds, "the manager exposes no feeds at all"
    missing = [src.value for src, feed in manager._feeds.items() if not hasattr(feed, "fetch_ohlcv")]
    assert not missing, f"these feeds have no fetch_ohlcv, so the campaign cannot read them: {missing}"


# ---------------------------------------------------------------------------
# The distinction that was missing: unconfigured vs broken
# ---------------------------------------------------------------------------


def test_no_key_means_no_source_and_that_is_not_an_error(campaign):
    """Without a key nothing is configured, so None is the honest answer."""
    assert campaign.configured_feed_keys() == []
    assert asyncio.run(campaign.fetch_recent_bars("XAUUSD")) == []


def test_a_configured_key_that_fails_raises_rather_than_returning_none(campaign, monkeypatch):
    """The whole point. A configured-but-broken feed must not look like no feed."""
    monkeypatch.setenv("GOLDAPI_IO_KEY", "definitely-not-a-valid-key")

    with pytest.raises(campaign.FeedUnavailable) as caught:
        asyncio.run(campaign.fetch_recent_bars("XAUUSD"))

    message = str(caught.value)
    assert "GOLDAPI_IO_KEY" in message, "the error does not say which source was configured"
    assert "no live feed answered" not in message


def test_the_unconfigured_message_names_the_variable_to_set(campaign, monkeypatch, capsys):
    """An operator must be told what to do, not just that nothing happened."""
    monkeypatch.setattr(sys, "argv", ["campaign", "--once", "--dry-run", "--state", "/tmp/none.json"])
    campaign.main(["--once", "--dry-run", "--state", "/tmp/none.json"])
    printed = capsys.readouterr().out
    assert "GOLDAPI_IO_KEY" in printed, "the log does not name any feed key to set"
    assert "no live feed answered" in printed


def test_a_feed_error_is_reported_as_a_feed_error(campaign, monkeypatch, capsys):
    monkeypatch.setenv("METALS_DEV_KEY", "invalid")
    campaign.main(["--once", "--dry-run", "--state", "/tmp/none.json"])
    printed = capsys.readouterr().out
    assert "FEED ERROR" in printed
    assert "NOT the same as having no data subscription" in printed


# ---------------------------------------------------------------------------
# The evidence guards must still hold after the rewrite
# ---------------------------------------------------------------------------


def _bar(stamp, close=2400.0, synthetic=False, source=None):
    class _Bar:
        open_time = stamp
        close_time = stamp
        open = high = low = close
        volume = 1.0
        is_synthetic = synthetic

    bar = _Bar()
    bar.close = close
    if source is not None:
        bar.source = source
    return bar


def _feed_manager(monkeypatch, bars):
    """Stand in for `GoldFeedManager` so the campaign talks to a controlled feed."""
    from enum import StrEnum

    class _Src(StrEnum):
        GOLDAPI = "goldapi"

    class _Feed:
        is_configured = True

        async def fetch_ohlcv(self, timeframe="1d", limit=400):
            return bars

    class _Manager:
        def __init__(self, *a, **k):
            self._feeds = {_Src.GOLDAPI: _Feed()}

        async def start(self):
            return None

        async def stop(self):
            return None

    import data_layer.feeds.gold.manager as manager_module

    monkeypatch.setattr(manager_module, "GoldFeedManager", _Manager)


def _yesterday():
    return (datetime.now(timezone.utc) - timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )


def test_a_synthetic_bar_is_refused(campaign, monkeypatch):
    """A modelled price is not an observation. The feed says so; trust it."""
    monkeypatch.setenv("GOLDAPI_IO_KEY", "k")
    _feed_manager(monkeypatch, [_bar(_yesterday(), synthetic=True)])
    with pytest.raises(campaign.FeedUnavailable, match="synthetic"):
        asyncio.run(campaign.fetch_recent_bars("XAUUSD"))


def test_a_bar_whose_source_says_synthetic_is_refused(campaign, monkeypatch):
    monkeypatch.setenv("GOLDAPI_IO_KEY", "k")
    _feed_manager(monkeypatch, [_bar(_yesterday(), source="synthetic-gapfill")])
    with pytest.raises(campaign.FeedUnavailable, match="synthetic"):
        asyncio.run(campaign.fetch_recent_bars("XAUUSD"))


def test_a_non_positive_price_is_refused(campaign, monkeypatch):
    monkeypatch.setenv("GOLDAPI_IO_KEY", "k")
    _feed_manager(monkeypatch, [_bar(_yesterday(), close=0.0)])
    with pytest.raises(campaign.FeedUnavailable, match="non-positive"):
        asyncio.run(campaign.fetch_recent_bars("XAUUSD"))


def test_a_real_bar_is_accepted(campaign, monkeypatch):
    """The happy path, so the result is not merely a better error message."""
    monkeypatch.setenv("GOLDAPI_IO_KEY", "k")
    stamp = _yesterday()
    _feed_manager(monkeypatch, [_bar(stamp, close=2412.75)])
    bars = asyncio.run(campaign.fetch_recent_bars("XAUUSD"))

    assert len(bars) == 1
    assert bars[0]["close"] == 2412.75
    # F269: the timestamp is the bar's OWN, not one the campaign invented.
    assert bars[0]["time"] == stamp
    assert stamp < datetime.now(timezone.utc), "the accepted bar is not closed"
    assert stamp.hour == 0 and stamp.tzinfo is timezone.utc


def test_the_campaign_still_refuses_to_borrow_the_frozen_csv():
    """The property that must survive the fix: no silent replay fallback."""
    source = SCRIPT.read_text()
    assert "frozen" in source.lower(), "the docstring no longer records the no-replay rule"
    for banned in ("XAUUSD_40Y.csv", "frozen/XAUUSD"):
        code_lines = [
            ln
            for ln in source.splitlines()
            if banned in ln and not ln.strip().startswith("#") and "not" not in ln.lower()
        ]
        assert not code_lines, f"the campaign reads {banned}: that would be a replay"
