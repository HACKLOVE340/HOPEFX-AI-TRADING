# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""SuperAdmin infrastructure sub-router — /infra/* endpoints only.

All other sections (compliance, risk, brokers, whitelabel, GDPR, nuclear,
alerting, rate-limiting, reporting, security-infra, system-health) are
handled by their dedicated sub-routers mounted in __init__.py.
This file retains only the unique /infra/* routes to avoid duplicate
route registration.
"""

import asyncio
import logging
import time
from typing import Any

from fastapi import APIRouter, Depends

from api.auth import TokenPayload

from ._shared import (
    _require_superadmin,
    _utcnow,
)
from api.error_details import safe_error

logger = logging.getLogger(__name__)

router = APIRouter()

# ── Infrastructure health / cache / db / queues ───────────────────────────────


def _get_cpu_pct() -> float:
    try:
        import psutil

        return round(psutil.cpu_percent(interval=0.1), 1)
    except Exception:
        return 0.0


def _get_mem_pct() -> float:
    try:
        import psutil

        return round(psutil.virtual_memory().percent, 1)
    except Exception:
        return 0.0


_BROKER_PROBE_TIMEOUT_S = 5.0


async def _probe_broker() -> dict[str, Any]:
    """Report whether the live broker actually answers.

    Two bugs lived in the four lines this replaces.

    It imported ``get_broker`` from ``brokers.factory``, which has never
    defined that name — the module's only public symbol is ``BrokerFactory``.
    Every request raised ``ImportError`` into the handler's ``except``, so this
    page reported the broker as ``error`` regardless of the broker's state.
    ``BrokerFactory`` would have been wrong even spelled correctly: it
    *constructs* a broker, and viewing a health page must not open a second
    connection. The live broker is the one ``app_state`` holds, which is also
    what ``health_check_service._check_broker`` reads.

    It then decided health with ``if broker:``. A broker whose connection
    dropped is still a truthy object, so once the import was fixed this would
    have reported ``ok`` for a broker that could not fill an order. Ask it for
    the account instead, and say what came back. ``call_broker`` handles both
    the async adapters and the sync ones.
    """
    t0 = time.perf_counter()

    def _elapsed() -> float:
        return round((time.perf_counter() - t0) * 1000, 2)

    try:
        from core.app_state import app_state

        broker = getattr(app_state, "broker", None)
        if broker is None:
            # Paper and backtest deployments legitimately run without one.
            # That is a known state, not a fault, and must not read as red.
            return {"status": "unavailable", "latency_ms": 0, "detail": "no broker configured"}

        from execution.broker_call import call_broker

        info = await asyncio.wait_for(call_broker(broker.get_account_info), timeout=_BROKER_PROBE_TIMEOUT_S)
        balance = getattr(info, "balance", None)
        if balance is None and isinstance(info, dict):
            balance = info.get("balance")
        return {
            "status": "ok",
            "latency_ms": _elapsed(),
            "detail": f"balance={balance}" if balance is not None else "account info OK",
        }
    except TimeoutError:
        return {
            "status": "error",
            "latency_ms": _elapsed(),
            "detail": f"broker did not answer within {_BROKER_PROBE_TIMEOUT_S}s",
        }
    except Exception as exc:
        return {"status": "error", "latency_ms": _elapsed(), "detail": safe_error(exc)}


@router.get("/infra/health")
async def get_infra_health(user: TokenPayload = Depends(_require_superadmin)) -> dict:
    results: dict[str, Any] = {}

    # ── Database ──────────────────────────────────────────────────────────────
    t0 = time.perf_counter()
    try:
        from database.connection import SessionLocal
        from sqlalchemy import text as _sa_text

        db = SessionLocal()
        try:
            db.execute(_sa_text("SELECT 1"))
        finally:
            db.close()
        results["database"] = {"status": "ok", "latency_ms": round((time.perf_counter() - t0) * 1000, 2)}
    except Exception as exc:
        results["database"] = {
            "status": "error",
            "detail": safe_error(exc),
            "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
        }

    # ── Redis ─────────────────────────────────────────────────────────────────
    t0 = time.perf_counter()
    try:
        from cache.redis_client import get_sync_redis_client

        rc = get_sync_redis_client()
        if rc:
            rc.ping()
            results["redis"] = {"status": "ok", "latency_ms": round((time.perf_counter() - t0) * 1000, 2)}
        else:
            results["redis"] = {"status": "unavailable", "latency_ms": 0}
    except Exception as exc:
        results["redis"] = {
            "status": "error",
            "detail": safe_error(exc),
            "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
        }

    # ── Broker ────────────────────────────────────────────────────────────────
    results["broker"] = await _probe_broker()

    overall = "ok" if all(v.get("status") == "ok" for v in results.values()) else "degraded"
    return {
        "overall": overall,
        "components": results,
        "checked_at": _utcnow(),
        "cpu_pct": _get_cpu_pct(),
        "mem_pct": _get_mem_pct(),
    }


@router.get("/infra/cache")
async def get_cache_stats(user: TokenPayload = Depends(_require_superadmin)) -> dict:
    try:
        from cache.redis_client import get_sync_redis_client, get_connection_mode

        rc = get_sync_redis_client()
        if rc is None:
            return {"available": False, "mode": "none"}
        mode = get_connection_mode()

        # `INFO` used to be wrapped in contextlib.suppress, leaving `info = {}`. Every figure below
        # was then computed from an empty mapping and returned as a real-looking 0 — a connected
        # cache with no keys, no memory and a 0.0% hit rate (F-225). A cache we can reach but cannot
        # describe has unknown figures, not zero ones.
        info: dict[str, Any] = {}
        info_error: str | None = None
        try:
            info = rc.info()
        except Exception as exc:
            info_error = safe_error(exc)

        if info_error is not None:
            reasons = dict.fromkeys(
                (
                    "hit_rate_pct",
                    "total_keys",
                    "memory_used_mb",
                    "evictions",
                    "connected_clients",
                    "ops_per_sec",
                    "uptime_seconds",
                ),
                f"the cache answered PING but INFO failed: {info_error}",
            )
            return {
                "available": True,
                "mode": mode,
                "hit_rate_pct": None,
                "total_keys": None,
                "memory_used_mb": None,
                "evictions": None,
                "connected_clients": None,
                "ops_per_sec": None,
                "uptime_seconds": None,
                "redis_version": None,
                "unmeasured": reasons,
                "error": info_error,
            }

        hits = info.get("keyspace_hits")
        misses = info.get("keyspace_misses")
        # A hit rate needs both counters. One present and one absent is not a 0% hit rate.
        hit_rate = round((hits / max(hits + misses, 1)) * 100, 2) if hits is not None and misses is not None else None
        unmeasured: dict[str, str] = {}
        if hit_rate is None:
            unmeasured["hit_rate_pct"] = "the cache INFO record carried no keyspace hit/miss counters"
        if "used_memory" not in info:
            unmeasured["memory_used_mb"] = "the cache INFO record carried no used_memory figure"
        if not any(k.startswith("db") for k in info):
            unmeasured["total_keys"] = "the cache INFO record listed no database keyspace"
        return {
            "available": True,
            "mode": mode,
            "hit_rate_pct": hit_rate,
            "total_keys": sum(v.get("keys", 0) for k, v in info.items() if k.startswith("db") and isinstance(v, dict))
            if "total_keys" not in unmeasured
            else None,
            "memory_used_mb": round(info["used_memory"] / 1_048_576, 2) if "used_memory" in info else None,
            "evictions": info.get("evicted_keys", 0),
            "connected_clients": info.get("connected_clients", 0),
            "ops_per_sec": info.get("instantaneous_ops_per_sec", 0),
            "uptime_seconds": info.get("uptime_in_seconds", 0),
            "redis_version": info.get("redis_version", "unknown"),
            "unmeasured": unmeasured,
        }
    except Exception as exc:
        return {"available": False, "error": safe_error(exc), "unmeasured": {}}


@router.post("/infra/cache/flush")
async def flush_cache(user: TokenPayload = Depends(_require_superadmin)) -> dict:
    try:
        from cache.redis_client import get_sync_redis_client

        rc = get_sync_redis_client()
        if rc is None:
            return {"ok": False, "detail": "Redis not available"}
        rc.flushdb()
        logger.warning("Cache flushed by superadmin %s", user.sub)
        return {"ok": True, "flushed_at": _utcnow()}
    except Exception as exc:
        return {"ok": False, "detail": safe_error(exc)}


@router.get("/infra/db")
async def get_db_stats(user: TokenPayload = Depends(_require_superadmin)) -> dict:
    """Database counters, with the queries that did not answer named as such.

    Three probes here are PostgreSQL-only. On SQLite they raise, and the handler used to swallow
    each exception with a bare `pass`, leaving `active_connections: 0`, `size_mb: 0.0` and
    `slow_queries: 0` — indistinguishable on the dashboard from a database measured at zero
    (F-225). Each unclaimed figure is now `None` and carries its reason.
    """
    try:
        from database.connection import SessionLocal, engine
        from sqlalchemy import text as _sa_text

        db = SessionLocal()
        try:
            unmeasured: dict[str, str] = {}

            active_conns: int | None = None
            try:
                result = db.execute(_sa_text("SELECT count(*) FROM pg_stat_activity WHERE state = 'active'"))
                active_conns = result.scalar() or 0
            except Exception as exc:
                unmeasured["active_connections"] = (
                    f"pg_stat_activity is unavailable on {engine.dialect.name}: {safe_error(exc)}"
                )

            size_mb: float | None = None
            try:
                result = db.execute(_sa_text("SELECT pg_database_size(current_database()) / 1048576.0"))
                size_mb = round(float(result.scalar() or 0), 2)
            except Exception as exc:
                unmeasured["size_mb"] = f"pg_database_size is unavailable on {engine.dialect.name}: {safe_error(exc)}"

            slow_queries: int | None = None
            try:
                result = db.execute(_sa_text("SELECT count(*) FROM pg_stat_statements WHERE mean_exec_time > 1000"))
                slow_queries = result.scalar() or 0
            except Exception as exc:
                unmeasured["slow_queries"] = (
                    f"pg_stat_statements is unavailable on {engine.dialect.name}: {safe_error(exc)}"
                )

            # These come from the engine's own pool object, not from a probe — they are measured.
            # `pool.size` is an int attribute on this SQLAlchemy, not a method; calling it raised,
            # the outer handler caught that, and `/infra/db` returned its error fallback on every
            # request — which is where the panel's zeros were actually coming from.
            def _pool_attr(name: str) -> int:
                value = getattr(engine.pool, name, None)
                return int(value() if callable(value) else value) if value is not None else 0

            return {
                "active_connections": active_conns,
                "pool_size": _pool_attr("size"),
                "pool_checked_out": _pool_attr("checkedout"),
                "pool_overflow": _pool_attr("overflow"),
                "size_mb": size_mb,
                "slow_queries": slow_queries,
                "dialect": engine.dialect.name,
                "unmeasured": unmeasured,
            }
        finally:
            db.close()
    except Exception as exc:
        return {
            "error": safe_error(exc),
            "active_connections": None,
            "pool_size": None,
            "pool_checked_out": None,
            "pool_overflow": None,
            "size_mb": None,
            "slow_queries": None,
            "dialect": None,
            "unmeasured": {
                "active_connections": "the platform database did not answer at all",
                "pool_size": "the platform database did not answer at all",
                "size_mb": "the platform database did not answer at all",
                "slow_queries": "the platform database did not answer at all",
            },
        }


@router.get("/infra/queues")
async def get_queue_stats(user: TokenPayload = Depends(_require_superadmin)) -> dict:
    """Celery queue depths — only from a cache that answered.

    This handler used to fall back to one fabricated queue (`default`, all depths 0, `workers`
    set to the host's CPU count) whenever Redis was unreachable or the read raised, and the
    dashboard rendered it as a real, idle task queue (F-225). A queue nobody listed does not
    exist; the correct answer is no queues and a stated reason.
    """

    queues: list[dict] = []
    unmeasured: dict[str, str] = {}

    try:
        from cache.redis_client import get_sync_redis_client

        rc = get_sync_redis_client()
        if rc is None:
            unmeasured["queues"] = "the cache is unreachable, so no queue depth was read"
        else:
            queue_names = ["default", "trading", "ml", "notifications", "reports"]
            for qname in queue_names:
                queues.append(
                    {
                        "name": qname,
                        "pending": int(rc.llen(f"celery:{qname}") or 0),
                        "processing": int(rc.llen(f"celery:{qname}:unacked") or 0),
                        "failed": int(rc.llen(f"celery:{qname}:failed") or 0),
                        # The cache lists queue depth; worker registration is not a cache fact.
                        "workers": None,
                    }
                )
            unmeasured["workers"] = "worker registration is not reported by the cache"
    except Exception as exc:
        unmeasured["queues"] = f"the cache read failed: {safe_error(exc)}"

    return {
        "queues": queues,
        "redis_available": bool(queues),
        "total_pending": sum(q["pending"] for q in queues),
        "total_processing": sum(q["processing"] for q in queues),
        "unmeasured": unmeasured,
    }
