"""AgentPhone telephony adapter for the AI Core. Flagged OFF by default.

Status (2026-10-23): built, not live. The owner chose "hold purchase":

* No phone number is bought. This module has no call to ``POST /v1/numbers``
  and must never gain one without a written owner decision on the number and
  the monthly cost.
* No outbound call is placed by any route. ``place_outbound_call`` exists only
  so the path can be tested. It refuses unless the flag is on, an API key is
  set, and a provisioned number id is configured.
* Inbound voice turns are answered with a fixed sentence, never with model
  output, until the owner approves a conversational path.

Webhook signature (AgentPhone docs): header ``X-Webhook-Signature`` is
``sha256=<hex>`` over ``"{X-Webhook-Timestamp}.{raw_body}"`` with HMAC-SHA256,
and the timestamp must be within 5 minutes.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

API_BASE = "https://api.agentphone.ai"
SIGNATURE_TOLERANCE_S = 300
INBOUND_REPLY = (
    "HOPEFX AI Core is not connected to phone calls yet. "
    "Please use the app or the website. Goodbye."
)
_E164 = re.compile(r"^\+[1-9]\d{7,14}$")
_TRUE = {"1", "true", "yes", "on"}


class TelephonyDisabled(RuntimeError):
    """The telephony flag is off. Nothing is sent and nothing is bought."""


class TelephonyNotProvisioned(RuntimeError):
    """The flag is on, but the API key or a provisioned number id is missing."""


class SignatureError(ValueError):
    """The webhook signature, timestamp or secret did not check out."""


@dataclass(frozen=True)
class AgentPhoneSettings:
    enabled: bool
    api_key: str
    webhook_secret: str
    agent_id: str
    number_id: str

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> AgentPhoneSettings:
        e = os.environ if env is None else env
        return cls(
            enabled=e.get("AGENTPHONE_ENABLED", "false").strip().lower() in _TRUE,
            api_key=e.get("AGENTPHONE_API_KEY", "").strip(),
            webhook_secret=e.get("AGENTPHONE_WEBHOOK_SECRET", "").strip(),
            agent_id=e.get("AGENTPHONE_AGENT_ID", "").strip(),
            number_id=e.get("AGENTPHONE_NUMBER_ID", "").strip(),
        )


def verify_signature(
    raw_body: bytes,
    *,
    timestamp: str | None,
    signature: str | None,
    secret: str,
    now: float | None = None,
    tolerance_s: int = SIGNATURE_TOLERANCE_S,
) -> None:
    """Raise ``SignatureError`` unless the delivery is authentic and fresh.

    Fails closed: an empty secret, a missing header, a stale timestamp or a
    digest mismatch all raise.
    """
    if not secret:
        raise SignatureError("webhook secret is not configured")
    if not timestamp or not signature:
        raise SignatureError("missing signature headers")
    try:
        sent_at = int(timestamp)
    except ValueError as exc:
        raise SignatureError("timestamp is not an integer") from exc
    current = time.time() if now is None else now
    if abs(current - sent_at) > tolerance_s:
        raise SignatureError("timestamp outside the replay window")
    if not signature.startswith("sha256="):
        raise SignatureError("signature must be sha256=<hex>")
    signed = f"{timestamp}.".encode() + raw_body
    expected = hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature[len("sha256=") :]):
        raise SignatureError("digest mismatch")


@dataclass(frozen=True)
class NormalizedEvent:
    kind: str  # "voice_turn" | "call_ended" | "ignored"
    call_id: str = ""
    from_number: str = ""
    transcript: str = ""
    duration_s: int | None = None
    summary: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


def parse_event(payload: Mapping[str, Any]) -> NormalizedEvent:
    """Reduce one webhook body to what the AI Core needs. Only voice is handled.

    Transcripts are returned to the caller in memory. This module does not
    persist them.
    """
    event = str(payload.get("event", ""))
    channel = str(payload.get("channel", ""))
    data = payload.get("data") or {}
    if not isinstance(data, Mapping):
        return NormalizedEvent(kind="ignored")
    if event == "agent.message" and channel == "voice":
        return NormalizedEvent(
            kind="voice_turn",
            call_id=str(data.get("callId", "")),
            from_number=str(data.get("from", "")),
            transcript=str(data.get("transcript", "")),
        )
    if event == "agent.call_ended" and channel == "voice":
        duration = data.get("durationSeconds")
        return NormalizedEvent(
            kind="call_ended",
            call_id=str(data.get("callId", "")),
            from_number=str(data.get("from", "")),
            duration_s=int(duration) if isinstance(duration, int) else None,
            summary=str(data.get("summary", "")),
        )
    return NormalizedEvent(kind="ignored")


def is_e164(number: str) -> bool:
    return bool(_E164.match(number or ""))


async def place_outbound_call(
    to_number: str,
    *,
    settings: AgentPhoneSettings,
    system_prompt: str,
    transport: Any | None = None,
) -> dict[str, Any]:
    """Place one outbound call. Not exposed by any route.

    Refuses unless the flag is on, the key is set, a provisioned number id is
    configured and the destination is E.164. ``transport`` is for tests only.
    """
    if not settings.enabled:
        raise TelephonyDisabled("AGENTPHONE_ENABLED is off")
    if not settings.api_key or not settings.number_id or not settings.agent_id:
        raise TelephonyNotProvisioned("no provisioned AgentPhone number and agent")
    if not is_e164(to_number):
        raise ValueError("destination must be E.164, e.g. +14155551234")
    import httpx

    body = {
        "agentId": settings.agent_id,
        "toNumber": to_number,
        "fromNumberId": settings.number_id,
        "systemPrompt": system_prompt,
    }
    async with httpx.AsyncClient(base_url=API_BASE, timeout=15, transport=transport) as client:
        resp = await client.post(
            "/v1/calls",
            json=body,
            headers={"Authorization": f"Bearer {settings.api_key}"},
        )
        resp.raise_for_status()
        return resp.json()
