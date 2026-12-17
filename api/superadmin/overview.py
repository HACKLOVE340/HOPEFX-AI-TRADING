# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""SuperAdmin overview sub-router."""

import asyncio
import importlib
import json as _json
import math
import logging
import pathlib
from datetime import timedelta
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends

from api.auth import TokenPayload

from ._shared import _get_config_store, _require_superadmin, _utcnow

logger = logging.getLogger(__name__)

router = APIRouter()

# ── Overview ──────────────────────────────────────────────────────────────────


def _live_kill_switch_active() -> bool | None:
    """The kill switch every order path consults: True / False, or None if unreadable.

    Status pages used to report a persisted copy (or a config-store string), which
    missed every activation that did not come through the superadmin route.
    """
    try:
        from kill_switch import get_kill_switch

        value = get_kill_switch().is_active()
    except Exception as exc:  # unreadable is unknown, never "off"
        logger.error("kill switch state unreadable for status: %s", type(exc).__name__)
        return None
    return value if isinstance(value, bool) else None


_DB_REASON = "the platform database did not answer this query"
_UNMEASURED_REASONS: dict[str, str] = {
    "total_users": _DB_REASON,
    "active_users_24h": _DB_REASON,
    "new_users_7d": _DB_REASON,
    "total_trades_today": _DB_REASON,
    "open_positions": _DB_REASON,
    "signals_generated_today": _DB_REASON,
    "active_sessions": _DB_REASON,
    "revenue_mtd": "neither the wallet ledger nor revenue analytics answered",
    "db_connections": "pg_stat_activity is not readable on this database",
    "error_rate_pct": "the request-timing record is unavailable",
    "avg_response_ms": "the request-timing record is unavailable",
    "redis_memory_mb": "the Redis client did not answer INFO",
    "cpu_pct": "host resource counters are unavailable",
    "memory_pct": "host resource counters are unavailable",
    "ml_model_accuracy": "no model evaluation record was found",
    "uptime_pct": "nothing on this deployment measures uptime",
}


@router.get("/overview")
async def get_overview(user: TokenPayload = Depends(_require_superadmin)) -> dict[str, Any]:
    """Platform-wide health snapshot — all KPI fields populated from real data."""
    now = _utcnow()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    mtd_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    overview: dict[str, Any] = {
        "total_users": None,
        "active_users_24h": None,
        "new_users_7d": None,
        "total_trades_today": None,
        "open_positions": None,
        "revenue_mtd": None,
        "revenue_currency": "USD",
        "system_health": "unknown",
        "uptime_pct": None,
        "active_sessions": None,
        "ml_model_accuracy": None,
        "signals_generated_today": None,
        "engine_status": "unknown",
        "kill_switch_active": None,
        "maintenance_mode": None,
        "db_connections": None,
        "redis_memory_mb": None,
        "cpu_pct": None,
        "memory_pct": None,
        "error_rate_pct": None,
        "avg_response_ms": None,
    }

    # ── DB queries: users, trades, signals, sessions, connections ─────────────
    # Run all blocking DB work in a thread so it never blocks the asyncio event
    # loop (which also serves the live WebSocket, feeds and every other request).
    # On a busy host, sync DB queries on the loop were a robustness gap that made
    # the whole superadmin section slow/time out.
    def _db_snapshot() -> dict[str, Any]:
        out: dict[str, Any] = {}
        try:
            from database.connection import SessionLocal
            from database.models import Signal, Trade, WalletTransaction
            from database.user_models import User, UserSession
            from sqlalchemy import func, text

            db = SessionLocal()
            try:
                out["total_users"] = db.query(User).count()
                out["active_users_24h"] = db.query(User).filter(User.last_login_at >= now - timedelta(hours=24)).count()
                out["new_users_7d"] = db.query(User).filter(User.created_at >= now - timedelta(days=7)).count()
                out["total_trades_today"] = db.query(Trade).filter(Trade.entry_time >= today_start).count()
                out["open_positions"] = db.query(Trade).filter(Trade.is_open == True).count()
                out["signals_generated_today"] = db.query(Signal).filter(Signal.generated_at >= today_start).count()
                out["active_sessions"] = (
                    db.query(UserSession).filter(UserSession.is_revoked == False, UserSession.expires_at > now).count()
                )
                try:
                    rev_row = (
                        db.query(func.sum(WalletTransaction.amount))  # pylint: disable=not-callable
                        .filter(
                            WalletTransaction.created_at >= mtd_start,
                            WalletTransaction.transaction_type.in_(
                                ["deposit", "subscription", "fee_credit", "commission"]
                            ),
                            WalletTransaction.status == "completed",
                        )
                        .scalar()
                    )
                    out["revenue_mtd"] = round(float(rev_row or 0.0), 2)
                except Exception as exc:
                    logger.warning("overview: revenue_mtd wallet query: %s", exc)
                try:
                    row = db.execute(text("SELECT count(*) FROM pg_stat_activity WHERE state = 'active'")).scalar()
                    out["db_connections"] = int(row or 0)
                except Exception:  # nosec B110  # noqa: S110
                    pass
            finally:
                db.close()
        except Exception as exc:
            logger.warning("overview: DB unavailable: %s", exc)
        return out

    import asyncio as _asyncio

    try:
        overview.update(await _asyncio.to_thread(_db_snapshot))
    except Exception as exc:
        logger.warning("overview: DB snapshot failed: %s", exc)

    # ── Revenue MTD fallback: monetization analytics ──────────────────────────
    if overview["revenue_mtd"] is None:
        try:
            from monetization.analytics import TimePeriod, revenue_analytics

            revenue_metrics = revenue_analytics.get_revenue_by_period(
                TimePeriod.MONTHLY,
                start_date=mtd_start,
                end_date=now,
            )
            revenue_total = sum((metric.amount for metric in revenue_metrics), Decimal("0.00"))
            overview["revenue_mtd"] = round(float(revenue_total), 2)
        except Exception as exc:
            logger.debug("overview: revenue_analytics unavailable: %s", exc)

    # ── ML model accuracy ─────────────────────────────────────────────────────
    # 1. Redis key written by the inference engine on each evaluation cycle.
    # 2. Evaluation JSON files written by the training pipeline.
    try:
        from cache.redis_client import get_sync_redis_client

        rc = get_sync_redis_client()
        if rc:
            raw = rc.get("ml:model:accuracy")
            if raw:
                overview["ml_model_accuracy"] = round(float(_json.loads(raw)), 4)
    except Exception as exc:
        logger.debug("overview: ml accuracy redis: %s", exc)

    if overview["ml_model_accuracy"] is None:
        try:
            ml_base = pathlib.Path(__file__).parent.parent.parent / "ml"
            for p in [
                ml_base / "saved_models" / "advanced_oos_meta.json",
                ml_base / "evaluation_results.json",
                ml_base / "saved_models" / "metrics.json",
            ]:
                if p.exists():
                    data = _json.loads(await asyncio.to_thread(p.read_text))
                    raw_accuracy = next(
                        (
                            data[key]
                            for key in ("accuracy", "oos_accuracy", "test_accuracy")
                            if data.get(key) is not None
                        ),
                        None,
                    )
                    if raw_accuracy is not None:
                        accuracy = float(raw_accuracy)
                        if math.isfinite(accuracy):
                            overview["ml_model_accuracy"] = round(accuracy, 4)
                            break
        except Exception as exc:
            logger.debug("overview: ml accuracy file: %s", exc)

    # ── Error rate + avg response time ────────────────────────────────────────
    # Written by the request-timing middleware into Redis key "metrics:request_stats".
    try:
        from cache.redis_client import get_sync_redis_client

        rc = get_sync_redis_client()
        if rc:
            raw = rc.get("metrics:request_stats")
            if raw:
                stats = _json.loads(raw)
                if stats.get("error_rate_pct") is not None:
                    overview["error_rate_pct"] = round(float(stats["error_rate_pct"]), 3)
                if stats.get("avg_response_ms") is not None:
                    overview["avg_response_ms"] = int(stats["avg_response_ms"])
    except Exception as exc:
        logger.debug("overview: request_stats redis: %s", exc)

    # ── Kill switch: the live switch (item 9). The config-store copy was read
    # with bool(), and the toggle stores "1"/"0", so bool("0") showed a
    # cleared switch as active.
    overview["kill_switch_active"] = _live_kill_switch_active()

    # ── Maintenance from config store ─────────────────────────────────────────
    try:
        cs = _get_config_store()
        if cs:
            mm = cs.get("maintenance_mode")
            if mm is not None:
                overview["maintenance_mode"] = bool(mm)
    except Exception:
        logger.debug("Suppressed exception (no detail) in %s", __name__)

    # ── Engine status ─────────────────────────────────────────────────────────
    try:
        from api.admin import app_state

        if app_state and hasattr(app_state, "engine"):
            eng = app_state.engine
            # _running is the authoritative live flag on HopeFXEngine
            running = getattr(eng, "_running", None)
            if running is not None:
                overview["engine_status"] = "running" if running else "stopped"
            # Use _get_status() for live open_positions
            if callable(getattr(eng, "_get_status", None)):
                try:
                    snap = eng._get_status()
                    live_pos = int(snap.get("open_positions", 0))
                    if live_pos > 0:
                        overview["open_positions"] = live_pos
                except Exception:
                    logger.debug("overview: _get_status() failed", exc_info=False)
            else:
                live_pos = len(getattr(eng, "positions", {}))
                if live_pos > 0:
                    overview["open_positions"] = live_pos
    except Exception:
        logger.debug("Suppressed exception (no detail) in %s", __name__)

    # ── Redis memory ──────────────────────────────────────────────────────────
    try:
        from cache.redis_client import get_sync_redis_client

        rc = get_sync_redis_client()
        if rc:
            info = rc.info("memory")
            overview["redis_memory_mb"] = round(info.get("used_memory", 0) / 1_048_576, 1)
    except Exception:
        logger.debug("Suppressed exception (no detail) in %s", __name__)

    # ── System resources ──────────────────────────────────────────────────────
    try:
        import asyncio as _asyncio

        psutil = importlib.import_module("psutil")

        def _read_sys() -> tuple[float, float]:
            return psutil.cpu_percent(interval=0.1), psutil.virtual_memory().percent

        _loop = _asyncio.get_running_loop()
        _cpu, _mem = await _loop.run_in_executor(None, _read_sys)
        overview["cpu_pct"] = round(_cpu, 1)
        overview["memory_pct"] = round(_mem, 1)
    except Exception:
        logger.debug("Suppressed exception (no detail) in %s", __name__)

    # ── Name every figure no source answered for, with the reason (F-225) ─────
    # `None` is not zero; the overview screen shows `—` and this reason under it.
    overview["unmeasured"] = {
        field: reason for field, reason in _UNMEASURED_REASONS.items() if overview.get(field) is None
    }

    # ── Derive system_health only from measured signals ───────────────────────
    # Missing metrics stay unknown instead of becoming a healthy 0%. An active
    # kill switch or maintenance mode is deliberate and therefore degraded, not
    # critical; critical is reserved for a measured severe error rate.
    error_rate = overview["error_rate_pct"]
    cpu_pct = overview["cpu_pct"]
    memory_pct = overview["memory_pct"]
    if isinstance(error_rate, (int, float)) and error_rate > 10:
        overview["system_health"] = "critical"
    elif (
        overview["kill_switch_active"] is True
        or overview["maintenance_mode"] is True
        or (isinstance(cpu_pct, (int, float)) and cpu_pct > 85)
        or (isinstance(memory_pct, (int, float)) and memory_pct > 85)
        or (isinstance(error_rate, (int, float)) and error_rate > 2)
    ):
        overview["system_health"] = "degraded"

    return overview
