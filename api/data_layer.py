# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
api/data_layer.py
==================
REST endpoints for the data layer orchestrator.

Architecture rule (non-negotiable):
  ALL data is fetched through MarketDataOrchestrator — the single entry point.
  No endpoint may import directly from data_layer sub-modules (feeds/, quality/,
  microstructure/, sentiment/, calendar/, cache/, lineage/).

Routes
------
GET  /api/data-layer/health          — full orchestrator health snapshot
GET  /api/data-layer/tick            — latest validated XAU/USD tick
GET  /api/data-layer/sentiment       — current news sentiment signal
GET  /api/data-layer/macro           — current macro features + calendar
GET  /api/data-layer/microstructure  — current microstructure snapshot
GET  /api/data-layer/quality         — data quality report
GET  /api/data-layer/lineage         — recent lineage records (audit trail)
GET  /api/data-layer/feeds           — per-feed health and configuration status
GET  /api/data-layer/ml-features     — complete ML feature set
"""

from __future__ import annotations

import importlib
import logging
from datetime import datetime, timezone

UTC = timezone.utc
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from api.auth import TokenPayload, get_current_user

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/data-layer", tags=["Data Layer"])


def _get_orchestrator() -> Any:
    """Return the MarketDataOrchestrator singleton — the ONLY data entry point."""
    try:
        from data_layer.orchestrator import orchestrator

        return orchestrator
    except Exception as exc:
        logger.error("Data layer unavailable: %s", exc)
        raise HTTPException(status_code=503, detail="Data layer unavailable — check server logs") from None


@router.get("/health")
async def data_layer_health(user: TokenPayload = Depends(get_current_user)) -> dict[str, Any]:
    """Full orchestrator health snapshot."""
    orch = _get_orchestrator()
    return orch.health()


def _tick_diagnosis(symbol: str) -> dict[str, Any]:
    """Why this symbol has no tick — a reason, not a shrug.

    "available: false" with "Live feed not started" is the same body for four
    different situations: no provider configured, a provider configured but not
    yet polled, a provider answering and the tick being rejected as stale, and a
    feed that is not running at all. An operator who has just added an API key
    needs to tell those apart from the response, because three of the four mean
    "wait or fix the key" and one means "the feed never started".
    """
    compact = symbol.replace("/", "").replace("_", "").upper()
    diagnosis: dict[str, Any] = {
        "symbol": compact,
        "reason_code": "feed_not_started",
        "reason": "the tick feed is not running for this symbol",
        "sources": [],
        "last_tick_age_s": None,
        "hint": None,
    }
    try:
        from data_feed.multi_source_feed import get_feed_status

        status = get_feed_status()
        entry = (status.get("symbols") or {}).get(compact) or {}
        sources = entry.get("serviceable_sources") or []
        diagnosis["sources"] = sources
        diagnosis["feed_running"] = bool(status.get("running"))
        if entry.get("last_update"):
            diagnosis["last_tick_age_s"] = entry.get("age_s")
            if diagnosis["last_tick_age_s"] is None:
                try:
                    stamp = datetime.fromisoformat(str(entry["last_update"]))
                    if stamp.tzinfo is None:
                        stamp = stamp.replace(tzinfo=UTC)
                    diagnosis["last_tick_age_s"] = round((datetime.now(UTC) - stamp).total_seconds(), 1)
                except (TypeError, ValueError) as exc:
                    logger.debug("tick diagnosis: unparseable last_update %r: %s", entry.get("last_update"), exc)
        if not status.get("running"):
            diagnosis["reason"] = (
                "the multi-symbol feed is not running — it starts with the orchestrator "
                "(POST /api/data-layer/health will show multi_source_feed.running)"
            )
        elif not sources:
            diagnosis["reason_code"] = "no_source_configured"
            diagnosis["reason"] = (
                "no provider can price this symbol: set TWELVE_API_KEY or ALPHA_VANTAGE_KEY, "
                "or give the symbol a ticker in config/multi_source_feed.yaml"
            )
            diagnosis["hint"] = "TWELVE_API_KEY / ALPHA_VANTAGE_KEY"
        elif entry.get("last_update") is None:
            diagnosis["reason_code"] = "configured_but_silent"
            diagnosis["reason"] = (
                f"{', '.join(sources)} can price this symbol but has not returned a tick yet — "
                "the first poll is in flight, or the provider is rejecting the request"
            )
        elif entry.get("fresh") is False:
            diagnosis["reason_code"] = "stale"
            diagnosis["reason"] = (
                f"the last tick is {diagnosis['last_tick_age_s'] or 0:.0f}s old, past the "
                f"{status.get('max_stale_seconds')}s staleness threshold — the provider "
                "answered earlier and is not answering now"
            )
        else:
            diagnosis["reason_code"] = "available_but_unreadable"
            diagnosis["reason"] = "the feed holds a fresh tick that this endpoint could not read"
    except Exception as exc:  # the diagnosis must never be the failure
        diagnosis["reason"] = f"feed status unavailable: {type(exc).__name__}"
    return diagnosis


@router.get("/tick")
async def get_latest_tick(
    symbol: str = Query("XAU_USD"), user: TokenPayload = Depends(get_current_user)
) -> dict[str, Any]:
    """Latest validated consensus tick.

    Returns the most recent tick from the live feed when available.
    When no live feed is running (e.g. dev environment without API keys),
    returns a 200 with ``available: false`` rather than a 503 so callers
    can distinguish "feed not started" from "service down".
    """
    orch = _get_orchestrator()
    tick = orch.get_latest_tick(symbol)
    if tick is None:
        # Try to get a price from yfinance as a fallback for dev environments.
        #
        # XAU_USD/XAUUSD are deliberately excluded: Yahoo has no spot gold
        # ticker (delisted, verified 2026-07-26), and GC=F is gold FUTURES —
        # a different instrument with a real, varying basis to spot. Every
        # field below ("source", "quality", "confidence") describes
        # freshness/reliability, none discloses an instrument swap, so
        # substituting GC=F here would silently mislabel a futures price as
        # this platform's primary spot symbol. CLAUDE.md: "Do not put a
        # yfinance ticker back" — refuse instead, matching the chart
        # endpoint's existing 503 behaviour for the same instrument.
        fallback_price: float | None = None
        if symbol not in ("XAU_USD", "XAUUSD"):
            try:
                _yf = importlib.import_module("yfinance")

                _ticker = _yf.Ticker(symbol)
                _info = _ticker.fast_info
                fallback_price = float(_info.last_price) if hasattr(_info, "last_price") and _info.last_price else None
            except Exception:  # nosec B110  # noqa: S110
                pass

        if fallback_price is not None:
            return {
                "symbol": symbol,
                "timestamp": datetime.now(UTC).isoformat(),
                "bid": round(fallback_price - 0.10, 5),
                "ask": round(fallback_price + 0.10, 5),
                "mid": fallback_price,
                "spread": 0.20,
                "source": "yfinance_fallback",
                "quality": "low",
                "confidence": 0.5,
                "lineage_id": None,
                "available": True,
                "note": "Live feed not started — using yfinance fallback price",
            }
        note = "Live feed not started. Start the orchestrator or configure GOLDAPI_KEY."
        if symbol in ("XAU_USD", "XAUUSD"):
            note += (
                " Yahoo Finance has no spot XAU/USD ticker (GC=F is gold futures, "
                "not spot), so no yfinance fallback is used for gold."
            )
        from data_layer.orchestrator import get_display_quote
        from core.app_state import app_state

        quote = get_display_quote(
            symbol, price_engine=getattr(app_state, "price_engine", None), broker=getattr(app_state, "broker", None)
        )
        if quote and quote.market_live:
            return {**quote.to_dict(), "timestamp": datetime.fromtimestamp(quote.timestamp, UTC).isoformat()}
        return {
            "symbol": symbol,
            "available": False,
            "market_live": False,
            "note": note,
            "diagnosis": _tick_diagnosis(symbol),
            "timestamp": datetime.now(UTC).isoformat(),
            "paper_quote": quote.to_dict() if quote else None,
        }
    return {
        "symbol": tick.symbol,
        "timestamp": tick.timestamp.isoformat(),
        "bid": tick.bid,
        "ask": tick.ask,
        "mid": tick.mid,
        "spread": tick.spread,
        "source": tick.source.value,
        "quality": tick.quality.value,
        "confidence": tick.confidence,
        "lineage_id": tick.lineage_id,
        "available": True,
    }


@router.get("/sentiment")
async def get_sentiment(user: TokenPayload = Depends(get_current_user)) -> dict[str, Any]:
    """Current news sentiment signal for gold — via orchestrator."""
    orch = _get_orchestrator()
    try:
        features = orch.get_ml_features()
        sentiment_features = {k: v for k, v in features.items() if k.startswith("news_")}
        health = orch.health()
        sentiment_health = health.get("sentiment", {})

        recent_articles: list[dict[str, Any]] = []
        try:
            articles = orch._sentiment.get_recent_articles(hours=1.0, min_relevance=0.1)
            recent_articles = [
                {
                    "headline": a.headline[:120],
                    "source": a.source.value,
                    "published_at": a.published_at.isoformat(),
                    "sentiment_score": a.sentiment_score,
                    "sentiment_label": a.sentiment_label,
                    "gold_relevance": a.gold_relevance,
                    "impact_score": a.impact_score,
                }
                for a in articles[:10]
            ]
        except Exception as exc:
            logger.debug("data_layer API: recent articles error: %s", exc)

        return {
            "signal": sentiment_features,
            "health": sentiment_health,
            "recent_articles": recent_articles,
        }
    except Exception as exc:
        logger.error("Data layer endpoint error: %s", exc)
        raise HTTPException(status_code=503, detail="Data unavailable — check server logs") from None


@router.get("/macro")
async def get_macro(user: TokenPayload = Depends(get_current_user)) -> dict[str, Any]:
    """Current macro features and economic calendar — via orchestrator."""
    orch = _get_orchestrator()
    try:
        features = orch.get_ml_features()
        cal_features = {k: v for k, v in features.items() if k.startswith("macro_")}
        macro_impact = orch.get_macro_impact_score()
        is_blackout = orch.is_blackout_window()

        upcoming: list[dict[str, Any]] = []
        try:
            events = orch._calendar.get_upcoming_events(hours_ahead=24)
            upcoming = [
                {
                    "name": e.name,
                    "country": e.country,
                    "scheduled_at": e.scheduled_at.isoformat(),
                    "impact": e.impact.value,
                    "gold_impact_score": e.gold_impact_score,
                    "forecast": e.forecast,
                    "actual": e.actual,
                    "surprise_pct": e.surprise_pct,
                }
                for e in events
            ]
        except Exception as exc:
            logger.debug("data_layer API: upcoming events error: %s", exc)

        macro_snapshot: dict[str, Any] = {}
        try:
            macro_snapshot = orch._macro_bridge.snapshot()
        except Exception as exc:
            logger.debug("data_layer API: macro snapshot error: %s", exc)

        return {
            "calendar_features": cal_features,
            "macro_impact_score": macro_impact,
            "is_blackout": is_blackout,
            "upcoming_events": upcoming,
            "fred_snapshot": macro_snapshot,
        }
    except Exception as exc:
        logger.error("Data layer endpoint error: %s", exc)
        raise HTTPException(status_code=503, detail="Data unavailable — check server logs") from None


@router.get("/microstructure")
async def get_microstructure(
    symbol: str = Query("XAU_USD"), user: TokenPayload = Depends(get_current_user)
) -> dict[str, Any]:
    """Current microstructure snapshot — via orchestrator."""
    orch = _get_orchestrator()
    try:
        features = orch.get_ml_features()
        micro_features = {k: v for k, v in features.items() if k.startswith("micro_")}

        snap = orch._micro.get_snapshot()
        snapshot_dict: dict[str, Any] | None = None
        if snap is not None:
            snapshot_dict = {
                "timestamp": snap.timestamp.isoformat(),
                "bid": snap.bid,
                "ask": snap.ask,
                "spread": snap.spread,
                "spread_pct": snap.spread_pct,
                "volume_delta": snap.volume_delta,
                "cumulative_delta": snap.cumulative_delta,
                "buy_pressure": snap.buy_pressure,
                "sell_pressure": snap.sell_pressure,
                "order_flow_imbalance": snap.order_flow_imbalance,
                "trade_pressure": snap.trade_pressure,
                "vwap": snap.vwap,
                "tick_count": snap.tick_count,
            }

        return {
            "symbol": symbol,
            "snapshot": snapshot_dict,
            "features": micro_features,
        }
    except Exception as exc:
        logger.error("Data layer endpoint error: %s", exc)
        raise HTTPException(status_code=503, detail="Data unavailable — check server logs") from None


@router.get("/quality")
async def get_quality_report(
    symbol: str = Query("XAU_USD"), user: TokenPayload = Depends(get_current_user)
) -> dict[str, Any]:
    """Data quality report — via orchestrator."""
    orch = _get_orchestrator()
    try:
        report = orch.get_quality_report(symbol)
        if report is None:
            return {
                "symbol": symbol,
                "message": "No quality data yet — feed not started or no ticks received",
            }
        return {
            "timestamp": report.timestamp.isoformat(),
            "symbol": report.symbol,
            "ticks_received": report.ticks_received,
            "ticks_accepted": report.ticks_accepted,
            "ticks_rejected": report.ticks_rejected,
            "stale_count": report.stale_count,
            "jump_count": report.jump_count,
            "anomaly_count": report.anomaly_count,
            "active_sources": report.active_sources,
            "primary_source": report.primary_source,
            "consensus_price": report.consensus_price,
            "price_spread_across_sources": report.price_spread_across_sources,
            "source_health": orch._dqe.get_source_health(),
        }
    except Exception as exc:
        logger.error("Data layer endpoint error: %s", exc)
        raise HTTPException(status_code=503, detail="Data unavailable — check server logs") from None


@router.get("/lineage")
async def get_lineage(
    record_type: str | None = Query(None),
    symbol: str | None = Query("XAU_USD"),
    limit: int = Query(50, ge=1, le=500),
    user: TokenPayload = Depends(get_current_user),
) -> dict[str, Any]:
    """Recent lineage records (immutable audit trail) — via orchestrator."""
    orch = _get_orchestrator()
    try:
        records = orch._lineage.query(
            record_type=record_type,
            symbol=symbol,
            limit=limit,
        )
        stats = orch._lineage.stats()
        return {"records": records, "stats": stats}
    except Exception as exc:
        logger.error("Data layer endpoint error: %s", exc)
        raise HTTPException(status_code=503, detail="Data unavailable — check server logs") from None


@router.get("/feeds")
async def get_feed_health(user: TokenPayload = Depends(get_current_user)) -> dict[str, Any]:
    """Per-feed health and configuration status — via orchestrator."""
    orch = _get_orchestrator()
    try:
        health = orch.health()
        # health() key is "gold_feed" (not "gold_feeds")
        from data_feed.multi_source_feed import provider_configuration

        return {
            "gold_feed": health.get("gold_feed", {}),
            "multi_source_feed": health.get("multi_source_feed", {}),
            "provider_configuration": provider_configuration()["providers"],
            "news_feeds": health.get("sentiment", {}).get("feed_health", {}),
            "macro_bridge": health.get("macro", {}),
            "cache_stats": health.get("redis", {}),
            "dqe_health": health.get("dqe", {}),
        }
    except Exception as exc:
        logger.error("Data layer endpoint error: %s", exc)
        raise HTTPException(status_code=503, detail="Data unavailable — check server logs") from None


@router.get("/tick-bars")
async def get_tick_bar_status(user: TokenPayload = Depends(get_current_user)) -> dict[str, Any]:
    """Whether intraday bars are being aggregated, and for how long.

    The chart needs this to distinguish three states that all render as an empty
    pane: (a) no intraday source is configured, so minutes will never appear;
    (b) a source is configured and the collector is accumulating, so minutes will
    appear but not yet; (c) bars exist. Only (a) is worth acting on, and only this
    endpoint can tell them apart.

    `accumulating_for_seconds` is the honest number: intraday history starts at
    process start because there is nothing to backfill from.
    """
    try:
        from data_layer import get_tick_bar_collector

        return {"available": True, **get_tick_bar_collector().status()}
    except Exception as exc:  # noqa: BLE001
        logger.error("tick-bar status error: %s", exc)
        return {
            "available": False,
            "reason": "the tick-bar collector could not be read",
            "note": "Intraday bars are unavailable; the chart will show bundled exports.",
        }


@router.get("/history-coverage")
async def get_history_coverage(user: TokenPayload = Depends(get_current_user)) -> dict[str, Any]:
    """Which bundled OHLCV history exists, per symbol and timeframe.

    The chart's menu should be the data's menu. Without this a deployment offers
    every symbol in the feed config and every timeframe in the picker, and the
    honest answer for half of them is a 503 — which reads as "the platform is
    broken" rather than "this deployment has no export for that pair".

    Reads the directory only: no file is decompressed, so this is cheap enough to
    call on page load. Bar counts and `as_of` come from the bars themselves when a
    chart asks for them.
    """
    try:
        from ml.approved_exports import APPROVED_DIR

        base = APPROVED_DIR
        coverage: dict[str, list[str]] = {}
        if base.is_dir():
            for path in sorted(base.glob("*_*.csv.gz")):
                stem = path.name[: -len(".csv.gz")]
                symbol, _, timeframe = stem.rpartition("_")
                if symbol and timeframe:
                    coverage.setdefault(symbol, []).append(timeframe)
        for symbol in coverage:
            coverage[symbol] = sorted(coverage[symbol])
        # Chart vocabulary, so a caller does not have to know that H1 means 1h.
        servable = {
            "1h": "H1",
            "4h": "H4",
            "1d": "D1",
            "1w": "W1",
            "1M": "MN1",
        }
        chart_timeframes = sorted(
            tf for tf, export in servable.items() if any(export in tfs for tfs in coverage.values())
        )
        return {
            "directory": str(base),
            "symbols": coverage,
            "symbol_count": len(coverage),
            "chart_timeframes": chart_timeframes,
            "minutes_available": False,
            "note": (
                "These are the bundled exports: history up to the export date, not live bars. "
                "Anything finer than hourly has no export in this deployment."
            ),
        }
    except Exception as exc:
        logger.error("Data layer endpoint error: %s", exc)
        raise HTTPException(status_code=503, detail="History coverage unavailable — check server logs") from None


@router.get("/provider-configuration")
async def get_provider_configuration(user: TokenPayload = Depends(get_current_user)) -> dict[str, Any]:
    """Read-only diagnostics under existing authentication; no credential values."""
    from data_feed.multi_source_feed import provider_configuration
    from data_layer.orchestrator import get_display_quote
    from core.app_state import app_state

    result = provider_configuration()
    quote = get_display_quote(
        "XAUUSD", price_engine=getattr(app_state, "price_engine", None), broker=getattr(app_state, "broker", None)
    )
    result["gold_quote"] = quote.to_dict() if quote else {"available": False}
    return result


@router.get("/feed-status")
async def get_feed_status(user: TokenPayload = Depends(get_current_user)) -> dict[str, Any]:
    """Whether the price feed can be believed right now, and what is held.

    One number every surface can agree on. The frontend audit found 59 of 62
    data-wired pages showing no staleness signal at all, so a price that had
    stopped updating looked identical to one that was current; this is the
    source of truth those pages should read.

    Distinguishes three states rather than a boolean, because they call for
    different behaviour:

      healthy  — a recent tick and at least one live provider
      degraded — the last tick is older than the staleness threshold, or its
                 timestamp is in the future (clock skew); still serving, but
                 nothing here should be called live
      outage   — no provider is answering, OR no tick has ever arrived. A fresh
                 cached tick with every provider dead is an outage that has not
                 surfaced yet, and reporting it as healthy is how an operator
                 learns about an outage from a customer.

    `age_s` is null when no tick has ever been seen — never 0.0, which would
    read as perfectly fresh.

    `deferred` reports work that arrived while the feed was down. It is held
    for re-decision, never replayed: an intent formed against a pre-outage
    price is not valid after it.
    """
    try:
        # Via the public surface, not `data_layer.outage` directly — the three
        # sanctioned names are orchestrator/tick_store/feeds.* (CLAUDE.md, and
        # scripts/ci/gate_g_import_discipline.py, which caught the original).
        from data_layer.orchestrator import get_feed_outage_status

        status = get_feed_outage_status()
    except Exception as exc:
        # A status endpoint that 200s with an optimistic body when it cannot
        # read the real state is worse than one that fails: the caller would
        # believe the feed is fine on exactly the evidence that something is
        # not.
        logger.error("Feed status unavailable: %s", exc, exc_info=True)
        raise HTTPException(status_code=503, detail="Feed status unavailable — check server logs") from None

    # Feed provenance: when the engine is running on its simulated feed, the
    # prices are model-generated — the UI must badge them as SIMULATED rather
    # than live, the same honesty rule the tick rows and engine status follow.
    try:
        from core.app_state import app_state

        pe = getattr(app_state, "price_engine", None)
        if pe is None or not hasattr(pe, "get_status"):
            # The badge is the point of this block: `simulated_feed_active` absent and
            # `simulated_feed_active: false` render as the same "live" price in the UI, and a
            # model-generated price presented as live is the market-data gate (G5) failing
            # quietly. Absence is therefore replaced by an explicit unknown.
            status["simulated_feed_active"] = None
            status["price_feed_mode"] = "unknown"
            status["price_source"] = "unverified"
            status["market_live"] = None
            status["provenance_unavailable_reason"] = (
                "price_engine_unavailable" if pe is None else "price_engine_has_no_get_status"
            )
        else:
            eng = pe.get_status()
            simulated = bool(eng.get("simulated_active"))
            status["simulated_feed_active"] = simulated
            status["price_feed_mode"] = eng.get("feed_mode")
            from data_layer.orchestrator import get_display_quote

            quote = get_display_quote("XAUUSD", price_engine=pe, broker=getattr(app_state, "broker", None))
            status["price_source"] = quote.source if quote else "none"
            status["market_live"] = bool(quote and quote.market_live)
            status["paper_reference_active"] = bool(quote and quote.paper_only)
            status["quote"] = quote.to_dict() if quote else {"available": False}
            status["last_real_tick_age_s"] = eng.get("last_real_tick_age_s")
            status["last_sim_tick_age_s"] = eng.get("last_sim_tick_age_s")
    except Exception as exc:
        logger.debug("feed-status provenance enrichment failed: %s", exc)
    from data_feed.multi_source_feed import provider_configuration

    status["provider_configuration"] = provider_configuration()["providers"]
    return status


@router.get("/ml-features")
async def get_ml_features(
    symbol: str = Query("XAU_USD"), user: TokenPayload = Depends(get_current_user)
) -> dict[str, Any]:
    """Complete ML feature set from all data layer components — via orchestrator."""
    orch = _get_orchestrator()
    try:
        features = orch.get_ml_features()
        return {
            "symbol": symbol,
            "features": features,
            "count": len(features),
            "timestamp": datetime.now(UTC).isoformat(),
        }
    except Exception as exc:
        logger.error("Data layer endpoint error: %s", exc)
        raise HTTPException(status_code=503, detail="Data unavailable — check server logs") from None
