"""Owner decision 2026-11-30: the financial-sentiment model is SHOWN only, weight 0."""

from __future__ import annotations

import ast
import asyncio
import pathlib

from ai.nlp import fin_sentiment as fs
from api import news_feed

ROOT = pathlib.Path(__file__).resolve().parents[2]


class _Mgr:
    async def get_latest(self, limit, symbol):
        return [{"id": "1", "title": "Stocks rally on earnings"}, {"id": "2", "title": "Bank cuts outlook"}]


class _Model:
    def predict(self, texts):
        return ["bullish" if "rally" in t else "bearish" for t in texts]


def _feed(monkeypatch, model):
    monkeypatch.setattr(news_feed, "_get_news_manager", lambda: _Mgr())
    monkeypatch.setattr(news_feed, "_get_nuclear_scorer", lambda: None)
    monkeypatch.setattr(fs, "active_model", lambda: model)
    return asyncio.run(news_feed.get_news_feed(limit=50, symbol=None, impact=None))


def test_feed_shows_a_labelled_weight_zero_market_mood(monkeypatch):
    arts = _feed(monkeypatch, _Model())["articles"]
    mood = arts[0]["market_mood"]
    assert mood["label"] == "bullish" and mood["weight"] == 0
    assert mood["scope"] == "general market mood, not gold-specific"
    assert arts[1]["market_mood"]["label"] == "bearish"


def test_feed_says_absent_without_the_model(monkeypatch):
    mood = _feed(monkeypatch, None)["articles"][0]["market_mood"]
    assert mood["label"] is None and mood["status"] == "absent"


def test_model_failure_does_not_break_the_feed(monkeypatch):
    class _Boom:
        def predict(self, texts):
            raise RuntimeError("x")

    arts = _feed(monkeypatch, _Boom())["articles"]
    assert len(arts) == 2 and arts[0]["market_mood"]["status"] == "absent"


def test_no_trading_or_signal_module_imports_it():
    banned = "ai.nlp.fin_sentiment"
    for pkg in ("core", "risk", "execution", "strategies", "strategy", "brain", "ml", "brokers", "signals"):
        for path in (ROOT / pkg).rglob("*.py") if (ROOT / pkg).exists() else ():
            tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"))
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.ImportFrom) and node.module:
                    names = [node.module] + [f"{node.module}.{a.name}" for a in node.names]
                elif isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                assert not any(n.startswith(banned) for n in names), path


def test_only_returned_articles_are_scored_off_the_event_loop(monkeypatch):
    import threading

    seen = {}

    class _Spy:
        def predict(self, texts):
            seen["n"] = len(texts)
            seen["thread"] = threading.current_thread() is threading.main_thread()
            return ["neutral"] * len(texts)

    class _Many:
        async def get_latest(self, limit, symbol):
            return [{"id": str(i), "title": f"t{i}", "impact": "high" if i % 2 else "low"} for i in range(10)]

    monkeypatch.setattr(news_feed, "_get_news_manager", lambda: _Many())
    monkeypatch.setattr(news_feed, "_get_nuclear_scorer", lambda: None)
    monkeypatch.setattr(fs, "active_model", lambda: _Spy())
    out = asyncio.run(news_feed.get_news_feed(limit=3, symbol=None, impact="high"))
    assert len(out["articles"]) == 3 and seen["n"] == 3 and seen["thread"] is False
