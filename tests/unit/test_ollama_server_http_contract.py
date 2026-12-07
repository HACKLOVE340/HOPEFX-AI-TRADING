"""The Ollama-compatible HTTP server, exercised over a real socket.

Covers routing, the auth gate, the rate limit, request-body validation and both
the non-streaming and NDJSON streaming shapes of /api/generate and /api/chat.
The model backend is replaced by a fixed reply so no model is needed.
"""

from __future__ import annotations

import http.client
import json
import threading
from http.server import ThreadingHTTPServer

import pytest

import ollama_server as srv

pytestmark = pytest.mark.unit

REPLY = "Gold is quoted per troy ounce. Position size should follow your stop distance."


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setattr(srv, "generate_response", lambda prompt, session_id=None, token="": REPLY)
    monkeypatch.setattr(srv, "stream_response", lambda prompt, session_id=None, token="": iter(["Gold is ", "quoted."]))
    monkeypatch.setattr(srv, "_AUTH_ENABLED", False)
    monkeypatch.setattr(srv._rate_limiter, "is_allowed", lambda ip: True)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), srv.OllamaHandler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    yield httpd.server_address[1]
    httpd.shutdown()
    httpd.server_close()


def _req(port, method, path, body=None, headers=None, raw=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    payload = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    h = {"Content-Type": "application/json", **(headers or {})}
    conn.request(method, path, body=payload, headers=h)
    resp = conn.getresponse()
    data = resp.read().decode()
    conn.close()
    return resp.status, data


@pytest.mark.parametrize(
    ("path", "key"), [("/", "message"), ("/api/tags", "models"), ("/api/version", "version"), ("/api/ps", "models")]
)
def test_get_routes_answer(server, path, key):
    status, data = _req(server, "GET", path)
    assert status == 200 and key in json.loads(data)


def test_unknown_paths_are_404(server):
    assert _req(server, "GET", "/nope")[0] == 404
    assert _req(server, "POST", "/nope", {})[0] == 404


def test_generate_returns_the_reply_and_counts(server):
    status, data = _req(server, "POST", "/api/generate", {"prompt": "what is a lot?"})
    body = json.loads(data)
    assert status == 200 and body["response"] == REPLY and body["done"] is True
    assert body["prompt_eval_count"] == len("what is a lot?") and body["eval_count"] == len(REPLY)


def test_generate_streams_ndjson_and_ends_with_done(server):
    status, data = _req(server, "POST", "/api/generate", {"prompt": "hi", "stream": True})
    lines = [json.loads(x) for x in data.strip().splitlines()]
    assert status == 200
    assert [c["response"] for c in lines[:-1]] == ["Gold is ", "quoted."]
    assert lines[-1]["done"] is True and lines[-1]["eval_count"] == len("Gold is quoted.")


@pytest.mark.parametrize("body", [{}, {"prompt": 7}, {"prompt": ""}])
def test_generate_refuses_a_missing_or_non_string_prompt(server, body):
    assert _req(server, "POST", "/api/generate", body)[0] == 400


def test_chat_answers_the_last_user_message(server):
    msgs = [
        {"role": "user", "content": "first"},
        {"role": "assistant", "content": "x"},
        {"role": "user", "content": "q"},
    ]
    status, data = _req(server, "POST", "/api/chat", {"messages": msgs})
    body = json.loads(data)
    assert status == 200 and body["message"] == {"role": "assistant", "content": REPLY}


def test_chat_streams_assistant_chunks(server):
    status, data = _req(server, "POST", "/api/chat", {"messages": [{"role": "user", "content": "q"}], "stream": True})
    lines = [json.loads(x) for x in data.strip().splitlines()]
    assert status == 200 and lines[0]["message"]["content"] == "Gold is " and lines[-1]["done"] is True


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"messages": "not a list"},
        {"messages": [{"role": "assistant", "content": "only me"}]},
        {"messages": [{"role": "user", "content": "x"}] * (srv.MAX_HISTORY_TURNS * 2 + 1)},
    ],
)
def test_chat_refuses_malformed_conversations(server, body):
    assert _req(server, "POST", "/api/chat", body)[0] == 400


def test_invalid_json_and_oversized_bodies_are_400(server):
    assert _req(server, "POST", "/api/generate", raw=b"{not json")[0] == 400
    status, data = _req(
        server, "POST", "/api/generate", raw=b"{}", headers={"Content-Length": str(srv.MAX_REQUEST_SIZE + 1)}
    )
    assert status == 400 and "too large" in data


def test_inference_requires_the_token_when_auth_is_on(server, monkeypatch):
    monkeypatch.setattr(srv, "_AUTH_ENABLED", True)
    monkeypatch.setattr(srv, "_AUTH_TOKEN", "tok-123")
    assert _req(server, "POST", "/api/generate", {"prompt": "hi"})[0] == 401
    assert _req(server, "POST", "/api/generate", {"prompt": "hi"}, {"Authorization": "Bearer wrong"})[0] == 401
    assert _req(server, "POST", "/api/generate", {"prompt": "hi"}, {"Authorization": "Bearer tok-123"})[0] == 200
    assert _req(server, "POST", "/api/generate", {"prompt": "hi"}, {"X-Access-Token": "tok-123"})[0] == 200


def test_the_rate_limit_answers_429(server, monkeypatch):
    monkeypatch.setattr(srv._rate_limiter, "is_allowed", lambda ip: False)
    status, data = _req(server, "POST", "/api/generate", {"prompt": "hi"})
    assert status == 429 and "Rate limit" in data
