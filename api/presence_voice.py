# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Speak one presence caption with the local Kokoro-82M (``ai/presence_voice.py``), superadmin only.

Owner decision 2026-12-01: optional and off by default. The AI Core loader asks for
speech only when its "Voice" toggle is on; this route never calls a network, and it
refuses with the reason when the pinned files or ``kokoro-onnx`` are not installed.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

from ai import presence_voice
from api.ai_presence_signals import PRESENCE_ROLE
from api.auth import TokenPayload, require_role

router = APIRouter(prefix="/api/presence/voice", tags=["presence"])


@router.get("/status")
async def voice_status(user: TokenPayload = Depends(require_role(PRESENCE_ROLE))) -> dict[str, object]:
    return presence_voice.status()


@router.get("/speak")
async def speak(
    text: str = Query(..., max_length=presence_voice.MAX_CHARS),
    user: TokenPayload = Depends(require_role(PRESENCE_ROLE)),
) -> Response:
    if not text.strip():
        raise HTTPException(status_code=422, detail="nothing to say")
    try:
        wav = await run_in_threadpool(presence_voice.synthesise, text)
    except presence_voice.VoiceUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return Response(content=wav, media_type="audio/wav", headers={"Cache-Control": "private, no-store"})
