"""Signed inbound webhook for the AgentPhone adapter. Off until flagged on.

Public by design, because AgentPhone calls it. Authentication is the HMAC
signature over the raw body, checked before anything is parsed. While
``AGENTPHONE_ENABLED`` is off the route answers 503 and does nothing else.
"""

from __future__ import annotations

import logging
import threading
from collections import OrderedDict
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from ai.telephony import agentphone as ap

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/telephony/agentphone", tags=["Telephony (AgentPhone, flagged)"])

_SEEN_LIMIT = 4096
_seen: OrderedDict[str, None] = OrderedDict()
_seen_lock = threading.Lock()


def _remember_delivery(delivery_id: str) -> bool:
    """Return True if this delivery id is new. Bounded, in memory."""
    if not delivery_id:
        return True
    with _seen_lock:
        if delivery_id in _seen:
            return False
        _seen[delivery_id] = None
        while len(_seen) > _SEEN_LIMIT:
            _seen.popitem(last=False)
        return True


@router.post("/webhook")
async def agentphone_webhook(request: Request) -> dict[str, Any]:
    settings = ap.AgentPhoneSettings.from_env()
    if not settings.enabled:
        raise HTTPException(status_code=503, detail="telephony is not enabled")
    raw = await request.body()
    try:
        ap.verify_signature(
            raw,
            timestamp=request.headers.get("X-Webhook-Timestamp"),
            signature=request.headers.get("X-Webhook-Signature"),
            secret=settings.webhook_secret,
        )
    except ap.SignatureError as exc:
        logger.warning("agentphone webhook refused: %s", exc)
        raise HTTPException(status_code=403, detail="invalid webhook signature") from exc
    if not _remember_delivery(request.headers.get("X-Webhook-ID", "")):
        return {"ok": True, "duplicate": True}
    try:
        payload = await request.json()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="body is not JSON") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="body must be an object")
    event = ap.parse_event(payload)
    if event.kind == "voice_turn":
        return {"text": ap.INBOUND_REPLY, "hangup": True}
    if event.kind == "call_ended":
        # Recorded as a count only. The transcript is not stored.
        logger.info("agentphone call ended, duration=%s", event.duration_s)
    return {"ok": True}
