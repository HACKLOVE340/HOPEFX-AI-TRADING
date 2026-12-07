"""Unusable hosted legs cost nothing; a hosted leg that hangs is capped before local is tried.

Measured 2026-12-07 (scripts/measure_chat_latency.py): with the egress policy
unsaved, saved ``local_only`` or no keys, the hosted vendors have no adapter and
the chain goes straight to local (0 s). The defect is the remaining case: hosted
allowed and keyed, hosts that accept and never answer. Each of the three hosted
legs was handed the whole ``CHAT_LEG_TIMEOUT_S`` (60 s) while a later leg could
answer, so a 90 s turn reached the local model with nothing left (3 x 60 s).
"""

from __future__ import annotations

import pytest

from ai.gateway import breakers, chain
from ai.gateway.client import GatewayClient, ModelRequest, ProviderError

KEYS = {
    "ANTHROPIC_API_KEY": "sk-test",  # pragma: allowlist secret
    "OPENAI_API_KEY": "sk-test",  # pragma: allowlist secret
    "GOOGLE_API_KEY": "k-test",  # pragma: allowlist secret
}


class _Hanging:
    supports_streaming = True
    supports_images = False

    def __init__(self, provider: str) -> None:
        self.provider = provider
        self.budgets: list[float] = []

    def stream(self, *, model, prompt, timeout_s, images=()):
        self.budgets.append(timeout_s)
        raise ProviderError("timeout", provider=self.provider, model=model)
        yield  # pragma: no cover


class _Local:
    provider = "ollama"
    supports_streaming = True
    supports_images = False

    def __init__(self) -> None:
        self.budgets: list[float] = []

    def stream(self, *, model, prompt, timeout_s, images=()):
        from ai.gateway.adapters import StreamChunk

        self.budgets.append(timeout_s)
        yield StreamChunk(text="ok", tokens_in=3, tokens_out=1)


def _defaults():
    from api.superadmin import platform

    return dict(platform._PLATFORM_CONFIG_DEFAULTS)


def _run(monkeypatch, *, policy, keys):
    breakers.reset_for_testing()
    for k in KEYS:
        monkeypatch.delenv(k, raising=False)
    for k, v in keys.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("CHAT_HOSTED_FIRST_BYTE_S", raising=False)
    monkeypatch.setattr(
        chain,
        "_read_saved_policy",
        (lambda: (None, "no saved egress policy")) if policy is None else (lambda: ({**_defaults(), **policy}, "")),
    )
    monkeypatch.setattr(chain, "_local_is_ready", lambda: True)
    hosted = {n: _Hanging(n) for n in ("anthropic", "openai", "google")}
    local = _Local()
    providers = {n: f for n, f in hosted.items() if n in chain._credentialed_providers()}
    providers["ollama"] = local
    request = ModelRequest(role="reasoning", prompt="hello", timeout_s=85.0, leg_timeout_s=60.0)
    text = "".join(GatewayClient(providers).stream_sync(request, operator="test"))
    return text, hosted, local


@pytest.mark.parametrize(
    "label,policy,keys",
    [
        ("no egress policy saved", None, KEYS),
        ("local_only saved", {"llm_local_only": True}, KEYS),
        ("hosted allowed, no keys", {"llm_local_only": False}, {}),
    ],
)
def test_an_unusable_hosted_leg_is_skipped_without_waiting(monkeypatch, label, policy, keys):
    text, hosted, local = _run(monkeypatch, policy=policy, keys=keys)
    assert text == "ok", label
    assert all(not h.budgets for h in hosted.values()), f"{label}: a hosted leg was called"
    assert local.budgets, label


def test_a_hosted_leg_that_hangs_is_capped_so_local_is_reached_with_time_left(monkeypatch):
    text, hosted, local = _run(monkeypatch, policy={"llm_local_only": False}, keys=KEYS)
    assert text == "ok"
    budgets = [b for h in hosted.values() for b in h.budgets]
    assert budgets, "no hosted leg was tried; the policy fixture is wrong"
    assert max(budgets) <= 12.0, f"a hosted leg was handed {max(budgets)} s"
    # 3 hosted legs at the cap leave the local model most of the 85 s turn.
    assert local.budgets and local.budgets[0] >= 85.0 - 3 * 12.0 - 1.0


def test_the_hosted_cap_is_configurable_and_zero_removes_it(monkeypatch):
    from ai.gateway.client import hosted_leg_cap_s

    monkeypatch.setenv("CHAT_HOSTED_FIRST_BYTE_S", "5")
    assert hosted_leg_cap_s() == 5.0
    monkeypatch.setenv("CHAT_HOSTED_FIRST_BYTE_S", "0")
    assert hosted_leg_cap_s() is None
    monkeypatch.setenv("CHAT_HOSTED_FIRST_BYTE_S", "junk")
    assert hosted_leg_cap_s() == 12.0
