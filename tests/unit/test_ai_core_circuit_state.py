"""Each vendor row on /api/ai-core/models carries its breaker state.

Pinned: an open breaker is reported as open; a vendor with no recorded call is
`unknown`, never `closed`, because a missing breaker is not a healthy one.
"""

from __future__ import annotations

import pytest

from api import ai_core


def test_an_open_breaker_is_reported_on_its_row(monkeypatch: pytest.MonkeyPatch):
    from ai.gateway import breakers

    monkeypatch.setattr(breakers, "status", lambda: {"openai": {"state": "open"}})
    rows = [{"provider": "openai"}, {"provider": "groq"}]
    ai_core._attach_circuit_state(rows)
    assert rows[0]["circuit"] == "open"
    assert rows[1]["circuit"] == "unknown"


def test_a_closed_breaker_is_closed_and_a_probing_one_is_half_open(monkeypatch: pytest.MonkeyPatch):
    from ai.gateway import breakers

    monkeypatch.setattr(
        breakers,
        "status",
        lambda: {"anthropic": {"state": "closed"}, "google": {"state": "half_open"}},
    )
    rows = [{"provider": "anthropic"}, {"provider": "google"}]
    ai_core._attach_circuit_state(rows)
    assert [r["circuit"] for r in rows] == ["closed", "half_open"]


def test_a_failing_breaker_status_leaves_every_row_unknown_not_healthy(monkeypatch: pytest.MonkeyPatch):
    from ai.gateway import breakers

    def boom() -> dict:
        raise RuntimeError("registry unavailable")

    monkeypatch.setattr(breakers, "status", boom)
    rows = [{"provider": "openai"}]
    ai_core._attach_circuit_state(rows)
    assert rows[0]["circuit"] == "unknown"
