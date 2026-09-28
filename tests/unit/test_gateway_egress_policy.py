"""A missing policy during an outage cannot authorize prompt egress."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from ai.gateway import budget, chain
from ai.gateway.adapters import OllamaAdapter
from ai.gateway.client import GatewayClient, ModelRequest, NoProviderAvailable
from api.superadmin import platform
from core.config_store import ConfigStore


@pytest.fixture(autouse=True)
def _reset_budget(monkeypatch):
    budget.reset_for_testing()
    monkeypatch.setattr("ai.cache.store.shared_cache", lambda: None)
    yield
    budget.reset_for_testing()


class PolicyStore:
    def __init__(self, value, available):
        self.value = value
        self.available = available

    def read_with_status(self, key):
        assert key == platform._PLATFORM_CONFIG_KEY
        return self.value, self.available


@pytest.mark.parametrize("role", ["reasoning", "fast", "vision", "embedding"])
def test_saved_local_only_survives_store_outage(monkeypatch, role):
    store = PolicyStore(json.dumps({"llm_local_only": True, "llm_local_model": "llama3"}), True)
    monkeypatch.setattr(platform, "_get_config_store", lambda: store)
    assert [leg.provider for leg in chain.resolve_chain(role)] == ["ollama"]

    store.value, store.available = None, False
    assert not any(leg.provider != "ollama" for leg in chain.resolve_chain(role))


def test_missing_row_or_outage_restricts_egress_until_policy_is_saved(monkeypatch):
    store = PolicyStore(None, True)
    monkeypatch.setattr(platform, "_get_config_store", lambda: store)
    assert [leg.provider for leg in chain.resolve_chain("reasoning")] == ["ollama"]
    store.value = json.dumps({"llm_local_only": False})
    assert chain.resolve_chain("reasoning")[0].provider == "anthropic"
    store.value = None  # A deleted row after a saved policy is still unknown.
    assert [leg.provider for leg in chain.resolve_chain("reasoning")] == ["ollama"]
    store.available = False
    assert not any(leg.provider != "ollama" for leg in chain.resolve_chain("reasoning"))


@pytest.mark.parametrize(
    "raw", ["{", json.dumps({"llm_provider": "anthropic"}), json.dumps({"llm_local_only": "false"})]
)
def test_corrupt_or_legacy_policy_does_not_grant_egress(monkeypatch, raw):
    monkeypatch.setattr(platform, "_get_config_store", lambda: PolicyStore(raw, True))
    assert not any(leg.provider != "ollama" for leg in chain.resolve_chain("reasoning"))


@pytest.mark.parametrize("path", ["completion", "stream", "embedding"])
def test_gateway_never_calls_hosted_adapter_without_policy(monkeypatch, path):
    monkeypatch.setattr(platform, "_get_config_store", lambda: PolicyStore(None, False))
    called = []
    hosted = SimpleNamespace(
        complete=lambda **kw: called.append(("complete", kw)),
        stream=lambda **kw: called.append(("stream", kw)),
        embed=lambda **kw: called.append(("embed", kw)),
        supports_streaming=True,
    )
    client = GatewayClient({"anthropic": hosted, "openai": hosted, "google": hosted})
    with pytest.raises(NoProviderAvailable):
        if path == "completion":
            client.call_sync(ModelRequest(prompt="sovereign market context"), operator="owner")
        elif path == "stream":
            list(client.stream_sync(ModelRequest(prompt="sovereign market context"), operator="owner"))
        else:
            client.embed_sync(["sovereign market context"], operator="owner")
    assert called == []


def test_local_only_rejects_a_remote_ollama_endpoint(monkeypatch):
    monkeypatch.setattr(platform, "_get_config_store", lambda: PolicyStore(json.dumps({"llm_local_only": True}), True))
    monkeypatch.setenv("OLLAMA_BASE_URL", "https://external.example/api")
    assert chain.resolve_chain("reasoning") == ()
    assert chain.resolve_embedding_model() is None


def test_embedding_status_names_the_local_model_under_local_only(monkeypatch):
    monkeypatch.setattr(platform, "_get_config_store", lambda: PolicyStore(json.dumps({"llm_local_only": True}), True))
    assert chain.resolve_embedding_model().provider == "ollama"


def test_status_read_distinguishes_db_absence_from_a_joint_outage(monkeypatch):
    store = ConfigStore()
    redis = SimpleNamespace(get=lambda key: None)
    monkeypatch.setattr(store, "_redis", lambda: redis)
    monkeypatch.setattr(store, "_db_session", lambda: None)
    assert store.read_with_status("superadmin_platform_config") == (None, False)

    session = SimpleNamespace(
        query=lambda model: SimpleNamespace(filter=lambda clause: SimpleNamespace(first=lambda: None)),
        close=lambda: None,
    )
    monkeypatch.setattr(store, "_db_session", lambda: session)
    assert store.read_with_status("superadmin_platform_config") == (None, True)


def test_status_read_does_not_trust_a_stale_redis_permission_during_db_outage(monkeypatch):
    store = ConfigStore()
    raw = json.dumps(json.dumps({"llm_local_only": True}))
    monkeypatch.setattr(store, "_redis", lambda: SimpleNamespace(get=lambda key: raw))
    monkeypatch.setattr(store, "_db_session", lambda: None)
    assert store.read_with_status("superadmin_platform_config") == (None, False)


@pytest.mark.asyncio
async def test_config_editor_does_not_claim_success_when_policy_is_not_saved(monkeypatch):
    monkeypatch.setattr(
        platform,
        "_get_config_store",
        lambda: SimpleNamespace(read_with_status=lambda *args: (None, True), set=lambda *args: False),
    )
    with pytest.raises(HTTPException) as exc:
        await platform.update_platform_config(platform.PlatformConfigBody(llm_local_only=True), user="owner")
    assert exc.value.status_code == 503

    class Request:
        async def json(self):
            return {"llm_local_only": True}

    with pytest.raises(HTTPException) as exc:
        await platform.save_full_platform_config(Request(), user="owner")
    assert exc.value.status_code == 503


@pytest.mark.asyncio
async def test_editor_refuses_to_overwrite_an_unreadable_restriction(monkeypatch):
    writes = []
    monkeypatch.setattr(
        platform,
        "_get_config_store",
        lambda: SimpleNamespace(read_with_status=lambda *args: (None, False), set=lambda *args: writes.append(args)),
    )
    with pytest.raises(HTTPException) as exc:
        await platform.update_platform_config(platform.PlatformConfigBody(platform_name="Updated"), user="owner")
    assert exc.value.status_code == 503
    assert writes == []


@pytest.mark.asyncio
async def test_partial_editor_save_on_missing_row_preserves_local_only(monkeypatch):
    writes = []
    monkeypatch.setattr(
        platform,
        "_get_config_store",
        lambda: SimpleNamespace(
            read_with_status=lambda *args: (None, True), set=lambda *args: writes.append(args) or True
        ),
    )
    await platform.update_platform_config(platform.PlatformConfigBody(platform_name="Updated"), user="owner")
    assert json.loads(writes[0][1])["llm_local_only"] is True


@pytest.mark.parametrize("path", ["completion", "stream", "embedding"])
def test_local_prompt_never_reaches_environment_proxy(monkeypatch, path):
    local_requests, proxy_requests = [], []

    def handler_for(received):
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                received.append(body)
                payload = (
                    b'{"response":"local answer","done":true}\n'
                    if self.path.endswith("/api/generate")
                    else b'{"embedding":[0.5,0.25]}'
                )
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                pass

        return Handler

    local = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(local_requests))
    proxy = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(proxy_requests))
    threads = [threading.Thread(target=server.serve_forever, daemon=True) for server in (local, proxy)]
    for thread in threads:
        thread.start()
    try:
        monkeypatch.setenv("OLLAMA_BASE_URL", f"http://localhost:{local.server_port}")
        monkeypatch.setenv("HTTP_PROXY", f"http://127.0.0.1:{proxy.server_port}")
        monkeypatch.setenv("HTTPS_PROXY", f"http://127.0.0.1:{proxy.server_port}")
        monkeypatch.setenv("ALL_PROXY", f"http://127.0.0.1:{proxy.server_port}")
        monkeypatch.setenv("NO_PROXY", "")
        monkeypatch.setattr(
            platform, "_get_config_store", lambda: PolicyStore(json.dumps({"llm_local_only": True}), True)
        )
        client = GatewayClient({"ollama": OllamaAdapter()})
        if path == "completion":
            client.call_sync(ModelRequest(prompt="private-strategy"), operator="owner")
        elif path == "stream":
            list(client.stream_sync(ModelRequest(prompt="private-strategy"), operator="owner"))
        else:
            client.embed_sync(["private-strategy"], operator="owner")
        assert local_requests and b"private-strategy" in local_requests[0]
        assert proxy_requests == []
    finally:
        for server in (local, proxy):
            server.shutdown()
            server.server_close()
        for thread in threads:
            thread.join(timeout=2)
