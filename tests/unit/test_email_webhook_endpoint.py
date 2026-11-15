# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The SendGrid webhook endpoint, exercised rather than assumed.

`core/email_webhook.py` was excluded from coverage measurement on the ground
that "no unit test imports it". `tests/unit/test_email_webhook_signature.py`
then began importing it — three cases over `_verify_sendgrid_signature` — so the
ground expired while the exclusion stayed, and the module measured 27.66%: the
signature check was tested, the handler around it was not. The handler is the
part that decides whether an unauthenticated POST may write to the suppression
table, so this file covers it and the exclusion is lifted.

What is pinned:

* the endpoint is mounted, and is deliberately absent from the OpenAPI schema
  (`include_in_schema=False`) so it is not discoverable by a client generator;
* with verification on, a request is accepted only with a signature over
  `timestamp + body` from the configured P-256 public key — an unset key, missing
  headers and a bad signature are all 403, and each has its own message;
* `SENDGRID_WEBHOOK_VERIFY=false` is the local-development escape hatch and
  requires no key;
* payload handling — invalid JSON is 400, a single object is treated as a
  one-event list, and only bounce/spam_report/unsubscribe/group_unsubscribe with
  an address are recorded;
* the suppression write is idempotent (the column is unique, so the handler
  checks first), and a database failure is logged rather than turned into a 5xx:
  SendGrid retries a 5xx, and retrying a suppression that failed for a local
  database reason would not record it either.
"""

from __future__ import annotations

import base64
import json

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from fastapi.testclient import TestClient

pytestmark = [pytest.mark.unit]

PUBLIC_KEY_ENV = "SENDGRID_WEBHOOK_PUBLIC_KEY"
SIGNATURE_HEADER = "X-Twilio-Email-Event-Webhook-Signature"
TIMESTAMP_HEADER = "X-Twilio-Email-Event-Webhook-Timestamp"


def _keypair():
    key = ec.generate_private_key(ec.SECP256R1())
    der = key.public_key().public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return key, base64.b64encode(der).decode()


def _signature(key, timestamp: str, body: bytes) -> str:
    return base64.b64encode(key.sign(timestamp.encode() + body, ec.ECDSA(hashes.SHA256()))).decode()


@pytest.fixture()
def client() -> TestClient:
    from core.email_webhook import register_email_webhook

    app = FastAPI()
    register_email_webhook(app)
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture()
def signer(monkeypatch):
    """A configured key pair and a `post()` that signs the body correctly."""
    key, public_b64 = _keypair()
    monkeypatch.setenv(PUBLIC_KEY_ENV, public_b64)
    monkeypatch.delenv("SENDGRID_WEBHOOK_VERIFY", raising=False)

    def post(client: TestClient, events, timestamp: str = "1700000000", **headers):
        body = json.dumps(events).encode()
        return client.post(
            "/api/email/webhook",
            content=body,
            headers={
                SIGNATURE_HEADER: _signature(key, timestamp, body),
                TIMESTAMP_HEADER: timestamp,
                **headers,
            },
        )

    return post


@pytest.fixture()
def unverified(monkeypatch):
    """Verification off, key unset: the documented local-development mode."""
    monkeypatch.delenv(PUBLIC_KEY_ENV, raising=False)
    monkeypatch.setenv("SENDGRID_WEBHOOK_VERIFY", "false")


@pytest.fixture()
def suppression_db(tmp_path, monkeypatch):
    """A real SQLite database behind `app_state.db_engine`.

    A file, not `:memory:`. The handler opens its own session, and a memory
    database is per-connection — the request would see an empty schema and the
    write would fail with "no such table" while looking like a handler bug.
    """
    from sqlalchemy import create_engine

    from core.app_state import app_state
    from database.models import EmailSuppression

    engine = create_engine(f"sqlite:///{tmp_path / 'suppressions.db'}", future=True)
    EmailSuppression.__table__.create(engine)
    monkeypatch.setattr(app_state, "db_engine", engine)
    return engine


def test_the_route_is_mounted_but_not_advertised(client: TestClient) -> None:
    assert "/api/email/webhook" not in client.get("/openapi.json").json()["paths"]


def test_a_validly_signed_event_is_accepted(client, signer) -> None:
    response = signer(client, [{"event": "delivered", "email": "someone@example.test"}])

    assert response.status_code == 200, response.text
    assert response.json() == {"suppressed": [], "processed": 1}


def test_an_unconfigured_public_key_refuses_rather_than_trusting(client, monkeypatch) -> None:
    """A webhook with no key to verify against is an open write endpoint."""
    monkeypatch.delenv(PUBLIC_KEY_ENV, raising=False)
    monkeypatch.delenv("SENDGRID_WEBHOOK_VERIFY", raising=False)

    response = client.post("/api/email/webhook", content=b"[]")

    assert response.status_code == 403
    assert response.json()["detail"] == "Webhook signature key not configured"


def test_missing_signature_headers_are_refused(client, monkeypatch) -> None:
    _, public_b64 = _keypair()
    monkeypatch.setenv(PUBLIC_KEY_ENV, public_b64)
    monkeypatch.delenv("SENDGRID_WEBHOOK_VERIFY", raising=False)

    response = client.post("/api/email/webhook", content=b"[]")

    assert response.status_code == 403
    assert response.json()["detail"] == "Missing webhook signature headers"


def test_a_signature_from_the_wrong_key_is_refused(client, signer) -> None:
    other_key, _ = _keypair()
    body = json.dumps([{"event": "bounce", "email": "victim@example.test"}]).encode()
    timestamp = "1700000000"

    response = client.post(
        "/api/email/webhook",
        content=body,
        headers={
            SIGNATURE_HEADER: _signature(other_key, timestamp, body),
            TIMESTAMP_HEADER: timestamp,
        },
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "Invalid webhook signature"


def test_a_signature_over_a_different_body_is_refused(client, signer) -> None:
    """The signed bytes are the body bytes, not the decoded events."""
    key, _ = _keypair()
    body = json.dumps([{"event": "bounce", "email": "a@example.test"}]).encode()
    timestamp = "1700000000"

    response = client.post(
        "/api/email/webhook",
        content=body,
        headers={
            SIGNATURE_HEADER: _signature(key, timestamp, b"[]"),
            TIMESTAMP_HEADER: timestamp,
        },
    )

    assert response.status_code == 403


def test_verification_can_be_disabled_for_local_development(client, unverified) -> None:
    response = client.post("/api/email/webhook", content=json.dumps([{"event": "delivered"}]).encode())

    assert response.status_code == 200
    assert response.json()["processed"] == 1


def test_invalid_json_is_a_400(client, unverified) -> None:
    response = client.post("/api/email/webhook", content=b"not json at all")

    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid JSON payload"


def test_a_single_object_is_treated_as_one_event(client, unverified) -> None:
    response = client.post(
        "/api/email/webhook",
        content=json.dumps({"event": "delivered", "email": "one@example.test"}).encode(),
    )

    assert response.status_code == 200
    assert response.json()["processed"] == 1


def test_a_suppression_event_is_recorded_once(client, unverified, suppression_db) -> None:
    """The column is unique and SendGrid retries, so the write must be idempotent."""
    from sqlalchemy import select

    from database.models import EmailSuppression

    events = [{"event": "bounce", "email": "Bounced@Example.Test "}]

    first = client.post("/api/email/webhook", content=json.dumps(events).encode())
    second = client.post("/api/email/webhook", content=json.dumps(events).encode())

    assert first.json()["suppressed"] == ["bounced@example.test"]
    assert second.json()["suppressed"] == [], "the duplicate was recorded or counted twice"
    with suppression_db.connect() as connection:
        rows = list(connection.execute(select(EmailSuppression.email, EmailSuppression.reason)))
    assert rows == [("bounced@example.test", "bounce")]


@pytest.mark.parametrize("event_type", ["spam_report", "unsubscribe", "group_unsubscribe"])
def test_every_suppressing_event_type_is_recorded(client, unverified, suppression_db, event_type) -> None:
    response = client.post(
        "/api/email/webhook",
        content=json.dumps([{"event": event_type, "email": f"{event_type}@example.test"}]).encode(),
    )

    assert response.json()["suppressed"] == [f"{event_type}@example.test"]


@pytest.mark.parametrize(
    "event",
    [
        {"event": "delivered", "email": "delivered@example.test"},
        {"event": "bounce"},
        {"event": "bounce", "email": "   "},
        {"email": "no-event@example.test"},
        {},
    ],
)
def test_events_that_suppress_nothing_are_ignored(client, unverified, suppression_db, event) -> None:
    response = client.post("/api/email/webhook", content=json.dumps([event]).encode())

    assert response.status_code == 200
    assert response.json()["suppressed"] == []


def test_a_database_failure_is_logged_and_not_retried_by_sendgrid(client, unverified, monkeypatch) -> None:
    """A 5xx here buys a retry that cannot succeed; the event is still counted."""
    from core.app_state import app_state

    monkeypatch.setattr(app_state, "db_engine", object())

    response = client.post(
        "/api/email/webhook",
        content=json.dumps([{"event": "bounce", "email": "unrecorded@example.test"}]).encode(),
    )

    assert response.status_code == 200
    assert response.json() == {"suppressed": [], "processed": 1}


def test_no_database_configured_still_answers(client, unverified, monkeypatch) -> None:
    from core.app_state import app_state

    monkeypatch.setattr(app_state, "db_engine", None)

    response = client.post(
        "/api/email/webhook",
        content=json.dumps([{"event": "bounce", "email": "nowhere@example.test"}]).encode(),
    )

    assert response.status_code == 200
    assert response.json()["suppressed"] == []
