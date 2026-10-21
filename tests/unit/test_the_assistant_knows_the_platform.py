# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The platform reference a model is handed, and the callers that reached no model.

Two defects of the same family — the AI layer not knowing what it was attached
to:

1. **Nothing told a model what HOPEFX is.** ``_CHAT_SYSTEM_PROMPT`` claimed the
   assistant was "an expert in ... the HOPEFX platform" and then gave it no
   fact about it. ``ai/assistant/knowledge.py`` builds the reference; these
   tests pin that it is accurate (only real pages), bounded (fits a local
   model's window), relevant (retrieves the section the question is about) and
   safe (no credential, ever).

2. **Three callers built ``GatewayClient()`` with no providers.** The
   constructor does not discover vendors — ``ai/evals/runner.py`` says so in
   its own docstring — so ``support/answering.py`` (support ticket answers),
   ``ai/improve/patcher.py`` (the improvement cycle) and
   ``ai/telemetry/neural.py`` (the "neural engine" state the presence reads)
   each held an empty map: every leg ``no_credentials``, every call
   ``NoProviderAvailable``, and telemetry permanently reporting zero providers
   on a deployment with several.
"""

from __future__ import annotations

import re
from unittest.mock import patch

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    from ai.assistant import knowledge

    knowledge.reset_caches()
    monkeypatch.setattr("ai.gateway.chain._stored_config", lambda: {"llm_local_only": False})
    monkeypatch.setattr("ai.gateway.chain._local_is_ready", lambda: False)
    yield
    knowledge.reset_caches()


def _real_paths() -> set[str]:
    from ai.assistant.knowledge import page_catalogue

    cat = page_catalogue()
    return {p["path"] for p in cat["pages"]} | {h["path"] for h in cat["hubs"]}


# ── the catalogue is the app's own navigation, and cannot drift from it ──────


def test_the_page_catalogue_matches_the_navigation_source():
    import importlib.util
    import pathlib

    spec = importlib.util.spec_from_file_location(
        "ai_platform_catalogue", pathlib.Path("scripts/ai_platform_catalogue.py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.main(["--check"]) == 0, "run: python scripts/ai_platform_catalogue.py --write"


def test_a_stale_catalogue_is_refused(tmp_path, monkeypatch):
    """The gate must be able to fail: a snapshot that disagrees with the source exits 1."""
    import importlib.util
    import json
    import pathlib

    spec = importlib.util.spec_from_file_location(
        "ai_platform_catalogue_stale", pathlib.Path("scripts/ai_platform_catalogue.py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    stale = json.loads(module.render(module.build()))
    stale["pages"][0]["description"] = "a sentence the navigation no longer says"
    snapshot = tmp_path / "platform_pages.json"
    snapshot.write_text(json.dumps(stale, indent=1) + "\n")
    monkeypatch.setattr(module, "SNAPSHOT", snapshot)
    monkeypatch.setattr(module, "ROOT", tmp_path)

    assert module.main(["--check"]) == 1
    snapshot.unlink()
    assert module.main(["--check"]) == 1, "a missing snapshot must not read as fresh"


def test_the_catalogue_knows_the_ai_pages_and_who_may_open_them():
    from ai.assistant.knowledge import page_catalogue

    pages = {p["path"]: p for p in page_catalogue()["pages"]}
    for path in ("/ai-assistant", "/ai-strategy", "/ai-chart", "/nuclear", "/intelligence", "/ai-core"):
        assert path in pages, f"{path} missing from the catalogue"
        assert pages[path]["description"], f"{path} has no description"
    # AI Core is superadmin-only: App.tsx wraps it in superAdminOnly and the
    # server gates it with api/ai_core.py::_VIEWER_ROLE. Both are checked here,
    # so this expectation cannot drift from the access the page really has.
    assert pages["/ai-core"]["access"] == "superadmin"


# ── the brief: accurate, bounded, relevant, safe ─────────────────────────────


def test_the_brief_names_only_pages_that_exist():
    from ai.assistant.knowledge import platform_brief

    brief = platform_brief("what pages are there?")
    mentioned = set(re.findall(r"(?<![\w/.])(/[a-z][a-z0-9-]+)(?![\w/.])", brief))
    invented = sorted(m for m in mentioned if m not in _real_paths())
    assert not invented, f"the reference names pages the app does not have: {invented}"


def test_the_brief_carries_the_rules_facts_pages_and_routing():
    from ai.assistant.knowledge import platform_brief

    brief = platform_brief("how does the kill switch work?")

    assert "say you do not know" in brief
    assert "## Platform facts" in brief and "kill switch" in brief.lower()
    assert "/ai-strategy" in brief
    assert "AI model routing on this deployment" in brief


def test_the_most_relevant_fact_is_retrieved_first():
    from ai.assistant.knowledge import facts_matching

    assert "Risk" in facts_matching("what does the kill switch do and what is max risk per trade")[0].heading
    assert "Ollama" in facts_matching("how do I run a local model with ollama")[0].heading
    assert "Strategy" in facts_matching("why was my generated strategy not backtested")[0].heading


def test_the_brief_fits_a_local_models_window_and_keeps_its_rules():
    from ai.assistant.knowledge import RULES, platform_brief

    brief = platform_brief("tell me everything " * 50, max_chars=3_000)
    assert len(brief) <= 3_000
    assert RULES in brief, "trimming must never drop the honesty rules"


def test_no_credential_or_endpoint_enters_the_brief(monkeypatch):
    from ai.assistant.knowledge import platform_brief

    secret = "sk-ant-api03-NEVER-IN-A-PROMPT-abcdef"  # pragma: allowlist secret
    monkeypatch.setenv("ANTHROPIC_API_KEY", secret)
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://10.9.8.7:11434")

    brief = platform_brief("which models and keys does this platform use?")

    assert secret not in brief
    assert "10.9.8.7" not in brief


def test_the_routing_section_reflects_the_saved_chain_now(monkeypatch):
    from ai.assistant.knowledge import routing_facts

    monkeypatch.setattr(
        "ai.gateway.chain._stored_config",
        lambda: {"llm_local_only": False, "llm_chain": {"reasoning": [{"provider": "google", "model": "gemini-x"}]}},
    )
    with patch("ai.gateway.adapters.build_providers", return_value={"google": object()}):
        text = routing_facts()

    assert "google/gemini-x (ready)" in text
    assert "Chat is currently answered by google/gemini-x" in text


def test_documentation_excerpts_are_labelled_as_possibly_stale():
    from ai.assistant.knowledge import platform_brief

    brief = platform_brief("how do I backtest a strategy and what is walk forward analysis?")
    if "## Documentation excerpts" in brief:
        assert "may be out of date" in brief


def test_shared_ml_rl_lifecycle_is_code_backed_and_retrievable_in_model_context():
    from ai.assistant.knowledge import platform_brief

    brief = platform_brief("Explain the shared ML RL OOF PPO dataset provenance and offline text lifecycle")
    lower = brief.lower()

    assert "technical source/provenance" in lower
    assert "raw optimizer weights" in lower
    assert "out-of-fold" in lower or "oof" in lower
    assert "purged" in lower and "chronolog" in lower
    assert "final oos" in lower and "evaluation-only" in lower
    assert "candidate_requires_review" in lower and "not_serving" in lower
    assert "docs/ai/shared_ml_rl_training.md" in lower
    assert "code: ml/shared_learning.py" in lower
    if "## documentation excerpts" in lower:
        assert lower.index("shared ml/rl learning lifecycle") < lower.index("## documentation excerpts")


def test_keyless_offline_text_explains_shared_ml_rl_lifecycle_without_a_model():
    from ai.assistant.service import offline_text

    reply = offline_text("What does offline text say about shared ML/RL OOF PPO provenance?")
    lower = reply.lower()

    assert "raw optimizer weights" in lower
    assert "out-of-fold" in lower or "oof" in lower
    assert "purged" in lower
    assert "final oos" in lower and "evaluation-only" in lower
    assert "candidate_requires_review" in lower and "not_serving" in lower
    assert "technical source/provenance" in lower


# ── the offline answer is grounded too ───────────────────────────────────────


def test_the_offline_answer_names_only_real_pages():
    from api.brain import _keyless_chat_reply

    for question in (
        "where are my open positions?",
        "how do I see my balance?",
        "how does the kill switch work?",
        "generate a strategy",
        "hello",
    ):
        reply = _keyless_chat_reply(question)
        mentioned = set(re.findall(r"(?<![\w/.])(/[a-z][a-z0-9-]+)(?![\w/.])", reply))
        invented = sorted(m for m in mentioned if m not in _real_paths())
        assert not invented, f"{question!r} → offline reply names pages that do not exist: {invented}"
        assert "Ollama" in reply, "the offline reply must name the keyless route to a model"


# ── the three callers that held an empty provider map ───────────────────────


def test_support_answers_reach_the_configured_vendors(monkeypatch):
    from support import answering

    seen = {}

    class _Client:
        def __init__(self, providers=None, **_kw):
            seen["providers"] = providers

        def call_sync(self, request, *, operator):
            return "ok"

    monkeypatch.setattr("ai.gateway.client.GatewayClient", _Client)
    monkeypatch.setattr("ai.gateway.adapters.build_providers", lambda: {"ollama": object()})

    answering._call_gateway(prompt="hello", operator="support", timeout_s=1.0)

    assert seen["providers"], "support/answering.py built GatewayClient() with no vendors"


def test_the_patcher_reaches_the_configured_vendors(monkeypatch):
    from ai.improve import patcher

    monkeypatch.setattr("ai.gateway.adapters.build_providers", lambda: {"ollama": object()})
    candidates = [
        v for v in vars(patcher).values() if isinstance(v, type) and "gateway" in getattr(v, "__dataclass_fields__", {})
    ]
    assert candidates, "the patcher no longer has a gateway field; update this test"
    instance = candidates[0]()

    assert instance.gateway.available_providers() == frozenset({"ollama"}), (
        "the improvement cycle's patcher held a GatewayClient with no vendors"
    )


def test_neural_telemetry_counts_the_real_providers(monkeypatch):
    from ai.telemetry import neural

    monkeypatch.setattr("ai.gateway.adapters.build_providers", lambda: {"ollama": object(), "google": object()})

    state = neural.neural_engine(open_breakers=())

    assert "google" in str(state) and "ollama" in str(state), (
        f"telemetry reported the vendors of an empty GatewayClient(): {state}"
    )
