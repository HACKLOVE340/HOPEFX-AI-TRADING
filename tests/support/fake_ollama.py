"""An Ollama-shaped HTTP server that records what it is sent.

Real sockets, real ``OllamaAdapter``: only the model is replaced. It answers
``GET /api/tags``, ``POST /api/show`` and ``POST /api/generate`` (streaming
NDJSON, ``prompt_eval_count`` and ``eval_count`` on the final line, as Ollama
does) and keeps one record per generate call.

Nothing here claims real-hardware speed. A record carries *counted* facts (prompt
characters, the characters it shares with the previous prompt for the same
model, the options and ``keep_alive`` it was sent) and a *modelled* column: the
seconds a prefill would take at ``prefill_tps`` for the tokens that were not
already in the KV cache. The modelled column is arithmetic on the counted one,
labelled as such; it exists so a before/after comparison is in the unit the
owner measured (11.8 prompt tokens/s on a 6-core box), not to predict a box.
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

#: Characters per token used for every token ESTIMATE in this file. Ollama's
#: own ``prompt_eval_count`` is what a real server reports; the stub has no
#: tokenizer, so it reports this estimate there and says so (``estimated``).
CHARS_PER_TOKEN = 4.0

#: What the owner measured on the Manus box (llama3.2:1b, 6 cores).
OWNER_PREFILL_TPS = 11.8
OWNER_DECODE_TPS = 8.0


def estimate_tokens(text: str) -> int:
    return max(1, round(len(text) / CHARS_PER_TOKEN))


def common_prefix_len(a: str, b: str) -> int:
    n = min(len(a), len(b))
    i = 0
    while i < n and a[i] == b[i]:
        i += 1
    return i


@dataclass
class GenerateCall:
    model: str
    prompt: str
    options: dict[str, Any]
    keep_alive: Any
    stream: bool
    at: float
    #: Characters shared with the previous prompt sent for this model: what a
    #: KV cache with prefix reuse would not have to evaluate again.
    cached_prefix_chars: int = 0

    @property
    def prompt_chars(self) -> int:
        return len(self.prompt)

    @property
    def prompt_tokens(self) -> int:
        return estimate_tokens(self.prompt)

    @property
    def uncached_tokens(self) -> int:
        return max(0, estimate_tokens(self.prompt[self.cached_prefix_chars :]))

    @property
    def num_ctx(self) -> int:
        """The window the server was asked for; Ollama's own default is 4096."""
        return int(self.options.get("num_ctx") or 4096)

    @property
    def exceeds_num_ctx(self) -> bool:
        """True when Ollama would silently drop the front of this prompt."""
        return self.prompt_tokens > self.num_ctx

    def modelled_prefill_s(self, tps: float = OWNER_PREFILL_TPS, *, cached: bool = True) -> float:
        tokens = self.uncached_tokens if cached else self.prompt_tokens
        return tokens / tps

    def summary(self) -> dict[str, Any]:
        return {
            "model": self.model,
            "prompt_chars": self.prompt_chars,
            "exceeds_num_ctx": self.exceeds_num_ctx,
            "prompt_tokens_est": self.prompt_tokens,
            "cached_prefix_chars": self.cached_prefix_chars,
            "uncached_tokens_est": self.uncached_tokens,
            "modelled_prefill_s_cold": round(self.modelled_prefill_s(cached=False), 1),
            "modelled_prefill_s_with_prefix_cache": round(self.modelled_prefill_s(), 1),
            "options": dict(self.options),
            "keep_alive": self.keep_alive,
        }


@dataclass
class FakeOllama:
    """Start with ``with FakeOllama(...) as server``; point ``OLLAMA_BASE_URL`` at ``server.url``."""

    models: tuple[str, ...] = ("llama3.2:1b",)
    #: Text returned for every generate call, streamed in word-sized pieces.
    reply: str = "Here is the answer, kept short for the test."
    #: Seconds slept before the first token (a stand-in for prefill) and
    #: between tokens. Zero by default: tests count, they do not wait.
    first_token_delay_s: float = 0.0
    token_delay_s: float = 0.0
    #: When non-zero, delays come from the model instead: the first token waits
    #: ``modelled_prefill_s() * time_scale`` (so a bigger or less-cached prompt
    #: really is slower) and each piece ``time_scale / OWNER_DECODE_TPS``.
    #: ``time_scale=0.01`` plays the owner's 11.8 tok/s box 100x faster.
    time_scale: float = 0.0
    #: Replies popped in order before falling back to ``reply``.
    scripted: list[str] = field(default_factory=list)
    calls: list[GenerateCall] = field(default_factory=list)
    tags_hits: int = 0
    _server: ThreadingHTTPServer | None = None
    _thread: threading.Thread | None = None
    _last_prompt: dict[str, str] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    # -- lifecycle ---------------------------------------------------------

    def __enter__(self) -> FakeOllama:
        owner = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_args: Any) -> None:  # silence
                return

            def _json(self, payload: dict[str, Any], status: int = 200) -> None:
                body = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:
                if self.path.startswith("/api/tags"):
                    with owner._lock:
                        owner.tags_hits += 1
                    self._json({"models": [{"name": m, "model": m} for m in owner.models]})
                else:
                    self._json({"error": "not found"}, 404)

            def do_POST(self) -> None:
                length = int(self.headers.get("content-length", "0") or 0)
                raw = self.rfile.read(length) if length else b"{}"
                try:
                    body = json.loads(raw or b"{}")
                except ValueError:
                    body = {}
                if self.path.startswith("/api/show"):
                    self._json({"capabilities": ["completion"]})
                    return
                if not self.path.startswith("/api/generate"):
                    self._json({"error": "not found"}, 404)
                    return
                owner._generate(self, body)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *_exc: Any) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=2)

    @property
    def url(self) -> str:
        assert self._server is not None
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}"

    # -- the one endpoint that matters -------------------------------------

    def _generate(self, handler: BaseHTTPRequestHandler, body: dict[str, Any]) -> None:
        model = str(body.get("model") or "")
        prompt = str(body.get("prompt") or "")
        call = GenerateCall(
            model=model,
            prompt=prompt,
            options=dict(body.get("options") or {}),
            keep_alive=body.get("keep_alive"),
            stream=bool(body.get("stream", True)),
            at=time.perf_counter(),
        )
        with self._lock:
            call.cached_prefix_chars = common_prefix_len(self._last_prompt.get(model, ""), prompt)
            self._last_prompt[model] = prompt
            self.calls.append(call)
            reply = self.scripted.pop(0) if self.scripted else self.reply
        if model not in self.models:
            payload = json.dumps({"error": f'model "{model}" not found, try pulling it first'}).encode()
            handler.send_response(404)
            handler.send_header("content-type", "application/json")
            handler.send_header("content-length", str(len(payload)))
            handler.end_headers()
            handler.wfile.write(payload)
            return
        if self.time_scale:
            time.sleep(call.modelled_prefill_s() * self.time_scale)
        elif self.first_token_delay_s:
            time.sleep(self.first_token_delay_s)
        pieces = reply.split(" ")
        pieces = [p + (" " if i < len(pieces) - 1 else "") for i, p in enumerate(pieces)]
        if not call.stream:
            payload = json.dumps(
                {
                    "model": model,
                    "response": reply,
                    "done": True,
                    "prompt_eval_count": call.prompt_tokens,
                    "eval_count": len(pieces),
                }
            ).encode()
            handler.send_response(200)
            handler.send_header("content-type", "application/json")
            handler.send_header("content-length", str(len(payload)))
            handler.end_headers()
            handler.wfile.write(payload)
            return
        handler.send_response(200)
        handler.send_header("content-type", "application/x-ndjson")
        handler.send_header("transfer-encoding", "chunked")
        handler.end_headers()

        def chunk(obj: dict[str, Any]) -> None:
            data = (json.dumps(obj) + "\n").encode()
            handler.wfile.write(f"{len(data):x}\r\n".encode() + data + b"\r\n")
            handler.wfile.flush()

        for piece in pieces:
            chunk({"model": model, "response": piece, "done": False})
            if self.time_scale:
                time.sleep(self.time_scale / OWNER_DECODE_TPS)
            elif self.token_delay_s:
                time.sleep(self.token_delay_s)
        chunk(
            {
                "model": model,
                "response": "",
                "done": True,
                "done_reason": "stop",
                "prompt_eval_count": call.prompt_tokens,
                "eval_count": len(pieces),
                "prompt_eval_duration": int(call.modelled_prefill_s() * 1e9),
                "eval_duration": int(len(pieces) / OWNER_DECODE_TPS * 1e9),
            }
        )
        handler.wfile.write(b"0\r\n\r\n")
        handler.wfile.flush()
