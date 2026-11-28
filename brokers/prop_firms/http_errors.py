# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Two small guards shared by the prop-firm connectors.

Both exist because the connectors duplicated the same HTTP shape across five firms and
got two details wrong in every copy, in ways that only show up when a venue refuses a
trade — which is exactly when the log has to be readable.

`brokers/prop_firms/all_brokers.py` and `brokers/prop_firms/ftmo.py` are independent
files (neither imports the other), so the fix belongs here rather than in one of them.
"""

from __future__ import annotations

import contextlib
import json
import logging
from typing import Any

import aiohttp

logger = logging.getLogger(__name__)

#: The keys prop-firm APIs use for a refusal reason, in the order they are tried.
_MESSAGE_KEYS = ("message", "error", "msg", "error_description", "detail", "reason", "status")

#: The two directions a prop-firm order can carry, normalised to the case the venues use.
SIDES = frozenset({"BUY", "SELL"})


async def venue_error(resp: aiohttp.ClientResponse) -> RuntimeError:
    """Build the exception for a rejected response without losing what the venue said.

    Every non-2xx branch in the connectors read
    `raise RuntimeError(await resp.json())`. Two failures were hiding in that line:

    * `resp.json()` raises `ContentTypeError` when the body is not JSON — the ordinary
      shape of a 502 from an nginx front, a Cloudflare challenge, or an empty 401. The
      exception that then leaves the connector is a complaint about decoding, and the
      status code and body text are gone. So "your IP is not whitelisted" arrives in the
      log as *Can not decode response body as JSON*.
    * A successful parse hands `RuntimeError` a dict, which formats as
      `{'message': 'insufficient margin'}` with no method, no URL, no status, and no
      account — unrecoverable from a log line if three firms are configured.

    So: read the body as text, parse it only to pull out a human-readable reason, and
    always keep the method, path and status. Never raises — it runs while another
    failure is being reported, and a guard that throws from inside an error path turns a
    refused order into an unhandled exception.
    """
    body = ""
    with contextlib.suppress(Exception):
        body = (await resp.text())[:4000]

    detail = body.strip()
    if detail:
        with contextlib.suppress(Exception):
            parsed = json.loads(detail)
            if isinstance(parsed, dict):
                detail = _first_string(parsed) or json.dumps(parsed)[:600]
            elif isinstance(parsed, str):
                detail = parsed
            elif isinstance(parsed, list) and parsed:
                first = parsed[0]
                detail = _first_string(first) if isinstance(first, dict) else str(first)[:600]

    request = resp.request_info
    method = getattr(getattr(request, "method", None), "value", None) or str(getattr(request, "method", "REQ"))
    return RuntimeError(f"prop-firm API {method} {resp.url} -> HTTP {resp.status}: {detail or '<empty response body>'}")


def _first_string(payload: dict[str, Any]) -> str:
    for key in _MESSAGE_KEYS:
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return f"{key}: {value.strip()}"
        if isinstance(value, dict):
            nested = _first_string(value)
            if nested:
                return nested
    return ""


def require_side(side: Any, *, venue: str) -> str:
    """Return *side* as the exact token the venue expects, or refuse before the request.

    The four order-placement paths passed the caller's `side` straight into
    `{"direction": side}` / `{"side": side}` / `{"action": side}` with no check
    (`all_brokers.py`, at each firm's placement method). Whatever string reached the
    method reached the venue: `""`, `"buy "`, `"LONG"`, `"buy"` — and a venue that
    defaults an unrecognised direction to BUY is a SELL request that became a BUY with
    a 200 OK. This is the one place a direction can be checked *before* money moves.

    Deliberately strict: it accepts the two words the venues use, in either case, and
    raises otherwise. Guessing that `"long"` means BUY is exactly the silent
    direction-flip this is meant to prevent — a refusal is recoverable, a wrong-side
    fill is not.
    """
    if not isinstance(side, str):
        raise ValueError(f"{venue}: order side must be 'BUY' or 'SELL', got {type(side).__name__}")
    normalised = side.strip().upper()
    if normalised not in SIDES:
        raise ValueError(f"{venue}: order side must be 'BUY' or 'SELL', got {side!r}")
    return normalised
