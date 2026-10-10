from __future__ import annotations

from collections import Counter

from ai.assistant import knowledge, routing
from ai.gateway import chain


def test_one_chain_resolution_probes_local_readiness_once_and_remeasures_next_call(monkeypatch):
    probes = []
    ready = [True]
    monkeypatch.setattr(chain, "_stored_config", lambda: {"llm_local_first": True})
    monkeypatch.setattr(chain, "_credentialed_providers", lambda: frozenset({"openai"}))

    def probe():
        probes.append(ready[0])
        return ready[0]

    monkeypatch.setattr(chain, "_local_is_ready", probe)
    first = chain.resolve_chain("reasoning")
    assert first[0].provider == "ollama"
    assert probes == [True], "one decision performed duplicate local HTTP probes"
    ready[0] = False
    second = chain.resolve_chain("reasoning")
    assert all(leg.provider != "ollama" for leg in second)
    assert probes == [True, False], "readiness must be fresh on the next resolution"


def test_routing_brief_resolves_each_role_once_without_cross_turn_cache(monkeypatch):
    resolutions = Counter()
    model = ["first"]
    monkeypatch.setattr(routing, "answerable_providers", lambda: frozenset({"ollama"}))

    def resolve(role):
        resolutions[role] += 1
        return (chain.ChainLeg("ollama", model[0]),)

    monkeypatch.setattr(chain, "resolve_chain", resolve)
    first = knowledge.routing_facts()
    assert "ollama/first" in first
    assert resolutions == Counter(dict.fromkeys(chain.DEFAULT_CHAINS, 1))
    model[0] = "second"
    second = knowledge.routing_facts()
    assert "ollama/second" in second
    assert "ollama/first" not in second
    assert resolutions == Counter(dict.fromkeys(chain.DEFAULT_CHAINS, 2))
