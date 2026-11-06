# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The trading and signals routes must reach real data, not a silent default.

Before 2026-10-18, ``api/signals.py`` imported ``get_sentiment`` from
``data_layer.sentiment`` and ``api/trading.py`` imported
``get_microstructure_snapshot`` from ``data_layer.microstructure``. Neither name
exists. Both imports sat inside ``try/except Exception: pass``, so every request
quietly returned the neutral or tick-only fallback and nothing reported it.

These tests pin the public replacements on ``data_layer.orchestrator`` and check
their output against the real dataclass and the real sentiment snapshot shape.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


def _orchestrator():
    from data_layer.orchestrator import orchestrator

    return orchestrator


def test_the_names_the_api_layer_imports_resolve() -> None:
    from data_layer.orchestrator import (  # noqa: F401
        canonical_symbol,
        detect_synthetic_bars,
        get_display_quote,
        get_market_quote,
        validate_features,
        validate_ohlcv,
    )


def test_the_dead_names_stay_dead() -> None:
    """Guard the original mistake: these were never exported by the packages."""
    import data_layer.microstructure as micro
    from data_layer import sentiment

    assert not hasattr(sentiment, "get_sentiment")
    assert not hasattr(micro, "get_microstructure_snapshot")


class _FakeSentiment:
    def __init__(self, snapshot: dict) -> None:
        self._snapshot = snapshot

    def get_sentiment_snapshot(self) -> dict:
        return self._snapshot


def _sentiment_snapshot(**overrides) -> dict:
    base = {
        "sentiment_ema": 0.42,
        "sentiment_momentum": 0.01,
        "article_count_1h": 4,
        "bullish_count_1h": 3,
        "bearish_count_1h": 1,
        "bullish_ratio_1h": 0.75,
        "per_source_1h": {"reuters": 2, "fed": 2},
        "total_articles": 90,
        "timestamp": "2026-10-18T10:00:00+00:00",
    }
    base.update(overrides)
    return base


def test_sentiment_summary_has_the_route_shape_and_real_values(monkeypatch) -> None:
    orch = _orchestrator()
    monkeypatch.setattr(orch, "_sentiment", _FakeSentiment(_sentiment_snapshot()))
    summary = orch.get_sentiment_summary()
    assert summary is not None
    assert summary["score"] == pytest.approx(0.42)
    assert summary["label"] == "bullish"
    assert summary["confidence"] == pytest.approx(0.4)
    assert summary["sources"] == 2
    assert summary["updatedAt"] == "2026-10-18T10:00:00+00:00"
    assert {"goldSpecificScore", "usdScore", "geopoliticalScore"} <= summary.keys()


def test_sentiment_summary_is_none_without_recent_articles(monkeypatch) -> None:
    """No articles means no measurement. The route then keeps its neutral default."""
    orch = _orchestrator()
    monkeypatch.setattr(
        orch,
        "_sentiment",
        _FakeSentiment(_sentiment_snapshot(article_count_1h=0, bullish_count_1h=0, bearish_count_1h=0)),
    )
    assert orch.get_sentiment_summary() is None


def test_sentiment_label_follows_the_engine_counts(monkeypatch) -> None:
    orch = _orchestrator()
    monkeypatch.setattr(orch, "_sentiment", _FakeSentiment(_sentiment_snapshot(bullish_count_1h=1, bearish_count_1h=3)))
    assert orch.get_sentiment_summary()["label"] == "bearish"


def test_microstructure_summary_maps_the_real_snapshot(monkeypatch) -> None:
    from data_layer.types import MicrostructureSnapshot

    snap = MicrostructureSnapshot(
        symbol="XAUUSD",
        timestamp=datetime(2026, 10, 18, 10, 0, tzinfo=UTC),
        bid=2000.0,
        ask=2000.4,
        spread=0.4,
        spread_pct=0.0002,
        volume_delta=5.0,
        cumulative_delta=12.0,
        buy_pressure=0.62,
        sell_pressure=0.38,
        order_flow_imbalance=0.24,
        trade_pressure=0.1,
        bid_depth=10.0,
        ask_depth=8.0,
        vwap=2000.2,
        tick_count=40,
    )
    orch = _orchestrator()
    monkeypatch.setattr(orch, "_micro", SimpleNamespace(get_snapshot=lambda: snap))
    out = orch.get_microstructure_summary()
    assert out is not None
    assert out["spread"] == pytest.approx(0.4)
    assert out["tradePressure"] == pytest.approx(62.0)
    assert out["tickDirection"] == "up"
    assert out["vwap"] == pytest.approx(2000.2)
    assert out["twap"] == pytest.approx(2000.2)
    assert out["marketImpact"] == 0
    assert out["timestamp"] == int(datetime(2026, 10, 18, 10, 0, tzinfo=UTC).timestamp() * 1000)


def test_microstructure_summary_is_none_without_a_snapshot(monkeypatch) -> None:
    orch = _orchestrator()
    monkeypatch.setattr(orch, "_micro", SimpleNamespace(get_snapshot=lambda: None))
    assert orch.get_microstructure_summary() is None
