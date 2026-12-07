"""`ai.assistant.routing` answers "who would reply" without ever failing the page.

Each read below is one a status page or a chat turn makes; a broken provider
map, chain or egress policy must turn into "nobody / unknown, and why", never
into an exception that takes the page (or the chat turn) down with it.
"""

from __future__ import annotations

from types import SimpleNamespace

from ai.assistant import routing


def _boom(*_a, **_k):
    raise RuntimeError("broken for the test")


def test_a_provider_map_that_raises_reads_as_no_providers(monkeypatch):
    from ai.gateway import adapters

    monkeypatch.setattr(adapters, "build_providers", _boom)
    assert routing.providers() == {}
    assert routing.answerable_providers() == frozenset()


def test_a_chain_that_raises_means_nothing_can_answer(monkeypatch):
    monkeypatch.setattr(routing, "_first_answerable", _boom)
    assert routing.can_answer("reasoning") is False
    assert routing.vision_leg() is None


def test_image_generation_is_reported_per_adapter(monkeypatch):
    monkeypatch.setattr(
        routing, "providers", lambda: {"x": SimpleNamespace(supports_image_generation=True), "y": object()}
    )
    status = routing.image_generation_status()
    assert status == {"available": True, "providers": ["x"], "detail": None}

    monkeypatch.setattr(routing, "providers", dict)
    status = routing.image_generation_status()
    assert status["available"] is False
    assert status["detail"] == routing.IMAGE_GENERATION_HELP


def test_status_survives_a_broken_chain_egress_and_probe(monkeypatch):
    from ai.gateway import chain
    from ai import local_model

    monkeypatch.setattr(routing, "providers", lambda: {"openai": object()})
    monkeypatch.setattr(chain, "resolve_chain", _boom)
    monkeypatch.setattr(chain, "egress_policy_state", _boom)
    monkeypatch.setattr(chain, "_local_is_ready", lambda: False)
    monkeypatch.setattr(local_model, "last_probe", _boom)

    status = routing.routing_status()
    assert status["available"] is False
    assert all(legs == [] for legs in status["chain"].values())
    assert status["egress"]["state"] == "unknown"
    assert status["local"] == {"ready": False, "probe": None}
    # A key is configured but the policy could not be read: the detail names
    # the policy, not "set a key".
    assert status["detail"].startswith("egress policy unreadable")
    assert routing.NO_MODEL_HELP in status["detail"]


def test_probe_ttl_setting_is_read_defensively(monkeypatch):
    from ai import local_model

    monkeypatch.setenv("LOCAL_MODEL_PROBE_TTL_S", "not-a-number")
    assert local_model.probe_cache_ttl_s() == local_model.DEFAULT_PROBE_CACHE_TTL_S
    monkeypatch.setenv("LOCAL_MODEL_PROBE_TTL_S", "-4")
    assert local_model.probe_cache_ttl_s() == 0.0
    monkeypatch.delenv("LOCAL_MODEL_PROBE_TTL_S")
    local_model.reset_probe_cache()
    assert local_model.last_probe() is None
