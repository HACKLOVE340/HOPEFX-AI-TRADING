# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
News Integration Module for HOPEFX AI Trading Platform

This module provides news data collection, sentiment analysis, and market impact prediction
to enhance trading decisions with fundamental analysis.

Components:
- News Providers: NewsAPI, Alpha Vantage, RSS feeds
- Sentiment Analysis: TextBlob, VADER, custom financial sentiment
- Impact Prediction: News-to-price correlation, event scoring
- Economic Calendar: Major economic events tracking
- Geopolitical Risk: World Monitor integration for conflict/sanctions/risk intelligence
  - Direct API access to World Monitor endpoints
  - Self-hosting support for custom deployments
  - Customizable data layers for trading strategies
- REST API Router: FastAPI endpoints for all news/geopolitical intelligence

Author: HOPEFX Development Team
Version: 1.2.0
"""

import logging
from datetime import timezone
from typing import TYPE_CHECKING

UTC = timezone.utc

if TYPE_CHECKING:
    from fastapi import APIRouter

from .economic_calendar import EconomicCalendar, EconomicEvent, EventImportance
from .geopolitical_risk import (
    CountryRisk,
    CustomDataLayerConfig,
    GeopoliticalEvent,
    GeopoliticalEventType,
    GeopoliticalRiskAssessment,
    # Core Classes
    GeopoliticalRiskProvider,
    GoldImpact,
    RiskSeverity,
    WorldMonitorAPIClient,
    # World Monitor Integration
    WorldMonitorIntegration,
    WorldMonitorSelfHostConfig,
    create_self_hosted_setup,
    get_api_client,
    get_custom_layer_config,
    # Convenience Functions
    get_geopolitical_provider,
    get_gold_geopolitical_signal,
    get_gold_signal_from_api,
)
from .impact_predictor import ImpactLevel, ImpactPredictor, MarketImpact
from .providers import (
    AlphaVantageNewsProvider,
    MultiSourceAggregator,
    NewsAPIProvider,
    NewsProvider,
    RSSFeedProvider,
)
from .sentiment import FinancialSentimentAnalyzer, SentimentAnalyzer, SentimentScore

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Singleton risk provider (lazy-initialised)
# ---------------------------------------------------------------------------
_risk_provider: GeopoliticalRiskProvider | None = None


def _get_risk_provider() -> GeopoliticalRiskProvider:
    """Return the module-level GeopoliticalRiskProvider singleton.

    Delegates to get_geopolitical_provider() so all callers share one instance
    and _all_sources_warned fires only once per process.
    """
    return get_geopolitical_provider()


# ---------------------------------------------------------------------------
# Sentiment result normalisation
# ---------------------------------------------------------------------------


def _normalise_sentiment(result: object) -> tuple[float, str]:
    """Read ``(polarity, label)`` out of whatever the analyzer returned.

    ``SentimentAnalyzer.analyze_batch`` returns a :class:`SentimentScore`, which
    carries ``polarity`` and a :class:`SentimentLabel` enum. Anything newer or
    third-party may return a different shape — a dataclass with ``score``, a
    plain float, a mapping — and the endpoint used to reach straight for
    ``result.polarity`` inside the same ``try`` that produces the
    "install textblob or vaderSentiment" fallback. A shape mismatch therefore
    reported a *missing dependency* to an operator who had one, and answered
    neutral: a wrong diagnosis attached to a wrong answer.

    Normalising here keeps that fallback for what it says — no engine at all —
    and gives every other shape a truthful result. A bare number has no label,
    so one is derived from its sign; nothing invents a magnitude it was not
    given.
    """

    def _field(obj: object, *names: str) -> object:
        if isinstance(obj, dict):
            for name in names:
                if obj.get(name) is not None:
                    return obj[name]
            return None
        for name in names:
            value = getattr(obj, name, None)
            if value is not None:
                return value
        return None

    polarity = _field(result, "polarity", "score", "compound_score")
    if polarity is None and isinstance(result, (int, float)) and not isinstance(result, bool):
        polarity = float(result)
    if polarity is None:
        raise TypeError(f"cannot read a sentiment score from {type(result).__name__}")
    polarity = float(polarity)  # type: ignore[arg-type]

    label = _field(result, "label", "sentiment")
    if label is not None:
        # `SentimentLabel.POSITIVE` and a plain string both end up as text.
        label = getattr(label, "value", label)
        return polarity, str(label).lower()
    if polarity > 0:
        return polarity, "bullish"
    if polarity < 0:
        return polarity, "bearish"
    return polarity, "neutral"


# ---------------------------------------------------------------------------
# FastAPI Router factory
# ---------------------------------------------------------------------------


def create_news_router() -> "APIRouter | None":
    """
    Build and return a FastAPI APIRouter with news, sentiment, and
    geopolitical intelligence endpoints.

    Register in app.py startup::

        from news import create_news_router
        app.include_router(create_news_router())

    Endpoints
    ---------
    GET  /api/news/geopolitical/signal        — Gold trading signal from geopolitical events
    GET  /api/news/geopolitical/events        — Current geopolitical events list
    GET  /api/news/geopolitical/assessment    — Full risk assessment report
    GET  /api/news/geopolitical/world-monitor — World Monitor integration URLs
    GET  /api/news/economic/upcoming          — Upcoming high-impact economic events
    GET  /api/news/sentiment/{symbol}         — Market sentiment for a symbol
    """
    try:
        from fastapi import APIRouter, HTTPException, Query
    except ImportError:
        logger.warning("FastAPI not available; news router not created.")
        return None

    news_router = APIRouter(prefix="/api/news", tags=["News & Geopolitical Intelligence"])

    # ── Geopolitical endpoints ──────────────────────────────────────────────

    @news_router.get("/geopolitical/signal")
    async def get_gold_signal():
        """
        Return a gold trading signal derived from live geopolitical intelligence.

        Uses the GeopoliticalRiskProvider (World Monitor layer + internal risk model).
        Falls back gracefully when no live data source is configured.

        The ``direction`` field is always returned in uppercase: BUY, SELL, or HOLD.
        """
        try:
            provider = _get_risk_provider()
            signal = await provider.get_gold_trading_signal()
            # Normalize direction to uppercase for consistent API contract
            if "direction" in signal and isinstance(signal["direction"], str):
                signal = dict(signal)
                signal["direction"] = signal["direction"].upper()
            return signal
        except Exception as exc:
            logger.error("Geopolitical signal error: %s", exc)
            raise HTTPException(status_code=500, detail="Geopolitical signal unavailable — check server logs") from None

    @news_router.get("/geopolitical/events")
    async def get_geopolitical_events(force_refresh: bool = Query(False)):
        """
        Return current geopolitical events tracked by the risk provider.

        Pass ``force_refresh=true`` to bypass the TTL cache and fetch fresh data.

        **Cache behaviour**: The provider caches events for a configurable TTL
        (default 5 minutes). When ``force_refresh=true`` the cache is ignored and
        a fresh fetch is performed. If the underlying data source is unavailable
        the provider returns an empty list rather than raising an error.
        """
        try:
            provider = _get_risk_provider()
            events = await provider.get_current_events(force_refresh=force_refresh)
            return {
                "events": [e.to_dict() for e in events],
                "count": len(events),
            }
        except Exception as exc:
            logger.error("Geopolitical events error: %s", exc)
            raise HTTPException(status_code=500, detail="Events unavailable — check server logs") from None

    @news_router.get("/geopolitical/assessment")
    async def get_risk_assessment():
        """
        Return a full GeopoliticalRiskAssessment including global risk score,
        gold outlook, high-risk regions, country risks, and trading recommendations.
        """
        try:
            provider = _get_risk_provider()
            assessment = await provider.get_risk_assessment()
            return assessment.to_dict()
        except Exception as exc:
            logger.error("Risk assessment error: %s", exc)
            raise HTTPException(status_code=500, detail="Assessment unavailable — check server logs") from None

    @news_router.get("/geopolitical/world-monitor")
    async def get_world_monitor_urls():
        """
        Return full WorldMonitor dashboard URL suite — gold-relevant regions, crisis hotspots,
        all regions, available layers, and a full global deep-link.

        These deep-links open specific intelligence views on https://worldmonitor.app/
        """
        try:
            wm = WorldMonitorIntegration()
            return wm.get_enhanced_views()
        except Exception as exc:
            logger.error("World Monitor URLs error: %s", exc)
            raise HTTPException(
                status_code=500, detail="World Monitor integration unavailable — check server logs"
            ) from None

    # ── Economic calendar endpoint ─────────────────────────────────────────

    @news_router.get("/economic/upcoming")
    async def get_upcoming_events(hours_ahead: int = Query(24, ge=1, le=168)):
        """
        Return upcoming high-impact economic events within the next N hours (1-168).

        Defaults to 24 hours. Only CRITICAL and HIGH importance events are returned.
        """
        try:
            from datetime import datetime, timedelta

            calendar = EconomicCalendar()
            now = datetime.now(UTC)
            cutoff = now + timedelta(hours=hours_ahead)
            events = calendar.get_upcoming_events()
            upcoming = []
            for evt in events:
                try:
                    evt_time = evt.scheduled_time
                    if evt_time.tzinfo is None:
                        evt_time = evt_time.replace(tzinfo=UTC)
                    if now <= evt_time <= cutoff:
                        upcoming.append(
                            {
                                "title": evt.title,
                                "time": evt_time.isoformat(),
                                "country": evt.country,
                                "importance": evt.importance.value
                                if hasattr(evt.importance, "value")
                                else str(evt.importance),
                                "forecast": evt.forecast,
                                "previous": evt.previous,
                            }
                        )
                except Exception as _exc:
                    logger.debug("Suppressed exception: %s", _exc)
            return {
                "events": upcoming,
                "count": len(upcoming),
                "hours_ahead": hours_ahead,
            }
        except Exception as exc:
            logger.error("Economic calendar error: %s", exc)
            raise HTTPException(status_code=500, detail="Economic calendar unavailable — check server logs") from None

    # ── Sentiment endpoint ──────────────────────────────────────────────────

    @news_router.get("/sentiment/{symbol}")
    async def get_symbol_sentiment(symbol: str):
        """
        Return aggregated news sentiment for a trading symbol (e.g. XAUUSD, BTCUSD).

        The sentiment score ranges from -1.0 (very bearish) to +1.0 (very bullish).
        Returns neutral (0.0) when no recent news is found.
        """
        try:
            analyzer = FinancialSentimentAnalyzer()
            # Map common symbol names to search terms
            search_terms = {
                "XAUUSD": ["gold", "XAU", "XAUUSD"],
                "BTCUSD": ["bitcoin", "BTC", "crypto"],
                "EURUSD": ["euro", "EUR", "EURUSD"],
                "GBPUSD": ["pound", "GBP", "sterling"],
                "USDJPY": ["yen", "JPY", "Japan"],
            }
            terms = search_terms.get(symbol.upper(), [symbol.upper()])
            polarity, label = _normalise_sentiment(analyzer.analyze_batch(terms))
            return {
                "symbol": symbol.upper(),
                "sentiment_score": polarity,
                "label": label,
            }
        except Exception as exc:
            logger.warning(
                "Sentiment analysis unavailable for %s: %s — returning neutral fallback",
                symbol,
                exc,
            )
            return {
                "symbol": symbol.upper(),
                "sentiment_score": 0.0,
                "label": "neutral",
                "note": ("Sentiment engine unavailable; install textblob or vaderSentiment for live scores."),
            }

    # ── /api/news/latest — recent news articles ───────────────────────────────
    @news_router.get("/latest")
    async def get_latest_news(
        symbol: str = Query("XAU_USD"),
        limit: int = Query(20, ge=1, le=100),
    ):
        """Return the most recent news articles for a symbol."""
        try:
            provider = _get_risk_provider()
            articles = []
            if hasattr(provider, "get_recent_news"):
                articles = provider.get_recent_news(symbol=symbol, limit=limit)
            elif hasattr(provider, "news_aggregator") and provider.news_aggregator:
                articles = provider.news_aggregator.get_latest(symbol=symbol, limit=limit)
            return {
                "symbol": symbol.upper(),
                "articles": articles,
                "total": len(articles),
            }
        except Exception as exc:
            logger.debug("news/latest error: %s", exc)
            return {"symbol": symbol.upper(), "articles": [], "total": 0}

    # ── /api/news/sentiment — aggregate sentiment (no symbol path param) ──────
    @news_router.get("/sentiment")
    async def get_aggregate_sentiment(symbol: str = Query("XAU_USD")):
        """Return aggregate market sentiment for a symbol (query-param variant)."""
        try:
            provider = _get_risk_provider()
            if hasattr(provider, "get_sentiment"):
                result = provider.get_sentiment(symbol)
                return result
        except Exception as exc:
            logger.debug("news/sentiment error: %s", exc)
        return {
            "symbol": symbol.upper(),
            "sentiment_score": 0.0,
            "label": "neutral",
        }

    return news_router


__all__ = [
    "AlphaVantageNewsProvider",
    "CountryRisk",
    "CustomDataLayerConfig",
    # Economic Calendar
    "EconomicCalendar",
    "EconomicEvent",
    "EventImportance",
    "FinancialSentimentAnalyzer",
    "GeopoliticalEvent",
    "GeopoliticalEventType",
    "GeopoliticalRiskAssessment",
    # Geopolitical Risk (World Monitor Integration)
    "GeopoliticalRiskProvider",
    "GoldImpact",
    "ImpactLevel",
    # Impact Prediction
    "ImpactPredictor",
    "MarketImpact",
    "MultiSourceAggregator",
    "NewsAPIProvider",
    # Providers
    "NewsProvider",
    "RSSFeedProvider",
    "RiskSeverity",
    # Sentiment
    "SentimentAnalyzer",
    "SentimentScore",
    "WorldMonitorAPIClient",
    "WorldMonitorIntegration",
    "WorldMonitorSelfHostConfig",
    # Router factory
    "create_news_router",
    "create_self_hosted_setup",
    "get_api_client",
    "get_custom_layer_config",
    "get_geopolitical_provider",
    "get_gold_geopolitical_signal",
    "get_gold_signal_from_api",
]

# Module metadata
__version__ = "1.2.0"
__author__ = "HOPEFX Development Team"
