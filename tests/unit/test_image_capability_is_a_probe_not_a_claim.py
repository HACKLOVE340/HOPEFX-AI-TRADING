# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""BOPS row 12: what the chat can do with a picture, answered by a probe.

The row asks for drawing and editing pictures in the chat. Verified state: the
workbench calls `/safe-platform/generate` (text), an attached image is routed to
the *vision* chain (image in), and no adapter synthesises an image (image out).

The failure this file guards is not "image generation is missing" — it is
"nobody can tell". A capability answered by a constant in a docstring is a claim;
a capability answered by scanning the adapters that were actually built is a
measurement, and it changes the day the capability arrives. Both directions are
asserted so the probe cannot quietly become a hard-coded `False`.
"""

from __future__ import annotations

import asyncio

from ai.assistant import routing


def test_the_shipped_adapters_declare_no_image_generation():
    """No leg synthesises an image today. If that changes, this test should fail."""
    from ai.gateway.adapters import build_providers

    capable = [
        name for name, adapter in build_providers().items() if getattr(adapter, "supports_image_generation", False)
    ]

    assert capable == []


def test_the_status_says_unavailable_and_explains_what_would_make_it_available():
    status = routing.image_generation_status()

    assert status["available"] is False
    assert status["providers"] == []
    assert "image-generation model" in str(status["detail"])


def test_an_adapter_that_declares_image_generation_flips_the_answer(monkeypatch):
    """The probe, not a promise: the answer follows the adapters that were built."""
    monkeypatch.setattr(
        routing,
        "providers",
        lambda: {"imagine": type("A", (), {"supports_image_generation": True})()},
    )

    status = routing.image_generation_status()

    assert status["available"] is True
    assert status["providers"] == ["imagine"]
    assert status["detail"] is None


def test_an_adapter_without_the_attribute_counts_as_unavailable(monkeypatch):
    """Absent means absent. A vendor nobody has taught is not assumed capable."""
    monkeypatch.setattr(routing, "providers", lambda: {"mute": object()})

    assert routing.image_generation_status()["available"] is False


def test_the_capabilities_endpoint_reports_generation_editing_and_understanding():
    from api.safe_agent_platform import chat_capabilities

    body = asyncio.run(chat_capabilities(_=None))

    assert body["images"]["generation"]["available"] is False
    assert body["images"]["editing"]["available"] is False
    # Understanding is a different capability and is answered by the vision chain.
    assert "available" in body["images"]["understanding"]


def test_the_capabilities_endpoint_does_not_fail_when_the_probe_does(monkeypatch):
    """A capability read must never take the page down with it."""
    import api.safe_agent_platform as platform

    def _explode():
        raise RuntimeError("provider build failed")

    monkeypatch.setattr(routing, "image_generation_status", _explode)
    monkeypatch.setattr(routing, "routing_status", _explode)

    body = asyncio.run(platform.chat_capabilities(_=None))

    assert body["images"]["generation"]["available"] is False
    assert "unreadable" in str(body["images"]["generation"]["detail"])
