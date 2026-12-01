# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Serve the owner's presence world page, unchanged, to PRESENCE_ROLE only.

Owner instruction 2026-12-01: the page the owner built and approved is the
Stage layout of AI Core, exactly as built. Why it is served this way, and the
options rejected, are in ``docs/ai/presence/STAGING_THE_OWNER_PAGE.md``.

* ``GET /api/presence/world/page`` reassembles the committed gzip-tar parts in
  memory (no single file in the repository may exceed 500 KB), and answers the
  HTML only when its sha256 equals :data:`PAGE_SHA256`. The bytes are sent as
  they are. The page embeds Mixamo-derived models and the owner's picture
  (private review only, directive 19), which is why it is not a static asset.
* The response carries its own Content-Security-Policy, built from the page's
  own inline scripts (sha256 hashes, no ``'unsafe-inline'`` for scripts), with
  ``frame-ancestors 'self'`` so AI Core may frame it and nothing else may.
* The page's import map names ``https://unpkg.com/three@0.186.1/...``.
  ``GET /api/presence/world/sw.js`` is a service worker scoped to
  ``/api/presence/world/`` that answers exactly those URLs from
  ``GET /api/presence/world/three/<path>`` (the local
  ``frontend/node_modules/three`` copy), and answers 404 for any other unpkg
  URL. Nothing is fetched from unpkg, and no byte of the page is edited.
"""

from __future__ import annotations

import base64
import functools
import hashlib
import io
import os
import re
import tarfile
from pathlib import Path
from typing import Final

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from api.ai_presence_signals import PRESENCE_ROLE
from api.auth import TokenPayload, require_role

ROOT: Final = Path(__file__).resolve().parent.parent
BUILT_DIR: Final = ROOT / "docs" / "ai" / "prototypes" / "presence-world" / "built"
PARTS_DIR: Final = BUILT_DIR / "rebuild-2026-11-27-camera-removed"
PAGE_NAME: Final = "presence-world-page-2026-11-27-camera-removed.html"
PAGE_SHA256 = "e8a5b38680b464216c85b4fe4cffd2bd94789a6602e0472bf188477e03857b91"  # pragma: allowlist secret

#: Owner decision 2026-12-01: the owner's page is the default and the fallback; a
#: newer version is a separate pinned build (docs/ai/presence/STAGING_THE_OWNER_PAGE.md).
ORIGINAL: Final = "2026-11-27"
VERSIONS: Final[dict[str, dict[str, object]]] = {
    ORIGINAL: {"dir": PARTS_DIR, "name": PAGE_NAME, "sha256": PAGE_SHA256},
    "2026-12-01-real-data": {
        "dir": BUILT_DIR / "v2-2026-12-01-real-data",
        "name": "presence-world-page-v2-2026-12-01-real-data.html",
        "sha256": "3a36efdc2f7920ff3c3322d8378da999460b022385c428a83de7773994554429",  # pragma: allowlist secret
    },
    "2026-12-01-globe-land": {
        "dir": BUILT_DIR / "v3-2026-12-01-globe-land",
        "name": "presence-world-page-v3-2026-12-01-globe-land.html",
        "sha256": "6103da015c614bb144da9bd28b105d0d3e37d805c1692f0d3a8b714a9d8ab8c9",  # pragma: allowlist secret
    },
}
THREE_VERSION: Final = "0.186.1"
UNPKG_PREFIX: Final = f"https://unpkg.com/three@{THREE_VERSION}/"
SCOPE: Final = "/api/presence/world/"

#: The page's own three.js module closure: its import map entry, the six addons
#: it imports, and every module those import (measured 2026-12-01). Nothing else
#: under three is served.
THREE_FILES: Final = frozenset(
    {
        "build/three.module.js",
        "build/three.core.js",
        "examples/jsm/loaders/GLTFLoader.js",
        "examples/jsm/objects/Reflector.js",
        "examples/jsm/postprocessing/EffectComposer.js",
        "examples/jsm/postprocessing/MaskPass.js",
        "examples/jsm/postprocessing/OutputPass.js",
        "examples/jsm/postprocessing/Pass.js",
        "examples/jsm/postprocessing/RenderPass.js",
        "examples/jsm/postprocessing/ShaderPass.js",
        "examples/jsm/postprocessing/UnrealBloomPass.js",
        "examples/jsm/shaders/CopyShader.js",
        "examples/jsm/shaders/LuminosityHighPassShader.js",
        "examples/jsm/shaders/OutputShader.js",
        "examples/jsm/utils/BufferGeometryUtils.js",
        "examples/jsm/utils/SkeletonUtils.js",
    }
)

router = APIRouter(prefix="/api/presence/world", tags=["presence"])


def parts_dir(version: str = ORIGINAL) -> Path:
    env = os.environ.get("PRESENCE_WORLD_PAGE_DIR")
    if env:
        return Path(env)
    return Path(str(VERSIONS[version]["dir"]))


def three_dir() -> Path:
    """``frontend/node_modules/three`` (development) or the image's copy of it."""
    env = os.environ.get("PRESENCE_WORLD_THREE_DIR")
    if env:
        return Path(env)
    return ROOT / "frontend" / "node_modules" / "three"


@functools.lru_cache(maxsize=4)
def _load_page(version: str = ORIGINAL) -> tuple[bytes, str]:
    """(page bytes, CSP) for one listed version — or raise HTTPException. Cached once verified."""
    spec = VERSIONS[version]
    name = str(spec["name"])
    pin = PAGE_SHA256 if version == ORIGINAL else str(spec["sha256"])
    folder = parts_dir(version)
    parts = sorted(folder.glob(f"{name.removesuffix('.html')}.tgz.part*"))
    if not parts:
        raise HTTPException(status_code=404, detail=f"owner page parts not found in {folder.name}")
    archive = b"".join(p.read_bytes() for p in parts)
    try:
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
            member = tar.getmember(name)
            handle = tar.extractfile(member)
            if handle is None:
                raise KeyError(name)
            body = handle.read()
    except (tarfile.TarError, KeyError, OSError) as exc:
        raise HTTPException(status_code=409, detail="owner page parts do not reassemble") from exc
    digest = hashlib.sha256(body).hexdigest()
    if digest != pin:
        raise HTTPException(
            status_code=409,
            detail=f"owner page is not the pinned file (sha256 {digest[:12]}, pinned {pin[:12]})",
        )
    return body, _page_csp(body)


def _sha(text: str) -> str:
    return "'sha256-" + base64.b64encode(hashlib.sha256(text.encode()).digest()).decode() + "'"


def _page_csp(body: bytes) -> str:
    """A policy for exactly this document: its inline scripts by hash, three by path."""
    html = body.decode("utf-8")
    hashes = []
    for attrs, code in re.findall(r"<script([^>]*)>(.*?)</script>", html, re.S):
        if 'type="text/plain"' in attrs:
            continue  # data blocks are never executed
        hashes.append(_sha(code))
        for handler in re.findall(r'\son[a-z]+="([^"]*)"', attrs):
            hashes.append(_sha(handler))
    script_src = " ".join(["'unsafe-hashes'", *sorted(set(hashes)), UNPKG_PREFIX])
    return (
        "default-src 'none'; "
        f"script-src {script_src}; "
        "style-src 'unsafe-inline'; "
        "img-src data: blob:; "
        "font-src data:; "
        "connect-src 'self' data: blob:; "
        "worker-src 'self' blob:; "
        "media-src 'none'; object-src 'none'; frame-src 'none'; "
        "base-uri 'none'; form-action 'none'; "
        "frame-ancestors 'self'"
    )


@router.get("/page")
async def owner_page(
    v: str = Query(ORIGINAL, max_length=40),
    user: TokenPayload = Depends(require_role(PRESENCE_ROLE)),
) -> Response:
    if v not in VERSIONS:
        raise HTTPException(status_code=404, detail="no such version of the owner page")
    body, csp = _load_page(v)
    return Response(
        content=body,
        media_type="text/html; charset=utf-8",
        headers={
            "Cache-Control": "private, no-store",
            "Content-Security-Policy": csp,
            "X-Page-Sha256": hashlib.sha256(body).hexdigest(),
            "X-Page-Version": v,
        },
    )


_WORKER = f"""// Owner page worker: answers three@{THREE_VERSION} from this host, never from unpkg.
const PREFIX = {UNPKG_PREFIX!r};
const LOCAL = {SCOPE + "three/"!r};
const FILES = new Set({sorted(THREE_FILES)!r});
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', (event) => {{
  const url = event.request.url;
  if (!url.startsWith('https://unpkg.com/')) return;
  const rel = url.startsWith(PREFIX) ? url.slice(PREFIX.length).split('?')[0] : null;
  if (rel === null || !FILES.has(rel)) {{
    event.respondWith(new Response('not served locally: ' + url, {{ status: 404 }}));
    return;
  }}
  event.respondWith(
    fetch(LOCAL + rel, {{ credentials: 'same-origin' }}).then(async (r) => {{
      if (!r.ok) return new Response('local three unavailable: ' + rel, {{ status: 503 }});
      return new Response(await r.blob(), {{ status: 200, headers: {{ 'Content-Type': 'text/javascript' }} }});
    }})
  );
}});
"""


@router.get("/sw.js")
async def page_worker(user: TokenPayload = Depends(require_role(PRESENCE_ROLE))) -> Response:
    return Response(
        content=_WORKER,
        media_type="text/javascript",
        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": SCOPE},
    )


@router.get("/three/{path:path}")
async def three_module(path: str, user: TokenPayload = Depends(require_role(PRESENCE_ROLE))) -> Response:
    if path not in THREE_FILES:
        raise HTTPException(status_code=404, detail="not part of the page's three.js closure")
    try:
        body = (three_dir() / path).read_bytes()
    except OSError as exc:
        raise HTTPException(status_code=503, detail=f"three@{THREE_VERSION} is not installed on this host") from exc
    return Response(content=body, media_type="text/javascript", headers={"Cache-Control": "private, max-age=3600"})
