"""Readiness must not say "ready" while every authenticated request is refused.

F-33: with the shared token-revocation store unreachable, the bearer dependency
fails closed — correctly, because a token whose revocation status is unknown must
not be accepted — and answers **503** to *every* authenticated request. Readiness
answered **200** in exactly that state, because its `redis` component is only
critical in production and the EventBus falls back in-process. A load balancer
therefore kept sending traffic to an instance that could serve nobody, and the
operator's first symptom was a login that "worked" followed by a signed-out app.

The controls here are the two halves of the fix and the invariant that joins
them:

* the store's own probe answers honestly (reachable / connected-but-silent /
  unreachable), rather than raising or defaulting to "fine";
* readiness carries that answer as a **critical** component, so the state that
  refuses every request is the state that fails the probe;
* the 503 a client receives names the dependency, from one shared message, so an
  operator reads the cause instead of guessing.

The invariant test is deliberate: a probe that is red while requests succeed, or
green while they are refused, is the defect, not either half on its own.
"""

from __future__ import annotations

import os
import time
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi import HTTPException

pytestmark = pytest.mark.unit

# Same reason as the review-surface suite: the default limit's counter is
# Redis-backed and shared across processes, and these controls assert on status
# codes for a handful of requests — they would otherwise fail on a machine where a
# browser pass had just run, for a reason that has nothing to do with the code.
os.environ["RATE_LIMIT_DEFAULT_ENABLED"] = "false"


# ── The store's own probe ────────────────────────────────────────────────────


def _blacklist_without_redis():
    """A blacklist that has just tried and failed to reach Redis.

    ``_last_attempt`` is set to *now* so the forced readiness attempt backs off
    the way it would under a probe storm — the state has to be reported from a
    stale connection, which is the real failure mode (Redis disappears between
    probes).
    """
    from auth.service import _TokenBlacklist

    bl = _TokenBlacklist.__new__(_TokenBlacklist)
    bl._redis = None
    bl._mem = set()
    bl._last_attempt = time.monotonic()
    return bl


def test_status_reports_false_when_the_store_cannot_be_reached():
    ok, detail = _blacklist_without_redis().status()

    assert ok is False
    # The message must carry the consequence, not just the state: this is the
    # string an operator reads in `/api/health/ready` after being signed out.
    assert "refused" in detail or "unreachable" in detail


def test_status_reports_false_when_the_client_is_connected_but_not_answering():
    class _Silent:
        def exists(self, _key):
            raise ConnectionError("connection reset by peer")

    bl = _blacklist_without_redis()
    bl._redis = _Silent()

    ok, detail = bl.status()

    assert ok is False
    assert "not answering" in detail


def test_status_reports_true_when_the_store_answers():
    class _Answering:
        def __init__(self):
            self.asked: list[str] = []

        def exists(self, key):
            self.asked.append(key)
            return False

    client = _Answering()
    bl = _blacklist_without_redis()
    bl._redis = client

    ok, detail = bl.status()

    assert ok is True
    assert detail == "store reachable"
    # It must actually ask the store. A probe that reports "reachable" without a
    # round trip is the thing this test exists to catch.
    assert len(client.asked) == 1
    assert client.asked[0].startswith("revoked:")


def test_the_probe_does_not_raise_even_when_it_cannot_connect(monkeypatch):
    """Readiness must get an answer, not an exception.

    ``_try_connect`` is where the socket work happens; a store that is down at
    the TCP level takes exactly this path.
    """
    monkeypatch.setattr(
        "auth.service._TokenBlacklist._try_connect", lambda self, force=False: None
    )
    ok, detail = _blacklist_without_redis().status()

    assert ok is False
    assert isinstance(detail, str) and detail


def test_the_readiness_probe_delegates_to_the_live_blacklist(monkeypatch):
    """No cache, no default: the probe asks the object the request path uses.

    Without this, `revocation_store_status()` could answer "reachable" from a
    constant and every other control here would stay green — they patch the
    function itself, which is exactly how a delegation defect hides.
    """

    class _Stub:
        def __init__(self, answer):
            self.answer = answer
            self.calls = 0

        def status(self):
            self.calls += 1
            return self.answer

    stub = _Stub((False, "token revocation store unreachable — requests are refused"))
    monkeypatch.setattr("auth.service._blacklist", stub)

    from auth.service import revocation_store_status

    assert revocation_store_status() == (False, "token revocation store unreachable — requests are refused")
    assert stub.calls == 1


# ── Readiness carries it, as a critical component ────────────────────────────


@pytest.fixture(scope="module")
def client():
    import os

    os.environ.setdefault("STARTUP_GATE", "false")
    from fastapi.testclient import TestClient

    from app import app

    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def _ready(client):
    response = client.get("/api/health/ready")
    return response.status_code, response.json()


def test_readiness_goes_503_when_the_revocation_store_cannot_answer(client, monkeypatch):
    monkeypatch.setattr(
        "auth.service.revocation_store_status",
        lambda: (False, "token revocation store unreachable — authenticated requests are refused"),
    )

    status_code, body = _ready(client)

    assert status_code == 503
    assert "token_revocation" in body["failed_critical"]
    component = next(c for c in body["components"] if c["name"] == "token_revocation")
    assert component["status"] == "down"
    assert component["critical"] is True


def test_readiness_reports_the_component_healthy_when_the_store_answers(client, monkeypatch):
    monkeypatch.setattr("auth.service.revocation_store_status", lambda: (True, "store reachable"))

    _status_code, body = _ready(client)

    component = next(c for c in body["components"] if c["name"] == "token_revocation")
    assert component["status"] == "healthy"
    # The invariant, not the environment's overall verdict: this sandbox has no
    # guaranteed database, so the test asserts the *relationship* — ready is
    # exactly "no critical component failed" — rather than a bare 200.
    assert body["ready"] is (body["failed_critical"] == [])
    assert "token_revocation" not in body["failed_critical"]


def test_the_component_is_critical_even_in_development(client, monkeypatch):
    """`redis` is non-critical outside production; this one cannot be.

    In development the EventBus falls back in-process, which is why `redis` is
    allowed to be down; the revocation check does not fall back, so an
    environment-dependent `critical` flag here would reintroduce F-33 on the
    developer's machine — where it was found.
    """
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setattr("auth.service.revocation_store_status", lambda: (False, "unreachable"))

    _status_code, body = _ready(client)

    redis_component = next(c for c in body["components"] if c["name"] == "redis")
    token_component = next(c for c in body["components"] if c["name"] == "token_revocation")
    assert redis_component["critical"] is False
    assert token_component["critical"] is True


# ── The 503 names the dependency ─────────────────────────────────────────────


def _access_token() -> str:
    from auth.service import _get_secret

    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": "user-1",
            "type": "access",
            "jti": "jti-f33",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=5)).timestamp()),
        },
        _get_secret(),
        algorithm="HS256",
    )


def test_the_503_a_client_receives_names_the_dependency(monkeypatch):
    from api.auth import _decode_token
    from auth.service import AUTH_STORE_UNAVAILABLE_DETAIL, TokenRevocationUnavailable

    monkeypatch.setattr(
        "auth.service.is_access_token_revoked",
        lambda _jti: (_ for _ in ()).throw(TokenRevocationUnavailable("redis down")),
    )

    with pytest.raises(HTTPException) as exc:
        _decode_token(_access_token())

    assert exc.value.status_code == 503
    # One message, five call sites: the string the client sees is the constant,
    # so a reworded detail cannot drift away from what the tests pin.
    assert exc.value.detail == AUTH_STORE_UNAVAILABLE_DETAIL
    assert "revocation" in str(exc.value.detail)


def test_the_denied_state_and_the_readiness_state_are_the_same_state(client, monkeypatch):
    """The finding's own acceptance criterion, asserted in one place.

    Patch the store's probe *and* the request path from the same cause, then
    require both to report the outage. Either one alone can be right while the
    platform is unusable.
    """
    from api.auth import _decode_token
    from auth.service import TokenRevocationUnavailable

    monkeypatch.setattr("auth.service.revocation_store_status", lambda: (False, "unreachable"))
    monkeypatch.setattr(
        "auth.service.is_access_token_revoked",
        lambda _jti: (_ for _ in ()).throw(TokenRevocationUnavailable("redis down")),
    )

    status_code, body = _ready(client)
    assert status_code == 503 and "token_revocation" in body["failed_critical"]

    with pytest.raises(HTTPException) as exc:
        _decode_token(_access_token())
    assert exc.value.status_code == 503

    # And the reverse: with the store answering, neither half reports an outage.
    monkeypatch.setattr("auth.service.revocation_store_status", lambda: (True, "store reachable"))
    monkeypatch.setattr("auth.service.is_access_token_revoked", lambda _jti: False)

    _status_code, body = _ready(client)
    assert "token_revocation" not in body["failed_critical"]
    assert _decode_token(_access_token()).jti == "jti-f33"
