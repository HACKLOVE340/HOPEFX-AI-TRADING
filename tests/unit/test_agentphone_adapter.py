"""AgentPhone adapter: flagged off, no number bought, no call placed by default."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ai.telephony import agentphone as ap
from api import telephony_webhook as tw

SECRET = "whsec_test_value"
NOW = 1_800_000_000.0
ROOT = Path(__file__).resolve().parents[2]


def _sign(body: bytes, ts: str, secret: str = SECRET) -> str:
    digest = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def _settings(
    *,
    enabled: bool = True,
    api_key: str = "ap_test",
    webhook_secret: str = SECRET,
    agent_id: str = "agt_1",
    number_id: str = "",
) -> ap.AgentPhoneSettings:
    return ap.AgentPhoneSettings(
        enabled=enabled,
        api_key=api_key,
        webhook_secret=webhook_secret,
        agent_id=agent_id,
        number_id=number_id,
    )


# ── flag and settings ────────────────────────────────────────────────────────


def test_flag_is_off_when_unset():
    assert ap.AgentPhoneSettings.from_env({}).enabled is False


@pytest.mark.parametrize("value", ["1", "true", "YES", " on "])
def test_flag_accepts_truthy_values(value):
    assert ap.AgentPhoneSettings.from_env({"AGENTPHONE_ENABLED": value}).enabled is True


@pytest.mark.parametrize("value", ["", "0", "no", "off", "enabled-please"])
def test_flag_rejects_everything_else(value):
    assert ap.AgentPhoneSettings.from_env({"AGENTPHONE_ENABLED": value}).enabled is False


# ── signature ────────────────────────────────────────────────────────────────


def test_valid_signature_passes():
    body = b'{"event":"agent.message"}'
    timestamp = str(int(NOW))
    signature = _sign(body, timestamp)
    assert ap.verify_signature(body, timestamp=timestamp, signature=signature, secret=SECRET, now=NOW) is None


def test_tampered_body_is_refused():
    ts = str(int(NOW))
    sig = _sign(b'{"a":1}', ts)
    with pytest.raises(ap.SignatureError, match="digest"):
        ap.verify_signature(b'{"a":2}', timestamp=ts, signature=sig, secret=SECRET, now=NOW)


def test_wrong_secret_is_refused():
    ts = str(int(NOW))
    with pytest.raises(ap.SignatureError):
        ap.verify_signature(b"{}", timestamp=ts, signature=_sign(b"{}", ts, "other"), secret=SECRET, now=NOW)


def test_stale_timestamp_is_refused_even_with_a_valid_digest():
    ts = str(int(NOW) - 301)
    with pytest.raises(ap.SignatureError, match="replay window"):
        ap.verify_signature(b"{}", timestamp=ts, signature=_sign(b"{}", ts), secret=SECRET, now=NOW)


def test_empty_secret_fails_closed():
    ts = str(int(NOW))
    with pytest.raises(ap.SignatureError, match="not configured"):
        ap.verify_signature(b"{}", timestamp=ts, signature=_sign(b"{}", ts, ""), secret="", now=NOW)


@pytest.mark.parametrize("ts,sig", [(None, "sha256=ab"), ("123", None), ("abc", "sha256=ab"), ("123", "md5=ab")])
def test_malformed_headers_are_refused(ts, sig):
    with pytest.raises(ap.SignatureError):
        ap.verify_signature(b"{}", timestamp=ts, signature=sig, secret=SECRET, now=123.0)


# ── events ───────────────────────────────────────────────────────────────────


def test_voice_turn_is_parsed():
    ev = ap.parse_event(
        {
            "event": "agent.message",
            "channel": "voice",
            "data": {"callId": "call_1", "from": "+15559876543", "transcript": "hello"},
        }
    )
    assert (ev.kind, ev.call_id, ev.from_number, ev.transcript) == ("voice_turn", "call_1", "+15559876543", "hello")


def test_call_ended_is_parsed():
    ev = ap.parse_event(
        {"event": "agent.call_ended", "channel": "voice", "data": {"callId": "c", "durationSeconds": 330}}
    )
    assert ev.kind == "call_ended" and ev.duration_s == 330


@pytest.mark.parametrize(
    "payload",
    [
        {"event": "agent.message", "channel": "sms", "data": {"message": "hi"}},
        {"event": "agent.reaction", "channel": "imessage", "data": {}},
        {"event": "agent.message", "channel": "voice", "data": "not-a-dict"},
        {},
    ],
)
def test_other_events_are_ignored(payload):
    assert ap.parse_event(payload).kind == "ignored"


# ── E.164 and outbound gate ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    "number,ok", [("+14155551234", True), ("4155551234", False), ("+1 415 555 1234", False), ("", False)]
)
def test_e164(number, ok):
    assert ap.is_e164(number) is ok


def test_outbound_refuses_when_flag_off():
    with pytest.raises(ap.TelephonyDisabled):
        asyncio.run(
            ap.place_outbound_call(
                "+14155551234", settings=_settings(enabled=False, number_id="num_1"), system_prompt="x"
            )
        )


def test_outbound_refuses_without_a_provisioned_number():
    with pytest.raises(ap.TelephonyNotProvisioned):
        asyncio.run(ap.place_outbound_call("+14155551234", settings=_settings(number_id=""), system_prompt="x"))


def test_outbound_refuses_bad_destination():
    with pytest.raises(ValueError):
        asyncio.run(ap.place_outbound_call("4155551234", settings=_settings(number_id="num_1"), system_prompt="x"))


def test_outbound_sends_when_provisioned_and_on():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"id": "call_9", "status": "queued"})

    out = asyncio.run(
        ap.place_outbound_call(
            "+14155551234",
            settings=_settings(number_id="num_1"),
            system_prompt="Say hello.",
            transport=httpx.MockTransport(handler),
        )
    )
    assert out["id"] == "call_9"
    assert seen["url"] == "https://api.agentphone.ai/v1/calls"
    assert seen["auth"] == "Bearer ap_test"
    assert seen["body"]["toNumber"] == "+14155551234" and seen["body"]["fromNumberId"] == "num_1"


def test_module_has_no_number_purchase_path():
    source = (ROOT / "ai" / "telephony" / "agentphone.py").read_text()
    assert '"/v1/numbers"' not in source
    assert "numbers.buy(" not in source
    assert not hasattr(ap, "buy_number")
    assert not hasattr(ap, "provision_number")


# ── webhook route ────────────────────────────────────────────────────────────


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(tw, "_seen", type(tw._seen)())
    app = FastAPI()
    app.include_router(tw.router)
    return TestClient(app)


def _env(monkeypatch, **over):
    values = {"AGENTPHONE_ENABLED": "true", "AGENTPHONE_WEBHOOK_SECRET": SECRET}
    values.update(over)
    for k, v in values.items():
        monkeypatch.setenv(k, v)


def _post(client, payload: dict, *, ts: str | None = None, secret: str = SECRET, delivery: str = "dlv_1"):
    body = json.dumps(payload).encode()
    ts = ts or str(int(__import__("time").time()))
    headers = {
        "X-Webhook-Timestamp": ts,
        "X-Webhook-Signature": _sign(body, ts, secret),
        "X-Webhook-ID": delivery,
        "Content-Type": "application/json",
    }
    return client.post("/api/telephony/agentphone/webhook", content=body, headers=headers)


VOICE = {
    "event": "agent.message",
    "channel": "voice",
    "data": {"callId": "c1", "from": "+15559876543", "transcript": "hi"},
}


def test_route_is_503_while_flag_is_off(client, monkeypatch):
    monkeypatch.delenv("AGENTPHONE_ENABLED", raising=False)
    assert _post(client, VOICE).status_code == 503


def test_route_refuses_bad_signature(client, monkeypatch):
    _env(monkeypatch)
    assert _post(client, VOICE, secret="forged").status_code == 403


def test_route_answers_voice_turn_with_fixed_sentence(client, monkeypatch):
    _env(monkeypatch)
    r = _post(client, VOICE)
    assert r.status_code == 200
    assert r.json() == {"text": ap.INBOUND_REPLY, "hangup": True}


def test_route_drops_replayed_delivery(client, monkeypatch):
    _env(monkeypatch)
    assert _post(client, VOICE, delivery="dlv_same").status_code == 200
    assert _post(client, VOICE, delivery="dlv_same").json() == {"ok": True, "duplicate": True}


def test_route_accepts_call_ended(client, monkeypatch):
    _env(monkeypatch)
    r = _post(client, {"event": "agent.call_ended", "channel": "voice", "data": {"callId": "c1", "durationSeconds": 5}})
    assert r.status_code == 200 and r.json() == {"ok": True}


def test_route_rejects_non_object_body(client, monkeypatch):
    _env(monkeypatch)
    body = b"[1,2]"
    ts = str(int(__import__("time").time()))
    r = client.post(
        "/api/telephony/agentphone/webhook",
        content=body,
        headers={"X-Webhook-Timestamp": ts, "X-Webhook-Signature": _sign(body, ts), "X-Webhook-ID": "dlv_arr"},
    )
    assert r.status_code == 400
