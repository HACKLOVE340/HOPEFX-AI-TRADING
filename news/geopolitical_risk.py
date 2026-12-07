# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Geopolitical Risk Intelligence Module

Integrates World Monitor data for geopolitical risk assessment in trading:
- Conflict zone monitoring (wars, military activities)
- Sanctions tracking (trade restrictions, economic warfare)
- Country instability index (political risk scores)
- Infrastructure disruptions (outages, natural disasters)
- Weather/natural hazard alerts

World Monitor Source: https://worldmonitor.app/
GitHub: https://github.com/koala73/worldmonitor

This module is particularly valuable for XAU/USD (Gold) trading since:
- Gold is a safe-haven asset that rises during geopolitical crises
- Sanctions affect global gold supply chains
- Conflicts drive flight-to-safety demand
- Currency instability increases gold appeal

Author: HOPEFX Development Team
"""

# ── Module constants ─────────────────────────────────────────────────────────
_RISK_HIGH = 70
_RISK_MEDIUM = 50
_RISK_LOW = 30
_RISK_VERY_LOW = 20  # corrected: base global risk when no events are present
_EVENT_WEIGHT_MAJOR = 6
_EVENT_WEIGHT_MODERATE = 4
_EVENT_WEIGHT_MINOR = 5
_EVENT_WEIGHT_MICRO = 3
_BULLISH_RATIO_STRONG = 2
_BLACKOUT_MINUTES = 60

import asyncio
import contextlib
import copy
import json
import logging
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
from enum import Enum
from typing import Any

import aiohttp

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    """Get current UTC time (timezone-aware)."""
    return datetime.now(UTC)


def _acled_date_range(days: int = 7) -> str:
    """Return ACLED date range string 'YYYY-MM-DD|YYYY-MM-DD' for the past N days."""
    end = datetime.now(UTC)
    start = end - timedelta(days=days)
    return f"{start.strftime('%Y-%m-%d')}|{end.strftime('%Y-%m-%d')}"


class GeopoliticalEventType(Enum):
    """Types of geopolitical events"""

    CONFLICT = "conflict"
    SANCTIONS = "sanctions"
    HOTSPOT = "hotspot"
    NATURAL_DISASTER = "natural_disaster"
    INFRASTRUCTURE_OUTAGE = "infrastructure_outage"
    MILITARY_ACTIVITY = "military_activity"
    POLITICAL_UNREST = "political_unrest"
    CYBER_ATTACK = "cyber_attack"
    ECONOMIC_CRISIS = "economic_crisis"
    TERRORISM = "terrorism"


class RiskSeverity(Enum):
    """Risk severity levels"""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


class GoldImpact(Enum):
    """Potential impact on gold prices"""

    STRONGLY_BULLISH = "strongly_bullish"
    BULLISH = "bullish"
    NEUTRAL = "neutral"
    BEARISH = "bearish"
    STRONGLY_BEARISH = "strongly_bearish"
    # Nothing was measured: every live source was down, only the static baseline is held, or the last live
    # measurement is past ``stale_cache_max_age_s``.  Not a direction, and never mapped to BUY or SELL.
    UNKNOWN = "unknown"


@dataclass
class GeopoliticalEvent:
    """Represents a geopolitical event that may impact markets"""

    event_type: GeopoliticalEventType
    severity: RiskSeverity
    title: str
    description: str
    region: str
    countries: list[str]
    coordinates: tuple[float, float] | None = None  # (lat, lon)
    timestamp: datetime = field(default_factory=_utc_now)
    source: str = "worldmonitor"
    confidence: float = 0.8

    # Trading impact assessment
    gold_impact: GoldImpact | None = None
    affected_currencies: list[str] = field(default_factory=list)
    risk_score: float = 0.0  # 0-100

    def to_dict(self) -> dict:
        """Convert to dictionary"""
        return {
            "event_type": self.event_type.value,
            "severity": self.severity.value,
            "title": self.title,
            "description": self.description,
            "region": self.region,
            "countries": self.countries,
            "coordinates": self.coordinates,
            "timestamp": self.timestamp.isoformat(),
            "source": self.source,
            "confidence": self.confidence,
            "gold_impact": self.gold_impact.value if self.gold_impact else None,
            "affected_currencies": self.affected_currencies,
            "risk_score": self.risk_score,
        }


@dataclass
class CountryRisk:
    """Country instability index data"""

    country_code: str
    country_name: str
    instability_index: float  # 0-100 (higher = more unstable)
    trend: str  # 'increasing', 'stable', 'decreasing'
    risk_factors: list[str]
    last_updated: datetime = field(default_factory=_utc_now)

    def to_dict(self) -> dict:
        """Convert to dictionary"""
        return {
            "country_code": self.country_code,
            "country_name": self.country_name,
            "instability_index": self.instability_index,
            "trend": self.trend,
            "risk_factors": self.risk_factors,
            "last_updated": self.last_updated.isoformat(),
        }


@dataclass
class GeopoliticalRiskAssessment:
    """Overall geopolitical risk assessment"""

    global_risk_score: float | None  # 0-100; None when nothing was measured (see data_available)
    gold_outlook: GoldImpact
    active_conflicts: int
    sanctions_count: int
    hotspots: int
    high_risk_regions: list[str]
    key_events: list[GeopoliticalEvent]
    country_risks: dict[str, CountryRisk]
    trading_recommendations: list[str]
    timestamp: datetime = field(default_factory=_utc_now)
    data_available: bool = True
    unavailable_reason: str | None = None

    def to_dict(self) -> dict:
        """Convert to dictionary"""
        return {
            "global_risk_score": self.global_risk_score,
            "gold_outlook": self.gold_outlook.value,
            "active_conflicts": self.active_conflicts,
            "sanctions_count": self.sanctions_count,
            "hotspots": self.hotspots,
            "high_risk_regions": self.high_risk_regions,
            "key_events": [e.to_dict() for e in self.key_events],
            "country_risks": {k: v.to_dict() for k, v in self.country_risks.items()},
            "trading_recommendations": self.trading_recommendations,
            "timestamp": self.timestamp.isoformat(),
            "data_available": self.data_available,
            "unavailable_reason": self.unavailable_reason,
        }


class _StaleEvents(list):
    """Events answered from the stale cache, not measured now.

    _refresh_cache must not re-stamp these as a fresh measurement (that kept the age limit from ever
    tripping), so the fetch marks the result itself rather than setting state on the provider.
    """


class GeopoliticalRiskProvider:
    """
    Provides geopolitical risk intelligence from World Monitor.

    World Monitor is a real-time global intelligence dashboard that tracks:
    - Active conflicts and military activity
    - Sanctions regimes
    - Natural disasters and weather events
    - Infrastructure outages
    - Country instability indices

    This data is crucial for XAU/USD trading since gold prices are
    highly sensitive to geopolitical risks (safe-haven demand).
    """

    # World Monitor layer mapping to event types
    LAYER_MAPPING = {
        "conflicts": GeopoliticalEventType.CONFLICT,
        "hotspots": GeopoliticalEventType.HOTSPOT,
        "sanctions": GeopoliticalEventType.SANCTIONS,
        "weather": GeopoliticalEventType.NATURAL_DISASTER,
        "outages": GeopoliticalEventType.INFRASTRUCTURE_OUTAGE,
        "natural": GeopoliticalEventType.NATURAL_DISASTER,
        "military": GeopoliticalEventType.MILITARY_ACTIVITY,
        "protests": GeopoliticalEventType.POLITICAL_UNREST,
    }

    # Regions that significantly impact gold prices
    GOLD_SENSITIVE_REGIONS = {
        "middle_east": [
            "Iran",
            "Iraq",
            "Syria",
            "Israel",
            "Saudi Arabia",
            "Yemen",
            "Lebanon",
            "Qatar",
            "UAE",
        ],
        "eastern_europe": ["Russia", "Ukraine", "Belarus", "Poland"],
        "asia_pacific": ["China", "Taiwan", "North Korea", "South Korea", "Japan"],
        "major_economies": [
            "United States",
            "China",
            "Germany",
            "Japan",
            "United Kingdom",
            "France",
            "Italy",
        ],
    }

    # Keywords that indicate high-impact events for gold
    HIGH_IMPACT_KEYWORDS = {
        "conflict": [
            "war",
            "invasion",
            "military strike",
            "bombing",
            "attack",
            "escalation",
            "nuclear",
            "missile",
            "troops",
            "deployed",
        ],
        "sanctions": [
            "sanctions",
            "embargo",
            "trade ban",
            "asset freeze",
            "financial restrictions",
            "export controls",
        ],
        "economic": [
            "default",
            "currency crisis",
            "inflation surge",
            "bank collapse",
            "recession",
            "debt crisis",
        ],
        "political": [
            "coup",
            "assassination",
            "revolution",
            "civil unrest",
            "election crisis",
            "government collapse",
        ],
    }

    # Currency exposure by country
    COUNTRY_CURRENCIES = {
        "United States": "USD",
        "European Union": "EUR",
        "United Kingdom": "GBP",
        "Japan": "JPY",
        "Switzerland": "CHF",
        "Australia": "AUD",
        "Canada": "CAD",
        "China": "CNY",
        "Russia": "RUB",
    }

    # ISO 3166-1 alpha-2 country codes for proper code generation
    COUNTRY_ISO_CODES = {
        "United States": "US",
        "United Kingdom": "GB",
        "European Union": "EU",
        "Russia": "RU",
        "Ukraine": "UA",
        "Belarus": "BY",
        "Poland": "PL",
        "China": "CN",
        "Taiwan": "TW",
        "Japan": "JP",
        "North Korea": "KP",
        "South Korea": "KR",
        "Iran": "IR",
        "Iraq": "IQ",
        "Syria": "SY",
        "Israel": "IL",
        "Saudi Arabia": "SA",
        "Yemen": "YE",
        "Lebanon": "LB",
        "Qatar": "QA",
        "UAE": "AE",
        "Germany": "DE",
        "France": "FR",
        "Italy": "IT",
        "Switzerland": "CH",
        "Australia": "AU",
        "Canada": "CA",
    }

    def __init__(self, config: dict | None = None):
        """
        Initialize geopolitical risk provider.

        Args:
            config: Configuration dictionary with optional settings:
                - api_endpoint: World Monitor API endpoint (if using API)
                - data_layers: List of layers to monitor
                - time_range: Time range for events (e.g., '7d')
                - cache_ttl: Cache time-to-live in seconds
                - poll_interval: Background poll interval in seconds (default 300)
        """
        self.config = config or {}

        # Default configuration
        self.base_url = self.config.get("api_endpoint", "https://worldmonitor.app")
        self.time_range = self.config.get("time_range", "7d")
        self.cache_ttl = self.config.get("cache_ttl", 300)  # 5 minutes
        self._poll_interval: float = float(self.config.get("poll_interval", 300))

        # Layers to monitor (from the URL provided)
        self.data_layers = self.config.get(
            "data_layers",
            ["conflicts", "hotspots", "sanctions", "weather", "outages", "natural"],
        )

        # Cache for events
        self._cache: dict = {}
        self._cache_timestamp: datetime | None = None

        # Historical events for trend analysis
        self.event_history: list[GeopoliticalEvent] = []

        # Background polling task
        self._poll_task: asyncio.Task | None = None
        self._running: bool = False

        # "All sources unavailable" warning suppression.
        # Set True after the first warning fires; reset to False when any live
        # source succeeds so the warning re-fires if sources go down again.
        self._all_sources_warned: bool = False

        # Per-source failure counters for diagnostics (reset on success).
        self._source_failures: dict[str, int] = {
            "worldmonitor": 0,
            "gdelt": 0,
            "acled": 0,
            "reliefweb": 0,
        }

        # Maximum age (seconds) for stale-cache serving when all live sources
        # are unavailable.  Beyond this threshold the cache is considered too
        # stale to be useful and the static fallback is used instead.
        self._stale_cache_max_age_s: float = float(
            self.config.get("stale_cache_max_age_s", 3600)  # 1 hour default
        )
        logger.info("GeopoliticalRiskProvider initialized with layers: %s", self.data_layers)

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    async def start(self) -> None:
        """Start the background polling loop."""
        if self._running:
            return
        self._running = True
        self._poll_task = asyncio.create_task(self._poll_loop(), name="geopolitical_risk_poll")
        logger.info(
            "GeopoliticalRiskProvider: background poll started (interval=%.0fs)",
            self._poll_interval,
        )

    async def stop(self) -> None:
        """Cancel the background polling loop."""
        self._running = False
        if self._poll_task and not self._poll_task.done():
            self._poll_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._poll_task
        self._poll_task = None
        logger.info("GeopoliticalRiskProvider: background poll stopped")

    async def _poll_loop(self) -> None:
        """Continuously refresh geopolitical events in the background."""
        # Stagger startup by 10 s so it doesn't race with other feed startups
        await asyncio.sleep(10)
        while self._running:
            t0 = time.monotonic()
            try:
                await self._refresh_cache()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("GeopoliticalRiskProvider poll error: %s", exc)
            elapsed = time.monotonic() - t0
            await asyncio.sleep(max(1.0, self._poll_interval - elapsed))

    async def _refresh_cache(self) -> None:
        """Fetch fresh events and update the internal cache. Called by the poll loop."""
        _env = os.getenv("ENVIRONMENT", "").lower()
        if os.getenv("HOPEFX_CI") or _env in ("testing", "test", "ci"):
            logger.debug(
                "GeopoliticalRiskProvider: cache refresh skipped in CI/test environment (HOPEFX_CI=%s ENVIRONMENT=%s)",
                os.getenv("HOPEFX_CI", ""),
                os.getenv("ENVIRONMENT", ""),
            )
            return

        try:
            events = await self._fetch_events_from_source()
            # The stale cache comes back as a _StaleEvents list. The marker travels with THIS result: a flag
            # on the provider was shared by overlapping refreshes, so one refresh's fallback made another's
            # live events look stale.
            served_stale = isinstance(events, _StaleEvents)
            for event in events:
                event.gold_impact = self._assess_gold_impact(event)
                event.risk_score = self._calculate_risk_score(event)
                event.affected_currencies = self._get_affected_currencies(event)

            # Only update the cache when we received live events (not static
            # fallback events).  Static fallback events carry source="static_fallback"
            # and should not overwrite a previously valid live cache entry.
            # The stale cache is not a new measurement either: keep its timestamp so its age keeps growing.
            live_events = [] if served_stale else [e for e in events if e.source != "static_fallback"]
            if live_events:
                self._cache["events"] = live_events
                self._cache_timestamp = datetime.now(UTC)
                # Reset the warning flag so it fires again if sources go down later.
                if self._all_sources_warned:
                    logger.info(
                        "GeopoliticalRiskProvider: live sources recovered — "
                        "%d events fetched. Warning suppression reset.",
                        len(live_events),
                    )
                    self._all_sources_warned = False
                # Reset per-source failure counters for sources that contributed events.
                sources_seen = {e.source.split("/")[0] for e in live_events}
                for src in sources_seen:
                    if src in self._source_failures:
                        self._source_failures[src] = 0
            elif served_stale:
                pass  # cache and its timestamp left exactly as they were
            elif events:
                # Static fallback only — don't overwrite cache timestamp so the
                # stale-cache guard continues to apply correctly.
                self._cache.setdefault("events", events)

            cutoff = datetime.now(UTC) - timedelta(days=7)
            if not served_stale:  # the stale events are already in the history
                self.event_history.extend(live_events if live_events else events)
            self.event_history = [e for e in self.event_history if e.timestamp > cutoff]

            logger.debug(
                "GeopoliticalRiskProvider: cache refreshed — %d live events, %d total",
                len(live_events) if live_events else 0,
                len(events),
            )
        except Exception as exc:
            logger.error("GeopoliticalRiskProvider: cache refresh failed: %s", exc)

    async def get_current_events(self, force_refresh: bool = False) -> list[GeopoliticalEvent]:
        """
        Return current geopolitical events.

        Normally served from the cache populated by the background poll loop.
        Pass force_refresh=True to trigger an immediate async fetch.
        """
        if not force_refresh and self._is_cache_valid():
            return self._cache.get("events", [])

        if os.getenv("HOPEFX_CI") or os.getenv("ENVIRONMENT", "").lower() in (
            "testing",
            "test",
            "ci",
        ):
            return self._cache.get("events", [])

        await self._refresh_cache()
        return self._cache.get("events", [])

    def _measurement_gap(self, events: list[GeopoliticalEvent]) -> str | None:
        """Why ``events`` are not a current measurement, or None when they are.

        The static baseline is curated context, not a measurement; a live cache older than
        ``stale_cache_max_age_s`` is no longer one.  Either way there is nothing to derive a direction from.
        """
        if not events:
            return "no geopolitical events were measured (every source unavailable, or ENABLE_GEOPOLITICAL_RISK is off)"
        if all(e.source == "static_fallback" for e in events):
            return "every live geopolitical source is unavailable; only the static baseline is held, which is not a measurement"
        if self._cache_timestamp is not None:
            age_s = (datetime.now(UTC) - self._cache_timestamp).total_seconds()
            if age_s > self._stale_cache_max_age_s:
                return (
                    f"the last live geopolitical measurement is {age_s:.0f}s old, past the "
                    f"{self._stale_cache_max_age_s:.0f}s stale limit"
                )
        return None

    async def get_risk_assessment(self) -> GeopoliticalRiskAssessment:
        """Return a comprehensive geopolitical risk assessment.

        When nothing current was measured the assessment says so (``data_available`` False, outlook
        UNKNOWN, no score) instead of scoring the static baseline or an expired cache as if it were live.
        """
        events = await self.get_current_events()
        gap = self._measurement_gap(events)
        if gap is not None:
            return GeopoliticalRiskAssessment(
                global_risk_score=None,
                gold_outlook=GoldImpact.UNKNOWN,
                active_conflicts=0,
                sanctions_count=0,
                hotspots=0,
                high_risk_regions=[],
                key_events=[],
                country_risks={},
                trading_recommendations=[f"GEOPOLITICAL DATA UNAVAILABLE: {gap} - no geopolitical signal"],
                data_available=False,
                unavailable_reason=gap,
            )
        events = [e for e in events if e.source != "static_fallback"]

        conflicts = [e for e in events if e.event_type == GeopoliticalEventType.CONFLICT]
        sanctions = [e for e in events if e.event_type == GeopoliticalEventType.SANCTIONS]
        hotspots = [e for e in events if e.event_type == GeopoliticalEventType.HOTSPOT]

        global_risk = self._calculate_global_risk(events)
        gold_outlook = self._determine_gold_outlook(events, global_risk)
        high_risk_regions = self._identify_high_risk_regions(events)
        country_risks = self._get_country_risks(events)
        recommendations = self._generate_trading_recommendations(events, global_risk, gold_outlook)

        return GeopoliticalRiskAssessment(
            global_risk_score=global_risk,
            gold_outlook=gold_outlook,
            active_conflicts=len(conflicts),
            sanctions_count=len(sanctions),
            hotspots=len(hotspots),
            high_risk_regions=high_risk_regions,
            key_events=events[:10],
            country_risks=country_risks,
            trading_recommendations=recommendations,
        )

    async def get_gold_trading_signal(self) -> dict[str, Any]:
        """Return a geopolitical-based gold trading signal.

        Fails closed: when nothing was measured the direction is HOLD with zero strength and confidence,
        ``data_available`` is False and the reason is given.  An unknown outlook is never BUY or SELL.
        """
        assessment = await self.get_risk_assessment()
        if not assessment.data_available or assessment.gold_outlook is GoldImpact.UNKNOWN:
            reason = assessment.unavailable_reason or "geopolitical outlook unknown"
            return {
                "symbol": "XAUUSD",
                "direction": "HOLD",
                "strength": 0.0,
                "confidence": 0.0,
                "risk_score": None,
                "gold_outlook": GoldImpact.UNKNOWN.value,
                "active_conflicts": 0,
                "key_regions": [],
                "recommendations": assessment.trading_recommendations,
                "data_available": False,
                "unavailable_reason": reason,
                "timestamp": datetime.now(UTC).isoformat(),
            }

        signal_map = {
            GoldImpact.STRONGLY_BULLISH: {"direction": "BUY", "strength": 1.0},
            GoldImpact.BULLISH: {"direction": "BUY", "strength": 0.7},
            GoldImpact.NEUTRAL: {"direction": "HOLD", "strength": 0.5},
            GoldImpact.BEARISH: {"direction": "SELL", "strength": 0.7},
            GoldImpact.STRONGLY_BEARISH: {"direction": "SELL", "strength": 1.0},
        }

        signal_info = signal_map.get(assessment.gold_outlook, {"direction": "HOLD", "strength": 0.5})
        confidence = self._calculate_signal_confidence(assessment)

        return {
            "symbol": "XAUUSD",
            "direction": signal_info["direction"],
            "strength": signal_info["strength"],
            "confidence": confidence,
            "risk_score": assessment.global_risk_score,
            "gold_outlook": assessment.gold_outlook.value,
            "active_conflicts": assessment.active_conflicts,
            "key_regions": assessment.high_risk_regions[:3],
            "recommendations": assessment.trading_recommendations,
            "data_available": True,
            "unavailable_reason": None,
            "timestamp": datetime.now(UTC).isoformat(),
        }

    async def _fetch_events_from_source(self) -> list[GeopoliticalEvent]:
        """
        Fetch live geopolitical events using a tiered source strategy:

        1. World Monitor REST API — always attempted first; free, no key required
           for web access. Covers ACLED conflicts, UCDP violence, CII risk scores,
           and Cloudflare internet outages. Override base URL with WORLDMONITOR_API_URL
           when running a self-hosted instance.
           Reference: https://worldmonitor.app/docs/api-reference
        2. GDELT 2.0 Doc API — free, no key required.
        3. ACLED API — free for research; requires ACLED_API_KEY + ACLED_EMAIL.
        4. ReliefWeb API — free, no key required.
        5. In-memory cache from the previous successful fetch.
        6. Empty list (graceful degradation) — a single WARNING is emitted, not
           one per layer, so logs stay readable.

        Configuration keys (passed via __init__ config dict or env vars):
            api_endpoint    : World Monitor base URL (default "https://worldmonitor.app")
            time_range      : lookback window, default "7d"
            request_timeout : HTTP timeout in seconds, default 15
        """
        # Honour kill-switch: ENABLE_GEOPOLITICAL_RISK=false disables all fetching
        # and returns an empty list silently.  Useful when outbound HTTPS to the
        # data sources is blocked or the feature is not needed.
        if os.getenv("ENABLE_GEOPOLITICAL_RISK", "true").lower() in ("false", "0", "no"):
            return []

        timeout_s = int(self.config.get("request_timeout", 15))
        _is_production = os.getenv("APP_ENV", "development").lower() == "production"

        # Track which sources failed this cycle for diagnostic logging.
        _failed_sources: list[str] = []

        # ── 1. World Monitor public REST API (no key required) ───────────────
        # Always attempted first — free, no authentication needed for web access.
        # WORLDMONITOR_API_URL can override the base URL for self-hosted instances.
        events = await self._fetch_from_worldmonitor(timeout_s)
        if events:
            logger.info("Fetched %d geopolitical events from World Monitor", len(events))
            self._source_failures["worldmonitor"] = 0
            return events
        else:
            self._source_failures["worldmonitor"] += 1
            _failed_sources.append(f"worldmonitor (consecutive_failures={self._source_failures['worldmonitor']})")

        # ── 2. GDELT fallback (always attempted — free, no key) ───────────────
        gdelt_events = await self._fetch_events_from_gdelt()
        if gdelt_events:
            logger.info("Fetched %d geopolitical events from GDELT", len(gdelt_events))
            self._source_failures["gdelt"] = 0
            return gdelt_events
        else:
            self._source_failures["gdelt"] += 1
            _failed_sources.append(f"gdelt (consecutive_failures={self._source_failures['gdelt']})")

        # ── 3. ACLED fallback (requires ACLED_API_KEY + ACLED_EMAIL) ──────────
        acled_events = await self._fetch_events_from_acled(timeout_s)
        if acled_events:
            logger.info("Fetched %d geopolitical events from ACLED", len(acled_events))
            self._source_failures["acled"] = 0
            return acled_events
        else:
            self._source_failures["acled"] += 1
            _failed_sources.append(f"acled (consecutive_failures={self._source_failures['acled']})")

        # ── 4. ReliefWeb fallback (free, no key) ──────────────────────────────
        reliefweb_events = await self._fetch_events_from_reliefweb(timeout_s)
        if reliefweb_events:
            logger.info("Fetched %d geopolitical events from ReliefWeb", len(reliefweb_events))
            self._source_failures["reliefweb"] = 0
            return reliefweb_events
        else:
            self._source_failures["reliefweb"] += 1
            _failed_sources.append(f"reliefweb (consecutive_failures={self._source_failures['reliefweb']})")

        # ── 5. Serve stale cache (with TTL guard) ─────────────────────────────
        # Only serve stale cache if it is not too old.  Beyond
        # _stale_cache_max_age_s the data is considered unreliable and the
        # static fallback is preferred.
        cached = self._cache.get("events", [])
        if cached and self._cache_timestamp is not None:
            cache_age_s = (datetime.now(UTC) - self._cache_timestamp).total_seconds()
            if cache_age_s <= self._stale_cache_max_age_s:
                logger.warning(
                    "All geopolitical sources unavailable — serving %d stale cached events "
                    "(age=%.0fs, max=%.0fs). Failed: %s",
                    len(cached),
                    cache_age_s,
                    self._stale_cache_max_age_s,
                    ", ".join(_failed_sources),
                )
                return _StaleEvents(cached)
            else:
                logger.warning(
                    "Stale cache too old (age=%.0fs > max=%.0fs) — skipping stale cache, "
                    "falling back to static events. Failed sources: %s",
                    cache_age_s,
                    self._stale_cache_max_age_s,
                    ", ".join(_failed_sources),
                )

        # ── 6. Graceful degradation warning ───────────────────────────────────
        # Never raise — doing so in an async poll task silently kills the task.
        # Log at CRITICAL in production so operators are paged; WARNING in dev.
        # The flag is reset in _refresh_cache() when a live source recovers so
        # the warning fires again after recovery → outage → recovery cycles.
        _log_fn = logger.critical if _is_production else logger.warning
        if not self._all_sources_warned:
            _log_fn(
                "All geopolitical data sources unavailable and cache empty/expired — "
                "serving static fallback events. Failed sources: %s. "
                "Ensure outbound HTTPS access to worldmonitor.app, "
                "api.gdeltproject.org, api.acleddata.com, api.reliefweb.int.",
                ", ".join(_failed_sources),
            )
            self._all_sources_warned = True
        else:
            logger.debug(
                "All geopolitical data sources still unavailable (warning suppressed). Failed: %s",
                ", ".join(_failed_sources),
            )

        # ── 7. Static curated fallback ─────────────────────────────────────────
        # When ALL live sources are unreachable (sandbox, airgap, proxy), return
        # a curated baseline of well-documented ongoing conflicts and hotspots so
        # the frontend shows meaningful geopolitical context instead of zeros.
        static = self._get_static_fallback_events()
        if static:
            logger.info(
                "GeopoliticalRiskProvider: serving %d static fallback events (live sources unreachable).",
                len(static),
            )
            return static
        return []

    def _get_static_fallback_events(self) -> list["GeopoliticalEvent"]:
        """Return a curated set of real ongoing geopolitical events used when
        all live data sources are unreachable.  Updated to reflect the major
        conflicts and tensions known to affect XAU/USD safe-haven demand.

        Events use conservative risk scores that reflect chronic/persistent
        situations rather than acute spikes so the gauge moves meaningfully
        without overstating short-term danger.
        """
        now = datetime.now(UTC)

        events: list[GeopoliticalEvent] = [
            # ── Russia–Ukraine war ────────────────────────────────────────────
            GeopoliticalEvent(
                event_type=GeopoliticalEventType.CONFLICT,
                severity=RiskSeverity.CRITICAL,
                title="Russia–Ukraine war: ongoing large-scale armed conflict",
                description=(
                    "Full-scale Russian invasion of Ukraine continues with sustained "
                    "artillery exchanges, drone strikes on civilian infrastructure, "
                    "and contested front lines across eastern and southern Ukraine. "
                    "NATO weapons deliveries and sanctions maintain elevated systemic risk."
                ),
                region="Eastern Europe",
                countries=["Ukraine", "Russia"],
                coordinates=(49.0, 32.0),
                timestamp=now,
                source="static_fallback",
                confidence=1.0,
                gold_impact=GoldImpact.STRONGLY_BULLISH,
                affected_currencies=["UAH", "RUB", "EUR"],
                risk_score=85.0,
            ),
            # ── Middle East – Gaza / Israel ───────────────────────────────────
            GeopoliticalEvent(
                event_type=GeopoliticalEventType.CONFLICT,
                severity=RiskSeverity.CRITICAL,
                title="Israel–Gaza conflict: continued military operations",
                description=(
                    "Israeli military operations in Gaza continue following the October 2023 "
                    "Hamas attacks. Regional escalation risk persists with Hezbollah exchanges "
                    "on the Lebanon border and Houthi missile/drone attacks on Red Sea shipping."
                ),
                region="Middle East",
                countries=["Israel", "Palestinian Territories", "Lebanon", "Yemen"],
                coordinates=(31.5, 34.5),
                timestamp=now,
                source="static_fallback",
                confidence=1.0,
                gold_impact=GoldImpact.STRONGLY_BULLISH,
                affected_currencies=["ILS", "USD"],
                risk_score=82.0,
            ),
            # ── Red Sea / Houthi shipping disruption ──────────────────────────
            GeopoliticalEvent(
                event_type=GeopoliticalEventType.MILITARY_ACTIVITY,
                severity=RiskSeverity.HIGH,
                title="Houthi Red Sea attacks: global shipping disruption",
                description=(
                    "Yemen's Houthi forces continue attacking commercial vessels in the Red Sea "
                    "and Gulf of Aden. Major shipping lines have rerouted around the Cape of Good "
                    "Hope, driving up energy and commodity transport costs."
                ),
                region="Middle East",
                countries=["Yemen", "Saudi Arabia"],
                coordinates=(15.0, 42.0),
                timestamp=now,
                source="static_fallback",
                confidence=0.95,
                gold_impact=GoldImpact.BULLISH,
                affected_currencies=["USD", "SAR"],
                risk_score=72.0,
            ),
            # ── US–China / Taiwan Strait ──────────────────────────────────────
            GeopoliticalEvent(
                event_type=GeopoliticalEventType.HOTSPOT,
                severity=RiskSeverity.HIGH,
                title="Taiwan Strait tensions: PLA military exercises and US naval presence",
                description=(
                    "Elevated military activity in the Taiwan Strait with regular PLA Air Force "
                    "and Navy exercises. US carrier strike groups conduct freedom-of-navigation "
                    "patrols. Risk of miscalculation remains a persistent systemic concern "
                    "for global supply chains and semiconductor markets."
                ),
                region="Asia Pacific",
                countries=["China", "Taiwan", "United States"],
                coordinates=(24.0, 121.0),
                timestamp=now,
                source="static_fallback",
                confidence=0.9,
                gold_impact=GoldImpact.BULLISH,
                affected_currencies=["CNY", "TWD", "USD"],
                risk_score=65.0,
            ),
            # ── Iran nuclear / regional proxy network ────────────────────────
            GeopoliticalEvent(
                event_type=GeopoliticalEventType.HOTSPOT,
                severity=RiskSeverity.HIGH,
                title="Iran nuclear programme and regional proxy network",
                description=(
                    "Iran continues uranium enrichment beyond JCPOA limits. "
                    "Iranian-backed proxy forces (Hezbollah, Houthi, Iraqi PMF) remain active "
                    "across the region. Risk of direct US/Israel–Iran confrontation "
                    "keeps oil and safe-haven assets elevated."
                ),
                region="Middle East",
                countries=["Iran", "Israel", "United States"],
                coordinates=(32.0, 53.0),
                timestamp=now,
                source="static_fallback",
                confidence=0.9,
                gold_impact=GoldImpact.BULLISH,
                affected_currencies=["IRR", "USD"],
                risk_score=68.0,
            ),
            # ── Sudan civil war ───────────────────────────────────────────────
            GeopoliticalEvent(
                event_type=GeopoliticalEventType.CONFLICT,
                severity=RiskSeverity.HIGH,
                title="Sudan civil war: SAF vs RSF armed conflict",
                description=(
                    "Fighting between the Sudanese Armed Forces (SAF) and the Rapid Support "
                    "Forces (RSF) has displaced over 8 million people and caused one of the "
                    "world's worst humanitarian crises. Khartoum and Darfur regions remain "
                    "active conflict zones."
                ),
                region="Africa",
                countries=["Sudan"],
                coordinates=(15.5, 32.5),
                timestamp=now,
                source="static_fallback",
                confidence=0.95,
                gold_impact=GoldImpact.NEUTRAL,
                affected_currencies=["SDG"],
                risk_score=60.0,
            ),
            # ── North Korea ballistic missile programme ───────────────────────
            GeopoliticalEvent(
                event_type=GeopoliticalEventType.MILITARY_ACTIVITY,
                severity=RiskSeverity.MEDIUM,
                title="North Korea: ballistic missile tests and nuclear posture",
                description=(
                    "North Korea continues ICBM and SLBM test launches. "
                    "Military cooperation with Russia (ammunition, personnel) has intensified "
                    "since 2024. The Korean Peninsula remains a chronic systemic risk "
                    "contributing to safe-haven gold demand."
                ),
                region="Asia Pacific",
                countries=["North Korea", "South Korea", "Japan"],
                coordinates=(40.0, 127.0),
                timestamp=now,
                source="static_fallback",
                confidence=0.9,
                gold_impact=GoldImpact.BULLISH,
                affected_currencies=["KRW", "JPY"],
                risk_score=55.0,
            ),
            # ── Western sanctions on Russia ───────────────────────────────────
            GeopoliticalEvent(
                event_type=GeopoliticalEventType.SANCTIONS,
                severity=RiskSeverity.HIGH,
                title="G7/EU sanctions on Russia: energy, finance, and technology",
                description=(
                    "Comprehensive Western sanctions on Russia cover energy exports, banking, "
                    "technology transfers, and luxury goods. Russia has redirected energy flows "
                    "to Asia. Sanctions risk of secondary enforcement on third-country entities "
                    "continues to affect global trade flows."
                ),
                region="Global",
                countries=["Russia", "United States", "Germany", "United Kingdom"],
                coordinates=(55.0, 37.0),
                timestamp=now,
                source="static_fallback",
                confidence=1.0,
                gold_impact=GoldImpact.BULLISH,
                affected_currencies=["RUB", "EUR", "USD"],
                risk_score=62.0,
            ),
            # ── Central bank gold buying ──────────────────────────────────────
            GeopoliticalEvent(
                event_type=GeopoliticalEventType.ECONOMIC_CRISIS,
                severity=RiskSeverity.MEDIUM,
                title="Central bank de-dollarisation: record gold reserve purchases",
                description=(
                    "Emerging-market central banks (China PBoC, India RBI, Turkey, Poland, "
                    "Saudi Arabia) continue record gold purchases to reduce USD dependency. "
                    "Global gold demand from official sector exceeded 1 000 tonnes in 2024 "
                    "for the third consecutive year, providing structural price support."
                ),
                region="Global",
                countries=["China", "India", "Turkey", "Russia", "Saudi Arabia"],
                coordinates=(0.0, 0.0),
                timestamp=now,
                source="static_fallback",
                confidence=0.95,
                gold_impact=GoldImpact.STRONGLY_BULLISH,
                affected_currencies=["USD", "CNY", "INR"],
                risk_score=58.0,
            ),
        ]

        # Apply gold impact and affected currency enrichment (same pipeline as live events)
        for ev in events:
            if ev.gold_impact is None:
                ev.gold_impact = self._assess_gold_impact(ev)
            if not ev.affected_currencies:
                ev.affected_currencies = self._get_affected_currencies(ev)

        return events

    async def _fetch_from_worldmonitor(self, timeout_s: int) -> list[GeopoliticalEvent]:
        """Fetch geopolitical events from the World Monitor public REST API.

        World Monitor exposes a typed REST API at https://worldmonitor.app.
        No API key is required for web access — the WORLDMONITOR_API_KEY is
        only used by the desktop app's cloud-fallback gate and is irrelevant
        for server-side requests.

        Endpoints used (all free, no auth):
          GET /api/conflict/v1/list-acled-events   — ACLED armed conflict events
          GET /api/conflict/v1/list-ucdp-events    — UCDP georeferenced violence
          GET /api/intelligence/v1/get-risk-scores — CII composite risk scores
          GET /api/infrastructure/v1/list-internet-outages — Cloudflare outages

        Reference: https://worldmonitor.app/docs/api-reference
        """
        base = self.base_url.rstrip("/")
        timeout = aiohttp.ClientTimeout(total=timeout_s)
        headers = {"Accept": "application/json", "User-Agent": "HOPEFX-AI-Trading/1.0"}

        # Time window: last 7 days in Unix epoch milliseconds
        _now_ms = int(datetime.now(UTC).timestamp() * 1000)
        _week_ms = _now_ms - 7 * 24 * 3600 * 1000

        events: list[GeopoliticalEvent] = []

        try:
            async with aiohttp.ClientSession(headers=headers, timeout=timeout) as session:
                # ── 1. ACLED conflict events ──────────────────────────────────
                try:
                    url = f"{base}/api/conflict/v1/list-acled-events"
                    async with session.get(url, params={"start": str(_week_ms), "page_size": 50}) as resp:
                        if resp.status < 400:
                            data = await resp.json(content_type=None)
                            for row in data.get("events", []):
                                country = row.get("country", "")
                                loc = row.get("location") or {}
                                fatalities = int(row.get("fatalities") or 0)
                                severity = (
                                    RiskSeverity.CRITICAL
                                    if fatalities > 100
                                    else RiskSeverity.HIGH
                                    if fatalities > 10
                                    else RiskSeverity.MEDIUM
                                    if fatalities > 0
                                    else RiskSeverity.LOW
                                )
                                ts_ms = row.get("occurredAt")
                                ts = datetime.fromtimestamp(ts_ms / 1000, tz=UTC) if ts_ms else datetime.now(UTC)
                                coords: tuple[float, float] | None = None
                                if loc.get("latitude") is not None:
                                    coords = (float(loc["latitude"]), float(loc["longitude"]))
                                events.append(
                                    GeopoliticalEvent(
                                        event_type=GeopoliticalEventType.CONFLICT,
                                        severity=severity,
                                        title=row.get("eventType", "Armed conflict"),
                                        description=f"{row.get('actors', [])} — {row.get('source', '')}",
                                        region=row.get("admin1", country) or "Global",
                                        countries=[country] if country else [],
                                        coordinates=coords,
                                        timestamp=ts,
                                        source="worldmonitor/acled",
                                        confidence=0.9,
                                    )
                                )
                        else:
                            logger.debug("World Monitor ACLED HTTP %s", resp.status)
                except aiohttp.ClientError as exc:
                    logger.debug("World Monitor ACLED fetch failed: %s", exc)

                # ── 2. UCDP violence events ───────────────────────────────────
                try:
                    url = f"{base}/api/conflict/v1/list-ucdp-events"
                    async with session.get(url, params={"start": str(_week_ms), "page_size": 50}) as resp:
                        if resp.status < 400:
                            data = await resp.json(content_type=None)
                            for row in data.get("events", []):
                                country = row.get("country", "")
                                loc = row.get("location") or {}
                                deaths = int(row.get("deathsBest") or 0)
                                severity = (
                                    RiskSeverity.CRITICAL
                                    if deaths > 100
                                    else RiskSeverity.HIGH
                                    if deaths > 10
                                    else RiskSeverity.MEDIUM
                                    if deaths > 0
                                    else RiskSeverity.LOW
                                )
                                ts_ms = row.get("dateStart")
                                ts = datetime.fromtimestamp(ts_ms / 1000, tz=UTC) if ts_ms else datetime.now(UTC)
                                coords = None
                                if loc.get("latitude") is not None:
                                    coords = (float(loc["latitude"]), float(loc["longitude"]))
                                vtype = row.get("violenceType", "")
                                events.append(
                                    GeopoliticalEvent(
                                        event_type=GeopoliticalEventType.CONFLICT,
                                        severity=severity,
                                        title=f"{vtype} conflict: {row.get('sideA', '')} vs {row.get('sideB', '')}",
                                        description=row.get("sourceOriginal", ""),
                                        region=country or "Global",
                                        countries=[country] if country else [],
                                        coordinates=coords,
                                        timestamp=ts,
                                        source="worldmonitor/ucdp",
                                        confidence=0.85,
                                    )
                                )
                        else:
                            logger.debug("World Monitor UCDP HTTP %s", resp.status)
                except aiohttp.ClientError as exc:
                    logger.debug("World Monitor UCDP fetch failed: %s", exc)

                # ── 3. Composite risk scores (CII) ────────────────────────────
                try:
                    url = f"{base}/api/intelligence/v1/get-risk-scores"
                    async with session.get(url) as resp:
                        if resp.status < 400:
                            data = await resp.json(content_type=None)
                            for risk in data.get("strategicRisks", []):
                                score = float(risk.get("score") or 0)
                                level = risk.get("level", "").lower()
                                severity = (
                                    RiskSeverity.CRITICAL
                                    if score >= 80
                                    else RiskSeverity.HIGH
                                    if level == "severity_level_high" or score >= 60
                                    else RiskSeverity.MEDIUM
                                    if level == "severity_level_medium" or score >= 40
                                    else RiskSeverity.LOW
                                )
                                region = risk.get("region", "Global")
                                factors = risk.get("factors", [])
                                events.append(
                                    GeopoliticalEvent(
                                        event_type=GeopoliticalEventType.POLITICAL_UNREST,
                                        severity=severity,
                                        title=f"Strategic risk: {region}",
                                        description=", ".join(factors),
                                        region=region,
                                        countries=[region],
                                        timestamp=datetime.now(UTC),
                                        source="worldmonitor/cii",
                                        confidence=0.8,
                                        risk_score=score,
                                    )
                                )
                        else:
                            logger.debug("World Monitor risk-scores HTTP %s", resp.status)
                except aiohttp.ClientError as exc:
                    logger.debug("World Monitor risk-scores fetch failed: %s", exc)

                # ── 4. Internet / infrastructure outages ──────────────────────
                try:
                    url = f"{base}/api/infrastructure/v1/list-internet-outages"
                    async with session.get(url, params={"start": str(_week_ms), "page_size": 25}) as resp:
                        if resp.status < 400:
                            data = await resp.json(content_type=None)
                            for row in data.get("outages", []):
                                sev_raw = row.get("severity", "").lower()
                                severity = (
                                    RiskSeverity.CRITICAL
                                    if "total" in sev_raw
                                    else RiskSeverity.HIGH
                                    if "major" in sev_raw
                                    else RiskSeverity.MEDIUM
                                )
                                ts_ms = row.get("detectedAt")
                                ts = datetime.fromtimestamp(ts_ms / 1000, tz=UTC) if ts_ms else datetime.now(UTC)
                                country = row.get("country", "")
                                loc = row.get("location") or {}
                                coords = None
                                if loc.get("latitude") is not None:
                                    coords = (float(loc["latitude"]), float(loc["longitude"]))
                                events.append(
                                    GeopoliticalEvent(
                                        event_type=GeopoliticalEventType.INFRASTRUCTURE_OUTAGE,
                                        severity=severity,
                                        title=row.get("title", "Internet outage"),
                                        description=row.get("description", ""),
                                        region=row.get("region", country) or "Global",
                                        countries=[country] if country else [],
                                        coordinates=coords,
                                        timestamp=ts,
                                        source="worldmonitor/outages",
                                        confidence=0.75,
                                    )
                                )
                        else:
                            logger.debug("World Monitor outages HTTP %s", resp.status)
                except aiohttp.ClientError as exc:
                    logger.debug("World Monitor outages fetch failed: %s", exc)

        except Exception as exc:
            logger.debug("World Monitor session error: %s", exc)
            return []

        return events

    async def _fetch_events_from_gdelt(self) -> list[GeopoliticalEvent]:
        """
        Fetch geopolitical events from the GDELT Project GKG API using aiohttp.

        Uses the GDELT 2.0 Event Database query API (free, no key required).
        Filters for conflict/crisis themes relevant to gold trading.

        Reference: https://blog.gdeltproject.org/gdelt-2-0-our-global-world-in-realtime/
        """
        timeout_s = int(self.config.get("request_timeout", 15))
        gdelt_url = (
            "https://api.gdeltproject.org/api/v2/doc/doc"
            "?query=gold+conflict+sanctions+geopolitical"
            "&mode=artlist&maxrecords=25&format=json"
            "&timespan=1d"
        )
        try:
            timeout = aiohttp.ClientTimeout(total=timeout_s)
            async with aiohttp.ClientSession(timeout=timeout) as session, session.get(gdelt_url) as resp:
                resp.raise_for_status()
                data = await resp.json(content_type=None)

            articles = data.get("articles", [])
            events: list[GeopoliticalEvent] = []
            for article in articles:
                title = article.get("title", "")
                url_str = article.get("url", "")
                seendate = article.get("seendate", "")
                domain = article.get("domain", "")
                try:
                    # GDELT seendate format: YYYYMMDDTHHMMSSZ
                    ts = datetime.strptime(seendate, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
                except (ValueError, TypeError):
                    ts = datetime.now(UTC)

                event = GeopoliticalEvent(
                    event_type=GeopoliticalEventType.POLITICAL_UNREST,
                    title=title,
                    description=f"Source: {domain} | {url_str}",
                    severity=RiskSeverity.MEDIUM,
                    region="Global",
                    countries=[],
                    timestamp=ts,
                    source="GDELT",
                )
                events.append(event)
            logger.debug("GDELT returned %d articles", len(events))
            return events
        except Exception as exc:
            logger.debug("GDELT fallback fetch failed: %s", exc)
            return []

    async def _fetch_events_from_acled(self, timeout_s: int = 15) -> list[GeopoliticalEvent]:
        """
        Fetch conflict events from the ACLED API (Armed Conflict Location & Event Data).

        Free for research/non-commercial use. Requires ACLED_API_KEY and ACLED_EMAIL
        environment variables. Returns empty list when credentials are absent.

        Reference: https://apidocs.acleddata.com/
        """
        api_key = os.getenv("ACLED_API_KEY", "")
        email = os.getenv("ACLED_EMAIL", "")
        if not api_key or not email:
            return []

        url = (
            "https://api.acleddata.com/acled/read"
            f"?key={api_key}&email={email}"
            "&limit=25&fields=event_date|event_type|country|location|notes|fatalities"
            "&event_date_where=BETWEEN"
            f"&event_date={_acled_date_range()}"
        )
        try:
            timeout = aiohttp.ClientTimeout(total=timeout_s)
            async with aiohttp.ClientSession(timeout=timeout) as session, session.get(url) as resp:
                resp.raise_for_status()
                data = await resp.json(content_type=None)

            events: list[GeopoliticalEvent] = []
            for row in data.get("data", []):
                title = f"{row.get('event_type', 'Event')} in {row.get('location', row.get('country', 'Unknown'))}"
                notes = row.get("notes", "")
                country = row.get("country", "")
                raw_date = row.get("event_date", "")
                try:
                    ts = datetime.strptime(raw_date, "%Y-%m-%d").replace(tzinfo=UTC)
                except (ValueError, TypeError):
                    ts = datetime.now(UTC)

                fatalities = int(row.get("fatalities", 0) or 0)
                severity = (
                    RiskSeverity.CRITICAL
                    if fatalities > 100
                    else RiskSeverity.HIGH
                    if fatalities > 10
                    else RiskSeverity.MEDIUM
                    if fatalities > 0
                    else RiskSeverity.LOW
                )

                events.append(
                    GeopoliticalEvent(
                        event_type=GeopoliticalEventType.CONFLICT,
                        title=title,
                        description=notes[:500] if notes else "",
                        severity=severity,
                        region=country,
                        countries=[country] if country else [],
                        timestamp=ts,
                        source="ACLED",
                    )
                )
            logger.debug("ACLED returned %d events", len(events))
            return events
        except Exception as exc:
            logger.debug("ACLED fallback fetch failed: %s", exc)
            return []

    async def _fetch_events_from_reliefweb(self, timeout_s: int = 15) -> list[GeopoliticalEvent]:
        """
        Fetch crisis/disaster events from the ReliefWeb API (UN OCHA).

        Free, no API key required.

        Reference: https://apidocs.reliefweb.int/
        """
        url = (
            "https://api.reliefweb.int/v1/reports"
            "?appname=hopefx-trading"
            "&filter[field]=theme.name&filter[value][]=Conflict and Violence"
            "&filter[value][]=Disaster Management"
            "&limit=25&fields[include][]=title&fields[include][]=date"
            "&fields[include][]=country&fields[include][]=body-html"
            "&sort[]=date:desc"
        )
        try:
            timeout = aiohttp.ClientTimeout(total=timeout_s)
            async with aiohttp.ClientSession(timeout=timeout) as session, session.get(url) as resp:
                resp.raise_for_status()
                data = await resp.json(content_type=None)

            events: list[GeopoliticalEvent] = []
            for item in data.get("data", []):
                fields = item.get("fields", {})
                title = fields.get("title", "Untitled")
                raw_date = (fields.get("date") or {}).get("created", "")
                countries_raw = fields.get("country", [])
                country_names = [c.get("name", "") for c in countries_raw if isinstance(c, dict)]

                try:
                    ts = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
                except (ValueError, TypeError, AttributeError):
                    ts = datetime.now(UTC)

                events.append(
                    GeopoliticalEvent(
                        event_type=GeopoliticalEventType.POLITICAL_UNREST,
                        title=title,
                        description="",
                        severity=RiskSeverity.MEDIUM,
                        region=", ".join(country_names) if country_names else "Global",
                        countries=country_names,
                        timestamp=ts,
                        source="ReliefWeb",
                    )
                )
            logger.debug("ReliefWeb returned %d events", len(events))
            return events
        except Exception as exc:
            logger.debug("ReliefWeb fallback fetch failed: %s", exc)
            return []

    # ── Severity / type mapping helpers ──────────────────────────────────────

    _SEVERITY_MAP: dict[str, RiskSeverity] = {
        "critical": RiskSeverity.CRITICAL,
        "high": RiskSeverity.HIGH,
        "medium": RiskSeverity.MEDIUM,
        "moderate": RiskSeverity.MEDIUM,
        "low": RiskSeverity.LOW,
        "info": RiskSeverity.INFO,
        "informational": RiskSeverity.INFO,
    }

    def _parse_geojson_features(self, features: list[dict], layer: str) -> list[GeopoliticalEvent]:
        """Convert World Monitor GeoJSON features to GeopoliticalEvent objects."""
        event_type = self.LAYER_MAPPING.get(layer, GeopoliticalEventType.HOTSPOT)
        parsed: list[GeopoliticalEvent] = []

        for feat in features:
            try:
                props = feat.get("properties") or {}
                geom = feat.get("geometry") or {}

                title = str(props.get("title") or props.get("name") or "Untitled event")
                description = str(props.get("description") or props.get("summary") or "")
                region = str(props.get("region") or props.get("area") or "Global")

                # Parse countries — may be a list or comma-separated string
                raw_countries = props.get("countries") or props.get("country") or ""
                if isinstance(raw_countries, list):
                    countries = [c.strip() for c in raw_countries if c]
                else:
                    countries = [c.strip() for c in str(raw_countries).split(",") if c.strip()]

                # Parse severity
                raw_sev = str(props.get("severity") or props.get("level") or "medium").lower()
                severity = self._SEVERITY_MAP.get(raw_sev, RiskSeverity.MEDIUM)

                # Parse timestamp
                raw_ts = props.get("date") or props.get("timestamp") or props.get("updated")
                try:
                    ts = datetime.fromisoformat(str(raw_ts))
                    if ts.tzinfo is None:
                        ts = ts.replace(tzinfo=UTC)
                except (TypeError, ValueError):
                    ts = datetime.now(UTC)

                # Parse coordinates [lon, lat] → (lat, lon)
                coordinates: tuple[float, float] | None = None
                if geom.get("type") == "Point":
                    coords = geom.get("coordinates", [])
                    if len(coords) >= 2:
                        coordinates = (float(coords[1]), float(coords[0]))

                # Confidence from API quality score (0–1), default 0.8
                confidence = float(props.get("confidence") or props.get("quality") or 0.8)
                confidence = max(0.0, min(1.0, confidence))

                event = GeopoliticalEvent(
                    event_type=event_type,
                    severity=severity,
                    title=title,
                    description=description,
                    region=region,
                    countries=countries,
                    coordinates=coordinates,
                    timestamp=ts,
                    source="worldmonitor",
                    confidence=confidence,
                )
                parsed.append(event)
            except Exception as exc:
                logger.debug("Skipping malformed World Monitor feature: %s", exc)

        return parsed

    def _assess_gold_impact(self, event: GeopoliticalEvent) -> GoldImpact:
        """
        Assess potential impact on gold prices.

        Gold typically rises during:
        - Military conflicts (safe-haven demand)
        - Economic sanctions (trade disruption)
        - Political instability (currency weakness)
        - Natural disasters affecting major economies
        """
        # Start with neutral
        impact_score = 0

        # Event type impact
        type_impact = {
            GeopoliticalEventType.CONFLICT: 2,
            GeopoliticalEventType.HOTSPOT: 1,
            GeopoliticalEventType.SANCTIONS: 1,
            GeopoliticalEventType.NATURAL_DISASTER: 1,
            GeopoliticalEventType.INFRASTRUCTURE_OUTAGE: 1,
            GeopoliticalEventType.MILITARY_ACTIVITY: 2,
            GeopoliticalEventType.POLITICAL_UNREST: 1,
            GeopoliticalEventType.CYBER_ATTACK: 1,
            GeopoliticalEventType.ECONOMIC_CRISIS: 2,
            GeopoliticalEventType.TERRORISM: 2,
        }
        impact_score += type_impact.get(event.event_type, 0)

        # Severity impact
        severity_impact = {
            RiskSeverity.CRITICAL: 3,
            RiskSeverity.HIGH: 2,
            RiskSeverity.MEDIUM: 1,
            RiskSeverity.LOW: 0,
            RiskSeverity.INFO: 0,
        }
        impact_score += severity_impact.get(event.severity, 0)

        # Region impact (gold-sensitive regions)
        for countries in self.GOLD_SENSITIVE_REGIONS.values():
            if any(country in countries for country in event.countries):
                impact_score += 1
                break

        # Check for high-impact keywords
        text = f"{event.title} {event.description}".lower()
        for keywords in self.HIGH_IMPACT_KEYWORDS.values():
            if any(keyword in text for keyword in keywords):
                impact_score += 1
                break

        # Map score to gold impact
        if impact_score >= 6:
            return GoldImpact.STRONGLY_BULLISH
        if impact_score >= 4:
            return GoldImpact.BULLISH
        if impact_score >= 2:
            return GoldImpact.NEUTRAL
        if impact_score >= 1:
            return GoldImpact.BEARISH
        return GoldImpact.NEUTRAL

    def _calculate_risk_score(self, event: GeopoliticalEvent) -> float:
        """Calculate risk score for an event (0-100)"""
        score = 0.0

        # Base score by severity
        severity_scores = {
            RiskSeverity.CRITICAL: 80,
            RiskSeverity.HIGH: 60,
            RiskSeverity.MEDIUM: 40,
            RiskSeverity.LOW: 20,
            RiskSeverity.INFO: 10,
        }
        score = severity_scores.get(event.severity, 30)

        # Adjust by event type
        if event.event_type in [
            GeopoliticalEventType.CONFLICT,
            GeopoliticalEventType.MILITARY_ACTIVITY,
        ]:
            score += 15

        # Adjust by region significance
        for countries in self.GOLD_SENSITIVE_REGIONS.values():
            if any(country in countries for country in event.countries):
                score += 10
                break

        # Apply confidence
        score *= event.confidence

        return min(100, score)

    def _get_affected_currencies(self, event: GeopoliticalEvent) -> list[str]:
        """Determine currencies affected by an event"""
        currencies = []

        for country in event.countries:
            if country in self.COUNTRY_CURRENCIES:
                currencies.append(self.COUNTRY_CURRENCIES[country])

        # Major events affect global reserve currencies
        if event.severity in [RiskSeverity.CRITICAL, RiskSeverity.HIGH]:
            if "USD" not in currencies:
                currencies.append("USD")
            if "CHF" not in currencies:
                currencies.append("CHF")  # Swiss franc safe haven

        return list(set(currencies))

    def _calculate_global_risk(self, events: list[GeopoliticalEvent]) -> float:
        """Calculate overall global risk score"""
        if not events:
            return float(_RISK_VERY_LOW)

        # Sum weighted risk scores
        total_risk = sum(e.risk_score for e in events)

        # Normalize by number of events using power of 0.7 for diminishing returns.
        # This ensures that 10 low-risk events don't outweigh 2 high-risk events.
        # The 0.7 exponent provides sub-linear scaling: more events increase risk
        # but at a decreasing rate, preventing score inflation from noise events.
        DIMINISHING_RETURNS_EXPONENT = 0.7
        avg_risk = total_risk / (len(events) ** DIMINISHING_RETURNS_EXPONENT) if events else 0

        # Count critical/high severity events
        critical_count = sum(1 for e in events if e.severity in [RiskSeverity.CRITICAL, RiskSeverity.HIGH])

        # Boost for multiple high-risk events
        risk_boost = min(critical_count * 5, 25)

        return min(100, avg_risk + risk_boost)

    def _determine_gold_outlook(self, events: list[GeopoliticalEvent], global_risk: float) -> GoldImpact:
        """Determine overall gold outlook based on events"""
        if not events:
            return GoldImpact.NEUTRAL

        # Count bullish vs bearish events for gold
        bullish_count = sum(1 for e in events if e.gold_impact in [GoldImpact.BULLISH, GoldImpact.STRONGLY_BULLISH])
        bearish_count = sum(1 for e in events if e.gold_impact in [GoldImpact.BEARISH, GoldImpact.STRONGLY_BEARISH])

        # Consider global risk level
        if global_risk >= _RISK_HIGH:
            return GoldImpact.STRONGLY_BULLISH
        if global_risk >= _RISK_MEDIUM and bullish_count > bearish_count:
            return GoldImpact.BULLISH

        # Default based on event balance
        if bullish_count > bearish_count * _BULLISH_RATIO_STRONG:
            return GoldImpact.STRONGLY_BULLISH
        if bullish_count > bearish_count:
            return GoldImpact.BULLISH
        if bearish_count > bullish_count:
            return GoldImpact.BEARISH
        return GoldImpact.NEUTRAL

    def _identify_high_risk_regions(self, events: list[GeopoliticalEvent]) -> list[str]:
        """Identify regions with highest risk"""
        region_scores = {}

        for event in events:
            if event.region not in region_scores:
                region_scores[event.region] = 0
            region_scores[event.region] += event.risk_score  # type: ignore[assignment]

        # Sort by risk score
        sorted_regions = sorted(region_scores.items(), key=lambda x: -x[1])

        # Return top 5 high-risk regions
        return [region for region, score in sorted_regions[:5] if score >= _RISK_LOW]

    def _get_country_risks(self, events: list[GeopoliticalEvent]) -> dict[str, CountryRisk]:
        """Calculate risk for individual countries"""
        country_risks = {}  # type: ignore[var-annotated]

        for event in events:
            for country in event.countries:
                if country not in country_risks:
                    country_risks[country] = {"risk_scores": [], "factors": []}

                country_risks[country]["risk_scores"].append(event.risk_score)
                country_risks[country]["factors"].append(event.event_type.value)

        # Create CountryRisk objects
        result = {}
        for country, data in country_risks.items():
            avg_risk = sum(data["risk_scores"]) / len(data["risk_scores"])

            # Use ISO country code mapping, fall back to first 2 chars if unknown
            country_code = self.COUNTRY_ISO_CODES.get(country, country[:2].upper())

            result[country] = CountryRisk(
                country_code=country_code,
                country_name=country,
                instability_index=avg_risk,
                trend="stable",  # Would need historical data
                risk_factors=list(set(data["factors"])),
            )

        return result

    def _generate_trading_recommendations(
        self,
        events: list[GeopoliticalEvent],
        global_risk: float,
        gold_outlook: GoldImpact,
    ) -> list[str]:
        """Generate trading recommendations based on geopolitical situation"""
        recommendations = []

        # Risk-based recommendations
        if global_risk >= _RISK_HIGH:
            recommendations.append("HIGH ALERT: Elevated geopolitical risk - Consider increasing gold allocation")
            recommendations.append("Reduce exposure to risk assets during heightened uncertainty")
        elif global_risk >= _RISK_MEDIUM:
            recommendations.append("MODERATE RISK: Monitor developing situations - Gold as portfolio hedge")
        else:
            recommendations.append("LOW RISK: Geopolitical environment relatively stable")

        # Gold-specific recommendations
        if gold_outlook == GoldImpact.STRONGLY_BULLISH:
            recommendations.append("GOLD BULLISH: Strong safe-haven demand expected - Consider long XAU/USD")
        elif gold_outlook == GoldImpact.BULLISH:
            recommendations.append("GOLD POSITIVE: Moderate safe-haven flows - Favor gold on dips")
        elif gold_outlook == GoldImpact.BEARISH:
            recommendations.append("GOLD CAUTIOUS: Risk-on sentiment may pressure gold - Reduce long exposure")

        # Region-specific recommendations
        conflict_events = [e for e in events if e.event_type == GeopoliticalEventType.CONFLICT]
        if conflict_events:
            regions = {e.region for e in conflict_events}
            recommendations.append(f"Active conflicts in {', '.join(regions)} - Monitor for escalation")

        # Sanctions recommendations
        sanctions_events = [e for e in events if e.event_type == GeopoliticalEventType.SANCTIONS]
        if sanctions_events:
            countries = set()
            for e in sanctions_events:
                countries.update(e.countries)
            recommendations.append(f"Sanctions affecting {', '.join(list(countries)[:3])} - Watch commodity flows")

        return recommendations

    def _calculate_signal_confidence(self, assessment: GeopoliticalRiskAssessment) -> float:
        """Calculate confidence in the trading signal"""
        confidence = 0.5  # Base confidence

        # More events = more data = higher confidence
        event_count = len(assessment.key_events)
        if event_count >= 5:
            confidence += 0.2
        elif event_count >= 3:
            confidence += 0.1

        # Clear direction = higher confidence
        if assessment.gold_outlook in [
            GoldImpact.STRONGLY_BULLISH,
            GoldImpact.STRONGLY_BEARISH,
        ]:
            confidence += 0.2
        elif assessment.gold_outlook in [GoldImpact.BULLISH, GoldImpact.BEARISH]:
            confidence += 0.1

        # High risk = higher confidence in bullish gold
        if assessment.global_risk_score >= 60:
            confidence += 0.1

        return min(confidence, 1.0)

    def _is_cache_valid(self) -> bool:
        """Check if cache is still valid"""
        if self._cache_timestamp is None:
            return False

        age = (datetime.now(UTC) - self._cache_timestamp).total_seconds()
        return age < self.cache_ttl


class WorldMonitorIntegration:
    """
    Integration layer for World Monitor dashboard.

    World Monitor URL structure (from user's link):
    https://worldmonitor.app/?lat=46.4000&lon=-163.8957&zoom=2.50&view=mena&timeRange=7d&layers=conflicts,hotspots,sanctions,weather,outages,natural

    Parameters
    ----------
    - lat/lon: Map center coordinates
    - zoom: Map zoom level
    - view: Regional view preset (global, americas, europe, mena, asia, etc.)
    - timeRange: Event time window (1h, 6h, 24h, 48h, 7d)
    - layers: Active data layers (conflicts, hotspots, sanctions, weather, outages, natural)
    """

    # Regional view presets with coordinates
    REGIONAL_VIEWS = {
        "global": {"lat": 20.0, "lon": 0.0, "zoom": 2.0},
        "americas": {"lat": 20.0, "lon": -100.0, "zoom": 3.0},
        "europe": {"lat": 50.0, "lon": 10.0, "zoom": 4.0},
        "mena": {"lat": 30.0, "lon": 45.0, "zoom": 4.0},  # Middle East & North Africa
        "asia": {"lat": 35.0, "lon": 105.0, "zoom": 3.5},
        "africa": {"lat": 0.0, "lon": 20.0, "zoom": 3.5},
        "oceania": {"lat": -25.0, "lon": 135.0, "zoom": 4.0},
    }

    # Available data layers
    DATA_LAYERS = [
        "conflicts",  # Active conflict zones
        "hotspots",  # Intelligence hotspots
        "sanctions",  # Economic sanctions
        "weather",  # Weather alerts
        "outages",  # Infrastructure outages
        "natural",  # Natural disasters
        "military",  # Military activity (bases, flights)
        "protests",  # Social unrest
        "nuclear",  # Nuclear facilities
        "pipelines",  # Energy infrastructure
        "cables",  # Undersea cables
        "datacenters",  # Major data centers
    ]

    def __init__(self, config: dict | None = None):
        """Initialize World Monitor integration"""
        self.config = config or {}
        self.base_url = "https://worldmonitor.app"

        logger.info("WorldMonitorIntegration initialized")

    def build_monitor_url(
        self,
        view: str = "global",
        time_range: str = "7d",
        layers: list[str] | None = None,
        lat: float | None = None,
        lon: float | None = None,
        zoom: float | None = None,
    ) -> str:
        """
        Build World Monitor dashboard URL.

        Args:
            view: Regional view preset
            time_range: Time range (1h, 6h, 24h, 48h, 7d)
            layers: Data layers to enable
            lat: Custom latitude
            lon: Custom longitude
            zoom: Custom zoom level

        Returns:
            Complete World Monitor URL
        """
        # Get view coordinates
        view_config = self.REGIONAL_VIEWS.get(view, self.REGIONAL_VIEWS["global"])

        # Use custom coordinates if provided
        lat = lat if lat is not None else view_config["lat"]
        lon = lon if lon is not None else view_config["lon"]
        zoom = zoom if zoom is not None else view_config["zoom"]

        # Default layers
        if layers is None:
            layers = [
                "conflicts",
                "hotspots",
                "sanctions",
                "weather",
                "outages",
                "natural",
            ]

        # Build URL
        url = f"{self.base_url}/"
        url += f"?lat={lat:.4f}"
        url += f"&lon={lon:.4f}"
        url += f"&zoom={zoom:.2f}"
        url += f"&view={view}"
        url += f"&timeRange={time_range}"
        url += f"&layers={','.join(layers)}"

        return url

    def get_gold_relevant_views(self) -> dict[str, str]:
        """
        Get World Monitor URLs for regions most relevant to gold trading.

        Returns:
            Dictionary of region names to URLs
        """
        gold_regions: dict[str, dict[str, Any]] = {
            "middle_east": {
                "view": "mena",
                "layers": ["conflicts", "hotspots", "sanctions", "military"],
            },
            "eastern_europe": {
                "view": "europe",
                "layers": ["conflicts", "hotspots", "sanctions", "military"],
                "lat": 50.0,
                "lon": 30.0,
                "zoom": 4.5,
            },
            "asia_pacific": {
                "view": "asia",
                "layers": ["conflicts", "hotspots", "sanctions", "military"],
            },
            "global_overview": {
                "view": "global",
                "layers": ["conflicts", "hotspots", "sanctions", "weather", "outages"],
            },
        }

        urls = {}
        for region, config in gold_regions.items():
            urls[region] = self.build_monitor_url(
                view=config.get("view", "global"),
                layers=config.get("layers"),
                lat=config.get("lat"),
                lon=config.get("lon"),
                zoom=config.get("zoom"),
                time_range="7d",
            )

        return urls

    def get_enhanced_views(self) -> dict:
        """Return the full suite of WorldMonitor views: gold-relevant, crisis hotspots, all regions, and layer metadata."""
        ALL_LAYERS = self.DATA_LAYERS  # all 12 layers

        # Crisis-specific zoomed views aligned with current major conflicts
        crisis_views = {
            "ukraine_russia": self.build_monitor_url(
                view="europe",
                lat=49.0,
                lon=32.0,
                zoom=5.0,
                time_range="7d",
                layers=["conflicts", "hotspots", "military", "outages"],
            ),
            "israel_gaza": self.build_monitor_url(
                view="mena",
                lat=31.5,
                lon=35.0,
                zoom=6.5,
                time_range="7d",
                layers=["conflicts", "hotspots", "military", "nuclear"],
            ),
            "red_sea_houthi": self.build_monitor_url(
                view="mena",
                lat=15.0,
                lon=43.0,
                zoom=5.5,
                time_range="7d",
                layers=["conflicts", "hotspots", "military", "outages"],
            ),
            "taiwan_strait": self.build_monitor_url(
                view="asia",
                lat=24.0,
                lon=120.0,
                zoom=6.0,
                time_range="7d",
                layers=["conflicts", "hotspots", "military", "nuclear"],
            ),
            "sudan_africa": self.build_monitor_url(
                view="africa",
                lat=15.0,
                lon=30.0,
                zoom=5.0,
                time_range="7d",
                layers=["conflicts", "hotspots", "military"],
            ),
            "korea_peninsula": self.build_monitor_url(
                view="asia",
                lat=38.0,
                lon=127.0,
                zoom=6.0,
                time_range="7d",
                layers=["conflicts", "hotspots", "military", "nuclear"],
            ),
        }

        # All WorldMonitor region views
        all_regions = {
            "global": self.build_monitor_url(view="global", time_range="7d", layers=ALL_LAYERS),
            "americas": self.build_monitor_url(view="americas", time_range="7d", layers=ALL_LAYERS),
            "europe": self.build_monitor_url(view="europe", time_range="7d", layers=ALL_LAYERS),
            "middle_east_north_africa": self.build_monitor_url(view="mena", time_range="7d", layers=ALL_LAYERS),
            "asia_pacific": self.build_monitor_url(view="asia", time_range="7d", layers=ALL_LAYERS),
            "africa": self.build_monitor_url(view="africa", time_range="7d", layers=ALL_LAYERS),
            "oceania": self.build_monitor_url(view="oceania", time_range="7d", layers=ALL_LAYERS),
        }

        full_global_url = self.build_monitor_url(view="global", time_range="7d", layers=ALL_LAYERS)

        return {
            "gold_relevant_views": self.get_gold_relevant_views(),
            "crisis_views": crisis_views,
            "all_region_views": all_regions,
            "full_global_url": full_global_url,
            "available_layers": ALL_LAYERS,
            "base_url": self.base_url,
            "crisis_labels": {
                "ukraine_russia": "Ukraine / Russia",
                "israel_gaza": "Israel / Gaza",
                "red_sea_houthi": "Red Sea / Houthi",
                "taiwan_strait": "Taiwan Strait",
                "sudan_africa": "Sudan / Africa",
                "korea_peninsula": "Korea Peninsula",
            },
            "region_labels": {
                "global": "Global",
                "americas": "Americas",
                "europe": "Europe",
                "middle_east_north_africa": "Middle East & N.Africa",
                "asia_pacific": "Asia Pacific",
                "africa": "Africa",
                "oceania": "Oceania",
            },
        }


class WorldMonitorAPIClient:
    """
    Direct API client for World Monitor data.

    World Monitor exposes modular REST APIs under /api/ for each data layer:
    - /api/acled.js - Armed Conflict Location & Event Data
    - /api/country-intel.js - Country-level risk, sanctions, market status
    - /api/firms-fires.js - NASA FIRMS satellite fire detection
    - /api/opensky.js - Military aircraft tracking
    - /api/theater-posture.js - Military force posture by region
    - /api/gdelt-doc.js - Global news intelligence
    - /api/cloudflare-outages.js - Internet outage monitoring

    Reference: https://github.com/koala73/worldmonitor/tree/main/api

    For self-hosting:
    1. Clone: git clone https://github.com/koala73/worldmonitor.git
    2. Install: npm install
    3. Run: npm run dev (or deploy to a Node.js host)
    4. Set self_hosted_url in config
    """

    # World Monitor REST API endpoints.
    # Base: https://worldmonitor.app  (no key required for web access)
    # Reference: https://worldmonitor.app/docs/api-reference
    API_ENDPOINTS = {
        "conflicts": "/api/conflict/v1/list-acled-events",
        "ucdp": "/api/conflict/v1/list-ucdp-events",
        "risk_scores": "/api/intelligence/v1/get-risk-scores",
        "outages": "/api/infrastructure/v1/list-internet-outages",
        "ddos": "/api/infrastructure/v1/list-internet-ddos-attacks",
        "cable_health": "/api/infrastructure/v1/get-cable-health",
        "disease_outbreaks": "/api/health/v1/list-disease-outbreaks",
        "cyber_threats": "/api/cyber/v1/list-cyber-threats",
    }

    # Layer weights for gold trading (higher = more gold-relevant)
    GOLD_LAYER_WEIGHTS = {
        "conflicts": 1.0,
        "country_intel": 0.9,
        "theater": 0.8,
        "fires": 0.4,
        "news": 0.7,
        "outages": 0.5,
        "earthquakes": 0.3,
        "weather": 0.3,
        "pipelines": 0.6,
        "cables": 0.4,
        "nuclear": 0.7,
        "flights": 0.5,
    }

    def __init__(self, config: dict | None = None):
        """
        Initialize World Monitor API client.

        Args:
            config: Configuration dictionary with:
                - base_url: API base URL (default: https://worldmonitor.app)
                - self_hosted_url: URL for self-hosted instance
                - api_key: Optional API key for rate limiting bypass
                - timeout: Request timeout in seconds (default: 30)
                - enabled_layers: List of layers to fetch
                - custom_weights: Custom layer weights for gold impact
        """
        self.config = config or {}

        # Use self-hosted URL if provided, otherwise use public instance
        self.base_url = self.config.get("self_hosted_url", self.config.get("base_url", "https://worldmonitor.app"))

        self.timeout = self.config.get("timeout", 30)

        # Configurable layers
        self.enabled_layers = self.config.get("enabled_layers", ["conflicts", "country_intel", "news", "outages"])

        # Custom layer weights
        self.layer_weights = {**self.GOLD_LAYER_WEIGHTS}
        if "custom_weights" in self.config:
            self.layer_weights.update(self.config["custom_weights"])

        # Cache for API responses
        self._cache: dict[str, Any] = {}
        self._cache_timestamps: dict[str, datetime] = {}
        self.cache_ttl = self.config.get("cache_ttl", 300)  # 5 minutes

        logger.info("WorldMonitorAPIClient initialized with base_url: %s", self.base_url)

    async def _make_request(self, endpoint: str, params: dict | None = None) -> dict | None:
        """
        Make an async API request to World Monitor via aiohttp.

        Args:
            endpoint: API endpoint path
            params: Query parameters

        Returns:
            JSON response or None if failed
        """
        url = f"{self.base_url}{endpoint}"
        # No API key required — World Monitor's public web API is open.
        # The WORLDMONITOR_API_KEY is only used by the desktop app's
        # cloud-fallback gate and is not applicable for server-side requests.
        headers = {"Accept": "application/json", "User-Agent": "HOPEFX-AI-Trading/1.0"}

        try:
            timeout = aiohttp.ClientTimeout(total=self.timeout)
            async with (
                aiohttp.ClientSession(headers=headers, timeout=timeout) as session,
                session.get(url, params=params) as response,
            ):
                response.raise_for_status()
                return await response.json(content_type=None)
        except aiohttp.ClientError as e:
            logger.warning("World Monitor API request failed: %s - %s", endpoint, e)
            return None
        except (json.JSONDecodeError, ValueError) as e:
            logger.warning("World Monitor API response not JSON: %s - %s", endpoint, e)
            return None

    async def _get_cached_or_fetch(self, layer: str, params: dict | None = None) -> dict | None:
        """Get data from cache or fetch from API (async)."""
        cache_key = f"{layer}:{json.dumps(params or {}, sort_keys=True)}"

        # Check cache
        if cache_key in self._cache:
            cache_time = self._cache_timestamps.get(cache_key)
            if cache_time:
                age = (datetime.now(UTC) - cache_time).total_seconds()
                if age < self.cache_ttl:
                    return self._cache[cache_key]

        # Fetch from API
        endpoint = self.API_ENDPOINTS.get(layer)
        if not endpoint:
            logger.warning("Unknown layer: %s", layer)
            return None

        data = await self._make_request(endpoint, params)

        if data:
            self._cache[cache_key] = data
            self._cache_timestamps[cache_key] = datetime.now(UTC)

        return data

    async def get_conflicts(self, region: str | None = None) -> list[dict]:
        """
        Get active conflict events from ACLED.

        Args:
            region: Filter by region (e.g., 'Middle East', 'Europe')

        Returns:
            List of conflict events
        """
        params = {}
        if region:
            params["region"] = region

        data = await self._get_cached_or_fetch("conflicts", params)

        if data and isinstance(data, dict):
            return data.get("events", data.get("data", []))
        return []

    async def get_country_intel(self, country: str | None = None) -> dict:
        """Get country-level intelligence including risk scores and sanctions."""
        params = {}
        if country:
            params["country"] = country
        data = await self._get_cached_or_fetch("country_intel", params)
        return data or {}

    async def get_military_theater(self, theater: str | None = None) -> dict:
        """Get military force posture by theater."""
        params = {}
        if theater:
            params["theater"] = theater
        data = await self._get_cached_or_fetch("theater", params)
        return data or {}

    async def get_news_intel(self, topic: str | None = None, hours: int = 24) -> list[dict]:
        """Get global news intelligence from GDELT."""
        params: dict = {"hours": hours}
        if topic:
            params["topic"] = topic
        data = await self._get_cached_or_fetch("news", params)
        if data and isinstance(data, dict):
            return data.get("articles", data.get("news", []))
        return []

    async def get_outages(self) -> list[dict]:
        """Get current internet/infrastructure outages."""
        data = await self._get_cached_or_fetch("outages")
        if data and isinstance(data, dict):
            return data.get("outages", [])
        return []

    async def get_satellite_fires(self, region: str | None = None) -> list[dict]:
        """Get satellite fire detections from NASA FIRMS."""
        params = {}
        if region:
            params["region"] = region
        data = await self._get_cached_or_fetch("fires", params)
        if data and isinstance(data, dict):
            return data.get("fires", [])
        return []

    async def get_military_flights(self, region: str | None = None) -> list[dict]:
        """Get military flight tracking data from OpenSky."""
        params = {}
        if region:
            params["region"] = region
        data = await self._get_cached_or_fetch("flights", params)
        if data and isinstance(data, dict):
            return data.get("flights", data.get("aircraft", []))
        return []

    async def get_all_layers(self) -> dict[str, Any]:
        """Fetch data from all enabled layers concurrently."""
        tasks = {
            layer: self._get_cached_or_fetch(layer) for layer in self.enabled_layers if layer in self.API_ENDPOINTS
        }
        results_list = await asyncio.gather(*tasks.values(), return_exceptions=True)
        results: dict[str, Any] = {}
        for layer, result in zip(tasks.keys(), results_list, strict=True):
            if isinstance(result, Exception):
                logger.debug("WorldMonitorAPIClient layer=%s error: %s", layer, result)
            elif result:
                results[layer] = result
        return results

    async def calculate_gold_risk_score(self) -> dict[str, Any]:
        """Calculate gold-relevant risk score from all layers.

        When no layer answered, nothing was measured: the outlook is "unknown" with no score and the reason,
        never "bearish" (a score of 0 from no data read as a calm, gold-bearish world).
        """
        all_data = await self.get_all_layers()
        if not all_data:
            return {
                "global_risk_score": None,
                "gold_outlook": GoldImpact.UNKNOWN.value,
                "layer_scores": {},
                "data_available": False,
                "unavailable_reason": "no World Monitor layer returned data",
                "timestamp": datetime.now(UTC).isoformat(),
            }

        total_score = 0.0
        total_weight = 0.0
        layer_scores = {}

        for layer, data in all_data.items():
            weight = self.layer_weights.get(layer, 0.5)
            if isinstance(data, dict):
                event_count = len(data.get("events", data.get("data", [])))  # type: ignore[arg-type]
            elif isinstance(data, list):
                event_count = len(data)
            else:
                event_count = 0

            layer_score = min(100, event_count * 10)
            layer_scores[layer] = {
                "score": layer_score,
                "weight": weight,
                "event_count": event_count,
            }
            total_score += layer_score * weight
            total_weight += weight

        final_score = total_score / total_weight if total_weight > 0 else 0

        if final_score >= _RISK_HIGH:
            outlook = GoldImpact.STRONGLY_BULLISH
        elif final_score >= _RISK_MEDIUM:
            outlook = GoldImpact.BULLISH
        elif final_score >= _RISK_LOW:
            outlook = GoldImpact.NEUTRAL
        else:
            outlook = GoldImpact.BEARISH

        return {
            "global_risk_score": round(final_score, 1),
            "gold_outlook": outlook.value,
            "layer_scores": layer_scores,
            "data_available": True,
            "unavailable_reason": None,
            "timestamp": datetime.now(UTC).isoformat(),
        }

    def clear_cache(self):
        """Clear the API response cache."""
        self._cache.clear()
        self._cache_timestamps.clear()
        logger.info("World Monitor API cache cleared")


class WorldMonitorSelfHostConfig:
    """
    Configuration helper for self-hosting World Monitor.

    World Monitor can be self-hosted for:
    - Full control over data and privacy
    - Custom API rate limits
    - Extended data retention
    - Custom integrations

    Requirements:
    - Node.js 18+
    - Any Node.js hosting provider (for local dev or deployment)
    - Optional: Redis for caching (Upstash recommended)
    - Optional: API keys for external services

    Docker deployment is also supported.
    """

    # Required environment variables for self-hosting
    ENV_TEMPLATE = {
        # AI/LLM Services (optional but recommended)
        "GROQ_API_KEY": "Your Groq API key for AI summarization",  # pragma: allowlist secret
        # Caching (optional)
        "UPSTASH_REDIS_REST_URL": "Redis URL for cross-user caching",
        "UPSTASH_REDIS_REST_TOKEN": "Redis auth token",  # nosec B105 - env var description, not a credential
        # Flight tracking (optional)
        "OPENSKY_USERNAME": "OpenSky Network username",
        "OPENSKY_PASSWORD": "OpenSky Network password",  # nosec B105 - env var description, not a credential  # pragma: allowlist secret
        # Ship tracking (optional)
        "VESSELFINDER_API_KEY": "VesselFinder API key",  # pragma: allowlist secret
        # Satellite fire detection (optional)
        "NASA_FIRMS_API_KEY": "NASA FIRMS API key",  # pragma: allowlist secret
    }

    # Docker compose template
    DOCKER_COMPOSE_TEMPLATE = """
version: '3.8'
services:
  worldmonitor:
    image: node:18-alpine
    working_dir: /app
    ports:
      - "5173:5173"
    environment:
      - NODE_ENV=production
      # Add your API keys here
      - GROQ_API_KEY=${GROQ_API_KEY:-}
      - NASA_FIRMS_API_KEY=${NASA_FIRMS_API_KEY:-}
    volumes:
      - ./worldmonitor:/app
    command: sh -c "npm install && npm run dev"

  # Optional: Redis cache
  redis:
    image: redis:alpine
    ports:
      - "6379:6379"
"""

    @staticmethod
    def generate_setup_script() -> str:
        """Generate bash setup script for self-hosting."""
        return """#!/bin/bash
# World Monitor Self-Hosting Setup Script
# For HOPEFX AI Trading Integration

set -e

echo "=== World Monitor Self-Hosting Setup ==="

# Clone repository
if [ ! -d "worldmonitor" ]; then
    echo "Cloning World Monitor..."
    git clone https://github.com/koala73/worldmonitor.git
    cd worldmonitor
else
    echo "Updating World Monitor..."
    cd worldmonitor
    git pull
fi

# Install dependencies
echo "Installing dependencies..."
npm install

# Create .env.local if not exists
if [ ! -f ".env.local" ]; then
    echo "Creating .env.local template..."
    cat > .env.local << 'EOF'
# World Monitor Configuration
# See: https://github.com/koala73/worldmonitor/blob/main/docs/DOCUMENTATION.md

# AI Summarization (Groq - free tier available)
GROQ_API_KEY=

# Caching (Upstash Redis - free tier available)
UPSTASH_REDIS_REST_URL=
UPSTASH_REDIS_REST_TOKEN=

# Flight tracking (OpenSky - free registration)
OPENSKY_USERNAME=
OPENSKY_PASSWORD=

# Satellite fires (NASA FIRMS - free API key)
NASA_FIRMS_API_KEY=
EOF
    echo "Please edit .env.local with your API keys"
fi

echo ""
echo "=== Setup Complete ==="
echo "To start World Monitor:"
echo "  cd worldmonitor && npm run dev"
echo ""
echo "Dashboard will be available at: http://localhost:5173"
echo "API endpoints at: http://localhost:5173/api/"
"""

    @staticmethod
    def generate_hopefx_config(self_hosted_url: str = "http://localhost:5173") -> dict:
        """
        Generate HOPEFX configuration for self-hosted World Monitor.

        Args:
            self_hosted_url: URL of self-hosted instance

        Returns:
            Configuration dictionary for GeopoliticalRiskProvider
        """
        return {
            "self_hosted_url": self_hosted_url,
            "timeout": 30,
            "cache_ttl": 300,
            "enabled_layers": [
                "conflicts",
                "country_intel",
                "theater",
                "news",
                "outages",
            ],
            "custom_weights": {
                # Customize layer weights for your trading strategy
                "conflicts": 1.0,  # Military conflicts - highest gold impact
                "theater": 0.9,  # Military posture
                "news": 0.8,  # News intelligence
                "country_intel": 0.7,  # Country risk/sanctions
                "outages": 0.5,  # Infrastructure issues
            },
        }


class CustomDataLayerConfig:
    """
    Configure custom data layers for your specific trading needs.

    This allows you to:
    1. Enable/disable specific data layers
    2. Customize weighting for gold trading
    3. Add custom filters and regions
    4. Set alert thresholds
    """

    # Default layer configurations
    LAYER_CONFIGS = {
        "conflicts": {
            "enabled": True,
            "weight": 1.0,
            "gold_correlation": "strong_positive",
            "description": "Active armed conflicts from ACLED",
            "alert_threshold": 5,  # Alert if >5 new events
        },
        "sanctions": {
            "enabled": True,
            "weight": 0.9,
            "gold_correlation": "positive",
            "description": "Economic sanctions and trade restrictions",
            "alert_threshold": 3,
        },
        "military": {
            "enabled": True,
            "weight": 0.8,
            "gold_correlation": "strong_positive",
            "description": "Military activity, bases, flights, vessels",
            "alert_threshold": 10,
        },
        "hotspots": {
            "enabled": True,
            "weight": 0.7,
            "gold_correlation": "positive",
            "description": "Intelligence hotspots with news correlation",
            "alert_threshold": 5,
        },
        "natural": {
            "enabled": True,
            "weight": 0.5,
            "gold_correlation": "moderate_positive",
            "description": "Natural disasters, earthquakes, fires",
            "alert_threshold": 10,
        },
        "outages": {
            "enabled": True,
            "weight": 0.5,
            "gold_correlation": "moderate_positive",
            "description": "Internet and infrastructure outages",
            "alert_threshold": 5,
        },
        "weather": {
            "enabled": False,
            "weight": 0.3,
            "gold_correlation": "weak_positive",
            "description": "Severe weather alerts",
            "alert_threshold": 20,
        },
        "nuclear": {
            "enabled": True,
            "weight": 0.8,
            "gold_correlation": "strong_positive",
            "description": "Nuclear facilities and radiation monitoring",
            "alert_threshold": 1,
        },
        "pipelines": {
            "enabled": True,
            "weight": 0.6,
            "gold_correlation": "positive",
            "description": "Oil and gas infrastructure",
            "alert_threshold": 3,
        },
        "protests": {
            "enabled": False,
            "weight": 0.4,
            "gold_correlation": "moderate_positive",
            "description": "Social unrest and protests",
            "alert_threshold": 20,
        },
    }

    def __init__(self, config: dict | None = None):
        """
        Initialize custom layer configuration.

        Args:
            config: Override default configurations
        """
        # Deep copy: a shallow copy shared the per-layer dicts with the class table, so one instance's
        # changes leaked into every later instance (and the gold factory damped weights again on each call).
        self.layers = copy.deepcopy(self.LAYER_CONFIGS)

        if config:
            for layer, settings in config.items():
                if layer in self.layers:
                    self.layers[layer].update(settings)
                else:
                    self.layers[layer] = dict(settings)

    def get_enabled_layers(self) -> list[str]:
        """Get list of enabled layer names."""
        return [name for name, cfg in self.layers.items() if cfg.get("enabled", False)]

    def get_layer_weights(self) -> dict[str, float]:
        """Get weight dictionary for enabled layers."""
        return {name: cfg["weight"] for name, cfg in self.layers.items() if cfg.get("enabled", False)}  # type: ignore[misc]

    def enable_layer(self, layer: str, weight: float | None = None):
        """Enable a data layer."""
        if layer in self.layers:
            self.layers[layer]["enabled"] = True
            if weight is not None:
                self.layers[layer]["weight"] = weight
        else:
            self.layers[layer] = {
                "enabled": True,
                "weight": weight or 0.5,
            }

    def disable_layer(self, layer: str):
        """Disable a data layer."""
        if layer in self.layers:
            self.layers[layer]["enabled"] = False

    def set_weight(self, layer: str, weight: float):
        """Set layer weight for gold impact calculation."""
        if layer in self.layers:
            self.layers[layer]["weight"] = max(0.0, min(1.0, weight))

    def set_alert_threshold(self, layer: str, threshold: int):
        """Set alert threshold for a layer."""
        if layer in self.layers:
            self.layers[layer]["alert_threshold"] = threshold

    def get_gold_optimized_config(self) -> dict:
        """
        Get configuration optimized for gold (XAU/USD) trading.

        Returns:
            Layer configuration prioritizing gold-correlated events
        """
        gold_config = {}

        # Enable layers with strong gold correlation
        for name, cfg in self.layers.items():
            correlation = cfg.get("gold_correlation", "unknown")

            if correlation in ["strong_positive", "positive"]:
                gold_config[name] = {**cfg, "enabled": True}
            elif correlation == "moderate_positive":
                gold_config[name] = {
                    **cfg,
                    "enabled": True,
                    "weight": cfg["weight"] * 0.7,  # type: ignore[operator]  # Reduce weight
                }
            else:
                gold_config[name] = {**cfg, "enabled": False}

        return gold_config

    def to_provider_config(self) -> dict:
        """Convert to GeopoliticalRiskProvider configuration format."""
        return {
            "data_layers": self.get_enabled_layers(),
            "custom_weights": self.get_layer_weights(),
        }


# Global provider instance
_geopolitical_provider = None
_api_client = None


def get_geopolitical_provider(
    config: dict | None = None,
) -> GeopoliticalRiskProvider:
    """Get or create global geopolitical risk provider"""
    global _geopolitical_provider
    if _geopolitical_provider is None:
        _geopolitical_provider = GeopoliticalRiskProvider(config)
    return _geopolitical_provider


def get_api_client(config: dict | None = None) -> WorldMonitorAPIClient:
    """
    Get or create global World Monitor API client.

    Args:
        config: API client configuration

    Returns:
        WorldMonitorAPIClient instance
    """
    global _api_client
    if _api_client is None:
        _api_client = WorldMonitorAPIClient(config)
    return _api_client


async def get_gold_geopolitical_signal() -> dict[str, Any]:
    """
    Async convenience function to get geopolitical-based gold trading signal.

    Returns:
        Trading signal dictionary
    """
    provider = get_geopolitical_provider()
    return await provider.get_gold_trading_signal()


async def get_gold_signal_from_api(config: dict | None = None) -> dict[str, Any]:
    """
    Get gold trading signal using direct World Monitor API (async).

    This uses the live API endpoints instead of sample data.

    Args:
        config: API client configuration

    Returns:
        Trading signal with real-time data
    """
    client = get_api_client(config)
    return await client.calculate_gold_risk_score()


def create_self_hosted_setup() -> str:
    """
    Generate setup script for self-hosting World Monitor.

    Returns:
        Bash script content
    """
    return WorldMonitorSelfHostConfig.generate_setup_script()


def get_custom_layer_config(gold_optimized: bool = True, custom_layers: dict | None = None) -> CustomDataLayerConfig:
    """
    Get custom data layer configuration.

    Args:
        gold_optimized: Use gold-optimized defaults
        custom_layers: Custom layer overrides

    Returns:
        CustomDataLayerConfig instance
    """
    config = CustomDataLayerConfig(custom_layers)

    if gold_optimized:
        gold_cfg = config.get_gold_optimized_config()
        return CustomDataLayerConfig(gold_cfg)

    return config
