# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Which providers this deployment holds a credential for.

`ai/gateway/providers.py` decides what the gateway reports as reachable. Every
branch here is one a wrong answer would show up in: a provider reported
credentialed with no key, a key ignored, or local readiness that errors and is
read as "not ready" without a trace.
"""

from __future__ import annotations

import logging

import pytest

from ai.gateway import providers
from ai.gateway.vendors import OPENAI_COMPATIBLE

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _no_credentials(monkeypatch):
    names = set(providers.CREDENTIAL_ENV.get("ollama", ()))
    for keys in providers.CREDENTIAL_ENV.values():
        names.update(keys)
    for name in names:
        monkeypatch.delenv(name, raising=False)
    # Default: local model not ready. Individual tests override this.
    from ai import local_model

    monkeypatch.setattr(local_model, "get_local_model_runtime", lambda: _Runtime(ready=False))


class _Runtime:
    def __init__(self, ready: bool) -> None:
        self._ready = ready

    def is_ready(self) -> bool:
        return self._ready


def test_a_set_key_makes_its_provider_credentialed(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    assert providers.is_credentialed("anthropic") is True
    assert providers.is_credentialed("openai") is False


def test_a_blank_key_is_not_a_credential(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "   ")
    assert providers.is_credentialed("openai") is False


def test_either_google_key_counts(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "g-test")
    assert providers.is_credentialed("google") is True


def test_an_unknown_provider_is_never_credentialed():
    assert providers.is_credentialed("no-such-provider") is False


def test_an_openai_compatible_vendor_uses_its_own_key_env(monkeypatch):
    name, vendor = next(iter(OPENAI_COMPATIBLE.items()))
    assert providers.CREDENTIAL_ENV[name] == (vendor.key_env,)
    monkeypatch.setenv(vendor.key_env, "v-test")
    assert providers.is_credentialed(name) is True


def test_ollama_is_credentialed_when_its_runtime_is_ready(monkeypatch):
    from ai import local_model

    monkeypatch.setattr(local_model, "get_local_model_runtime", lambda: _Runtime(ready=True))
    assert providers.is_credentialed("ollama") is True
    assert providers.local_inference_enabled() is True


def test_ollama_falls_back_to_its_base_url_when_not_ready(monkeypatch):
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    assert providers.is_credentialed("ollama") is True


def test_a_failing_readiness_check_reads_as_not_ready_and_is_logged(monkeypatch, caplog):
    from ai import local_model

    def _broken():
        raise RuntimeError("runtime missing")

    monkeypatch.setattr(local_model, "get_local_model_runtime", _broken)
    with caplog.at_level(logging.DEBUG, logger="ai.gateway.providers"):
        assert providers.is_credentialed("ollama") is False
    assert any("runtime missing" in record.getMessage() for record in caplog.records)


def test_credentialed_providers_lists_only_the_ones_with_a_credential(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    if "groq" in OPENAI_COMPATIBLE:
        monkeypatch.setenv("GROQ_API_KEY", "gq-test")
    found = providers.credentialed_providers()
    assert isinstance(found, frozenset)
    assert "anthropic" in found
    assert "openai" not in found


def test_reachability_reports_every_known_provider(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    report = providers.reachability()
    assert set(report) == set(providers.CREDENTIAL_ENV)
    assert report["openai"] is True
    assert report["anthropic"] is False
