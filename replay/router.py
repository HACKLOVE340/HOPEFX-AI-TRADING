# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""replay/router.py — FastAPI router for chart replay endpoints."""

import logging

from replay.engine import ChartReplayEngine
from replay.models import ReplaySpeed

logger = logging.getLogger(__name__)


def create_replay_router(engine: "ChartReplayEngine"):
    """
    Create a FastAPI router for the Chart Replay Engine module.

    Args:
        engine: ChartReplayEngine instance

    Returns:
        FastAPI APIRouter
    """
    from fastapi import APIRouter, Depends, HTTPException
    from pydantic import BaseModel
    from api.auth import TokenPayload, get_current_user

    router = APIRouter(prefix="/api/replay", tags=["Replay"], dependencies=[Depends(get_current_user)])

    # Session id -> the `sub` of the token that created it. Every route that
    # names a session resolves it through `_owned`, which answers 404 for an id
    # that is not the caller's — the same answer as an id that does not exist,
    # so ids (`replay_<n>_<unix seconds>`, a counter away from each other) cannot
    # be confirmed. A session created behind the router's back has no entry and
    # is nobody's. tests/unit/test_replay_sessions_are_owner_scoped.py.
    _owners: dict[str, str] = {}

    def _owned(session_id: str, user: TokenPayload):
        session = engine.sessions.get(session_id)
        if session is None or _owners.get(session_id) != user.sub:
            raise HTTPException(status_code=404, detail=f"Session {session_id} not found")
        return session

    class CreateSessionRequest(BaseModel):
        symbol: str = "XAUUSD"
        timeframe: str = "1h"
        start_date: str
        end_date: str
        initial_balance: float = 100000.0

    class SetSpeedRequest(BaseModel):
        speed: int = 1

    class PlaceOrderRequest(BaseModel):
        side: str
        size: float
        order_type: str = "MARKET"
        price: float | None = None
        stop_loss: float | None = None
        take_profit: float | None = None

    @router.get("/sessions")
    async def list_sessions(user: TokenPayload = Depends(get_current_user)):
        """List the caller's replay sessions."""
        sessions = []
        for session in engine.sessions.values():
            if _owners.get(session.session_id) != user.sub:
                continue
            sessions.append(
                {
                    "session_id": session.session_id,
                    "symbol": session.symbol,
                    "timeframe": session.timeframe,
                    "status": session.state.value,
                    "current_bar": getattr(session, "current_bar_index", 0),
                    "total_bars": len(engine.data_cache.get(f"{session.symbol}_{session.timeframe}", [])),
                    "current_price": getattr(session, "current_price", 0.0),
                    "equity": session.current_balance,
                    "pnl": session.current_balance - session.initial_balance,
                    "created_at": session.created_at.isoformat(),
                }
            )
        return sessions

    @router.post("/sessions")
    async def create_session(req: CreateSessionRequest, user: TokenPayload = Depends(get_current_user)):
        """Create a new replay session."""
        from datetime import datetime

        try:
            start = datetime.fromisoformat(req.start_date)
            end = datetime.fromisoformat(req.end_date)
        except ValueError as exc:
            logger.warning("Invalid date format in replay request: %s", exc)
            raise HTTPException(
                status_code=400, detail="Invalid date format — use ISO 8601 (e.g. 2024-01-15T00:00:00)"
            ) from None
        session = engine.create_session(
            symbol=req.symbol,
            timeframe=req.timeframe,
            start_date=start,
            end_date=end,
            initial_balance=req.initial_balance,
        )
        _owners[session.session_id] = user.sub
        return {
            "session_id": session.session_id,
            "symbol": session.symbol,
            "timeframe": session.timeframe,
            "state": session.state.value,
            "start_date": session.start_date.isoformat(),
            "end_date": session.end_date.isoformat(),
        }

    @router.post("/sessions/{session_id}/play")
    async def play(session_id: str, user: TokenPayload = Depends(get_current_user)):
        """Start or resume a replay session."""
        _owned(session_id, user)
        success = engine.play(session_id)
        if not success:
            raise HTTPException(status_code=404, detail=f"Session {session_id} not found")
        return {"session_id": session_id, "status": "playing"}

    @router.post("/sessions/{session_id}/pause")
    async def pause(session_id: str, user: TokenPayload = Depends(get_current_user)):
        """Pause a replay session."""
        _owned(session_id, user)
        success = engine.pause(session_id)
        if not success:
            raise HTTPException(status_code=404, detail=f"Session {session_id} not found")
        return {"session_id": session_id, "status": "paused"}

    @router.post("/sessions/{session_id}/resume")
    async def resume(session_id: str, user: TokenPayload = Depends(get_current_user)):
        """Resume a paused replay session (or start it if not yet started).

        Delegates to engine.play() which handles both initial start and
        resume-from-pause transitions.
        """
        _owned(session_id, user)
        success = engine.play(session_id)
        if not success:
            raise HTTPException(status_code=404, detail=f"Session {session_id} not found")
        return {"session_id": session_id, "status": "playing"}

    @router.post("/sessions/{session_id}/stop")
    async def stop(session_id: str, user: TokenPayload = Depends(get_current_user)):
        """Stop and reset a replay session."""
        _owned(session_id, user)
        success = engine.stop(session_id)
        if not success:
            raise HTTPException(status_code=404, detail=f"Session {session_id} not found")
        return {"session_id": session_id, "status": "idle"}

    @router.put("/sessions/{session_id}/speed")
    @router.post("/sessions/{session_id}/speed")
    async def set_speed(session_id: str, req: SetSpeedRequest, user: TokenPayload = Depends(get_current_user)):
        """Set replay speed (1x, 2x, 5x, 10x, 50x, 100x)."""
        _owned(session_id, user)
        valid_speeds = {s.value: s for s in ReplaySpeed if s != ReplaySpeed.PAUSED}
        if req.speed not in valid_speeds:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid speed. Choose from {sorted(valid_speeds.keys())}",
            )
        success = engine.set_speed(valid_speeds[req.speed], session_id)
        if not success:
            raise HTTPException(status_code=404, detail=f"Session {session_id} not found")
        return {"session_id": session_id, "speed": req.speed}

    @router.get("/sessions/{session_id}/summary")
    async def get_summary(session_id: str, user: TokenPayload = Depends(get_current_user)):
        """Get current session summary (P&L, state, positions)."""
        _owned(session_id, user)
        summary = engine.get_session_summary(session_id)
        if not summary:
            raise HTTPException(status_code=404, detail=f"Session {session_id} not found")
        return summary

    @router.get("/sessions/{session_id}")
    async def get_session(session_id: str, user: TokenPayload = Depends(get_current_user)):
        """Return full session state including bars and trades."""
        session = _owned(session_id, user)
        data_key = f"{session.symbol}_{session.timeframe}"
        bars_raw = engine.data_cache.get(data_key, [])
        bar_idx = getattr(session, "current_bar_index", 0)
        # Return bars up to current position so the frontend can render the chart
        visible_bars = bars_raw[: bar_idx + 1] if bars_raw else []
        return {
            "session_id": session.session_id,
            "symbol": session.symbol,
            "timeframe": session.timeframe,
            "start_date": session.start_date.isoformat(),
            "end_date": session.end_date.isoformat(),
            "current_bar": bar_idx,
            "total_bars": len(bars_raw),
            "status": session.state.value,
            "current_price": visible_bars[-1].close if visible_bars else 0.0,
            "equity": session.current_balance,
            "pnl": session.current_balance - session.initial_balance,
            "trades": session.trades,
            "bars": [
                {
                    "time": int(b.timestamp.timestamp()),
                    "open": b.open,
                    "high": b.high,
                    "low": b.low,
                    "close": b.close,
                    "volume": b.volume,
                }
                for b in visible_bars
            ],
            "created_at": session.created_at.isoformat(),
        }

    @router.post("/sessions/{session_id}/step")
    async def step_session(session_id: str, user: TokenPayload = Depends(get_current_user)):
        """Advance the replay session by exactly one bar."""
        session = _owned(session_id, user)
        data_key = f"{session.symbol}_{session.timeframe}"
        bars = engine.data_cache.get(data_key, [])
        bar_idx = getattr(session, "current_bar_index", 0)
        if bar_idx >= len(bars) - 1:
            from replay.models import ReplayState

            session.state = ReplayState.FINISHED
            return {"session_id": session_id, "status": "completed", "current_bar": bar_idx}
        bar_idx += 1
        session.current_bar_index = bar_idx
        current_bar = bars[bar_idx]
        return {
            "session_id": session_id,
            "current_bar": bar_idx,
            "total_bars": len(bars),
            "status": session.state.value,
            "bar": {
                "time": int(current_bar.timestamp.timestamp()),
                "open": current_bar.open,
                "high": current_bar.high,
                "low": current_bar.low,
                "close": current_bar.close,
                "volume": current_bar.volume,
            },
        }

    @router.post("/sessions/{session_id}/run")
    async def run_session(session_id: str, bars: int = 10, user: TokenPayload = Depends(get_current_user)):
        """Advance the replay session by N bars at once."""
        session = _owned(session_id, user)
        data_key = f"{session.symbol}_{session.timeframe}"
        all_bars = engine.data_cache.get(data_key, [])
        bar_idx = getattr(session, "current_bar_index", 0)
        new_idx = min(bar_idx + max(1, bars), len(all_bars) - 1)
        session.current_bar_index = new_idx
        if new_idx >= len(all_bars) - 1:
            from replay.models import ReplayState

            session.state = ReplayState.FINISHED
        advanced = new_idx - bar_idx
        return {
            "session_id": session_id,
            "bars_advanced": advanced,
            "current_bar": new_idx,
            "total_bars": len(all_bars),
            "status": session.state.value,
        }

    @router.delete("/sessions/{session_id}", status_code=204)
    async def delete_session(session_id: str, user: TokenPayload = Depends(get_current_user)):
        """Delete one of the caller's replay sessions."""
        _owned(session_id, user)
        del engine.sessions[session_id]
        _owners.pop(session_id, None)

    @router.post("/sessions/{session_id}/orders")
    async def place_order(session_id: str, req: PlaceOrderRequest, user: TokenPayload = Depends(get_current_user)):
        """Place a practice order in the replay session.

        The order type is derived from the request rather than assumed. It used
        to be left at MARKET whatever the caller sent, so a limit *price* was
        accepted and ignored — the order filled at the bar's close — and the two
        contradictions below were unanswerable: a MARKET order that names a limit
        price, and a LIMIT order with no price. Each is now refused by name.
        """
        _owned(session_id, user)
        order_type = req.order_type.upper()
        if order_type not in {"MARKET", "LIMIT"}:
            raise HTTPException(
                status_code=400,
                detail=f"Order type must be MARKET or LIMIT, not {req.order_type!r}",
            )
        if order_type == "MARKET" and req.price is not None:
            raise HTTPException(
                status_code=400,
                detail=(
                    "A MARKET practice order fills at the replay bar's close; drop the price, or send "
                    "order_type=LIMIT to have it filled at yours."
                ),
            )
        if order_type == "LIMIT" and req.price is None:
            raise HTTPException(status_code=400, detail="A LIMIT practice order needs the price it is limited to.")

        result = engine.place_practice_order(
            side=req.side,
            size=req.size,
            order_type=order_type,
            price=req.price,
            session_id=session_id,
            stop_loss=req.stop_loss,
            take_profit=req.take_profit,
        )
        if result is None:
            raise HTTPException(status_code=400, detail="Could not place order")
        return result

    return router


# Canonical alias used by app.py and WORDMAP
ReplayEngine = ChartReplayEngine

# Module exports

# Module-level router — imported by core.router_registry
_replay_engine_instance = None


def _get_replay_engine():
    global _replay_engine_instance
    if _replay_engine_instance is None:
        _replay_engine_instance = ChartReplayEngine()
    return _replay_engine_instance


router = create_replay_router(_get_replay_engine())
