#!/usr/bin/env python
"""Measure what one chat turn sends to a local model, and which legs it tries.

Runs the REAL ``POST /api/chat/stream`` route, service, agent, gateway and
``OllamaAdapter`` against an Ollama-shaped HTTP server that records every
request (``tests/support/fake_ollama.py``). Only the model is replaced.

It reports COUNTED facts (characters and an estimated token count per request,
the prefix a KV cache could reuse, the options sent, which legs were attempted
and in what order) and a MODELLED column: seconds of prefill at the rate the
owner measured (11.8 prompt tokens/s). It does not measure a CPU and says so in
its output. Run it on the real box with the real model for real numbers; the
counted columns will not change.

    python scripts/measure_chat_latency.py            # human table
    python scripts/measure_chat_latency.py --json     # machine readable
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# The stub lives under tests/ and the package register allows no scripts -> tests
# edge, so it is loaded by path rather than imported.
import importlib.util

_spec = importlib.util.spec_from_file_location("fake_ollama", ROOT / "tests" / "support" / "fake_ollama.py")
_fake = importlib.util.module_from_spec(_spec)
sys.modules["fake_ollama"] = _fake  # dataclasses resolve their module through sys.modules
_spec.loader.exec_module(_fake)
OWNER_DECODE_TPS = _fake.OWNER_DECODE_TPS
OWNER_PREFILL_TPS = _fake.OWNER_PREFILL_TPS
FakeOllama = _fake.FakeOllama
estimate_tokens = _fake.estimate_tokens

QUESTION = "How do I turn on two-factor authentication for my account?"
LOOKUP_QUESTION = "What is my current drawdown and equity?"
SUPERADMIN_HUB = {
    "page": {
        "label": "SuperAdmin AI Assistant",
        "area": "superadmin-dashboard",
        "known": True,
        "inspected": True,
        "reason": "Superadmin is viewing the AI Assistant tab in the Master Control Center. engine status unknown.",
    },
    "workspace": {
        "surfaces": [
            {
                "id": "ai-assistant-chat",
                "kind": "chat",
                "meaning": "AI conversational assistant with full AI capability access",
                "priority": "high",
            },
            {
                "id": "model-chain",
                "kind": "dashboard",
                "meaning": "AI model routing and provider chain status",
                "priority": "medium",
            },
            {"id": "ai-budget", "kind": "dashboard", "meaning": "AI spend against ceilings", "priority": "medium"},
            {
                "id": "capabilities-registry",
                "kind": "dashboard",
                "meaning": "AI capability registry and readiness",
                "priority": "medium",
            },
            {
                "id": "superadmin-engine",
                "kind": "dashboard",
                "meaning": "Trading engine status: engine status unknown",
                "priority": "high",
            },
            {
                "id": "superadmin-ml-ai",
                "kind": "dashboard",
                "meaning": "ML model management and RL agent control",
                "priority": "medium",
            },
        ]
    },
}


def _client(sub: str, role: str):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from api.auth import TokenPayload, get_current_user
    from api.chat import router

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub=sub, role=role)
    return TestClient(app, raise_server_exceptions=False)


def _frames(response) -> list[dict[str, Any]]:
    return [json.loads(line) for line in response.text.splitlines() if line.strip()]


def _reset_process_state() -> None:
    from api import chat
    from ai.gateway import breakers

    breakers.reset_for_testing()
    for name in ("_agents", "_agent_locks"):
        store = getattr(chat, name, None)
        if hasattr(store, "clear"):
            store.clear()
    try:
        from ai import local_model

        local_model.reset_probe_cache()
    except Exception:  # an older tree without the cache
        sys.stderr.write("probe cache not resettable on this tree\n")


def turn(client, message: str, *, session: str, hub: dict | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {"message": message, "session_id": session}
    if hub is not None:
        body["hub_context"] = hub
    started = time.perf_counter()
    # A bearer token makes the route bind a tool caller, as a browser session does.
    response = client.post("/api/chat/stream", json=body, headers={"Authorization": "Bearer measure-token"})
    wall = time.perf_counter() - started
    frames = _frames(response)
    return {
        "wall_s": round(wall, 2),
        "frame_types": [f["type"] for f in frames],
        "mode": next((f.get("mode") for f in frames if f["type"] == "done"), None),
        "done": next((f for f in frames if f["type"] == "done"), None),
    }


def _sections(prompt: str) -> list[dict[str, Any]]:
    """Where the prompt's tokens go: each "[role]" block, by its first line."""
    import re

    pieces = re.split(r"\n\n(?=\[(?:system|assistant)\]\n)", prompt)
    return [
        {"starts": p.strip().splitlines()[0][:48] if p.strip() else "", "tokens_est": estimate_tokens(p)}
        for p in pieces
    ]


def measure_prompts() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    with FakeOllama(models=("llama3.2:1b",)) as server:
        os.environ["OLLAMA_BASE_URL"] = server.url
        os.environ["OLLAMA_MODEL"] = "llama3.2:1b"
        os.environ.pop("LOCAL_MODEL_NAMES", None)
        os.environ.pop("OLLAMA_NUM_CTX", None)
        os.environ.pop("OLLAMA_NUM_PREDICT", None)
        os.environ.pop("OLLAMA_KEEP_ALIVE", None)
        cases = [
            ("platform question (user)", "alice", "starter", QUESTION, None, "s-user"),
            (
                "same conversation, 2nd turn (user)",
                "alice",
                "starter",
                "And how do I turn it off again?",
                None,
                "s-user",
            ),
            ("lookup question (user)", "alice", "starter", LOOKUP_QUESTION, None, "s-user2"),
            ("SuperAdmin assistant question", "root", "superadmin", QUESTION, SUPERADMIN_HUB, "s-admin"),
            (
                "SuperAdmin 2nd turn",
                "root",
                "superadmin",
                "Which model is answering me right now?",
                SUPERADMIN_HUB,
                "s-admin",
            ),
            ("greeting", "alice", "starter", "hi", None, "s-hi"),
        ]
        for label, sub, role, message, hub, session in cases:
            _reset_before = len(server.calls)
            client = _client(sub, role)
            result = turn(client, message, session=session, hub=hub)
            new_calls = server.calls[_reset_before:]
            out.append(
                {
                    "case": label,
                    "model_calls": len(new_calls),
                    "mode": result["mode"],
                    "requests": [c.summary() for c in new_calls],
                    "sections": _sections(new_calls[0].prompt) if new_calls else [],
                }
            )
    return out


class _Hanging:
    """A hosted vendor that accepts the request and never answers (a blackholed host)."""

    supports_streaming = True
    supports_images = False

    def __init__(self, provider: str) -> None:
        self.provider = provider
        self.waited: list[float] = []

    def stream(self, *, model: str, prompt: str, timeout_s: float, images=()):
        from ai.gateway.client import ProviderError

        waited = min(timeout_s, 6.0)  # capped so the script finishes; the budget it was GIVEN is recorded
        self.waited.append(timeout_s)
        time.sleep(waited)
        raise ProviderError("timeout", provider=self.provider, model=model)
        yield  # pragma: no cover

    def complete(self, **_kw):  # pragma: no cover
        raise NotImplementedError


def measure_legs() -> list[dict[str, Any]]:
    """Which legs a turn tries, and the time budget each was handed, per policy."""
    from ai.gateway import breakers, chain
    from ai.gateway.client import GatewayClient, ModelRequest

    results: list[dict[str, Any]] = []

    def run(label: str, *, policy: dict | None, keys: dict[str, str], local_ready: bool = True) -> None:
        breakers.reset_for_testing()
        saved_env = {k: os.environ.get(k) for k in keys}
        os.environ.update(keys)
        orig_policy, orig_ready = chain._read_saved_policy, chain._local_is_ready
        chain._read_saved_policy = (
            (lambda: (None, "no saved egress policy")) if policy is None else (lambda: ({**_defaults(), **policy}, ""))
        )
        chain._local_is_ready = lambda: local_ready
        try:
            legs = chain.resolve_chain("reasoning")
            fakes = {"anthropic": _Hanging("anthropic"), "openai": _Hanging("openai"), "google": _Hanging("google")}

            class Local:
                provider = "ollama"
                supports_streaming = True
                supports_images = False
                first = None

                def stream(self, *, model, prompt, timeout_s, images=()):
                    from ai.gateway.adapters import StreamChunk

                    Local.first = timeout_s
                    yield StreamChunk(text="ok", tokens_in=3, tokens_out=1)

            providers = {name: f for name, f in fakes.items() if name in chain._credentialed_providers()}
            providers["ollama"] = Local()
            request = ModelRequest(role="reasoning", prompt="hello", timeout_s=85.0, leg_timeout_s=60.0)
            started = time.perf_counter()
            response = None
            try:
                chunks = list(GatewayClient(providers).stream_sync(request, operator="measure"))
                response = "".join(chunks)
            except Exception as exc:  # NoProviderAvailable and friends
                response = f"<{type(exc).__name__}>"
            elapsed = time.perf_counter() - started
            results.append(
                {
                    "case": label,
                    "chain": [f"{leg.provider}/{leg.model}" for leg in legs],
                    "hosted_budgets_s": {n: f.waited for n, f in fakes.items() if f.waited},
                    "local_budget_s_with_hosted_wait_capped_at_6s": Local.first,
                    # Arithmetic, not a run: if each hosted host really hung for the whole
                    # budget it was handed, this is what is left of the 85 s turn for local.
                    "local_budget_s_if_hosted_hang_for_their_full_budget": round(
                        max(0.0, 85.0 - sum(sum(f.waited) for f in fakes.values())), 1
                    ),
                    "elapsed_s_with_hosted_wait_capped_at_6s": round(elapsed, 1),
                    "answer": response,
                }
            )
        finally:
            chain._read_saved_policy, chain._local_is_ready = orig_policy, orig_ready
            for k, v in saved_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    keys = {
        "ANTHROPIC_API_KEY": "sk-test",  # pragma: allowlist secret
        "OPENAI_API_KEY": "sk-test",  # pragma: allowlist secret
        "GOOGLE_API_KEY": "k-test",  # pragma: allowlist secret
    }
    run("keys set, no egress policy saved (fresh server)", policy=None, keys=keys)
    run("keys set, policy saved local_only=true", policy={"llm_local_only": True}, keys=keys)
    run("keys set, policy saved hosted allowed, hosted hosts hang", policy={"llm_local_only": False}, keys=keys)
    run("no keys, hosted allowed", policy={"llm_local_only": False}, keys={})
    return results


def _defaults() -> dict[str, Any]:
    from api.superadmin import platform

    return dict(platform._PLATFORM_CONFIG_DEFAULTS)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--skip-legs", action="store_true")
    args = parser.parse_args()
    os.environ.setdefault("APP_ENV", "development")
    prompts = measure_prompts()
    legs = [] if args.skip_legs else measure_legs()
    report = {
        "method": (
            "real /api/chat/stream + service + gateway + OllamaAdapter against an Ollama-shaped HTTP recorder; "
            "tokens are chars/4 ESTIMATES; prefill seconds are MODELLED at "
            f"{OWNER_PREFILL_TPS} prompt tok/s (owner's box), decode {OWNER_DECODE_TPS} tok/s; no CPU was measured"
        ),
        "prompts": prompts,
        "legs": legs,
    }
    if args.json:
        print(json.dumps(report, indent=2, default=str))
        return 0
    print(report["method"], "\n")
    for case in prompts:
        print(f"== {case['case']}: {case['model_calls']} model call(s), mode={case['mode']}")
        for r in case["requests"]:
            print(
                f"   {r['prompt_chars']:>6} chars  ~{r['prompt_tokens_est']:>5} tok  "
                f"prefix reusable {r['cached_prefix_chars']:>6} chars  "
                f"prefill cold {r['modelled_prefill_s_cold']:>6}s / with prefix cache {r['modelled_prefill_s_with_prefix_cache']:>6}s  "
                f"options={r['options']} keep_alive={r['keep_alive']}"
            )
    for case in legs:
        print(
            f"\n== legs: {case['case']}\n   chain {case['chain']}\n   hosted budgets handed {case['hosted_budgets_s']} local budget {case['local_budget_s']}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
