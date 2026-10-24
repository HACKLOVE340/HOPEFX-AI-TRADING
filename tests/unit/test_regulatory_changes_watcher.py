"""Legal: regulatory changes from the SEC Nigeria circulars feed.

The feed is public and needs no credentials. Tests inject feed bytes; they never
touch the network. Window (14 days) is a default pending owner confirmation.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

from ai.awareness import watchers


def _rss(items: list[tuple[str, datetime]]) -> bytes:
    body = "".join(
        f"<item><title>{title}</title><link>http://localhost/x</link>"
        f"<pubDate>{format_datetime(when)}</pubDate></item>"
        for title, when in items
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>'
        f"<title>Circulars</title>{body}</channel></rss>"
    ).encode()


def _now() -> datetime:
    return datetime.now(UTC)


def test_a_recent_circular_is_reported_with_its_title():
    feed = _rss([("CIRCULAR ON NEW RULES", _now() - timedelta(days=2))])
    obs = watchers._watch_regulatory_changes(read=lambda: feed)
    assert obs is not None
    assert obs.department == "legal" and obs.trigger == "regulatory changes"
    assert obs.detail["count"] == 1
    assert "CIRCULAR ON NEW RULES" in obs.summary


def test_old_circulars_are_not_reported():
    feed = _rss([("OLD CIRCULAR", _now() - timedelta(days=90))])
    assert watchers._watch_regulatory_changes(read=lambda: feed) is None


def test_only_the_window_counts():
    feed = _rss(
        [
            ("RECENT ONE", _now() - timedelta(days=1)),
            ("OLD ONE", _now() - timedelta(days=60)),
        ]
    )
    obs = watchers._watch_regulatory_changes(read=lambda: feed)
    assert obs is not None and obs.detail["count"] == 1
    assert "OLD ONE" not in obs.summary


def test_an_unreadable_feed_is_unavailable_not_clear():
    def boom() -> bytes:
        raise OSError("connection refused")

    obs = watchers._watch_regulatory_changes(read=boom)
    assert obs is not None
    assert obs.severity == "info"
    assert obs.detail == {"available": False}
    assert "unavailable" in obs.summary and "OSError" in obs.summary


def test_an_empty_feed_is_silent_not_unavailable():
    obs = watchers._watch_regulatory_changes(read=lambda: _rss([]))
    assert obs is None


def test_links_are_never_followed():
    # The feed carries localhost links. The watcher must not use them.
    feed = _rss([("A CIRCULAR", _now() - timedelta(days=1))])
    obs = watchers._watch_regulatory_changes(read=lambda: feed)
    assert "localhost" not in obs.summary


def test_the_watcher_is_registered_for_legal():
    watchers.install_default_watchers()
    assert ("legal", "regulatory changes") in watchers.registered()
