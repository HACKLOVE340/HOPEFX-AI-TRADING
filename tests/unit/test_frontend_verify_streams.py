"""``ai.observability.frontend_verify`` against a faked ``urllib`` transport.

No socket is opened: ``urllib.request.urlopen`` is replaced by a fake that
yields NDJSON lines (or a single JSON body), so each verdict branch (pass,
single-chunk, empty, too short, no ``done``, transport error) is exercised.
"""

from __future__ import annotations

import json

import pytest

from ai.observability import frontend_verify
from ai.observability.frontend_verify import (
    FrontendVerificationReport,
    FrontendVerifier,
    StreamVerificationResult,
)

pytestmark = pytest.mark.unit

MIN = frontend_verify._MIN_CONTENT_CHARS


class FakeResp:
    def __init__(self, lines=None, body=b""):
        self._lines = lines or []
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __iter__(self):
        return iter(self._lines)

    def read(self):
        return self._body


def ndjson(*chunks, blank=False):
    lines = [(json.dumps(c) + "\n").encode() for c in chunks]
    if blank:
        lines.insert(1, b"\n")
    return lines


def install(monkeypatch, resp=None, exc=None):
    seen = {}

    def fake_urlopen(req, timeout=None):
        seen["url"] = req.full_url
        seen["method"] = req.get_method()
        seen["body"] = json.loads(req.data.decode())
        seen["timeout"] = timeout
        if exc:
            raise exc
        return resp

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    return seen


def good_generate_chunks():
    word = "x" * (MIN + 5)
    return [
        {"response": word, "done": False},
        {"response": " more", "done": False},
        {"response": "", "done": True},
    ]


class TestVerifyStreaming:
    def test_pass_on_incremental_stream_with_done(self, monkeypatch):
        seen = install(monkeypatch, FakeResp(ndjson(*good_generate_chunks(), blank=True)))
        res = FrontendVerifier("http://h:1/").verify_streaming(prompt="hi")
        assert res.passed is True
        assert res.errors == []
        assert res.total_chunks == 3
        assert res.chunks_are_incremental is True
        assert res.content_integrity is True
        assert res.reconstructed_text.startswith("x" * MIN)
        assert res.first_chunk_ms == pytest.approx(res.total_duration_ms / 3)
        assert seen["url"] == "http://h:1/api/generate"
        assert seen["method"] == "POST"
        assert seen["body"]["prompt"] == "hi"
        assert seen["body"]["stream"] is True

    def test_single_blob_is_not_incremental(self, monkeypatch):
        install(monkeypatch, FakeResp(ndjson({"response": "y" * (MIN + 10), "done": True})))
        res = FrontendVerifier().verify_streaming()
        assert res.passed is False
        assert res.chunks_are_incremental is False
        assert any("Only 1 content chunk(s)" in e for e in res.errors)

    def test_no_chunks(self, monkeypatch):
        install(monkeypatch, FakeResp([]))
        res = FrontendVerifier().verify_streaming()
        assert res.passed is False
        assert res.errors == ["No chunks received"]
        assert res.total_chunks == 0

    def test_short_content_and_missing_done_are_both_reported(self, monkeypatch):
        install(monkeypatch, FakeResp(ndjson({"response": "a"}, {"response": "b"})))
        res = FrontendVerifier().verify_streaming()
        assert res.passed is False
        assert res.content_integrity is False
        assert "Reconstructed content is too short" in res.errors
        assert "No 'done' chunk received" in res.errors

    def test_malformed_json_is_a_failed_request(self, monkeypatch):
        install(monkeypatch, FakeResp([b"not json\n"]))
        res = FrontendVerifier().verify_streaming()
        assert res.passed is False
        assert res.errors[0].startswith("Request failed:")

    def test_transport_error_is_captured(self, monkeypatch):
        install(monkeypatch, exc=OSError("refused"))
        res = FrontendVerifier().verify_streaming()
        assert res.passed is False
        assert res.errors == ["Request failed: refused"]


class TestVerifyChatStreaming:
    def test_chat_shape_uses_message_content(self, monkeypatch):
        chunks = [
            {"message": {"content": "z" * (MIN + 3)}, "done": False},
            {"message": {"content": " tail"}, "done": False},
            {"message": {"content": ""}, "done": True},
        ]
        seen = install(monkeypatch, FakeResp(ndjson(*chunks)))
        res = FrontendVerifier("http://h:1").verify_chat_streaming("What is RSI?")
        assert res.passed is True
        assert res.endpoint == "/api/chat"
        assert res.reconstructed_text == "z" * (MIN + 3) + " tail"
        assert seen["url"] == "http://h:1/api/chat"
        assert seen["body"]["messages"] == [{"role": "user", "content": "What is RSI?"}]

    def test_chat_no_chunks(self, monkeypatch):
        install(monkeypatch, FakeResp([]))
        res = FrontendVerifier().verify_chat_streaming()
        assert res.passed is False
        assert res.errors == ["No chunks received"]

    def test_chat_single_chunk_missing_done(self, monkeypatch):
        install(monkeypatch, FakeResp(ndjson({"response": "q"})))
        res = FrontendVerifier()._verify_endpoint("/x", {"a": 1})
        assert res.endpoint == "/x"  # label defaults to the endpoint
        assert res.passed is False
        assert "No 'done' chunk received" in res.errors
        assert any("Only 1 content chunk(s)" in e for e in res.errors)

    def test_chat_transport_error(self, monkeypatch):
        install(monkeypatch, exc=TimeoutError("slow"))
        res = FrontendVerifier().verify_chat_streaming()
        assert res.passed is False
        assert res.errors == ["Request failed: slow"]


class TestVerifyNonStreaming:
    def test_pass_on_full_body_with_done(self, monkeypatch):
        body = json.dumps({"response": "w" * (MIN + 1), "done": True}).encode()
        seen = install(monkeypatch, FakeResp(body=body))
        res = FrontendVerifier().verify_non_streaming("What is leverage?")
        assert res.passed is True
        assert res.total_chunks == 1
        assert res.total_bytes == MIN + 1
        assert seen["body"]["stream"] is False

    def test_short_response_fails(self, monkeypatch):
        body = json.dumps({"response": "no", "done": True}).encode()
        install(monkeypatch, FakeResp(body=body))
        res = FrontendVerifier().verify_non_streaming()
        assert res.passed is False
        assert res.errors == ["Response too short"]

    def test_long_but_not_done_fails_without_error_text(self, monkeypatch):
        body = json.dumps({"response": "w" * (MIN + 1)}).encode()
        install(monkeypatch, FakeResp(body=body))
        res = FrontendVerifier().verify_non_streaming()
        assert res.passed is False
        assert res.errors == []

    def test_transport_error(self, monkeypatch):
        install(monkeypatch, exc=OSError("down"))
        res = FrontendVerifier().verify_non_streaming()
        assert res.passed is False
        assert res.errors == ["Request failed: down"]


class TestFullReport:
    def test_run_full_verification_aggregates(self, monkeypatch):
        v = FrontendVerifier()
        ok = StreamVerificationResult(endpoint="a", passed=True)
        bad = StreamVerificationResult(endpoint="b", passed=False, errors=["e"])
        monkeypatch.setattr(v, "verify_streaming", lambda: ok)
        monkeypatch.setattr(v, "verify_chat_streaming", lambda: bad)
        monkeypatch.setattr(v, "verify_non_streaming", lambda: ok)
        report = v.run_full_verification()
        assert isinstance(report, FrontendVerificationReport)
        assert (report.total, report.passed, report.failed) == (3, 2, 1)
        d = report.to_dict()
        assert d["total"] == 3 and d["passed"] == 2 and d["failed"] == 1
        assert [r["endpoint"] for r in d["results"]] == ["a", "b", "a"]
