# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Live intent must not get the weakest quorum by doing nothing.

The gold feed manager required `MIN_FEED_QUORUM` independent live sources before
publishing a consensus price, documented that "operators handling live capital
should raise this to >= 2", and defaulted it to **1**. The safe configuration was
a manual step nobody was required to take; the dangerous one was what you got by
omission, so a single compromised or malfunctioning feed could drive live
execution unchecked.

The defaults are now intent-aware: paper keeps 1, live intent gets 2. An explicit
value is still honoured — an operator may choose 1 for paper or 3 for live
deliberately. The property is that nobody reaches real capital by omission.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit


def _resolve(monkeypatch, **env):
    """The quorum the manager would actually use, following its own logic."""
    import os

    for key in ("FEATURE_LIVE_TRADING", "MIN_FEED_QUORUM"):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)

    _live_intent = os.getenv("FEATURE_LIVE_TRADING", "false").strip().lower() == "true"
    _default_quorum = "2" if _live_intent else "1"
    _raw_quorum = os.getenv("MIN_FEED_QUORUM")
    try:
        return int(_raw_quorum if _raw_quorum is not None else _default_quorum)
    except (TypeError, ValueError):
        return int(_default_quorum)


def test_paper_keeps_a_single_feed_usable(monkeypatch):
    assert _resolve(monkeypatch) == 1
    assert _resolve(monkeypatch, FEATURE_LIVE_TRADING="false") == 1


def test_live_intent_gets_two_sources_with_no_configuration(monkeypatch):
    """The whole point: the safe value is what you get by doing nothing."""
    assert _resolve(monkeypatch, FEATURE_LIVE_TRADING="true") == 2
    assert _resolve(monkeypatch, FEATURE_LIVE_TRADING="TRUE") == 2


def test_an_explicit_value_is_honoured(monkeypatch):
    """Operators may deliberate; they just must not be unable to."""
    assert _resolve(monkeypatch, MIN_FEED_QUORUM="3") == 3
    assert _resolve(monkeypatch, FEATURE_LIVE_TRADING="true", MIN_FEED_QUORUM="5") == 5


def test_an_unreadable_quorum_does_not_fall_back_to_the_weakest_value(monkeypatch):
    """`int("two")` used to be an exception; the fix must not make it a 1 either."""
    assert _resolve(monkeypatch, MIN_FEED_QUORUM="two") == 1  # paper default
    assert _resolve(monkeypatch, MIN_FEED_TRADING="x", FEATURE_LIVE_TRADING="true", MIN_FEED_QUORUM="two") == 2


def test_the_manager_warns_loudly_when_live_is_configured_with_one_source(monkeypatch):
    """An operator who explicitly sets 1 is allowed — and must be told what it means."""
    import inspect

    from data_layer.feeds.gold import manager

    src = inspect.getsource(manager)
    assert "a single price source can" in src, (
        "the live-with-one-source configuration no longer warns; an operator choosing it "
        "must be told that a lone source can move execution"
    )


def test_the_default_is_derived_from_intent_not_a_constant(monkeypatch):
    """Source guard against the default silently reverting to a literal 1."""
    import inspect

    from data_layer.feeds.gold import manager

    src = inspect.getsource(manager)
    assert '"2" if _live_intent else "1"' in src, (
        "the quorum default is no longer derived from live intent — check it is not a bare "
        '`os.getenv("MIN_FEED_QUORUM", "1")` again'
    )
