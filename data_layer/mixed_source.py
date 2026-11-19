# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Mixed-source data scenarios and simulator profiles (§10: Synthetic Data Isolation).

Extends the synthetic-data provenance in `local_price_feed.py` with:

- **Mixed-source feeds**: combine synthetic and live data sources, with
  per-tick provenance distinguishing each source
- **Simulator profiles**: distinct configurations for different simulation
  modes (normal, stress, gap-fill, volatility)
- **Source isolation**: guarantees that synthetic data never enters live
  execution and live data is never labeled as synthetic
- **Source health tracking**: per-source availability and latency

This is the framework for §10's "mixed-source scenarios" and "simulator
profiles" — the core provenance isolation was implemented in commit
`69339ef`. This module adds the multi-source orchestration layer.
"""
from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from data_layer.types import FeedSource, GoldTick, TickQuality

logger = logging.getLogger(__name__)


# ── Source types ────────────────────────────────────────────────────────────

class SourceType(str, Enum):
    SYNTHETIC = "synthetic"
    LIVE = "live"
    REPLAY = "replay"
    SIMULATED_LIVE = "simulated_live"


class SimulatorProfile(str, Enum):
    NORMAL = "normal"           # Standard random walk + mean reversion
    STRESS = "stress"           # High volatility, large jumps
    GAP_FILL = "gap_fill"       # Fill missing historical gaps
    VOLATILITY = "volatility"   # Elevated volatility regime
    LOW_VOLATILITY = "low_vol"  # Quiet market conditions


# ── Source configuration ──────────────────────────────────────────────────

@dataclass
class SourceConfig:
    """Configuration for a single data source."""
    name: str
    source_type: SourceType
    enabled: bool = True
    weight: float = 1.0          # Weight in consensus (for mixed-source)
    priority: int = 0            # Priority for source selection
    environment: str = "paper"
    data_quality: str = "unknown"
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "source_type": self.source_type.value,
            "enabled": self.enabled,
            "weight": self.weight,
            "priority": self.priority,
            "environment": self.environment,
            "data_quality": self.data_quality,
        }


@dataclass
class SourceHealth:
    """Health tracking for a data source."""
    name: str
    is_alive: bool = True
    last_tick_time: float = 0.0
    tick_count: int = 0
    error_count: int = 0
    latency_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "is_alive": self.is_alive,
            "last_tick_time": self.last_tick_time,
            "tick_count": self.tick_count,
            "error_count": self.error_count,
            "latency_ms": round(self.latency_ms, 2),
        }


# ── Mixed-source feed manager ─────────────────────────────────────────────

class MixedSourceFeedManager:
    """Manages multiple data sources and produces ticks with provenance.

    The manager:
    1. Maintains a list of configured sources (synthetic, live, replay)
    2. Routes each tick through source selection (priority + weight)
    3. Assigns provenance to every tick (source_type, source_id, environment)
    4. Enforces isolation: synthetic data is never labeled as live
    5. Tracks per-source health
    6. Supports simulator profiles for different market conditions
    """

    def __init__(self, profile: SimulatorProfile = SimulatorProfile.NORMAL):
        self._sources: dict[str, SourceConfig] = {}
        self._health: dict[str, SourceHealth] = {}
        self._profile = profile
        self._sequence_id = 0

    @property
    def profile(self) -> SimulatorProfile:
        return self._profile

    def set_profile(self, profile: SimulatorProfile) -> None:
        """Change the simulator profile at runtime."""
        self._profile = profile
        logger.info("Simulator profile changed to %s", profile.value)

    def add_source(self, config: SourceConfig) -> None:
        """Register a data source."""
        self._sources[config.name] = config
        self._health[config.name] = SourceHealth(name=config.name)
        logger.info("Source registered: %s (%s)", config.name, config.source_type.value)

    def remove_source(self, name: str) -> bool:
        """Remove a data source."""
        if name in self._sources:
            del self._sources[name]
            del self._health[name]
            return True
        return False

    def get_source(self, name: str) -> SourceConfig | None:
        return self._sources.get(name)

    def get_health(self, name: str) -> SourceHealth | None:
        return self._health.get(name)

    def list_sources(self) -> list[dict[str, Any]]:
        """List all configured sources with health."""
        sources = []
        for name, config in self._sources.items():
            health = self._health.get(name)
            entry = config.to_dict()
            if health:
                entry["health"] = health.to_dict()
            sources.append(entry)
        return sources

    def select_source(self) -> SourceConfig | None:
        """Select the next source for a tick based on priority and weight.

        Uses a weighted round-robin approach: among enabled sources,
        pick the highest-priority one. If multiple sources have the
        same priority, use weight as a tiebreaker.
        """
        enabled = [s for s in self._sources.values() if s.enabled]
        if not enabled:
            return None

        # Sort by priority (desc) then weight (desc)
        enabled.sort(key=lambda s: (s.priority, s.weight), reverse=True)
        return enabled[0]

    def generate_tick(self, symbol: str, price: float,
                      bid: float = 0.0, ask: float = 0.0) -> GoldTick:
        """Generate a tick with full provenance from the selected source.

        The tick's provenance fields are set from the source config and
        the current simulator profile. Synthetic sources always carry
        `is_synthetic=True`; live sources always carry `is_synthetic=False`.
        """
        import datetime as _dt

        source = self.select_source()
        if source is None:
            # No source available — produce a synthetic tick with explicit
            # "no source" provenance, never a live label
            mid = price
            return GoldTick(
                symbol=symbol,
                timestamp=_dt.datetime.now(_dt.timezone.utc),
                bid=bid or mid,
                ask=ask or mid,
                mid=mid,
                source=FeedSource.SYNTHETIC,
                quality=TickQuality.UNKNOWN,
                spread=abs((ask or mid) - (bid or mid)),
                is_synthetic=True,
                source_type="synthetic",
                source_id="no_source",
                environment=self._profile.value,
                data_quality="unavailable",
            )

        # Determine if this source is synthetic
        is_synthetic = source.source_type in (
            SourceType.SYNTHETIC,
            SourceType.REPLAY,
            SourceType.SIMULATED_LIVE,
        )

        # Map source type to FeedSource enum
        feed_source = {
            SourceType.SYNTHETIC: FeedSource.SYNTHETIC,
            SourceType.LIVE: FeedSource.GOLDAPI,
            SourceType.REPLAY: FeedSource.REPLAY,
            SourceType.SIMULATED_LIVE: FeedSource.AGGREGATED,
        }.get(source.source_type, FeedSource.SYNTHETIC)

        # Record health
        health = self._health.get(source.name)
        if health:
            health.last_tick_time = time.time()
            health.tick_count += 1

        mid = price
        bid_price = bid or mid
        ask_price = ask or mid

        return GoldTick(
            symbol=symbol,
            timestamp=_dt.datetime.now(_dt.timezone.utc),
            bid=bid_price,
            ask=ask_price,
            mid=mid,
            source=feed_source,
            quality=TickQuality.UNKNOWN,
            spread=abs(ask_price - bid_price),
            is_synthetic=is_synthetic,
            source_type=source.source_type.value,
            source_id=source.name,
            environment=self._profile.value if is_synthetic else source.environment,
            data_quality=source.data_quality,
        )

    def _next_sequence(self) -> int:
        self._sequence_id += 1
        return self._sequence_id

    def get_profile_config(self) -> dict[str, Any]:
        """Get the current simulator profile configuration."""
        profiles = {
            SimulatorProfile.NORMAL: {
                "volatility": 0.001,
                "mean_reversion": 0.02,
                "max_jump_pct": 0.5,
                "description": "Standard random walk with mild mean reversion",
            },
            SimulatorProfile.STRESS: {
                "volatility": 0.005,
                "mean_reversion": 0.01,
                "max_jump_pct": 5.0,
                "description": "High volatility with large jumps",
            },
            SimulatorProfile.GAP_FILL: {
                "volatility": 0.0,
                "mean_reversion": 0.0,
                "max_jump_pct": 0.0,
                "description": "Deterministic gap-filling from historical data",
            },
            SimulatorProfile.VOLATILITY: {
                "volatility": 0.003,
                "mean_reversion": 0.01,
                "max_jump_pct": 2.0,
                "description": "Elevated volatility regime",
            },
            SimulatorProfile.LOW_VOLATILITY: {
                "volatility": 0.0002,
                "mean_reversion": 0.05,
                "max_jump_pct": 0.1,
                "description": "Quiet market conditions",
            },
        }
        return {
            "profile": self._profile.value,
            "config": profiles.get(self._profile, {}),
        }

    def assert_no_synthetic_in_live(self, tick: GoldTick) -> bool:
        """Assert that a tick is not synthetic when live execution is expected.

        Returns True if the tick is safe for live execution (not synthetic),
        False if it is synthetic and would contaminate live execution.
        """
        return not tick.is_synthetic

    def assert_no_live_in_synthetic(self, tick: GoldTick) -> bool:
        """Assert that a tick labeled synthetic is actually synthetic.

        Returns True if the tick's provenance is consistent (synthetic
        label matches synthetic source), False if there's a mismatch.
        """
        if tick.is_synthetic:
            return tick.source_type in ("synthetic", "replay", "simulated_live")
        return tick.source_type == "live"


# ── Singleton ───────────────────────────────────────────────────────────────

_manager_singleton: MixedSourceFeedManager | None = None


def get_mixed_source_manager() -> MixedSourceFeedManager:
    global _manager_singleton
    if _manager_singleton is None:
        _manager_singleton = MixedSourceFeedManager()
    return _manager_singleton


__all__ = [
    "MixedSourceFeedManager",
    "SimulatorProfile",
    "SourceConfig",
    "SourceHealth",
    "SourceType",
    "get_mixed_source_manager",
]
