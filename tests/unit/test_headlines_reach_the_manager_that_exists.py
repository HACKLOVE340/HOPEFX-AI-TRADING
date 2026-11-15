"""The headlines action must call the news manager's real method.

`news_intelligence.fetch_headlines` is declared on the News Intelligence
department, permissioned and audited. Every call returned

    'NewsFeedManager' object has no attribute 'latest'

because the handler looked for `get_recent`, then `latest`, and the manager has
neither: its method is `async def get_latest(self, limit, symbol)`. The handler
was synchronous, so nothing ever noticed the mismatch — the action simply never
worked, and it reported a bug as if it were a reason.

There is a second thing in the same handler. An empty list means "there is no
news" and "no provider is configured" at once. The manager returns `[]` in both
cases, and reporting the first when the second is true is the same false
reassurance as a CPU gauge reading 0% because nobody probed it.
"""

from __future__ import annotations

import asyncio
import time

import pytest


class _AsyncManager:
    """The real shape: `async def get_latest(limit=..., symbol=...)` -> list[dict]."""

    def __init__(self, rows, configured=True):
        self.rows = rows
        self.configured = configured
        self.calls: list[int] = []

    async def get_latest(self, limit: int = 50, symbol: str | None = None):
        self.calls.append(limit)
        return self.rows[:limit]

    def health_summary(self):
        return {"FinnhubFeed": {"configured": self.configured}}


class _SyncDouble:
    """A test double with the older synchronous shape still works."""

    def __init__(self, rows):
        self.rows = rows

    def get_recent(self, limit: int = 10):
        return self.rows[:limit]


def _row(title: str, source: str = "finnhub", published: str = "2026-11-05T09:00:00+00:00"):
    return {"title": title, "source": source, "published_at": published, "url": "https://example.test/a"}


def test_it_calls_the_async_method_the_manager_actually_has():
    from ai.departments import news_intelligence

    manager = _AsyncManager([_row("Gold holds gains"), _row("Fed minutes due")])
    out = news_intelligence.fetch_headlines(limit=5, manager=lambda: manager)
    assert out["available"] is True, out
    assert [h["title"] for h in out["headlines"]] == ["Gold holds gains", "Fed minutes due"]
    assert out["headlines"][0]["source"] == "finnhub"
    assert manager.calls == [5], "the limit was not passed to the manager"


def test_it_works_from_inside_a_running_event_loop():
    """The tool bus may be called from a thread with a loop already running."""

    async def _call():
        from ai.departments import news_intelligence

        manager = _AsyncManager([_row("Gold holds gains")])
        return news_intelligence.fetch_headlines(limit=3, manager=lambda: manager)

    out = asyncio.run(_call())
    assert out["available"] is True
    assert out["headlines"][0]["title"] == "Gold holds gains"


def test_a_synchronous_double_still_works():
    from ai.departments import news_intelligence

    out = news_intelligence.fetch_headlines(manager=lambda: _SyncDouble([_row("Old shape")]))
    assert out["available"] is True
    assert out["headlines"][0]["title"] == "Old shape"


def test_an_object_with_no_headline_method_is_named_not_guessed():
    from ai.departments import news_intelligence

    out = news_intelligence.fetch_headlines(manager=lambda: object())
    assert out["available"] is False
    assert "get_latest" in out["reason"] and "object" in out["reason"]
    assert "headlines" not in out


def test_no_configured_feed_is_not_reported_as_no_news():
    from ai.departments import news_intelligence

    out = news_intelligence.fetch_headlines(manager=lambda: _AsyncManager([], configured=False))
    assert out["available"] is False
    assert "no news feed is configured" in out["reason"]
    assert "not the same as there being no news" in out["reason"]
    assert "headlines" not in out


def test_a_configured_feed_with_no_articles_is_available_and_empty():
    from ai.departments import news_intelligence

    out = news_intelligence.fetch_headlines(manager=lambda: _AsyncManager([], configured=True))
    assert out["available"] is True
    assert out["headlines"] == []


def test_the_limit_is_honoured():
    from ai.departments import news_intelligence

    manager = _AsyncManager([_row(f"story {i}") for i in range(10)])
    out = news_intelligence.fetch_headlines(limit=2, manager=lambda: manager)
    assert len(out["headlines"]) == 2


def test_the_default_manager_in_this_process_says_what_is_missing():
    """No API keys here, so the honest answer names the unconfigured feeds."""
    from ai.departments import news_intelligence

    out = news_intelligence.fetch_headlines()
    assert out["available"] is False
    assert ("no news feed is configured" in out["reason"]) or ("news feed manager" in out["reason"])


@pytest.mark.parametrize("limit", [1, 5])
def test_each_headline_carries_the_three_fields_the_panel_shows(limit):
    from ai.departments import news_intelligence

    manager = _AsyncManager([_row("a"), _row("b")])
    out = news_intelligence.fetch_headlines(limit=limit, manager=lambda: manager)
    for headline in out["headlines"]:
        assert set(headline) == {"title", "source", "published_at"}


def test_the_handler_never_blocks_for_long():
    """A read an agent waits on: the bridge must not add a loop of its own latency."""
    from ai.departments import news_intelligence

    started = time.monotonic()
    news_intelligence.fetch_headlines(limit=1, manager=lambda: _AsyncManager([_row("a")]))
    assert time.monotonic() - started < 2.0
