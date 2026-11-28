# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
api/watchlist.py
================
User watchlist endpoints backed by the dedicated `watchlists` table.

Routes
------
GET    /api/watchlist              — get user's watchlist with live prices
POST   /api/watchlist/{symbol}     — add symbol to watchlist
DELETE /api/watchlist/{symbol}     — remove symbol from watchlist
GET    /api/watchlist/prices       — live prices for all watchlist symbols

All routes require a valid JWT bearer token (Depends(get_current_user)).

Persistence strategy (in priority order):
  1. Dedicated `watchlists` table (Alembic migration f1a2b3c4d5e6)
  2. In-memory dict fallback when DB is unavailable (dev / test mode)
"""

from __future__ import annotations

import contextlib
import logging
import time
from typing import Any, cast

from fastapi import APIRouter, Depends, HTTPException, Path, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from api.auth import TokenPayload, get_current_user

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/watchlist", tags=["Watchlist"])

# ── App state (injected at startup) ──────────────────────────────────────────
app_state = None


def set_state(state: Any) -> None:
    global app_state
    app_state = state


# ── In-memory fallback ────────────────────────────────────────────────────────
_watchlists: dict[str, list[str]] = {}

DEFAULT_SYMBOLS = ["XAUUSD", "EURUSD", "GBPUSD", "BTCUSD"]


def _reset_watchlists() -> None:
    """Clear watchlist state — in-memory **and** the `watchlists` table.

    Clearing only `_watchlists` left the DB rows behind, which is not "cross-test
    leakage prevented" whenever a database is reachable: a test that adds a
    symbol for a fixed user id and asserts 201 Created passed on a database that
    had never seen it and returned 409 on every run after. Tests like that are
    green in CI (fresh database each time) and fail for anyone running twice.

    Only ever called from tests — hence the module-private name — but it has to
    reset both backends or it does not do what its name says.
    """
    _watchlists.clear()

    session = _get_session()
    if session is None:
        return
    try:
        from database.models import WatchlistEntry

        session.query(WatchlistEntry).delete()
        session.commit()
    except Exception as exc:
        logger.debug("watchlist reset: could not clear DB rows (%s)", exc)
        with contextlib.suppress(Exception):
            session.rollback()
    finally:
        with contextlib.suppress(Exception):
            session.close()


# ── DB session helper ─────────────────────────────────────────────────────────


def _get_session() -> Session | None:
    """Return a live SQLAlchemy Session, or None when the DB is unavailable."""
    try:
        from database.connection import get_db_manager

        mgr = get_db_manager()
        if mgr is None:
            return None
        ctx = mgr.session()
        return ctx.__enter__()  # caller is responsible for close/rollback in finally
    except Exception as exc:
        logger.debug("watchlist: DB session unavailable: %s", exc)
        return None


# ── Dedicated-table persistence ───────────────────────────────────────────────


def _db_load(user_id: str) -> list[str] | None:
    """Load from dedicated watchlists table. Returns None when DB unavailable."""
    session = _get_session()
    if session is None:
        return None
    try:
        from database.models import WatchlistEntry

        rows = (
            session.query(WatchlistEntry)
            .filter(WatchlistEntry.user_id == user_id)
            .order_by(WatchlistEntry.sort_order, WatchlistEntry.added_at)
            .all()
        )
        return [cast(str, r.symbol) for r in rows]
    except Exception as exc:
        logger.debug("watchlist: DB load failed for %s: %s", user_id, exc)
        return None
    finally:
        try:
            session.close()
        except Exception as _exc:
            logger.debug("Suppressed exception: %s", _exc)


def _db_add(user_id: str, symbol: str) -> bool:
    """Insert into watchlists table. Raises 409 on duplicate. Returns False when DB unavailable."""
    session = _get_session()
    if session is None:
        return False
    try:
        from database.models import WatchlistEntry

        entry = WatchlistEntry(user_id=user_id, symbol=symbol)
        session.add(entry)
        session.commit()
        return True
    except HTTPException:
        raise
    except Exception as exc:
        session.rollback()
        exc_str = str(exc).lower()
        if "unique" in exc_str or "duplicate" in exc_str:
            raise HTTPException(status_code=409, detail=f"{symbol} already in watchlist") from None
        logger.debug("watchlist: DB add failed for %s/%s: %s", user_id, symbol, exc)
        return False
    finally:
        try:
            session.close()
        except Exception as _exc:
            logger.debug("Suppressed exception: %s", _exc)


def _db_seed(user_id: str, symbols: list[str]) -> bool:
    """Persist the defaults this user is already being shown.

    ``_load_watchlist`` falls back to ``DEFAULT_SYMBOLS`` while the table has no rows for the user.
    Writing only the newly added symbol made that fallback disappear on the next read, so four
    instruments a user could see one second earlier vanished when they added a fifth. Seeding the
    defaults first keeps the screen and the table describing the same watchlist.

    Returns True when the rows were written. A duplicate row (the user added a default twice in
    another tab) does not abort the seed: the symbol is already there, which is the outcome asked
    for.
    """
    session = _get_session()
    if session is None:
        return False
    try:
        from database.models import WatchlistEntry

        for index, symbol in enumerate(symbols):
            session.add(WatchlistEntry(user_id=user_id, symbol=symbol, sort_order=index))
        session.commit()
        return True
    except Exception as exc:
        session.rollback()
        logger.debug("watchlist: seed failed for %s/%s: %s", user_id, symbols, exc)
        return False
    finally:
        try:
            session.close()
        except Exception as _exc:
            logger.debug("Suppressed exception: %s", _exc)


def _db_remove(user_id: str, symbol: str) -> bool:
    """Delete from watchlists table. Returns False when DB unavailable or row not found."""
    session = _get_session()
    if session is None:
        return False
    try:
        from database.models import WatchlistEntry

        row = (
            session.query(WatchlistEntry)
            .filter(
                WatchlistEntry.user_id == user_id,
                WatchlistEntry.symbol == symbol,
            )
            .first()
        )
        if row is None:
            # Row not in DB — caller will fall back to memory store.
            return False
        session.delete(row)
        session.commit()
        return True
    except HTTPException:
        raise
    except Exception as exc:
        session.rollback()
        logger.debug("watchlist: DB remove failed for %s/%s: %s", user_id, symbol, exc)
        return False
    finally:
        try:
            session.close()
        except Exception as _exc:
            logger.debug("Suppressed exception: %s", _exc)


# ── Unified load / save (DB-first, memory fallback) ───────────────────────────


def _load_watchlist(user_id: str) -> list[str]:
    db_val = _db_load(user_id)
    # Only use DB value when it contains symbols — an empty DB row means the
    # user has never customised their watchlist, so fall through to defaults.
    if db_val:
        _watchlists[user_id] = db_val
        return db_val
    if user_id not in _watchlists:
        _watchlists[user_id] = list(DEFAULT_SYMBOLS)
    return _watchlists[user_id]


def _mem_add(user_id: str, symbol: str) -> None:
    wl = _watchlists.setdefault(user_id, list(DEFAULT_SYMBOLS))
    if symbol in wl:
        raise HTTPException(status_code=409, detail=f"{symbol} already in watchlist")
    wl.append(symbol)


def _mem_remove(user_id: str, symbol: str) -> None:
    wl = _watchlists.get(user_id, [])
    if symbol not in wl:
        raise HTTPException(status_code=404, detail=f"{symbol} not in watchlist")
    wl.remove(symbol)


# ── Price helper ──────────────────────────────────────────────────────────────


def _get_price(symbol: str) -> dict | None:
    """
    Return a live price dict for *symbol*, or None if no feed is available.

    Priority:
    1. Live price from app_state.price_engine (real-time feed)
    2. Live price from app_state.broker.market_prices (paper broker cache)

    Returns None when both sources are unavailable — callers must handle
    the missing-price case and must not substitute synthetic data.
    """
    # 1. Price engine
    try:
        pe = getattr(app_state, "price_engine", None) if app_state else None
        if pe is not None:
            tick = pe.get_last_price(symbol)
            if tick is not None:
                bid = float(getattr(tick, "bid", 0) or getattr(tick, "last_price", 0))
                ask = float(getattr(tick, "ask", 0) or bid)
                mid = (bid + ask) / 2 if bid and ask else bid or ask
                return {
                    "symbol": symbol,
                    "bid": round(bid, 5),
                    "ask": round(ask, 5),
                    "mid": round(mid, 5),
                    "change_pct": round(float(getattr(tick, "change_pct", 0) or 0), 2),
                    "timestamp": int(time.time() * 1000),
                }
    except Exception as exc:
        logger.debug("watchlist price_engine miss for %s: %s", symbol, exc)

    # 2. Broker market_prices cache
    try:
        broker = getattr(app_state, "broker", None) if app_state else None
        if broker is not None:
            prices = getattr(broker, "market_prices", {})
            # market_prices is seeded with a hardcoded table (see
            # PaperTradingBroker.has_live_price). A seed is not a quote: only a value a
            # feed has written, and that is still fresh, may be shown as live.
            # A broker without has_live_price() keeps the old behaviour, as in
            # api/ws_live.py::_get_live_price.
            _checker = getattr(broker, "has_live_price", None)
            _is_fed = _checker(symbol) if callable(_checker) else True
            if _is_fed and symbol in prices:
                p = prices[symbol]
                bid = float(getattr(p, "bid", p) if hasattr(p, "bid") else p)
                ask = float(getattr(p, "ask", bid) if hasattr(p, "ask") else bid)
                mid = (bid + ask) / 2
                return {
                    "symbol": symbol,
                    "bid": round(bid, 5),
                    "ask": round(ask, 5),
                    "mid": round(mid, 5),
                    "change_pct": 0.0,
                    "timestamp": int(time.time() * 1000),
                }
    except Exception as exc:
        logger.debug("watchlist broker price miss for %s: %s", symbol, exc)

    # No live price available
    logger.debug("watchlist: no live price for %s — omitting from response", symbol)
    return None


# ── Pydantic models ───────────────────────────────────────────────────────────


class WatchlistItem(BaseModel):
    symbol: str
    bid: float
    ask: float
    mid: float
    change_pct: float
    timestamp: int


class WatchlistResponse(BaseModel):
    user_id: str
    symbols: list[str]
    items: list[WatchlistItem]


# ── Endpoints ─────────────────────────────────────────────────────────────────


@router.get("", response_model=WatchlistResponse)
async def get_watchlist(
    user: TokenPayload = Depends(get_current_user),
) -> WatchlistResponse:
    """Return the authenticated user's watchlist with live prices."""
    symbols = _load_watchlist(user.sub)
    items = [WatchlistItem(**p) for s in symbols if (p := _get_price(s)) is not None]
    return WatchlistResponse(user_id=user.sub, symbols=symbols, items=items)


@router.post("/{symbol}", status_code=status.HTTP_201_CREATED)
async def add_symbol(
    symbol: str = Path(..., min_length=3, max_length=12),
    user: TokenPayload = Depends(get_current_user),
) -> dict:
    """Add a symbol to the authenticated user's watchlist."""
    sym = symbol.upper()
    wl = _load_watchlist(user.sub)
    # A symbol that is already visible is already on this watchlist. Saying so is more useful than
    # writing it silently — and on a fresh table the silent write is what collapsed the defaults.
    if sym in wl:
        raise HTTPException(status_code=409, detail=f"{sym} already in watchlist")
    if len(wl) >= 20:
        raise HTTPException(status_code=400, detail="Watchlist limit is 20 symbols")

    # The list this user sees may still be the unpersisted defaults. Write them before the new
    # symbol, or the next read finds a one-row table and the defaults are gone.
    existing_rows = _db_load(user.sub)
    if existing_rows is not None and not existing_rows and wl:
        _db_seed(user.sub, list(wl))

    persisted = _db_add(user.sub, sym)
    if not persisted:
        _mem_add(user.sub, sym)
    else:
        # Keep in-memory cache in sync with DB so subsequent operations
        # within the same request cycle see the updated state.
        rows = _db_load(user.sub)
        if rows is not None:
            _watchlists[user.sub] = rows

    return {"symbol": sym, "added": True, "persisted": persisted}


@router.delete("/{symbol}")
async def remove_symbol(
    symbol: str = Path(..., min_length=3, max_length=12),
    user: TokenPayload = Depends(get_current_user),
) -> dict:
    """Remove a symbol from the authenticated user's watchlist."""
    sym = symbol.upper()

    removed = _db_remove(user.sub, sym)
    if not removed:
        _mem_remove(user.sub, sym)
    else:
        # Keep in-memory cache in sync with DB.
        wl = _watchlists.get(user.sub, [])
        if sym in wl:
            wl.remove(sym)

    return {"symbol": sym, "removed": True}


@router.get("/prices", response_model=list[WatchlistItem])
async def get_prices(
    user: TokenPayload = Depends(get_current_user),
) -> list[WatchlistItem]:
    """Return live prices for all symbols in the authenticated user's watchlist."""
    symbols = _load_watchlist(user.sub)
    return [WatchlistItem(**p) for s in symbols if (p := _get_price(s)) is not None]


@router.patch("/order")
async def reorder_watchlist(
    body: dict,
    user: TokenPayload = Depends(get_current_user),
) -> dict:
    """Persist a drag-to-reorder operation.

    Expects ``{"symbols": ["XAU_USD", "EUR_USD", ...]}`` — the full ordered list.
    """
    symbols: list[str] = [str(s).upper() for s in (body.get("symbols") or [])]
    if not symbols:
        raise HTTPException(status_code=400, detail="symbols list is required")
    if len(symbols) > 20:
        raise HTTPException(status_code=400, detail="Watchlist limit is 20 symbols")

    # Persist order to DB when available, otherwise keep in memory.
    try:
        session = _get_session()
        if session is not None:
            import asyncio

            def _reorder() -> None:
                from database.models import WatchlistEntry

                with session as db:
                    # Delete existing rows and re-insert in order using the ORM,
                    # so this works on both SQLite and PostgreSQL.
                    db.query(WatchlistEntry).filter(WatchlistEntry.user_id == user.sub).delete(
                        synchronize_session=False
                    )
                    db.add_all(
                        [
                            WatchlistEntry(user_id=user.sub, symbol=sym, sort_order=idx)
                            for idx, sym in enumerate(symbols)
                        ]
                    )
                    db.commit()

            await asyncio.get_running_loop().run_in_executor(None, _reorder)
    except Exception as exc:
        logger.debug("watchlist reorder DB error: %s", exc)

    # Always update in-memory cache.
    _watchlists[user.sub] = symbols
    return {"symbols": symbols, "reordered": True}


@router.put("/order", summary="Reorder watchlist symbols (PUT alias for PATCH /order)")
async def reorder_watchlist_put(
    body: dict,
    user: TokenPayload = Depends(get_current_user),
) -> dict:
    """PUT alias for PATCH /order — accepts the same payload for backward compatibility."""
    return await reorder_watchlist(body, user)
