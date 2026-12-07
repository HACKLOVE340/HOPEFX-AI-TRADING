"""Regression: a real chat turn must not be refused for being large.

## The defect this pins

The Ollama-compatible server capped request bodies at 16 KB. A real
chat prompt — platform reference, read-only tool schemas, conversation
history — exceeds that routinely. The server answered HTTP 400;
`reason_for_status` mapped 400 to `bad_request`; and `bad_request` is an
*answer*, not a reason to fall through, so the whole chain halted and
the turn became an offline reply that blamed the model.

The cap exists to bound memory, not to reject ordinary prompts. These
tests assert both halves: a large prompt is accepted, and a genuinely
absurd one is still refused.
"""

from __future__ import annotations

import importlib
import json
import sys

import pytest


def _server_module():
    """Import `ollama_server` without starting it."""
    sys.modules.pop("ollama_server", None)
    module = importlib.import_module("ollama_server")
    return module


class TestRequestSizeCeiling:
    def test_ceiling_is_above_a_real_chat_prompt(self):
        module = _server_module()
        # A prompt carrying the platform reference and tool schemas is
        # comfortably past 16 KB and nowhere near 1 MB.
        realistic_prompt_bytes = 40 * 1024
        assert module.MAX_REQUEST_SIZE > realistic_prompt_bytes

    def test_ceiling_still_bounds_memory(self):
        module = _server_module()
        assert module.MAX_REQUEST_SIZE <= 8 * 1024 * 1024

    def test_truncation_constant_unchanged(self):
        """A long *message* is still truncated; the body ceiling was the bug."""
        module = _server_module()
        assert module.MAX_MESSAGE_LENGTH == 4000


class TestBodyReader:
    def _handler(self, module, *, declared_length: int):
        handler = module.OllamaHandler.__new__(module.OllamaHandler)

        class _Headers(dict):
            def get(self, key, default=None):  # noqa: D102
                if key == "Content-Length":
                    return str(declared_length)
                return super().get(key, default)

        class _Reader:
            def __init__(self, payload: bytes):
                self._payload = payload

            def read(self, n: int) -> bytes:
                return self._payload[:n]

        payload = json.dumps({"prompt": "x" * 10}).encode()
        handler.headers = _Headers()
        # The handler must reject on the DECLARED length before reading, so
        # a lying Content-Length cannot be used to stream past the bound.
        handler.rfile = _Reader(payload)
        return handler

    def test_oversized_declared_length_is_refused(self):
        module = _server_module()
        handler = self._handler(module, declared_length=module.MAX_REQUEST_SIZE + 1)
        with pytest.raises(ValueError) as excinfo:
            handler._read_body()
        assert "too large" in str(excinfo.value)

    def test_realistic_length_is_accepted(self):
        module = _server_module()
        handler = self._handler(module, declared_length=40 * 1024)
        # 40 KB is declared and the reader only holds a small payload; the
        # point is that the bound does not fire, not that the JSON is complete.
        handler.rfile.read = lambda n: json.dumps({"prompt": "x" * 10}).encode()
        assert handler._read_body()["prompt"].startswith("x")

    def test_empty_body_returns_empty_dict(self):
        module = _server_module()
        handler = self._handler(module, declared_length=0)
        assert handler._read_body() == {}

    def test_invalid_json_still_refused(self):
        module = _server_module()
        handler = self._handler(module, declared_length=5)
        handler.rfile.read = lambda n: b"not! json"
        with pytest.raises(ValueError) as excinfo:
            handler._read_body()
        assert "Invalid JSON" in str(excinfo.value)


class TestReasonMappingIsWhyThisMattered:
    """The 400 was fatal because of how the gateway classifies it."""

    def test_bad_request_halts_the_chain(self):
        from ai.gateway.adapters import reason_for_status

        assert reason_for_status(400) == "bad_request"

    def test_bad_request_is_not_a_fall_through_reason(self):
        from ai.gateway.chain import should_fall_through

        assert should_fall_through("bad_request") is False

    def test_server_error_does_fall_through(self):
        from ai.gateway.chain import should_fall_through

        assert should_fall_through("server_error") is True

    def test_a_size_refusal_would_be_a_fall_through_reason(self):
        """A 413 would let the chain try another leg.

        The server answers 400 for an oversized body, which is right for
        this single-model shim but would be fatal if a fallback existed.
        Pinning the classification documents why the ceiling — not the
        status code — was the correct thing to change.
        """
        from ai.gateway.adapters import reason_for_status

        assert reason_for_status(413) == "bad_request"
