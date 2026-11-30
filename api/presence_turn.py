# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Server fallback for the presence's end-of-turn detector (smart-turn v3.2).

The browser runs smart-turn itself (``frontend/src/hub/smartTurn.ts``); when it
cannot, it sends the last 8 s of audio here. Superadmin only (PRESENCE_ROLE).
Inference runs on this host with the pinned ONNX (``ai.evals.smart_turn``):
the audio is not stored, logged or forwarded, and no network call is made, so
the route does not depend on the §A22 hosted-egress policy.
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Final

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Request

from api.ai_presence_signals import PRESENCE_ROLE
from api.auth import TokenPayload, require_role

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/presence", tags=["presence"])

MAX_BYTES: Final = 8 * 16000 * 4
_lock = threading.Lock()
_cached: Any = None


def _model() -> Any:
    global _cached
    with _lock:
        if _cached is None:
            from ai.evals.smart_turn import SmartTurn

            _cached = SmartTurn()
        return _cached


@router.post("/smart-turn")
async def smart_turn(request: Request, user: TokenPayload = Depends(require_role(PRESENCE_ROLE))) -> dict[str, Any]:
    body = await request.body()
    if len(body) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="at most 8 s of 16 kHz float32 audio")
    if not body or len(body) % 4:
        raise HTTPException(status_code=422, detail="body must be 16 kHz mono float32 little-endian samples")
    audio = np.frombuffer(body, dtype="<f4")
    if not np.isfinite(audio).all():
        raise HTTPException(status_code=422, detail="audio contains non-finite samples")
    try:
        model = _model()
    except Exception as exc:  # weights absent, unpinned or runtime missing
        logger.error("presence smart-turn unavailable: %s", exc)
        raise HTTPException(status_code=503, detail=f"end-of-turn model unavailable: {exc}") from exc
    r = model.predict(audio.astype(np.float32))
    return {
        "complete": bool(r["complete"]),
        "probability": float(r["probability"]),
        "source": "server",
        "stored": False,
    }
