# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""``/signals/sentiment`` must read the real orchestrator sentiment, not a silent default.

Before 2026-10-18 the fallback imported ``get_sentiment`` from ``data_layer.sentiment``,
which does not exist, so the failure was swallowed and the route always returned the
neutral default. The fallback now reads ``orchestrator.get_sentiment_summary()``. These
tests exercise that branch and the neutral default through the registered route.
"""

from __future__ import annotations

import asyncio

import pytest
from fastapi import APIRouter

pytestmark = pytest.mark.unit


def _sentiment_endpoint():
    from api.signals import _register_signal_alias_routes

    router = APIRouter()
    _register_signal_alias_routes(router)
    matches = [r for r in router.routes if getattr(r, "path", "").endswith("/sentiment")]
    assert len(matches) == 1, "the sentiment alias route must be registered exactly once"
    return matches[0].endpoint


def _primary_source_unavailable(monkeypatch) -> None:
    """Force the primary news source to fail so the orchestrator fallback is the path under test."""
    from api import news

    async def _unavailable(_symbol):
        raise RuntimeError("primary sentiment source unavailable")

    monkeypatch.setattr(news, "get_sentiment_for_symbol", _unavailable)


def test_fallback_returns_the_orchestrator_summary(monkeypatch) -> None:
    from data_layer.orchestrator import orchestrator

    summary = {
        "score": 0.42,
        "label": "bullish",
        "confidence": 0.8,
        "sources": 3,
        "goldSpecificScore": 0.0,
        "usdScore": 0.0,
        "geopoliticalScore": 0.0,
        "updatedAt": 1_700_000_000_000,
    }
    _primary_source_unavailable(monkeypatch)
    monkeypatch.setattr(orchestrator, "get_sentiment_summary", lambda: summary)

    result = asyncio.run(_sentiment_endpoint()(symbol="XAUUSD", user=None))

    assert result == summary


def test_no_recent_articles_falls_back_to_the_neutral_default(monkeypatch) -> None:
    from data_layer.orchestrator import orchestrator

    _primary_source_unavailable(monkeypatch)
    monkeypatch.setattr(orchestrator, "get_sentiment_summary", lambda: None)

    result = asyncio.run(_sentiment_endpoint()(symbol="XAUUSD", user=None))

    assert result["label"] == "neutral"
    assert result["score"] == 0.0
    assert result["sources"] == 0
    assert isinstance(result["updatedAt"], int)
