# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Behavioral unit tests for data_layer/microstructure/engine.py."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest

from data_layer.microstructure.engine import MicrostructureEngine
from data_layer.types import FeedSource, GoldTick

UTC = timezone.utc


def _make_tick(
    bid: float,
    ask: float,
    ts: datetime | None = None,
) -> GoldTick:
    now = ts or datetime.now(UTC)
    return GoldTick(
        symbol="XAU_USD",
        timestamp=now,
        bid=bid,
        ask=ask,
        mid=round((bid + ask) / 2.0, 6),
        source=FeedSource.GOLDAPI,
    )


class TestMicrostructureEngineEmptyAndWarmup:
    def test_empty_engine_returns_safe_defaults(self):
        engine = MicrostructureEngine()
        assert engine.get_snapshot() is None
        assert engine.amihud_illiquidity() == 0.0
        assert engine.hasbrouck_information_share() == 0.5
        pin = engine.pin_model()
        assert pin["pin"] == 0.0 and pin["buy_ticks"] == 0
        assert engine.tick_rate() == 0.0

        features = engine.get_ml_features()
        assert features["micro_measured"] == 0.0
        assert features["micro_buy_pressure"] == 0.5
        assert features["micro_tick_count"] == 0.0

        health = engine.health()
        assert health["has_data"] is False
        assert health["tick_count"] == 0

    def test_lee_ready_classification_and_under_10_ticks(self):
        engine = MicrostructureEngine()
        t0 = datetime.now(UTC)
        # First tick assumed buy
        s1 = engine.on_tick(_make_tick(2000.0, 2000.4, ts=t0))
        assert s1.volume_delta == 1.0
        # Uptick -> buy
        s2 = engine.on_tick(_make_tick(2000.5, 2000.9, ts=t0 + timedelta(seconds=1)))
        assert s2.volume_delta == 1.0
        # Downtick -> sell
        s3 = engine.on_tick(_make_tick(1999.8, 2000.2, ts=t0 + timedelta(seconds=2)))
        assert s3.volume_delta == -1.0
        # Same mid -> quote rule (at midpoint -> buy)
        s4 = engine.on_tick(_make_tick(1999.8, 2000.2, ts=t0 + timedelta(seconds=3)))
        assert s4.volume_delta == 1.0

        snap = engine.get_snapshot()
        assert snap is not None and snap.tick_count == 4
        # Still < 10 ticks -> zero features with micro_measured = 0.0
        assert engine.get_ml_features()["micro_measured"] == 0.0
        assert engine.amihud_illiquidity() > 0.0


class TestMicrostructureEngineFullWindowAndL2:
    def test_full_analytics_ml_features_amihud_hasbrouck_pin_and_l2_depth(self):
        engine = MicrostructureEngine()
        prom_spread = MagicMock()
        prom_ofi = MagicMock()
        prom_cum = MagicMock()
        engine._prom_spread = prom_spread
        engine._prom_ofi = prom_ofi
        engine._prom_cum_delta = prom_cum

        base_ts = datetime.now(UTC) - timedelta(seconds=30)
        # Push 210 alternating/trending ticks so >= 200 Hasbrouck/PIN windows trigger
        for idx in range(210):
            drift = idx * 0.05 + (0.2 if idx % 3 == 0 else -0.02)
            bid = 2000.0 + drift
            ask = bid + 0.30 + (idx % 5) * 0.02
            ts = base_ts + timedelta(milliseconds=100 * idx)
            engine.on_tick(_make_tick(bid, ask, ts=ts))

        # Ignored symbol must leave L2 depths untouched
        engine.inject_l2_depth("EUR_USD", 500.0, 100.0)
        assert engine.get_snapshot().bid_depth == 0.0

        # Valid XAU_USD L2 updates OFI delta & EMA
        engine.inject_l2_depth("XAU_USD", 1200.0, 400.0)
        engine.inject_l2_depth("XAU_USD", 1500.0, 300.0)

        features = engine.get_ml_features()
        assert features["micro_measured"] == 1.0
        assert features["micro_tick_count"] == 210.0
        assert features["micro_ofi_l2_delta"] == pytest.approx(400.0)
        assert 0.0 <= features["micro_hasbrouck_is"] <= 1.0
        assert 0.0 <= features["micro_pin"] <= 1.0
        assert features["micro_amihud"] > 0.0

        assert engine.amihud_illiquidity(window=50) > 0.0
        assert 0.0 <= engine.hasbrouck_information_share(window=200) <= 1.0
        pin = engine.pin_model(window=200)
        assert pin["buy_ticks"] + pin["sell_ticks"] == 200

        health = engine.health()
        assert health["has_data"] is True
        assert health["window_size"] == 210
        assert engine.tick_rate(window_s=60.0) > 0.0
        prom_spread.set.assert_called()
        prom_ofi.set.assert_called()
        prom_cum.set.assert_called()

    def test_utc_midnight_rollover_and_manual_session_reset(self):
        engine = MicrostructureEngine()
        day1 = datetime(2026, 12, 13, 23, 59, 50, tzinfo=UTC)
        day2 = datetime(2026, 12, 14, 0, 0, 5, tzinfo=UTC)

        with patch("data_layer.microstructure.engine.datetime") as mock_dt:
            mock_dt.now.return_value = day1
            engine.on_tick(_make_tick(2010.0, 2010.4, ts=day1))
            assert engine._cumulative_delta == 1.0

            mock_dt.now.return_value = day2
            engine.on_tick(_make_tick(2011.0, 2011.4, ts=day2))
            # Auto-reset at midnight cleared day1's +1.0 delta before accumulating day2
            assert engine._cumulative_delta == 0.0

        engine.reset_session()
        assert engine._cumulative_delta == 0.0
        assert engine.health()["session_open_age_s"] is not None
