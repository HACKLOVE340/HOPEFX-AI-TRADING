# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Grant, read and withdraw sensor consent for the signed-in superadmin.

The presence is superadmin-only (directive 22), so is its camera consent.
Every route acts on the caller's own ``sub``: no operator in the path or body,
because an identity the caller chooses is not an identity.
"""

from __future__ import annotations

import logging
from typing import Any, Final

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ai.privacy import audio_retention, consent
from ai.privacy.durable_store import PRIVACY_NOTE, RETENTION_DAYS, install_durable_store
from api.auth import TokenPayload, require_role

logger = logging.getLogger(__name__)

CONSENT_ROLE: Final = "superadmin"

router = APIRouter(prefix="/api/privacy/consent", tags=["privacy"])


class GrantBody(BaseModel):
    scope: str = "session"


def _ensure_store() -> None:
    try:
        install_durable_store()
    except Exception as exc:  # the in-memory default still refuses by default
        logger.error("privacy: durable consent store unavailable: %s", exc)
        raise HTTPException(status_code=503, detail="consent store unavailable; nothing was recorded") from exc


def _sensor(sensor: str) -> str:
    if sensor not in consent.SENSORS:
        raise HTTPException(status_code=422, detail=f"unknown sensor {sensor!r}")
    return sensor


@router.get("")
async def read_consent(user: TokenPayload = Depends(require_role(CONSENT_ROLE))) -> dict[str, Any]:
    _ensure_store()
    return {
        "operator": user.sub,
        "sensors": consent.snapshot(user.sub),
        "camera": consent.check(user.sub, "camera").__dict__,
        "retention_days": RETENTION_DAYS,
        "privacy_note": PRIVACY_NOTE,
        "audio_retention": {
            **audio_retention.read_setting(),
            "privacy_note": audio_retention.PRIVACY_NOTE,
            "options": list(audio_retention.POLICIES),
        },
    }


class RetentionBody(BaseModel):
    policy: str


@router.put("/audio-retention")
async def set_audio_retention(
    body: RetentionBody, user: TokenPayload = Depends(require_role(CONSENT_ROLE))
) -> dict[str, Any]:
    if body.policy not in audio_retention.POLICIES:
        raise HTTPException(status_code=422, detail=f"unknown audio retention policy {body.policy!r}")
    try:
        setting = audio_retention.set_policy(body.policy, actor=user.sub)
    except Exception as exc:
        logger.error("privacy: audio retention not saved: %s", exc)
        raise HTTPException(status_code=503, detail="audio retention store unavailable; nothing was changed") from exc
    return {**setting, "privacy_note": audio_retention.PRIVACY_NOTE}


@router.post("/{sensor}")
async def grant_consent(
    sensor: str, body: GrantBody, user: TokenPayload = Depends(require_role(CONSENT_ROLE))
) -> dict[str, Any]:
    _sensor(sensor)
    if body.scope not in consent.SCOPES:
        raise HTTPException(status_code=422, detail=f"unknown scope {body.scope!r}")
    _ensure_store()
    return consent.grant(user.sub, sensor, scope=body.scope).__dict__


@router.delete("/{sensor}")
async def revoke_consent(sensor: str, user: TokenPayload = Depends(require_role(CONSENT_ROLE))) -> dict[str, Any]:
    _sensor(sensor)
    _ensure_store()
    return {"sensor": sensor, "revoked": consent.revoke(user.sub, sensor)}
