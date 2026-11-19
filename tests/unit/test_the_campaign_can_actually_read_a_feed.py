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

`--id F260`
"""

from __future__ import annotations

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
    source = SCRIPT.read_text()
    assert "get_latest_tick" in source, "the campaign does not read ticks from the real API"
    assert "await manager.start()" in source, (
        "the campaign does not start the poll loops; get_latest_tick() returns nothing "
        "until start() has been awaited"
    )


# ---------------------------------------------------------------------------
# The distinction that was missing: unconfigured vs broken
# ---------------------------------------------------------------------------


def test_no_key_means_no_source_and_that_is_not_an_error(campaign):
    """Without a key nothing is configured, so None is the honest answer."""
    assert campaign.configured_feed_keys() == []
    assert campaign.fetch_last_closed_bar("XAUUSD") is None


def test_a_configured_key_that_fails_raises_rather_than_returning_none(campaign, monkeypatch):
    """The whole point. A configured-but-broken feed must not look like no feed."""
    monkeypatch.setenv("GOLDAPI_IO_KEY", "definitely-not-a-valid-key")

    with pytest.raises(campaign.FeedUnavailable) as caught:
        campaign.fetch_last_closed_bar("XAUUSD")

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


def test_a_synthetic_tick_is_refused(campaign, monkeypatch):
    """A synthetic price is not an observation. The feed says so; trust it."""
    monkeypatch.setenv("GOLDAPI_IO_KEY", "k")

    class _Tick:
        mid = 2400.0
        is_synthetic = True

    class _Manager:
        def __init__(self, *a, **k):
            pass

        async def start(self):
            return None

        def get_latest_tick(self, prefer_consensus=True):
            return _Tick()

        async def stop(self):
            return None

    import data_layer.feeds.gold.manager as manager_module

    monkeypatch.setattr(manager_module, "GoldFeedManager", _Manager)
    with pytest.raises(campaign.FeedUnavailable, match="synthetic"):
        campaign.fetch_last_closed_bar("XAUUSD")


def test_a_non_positive_price_is_refused(campaign, monkeypatch):
    monkeypatch.setenv("GOLDAPI_IO_KEY", "k")

    class _Tick:
        mid = 0.0
        is_synthetic = False

    class _Manager:
        def __init__(self, *a, **k):
            pass

        async def start(self):
            return None

        def get_latest_tick(self, prefer_consensus=True):
            return _Tick()

        async def stop(self):
            return None

    import data_layer.feeds.gold.manager as manager_module

    monkeypatch.setattr(manager_module, "GoldFeedManager", _Manager)
    with pytest.raises(campaign.FeedUnavailable, match="non-positive"):
        campaign.fetch_last_closed_bar("XAUUSD")


def test_a_real_tick_yields_yesterdays_closed_bar(campaign, monkeypatch):
    """The happy path, so the fix is not merely a better error message."""
    monkeypatch.setenv("GOLDAPI_IO_KEY", "k")

    class _Tick:
        mid = 2412.75
        is_synthetic = False

    class _Manager:
        def __init__(self, *a, **k):
            pass

        async def start(self):
            return None

        def get_latest_tick(self, prefer_consensus=True):
            return _Tick()

        async def stop(self):
            return None

    import data_layer.feeds.gold.manager as manager_module

    monkeypatch.setattr(manager_module, "GoldFeedManager", _Manager)
    bar_at, price = campaign.fetch_last_closed_bar("XAUUSD")

    assert price == 2412.75
    assert bar_at.hour == 0 and bar_at.minute == 0 and bar_at.second == 0
    now = datetime.now(timezone.utc)
    assert bar_at < now, "the closed bar is not in the past"
    assert now - bar_at < timedelta(days=2), "the closed bar is not yesterday's"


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
