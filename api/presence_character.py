# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Serve the owner's private presence character to PRESENCE_ROLE only.

Owner decision 2026-12-01 (docs/ai/presence/OWNER_DECISION_2026-12-01_MIXAMO_PRIMARY.md):
the owner's own Mixamo-derived file is the primary presence character. A static
file under ``frontend/public`` could be downloaded by anyone, which is the
redistribution of the raw file the Mixamo FAQ excludes, so it is served only
here, behind the superadmin role. It is read from ``PRESENCE_CHARACTER_DIR``
(default ``<repo>/.cache/hopefx-presence``: gitignored and docker-ignored). It
is installed by ``python scripts/fetch_presence_character.py --private <file>``
(or ``PRESENCE_CHARACTER_PATH``) and only served when its bytes match the sha256
pin in ``character.json``.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Final

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from api.ai_presence_signals import PRESENCE_ROLE
from api.auth import TokenPayload, require_role

ROOT: Final = Path(__file__).resolve().parent.parent
DEFAULT_DIR: Final = ROOT / ".cache" / "hopefx-presence"
MAX_BYTES: Final = 64 * 1024 * 1024
_FILE_RE: Final = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9._-]*\.glb$")
_SHA_RE: Final = re.compile(r"^[0-9a-f]{64}$")
NOT_INSTALLED: Final = (
    "private character not installed on this host "
    "(run `python scripts/fetch_presence_character.py --private <file.glb>`)"
)

router = APIRouter(prefix="/api/presence", tags=["presence"])


def character_dir() -> Path:
    return Path(os.environ.get("PRESENCE_CHARACTER_DIR") or DEFAULT_DIR)


@router.get("/character/private")
async def private_character(user: TokenPayload = Depends(require_role(PRESENCE_ROLE))) -> Response:
    folder = character_dir()
    try:
        manifest = json.loads((folder / "character.json").read_text())
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=NOT_INSTALLED) from exc
    name = manifest.get("file")
    pin = manifest.get("sha256")
    if not isinstance(name, str) or not _FILE_RE.match(name) or not isinstance(pin, str) or not _SHA_RE.match(pin):
        raise HTTPException(
            status_code=409, detail="character.json names no .glb inside its folder, or has no sha256 pin"
        )
    path = folder / name
    try:
        if path.stat().st_size > MAX_BYTES:
            raise HTTPException(status_code=413, detail="private character file is too large")
        body = path.read_bytes()
    except OSError as exc:
        raise HTTPException(status_code=404, detail=NOT_INSTALLED) from exc
    digest = hashlib.sha256(body).hexdigest()
    if digest != pin:
        raise HTTPException(
            status_code=409,
            detail=f"private character is not the pinned file (sha256 {digest[:12]}, pinned {pin[:12]})",
        )
    label = manifest.get("name") if isinstance(manifest.get("name"), str) else name
    return Response(
        content=body,
        media_type="model/gltf-binary",
        headers={
            "Cache-Control": "private, no-store",
            "X-Character-Sha256": digest,
            "X-Character-Name": re.sub(r"[^A-Za-z0-9 ._-]", "", label)[:64],
        },
    )
