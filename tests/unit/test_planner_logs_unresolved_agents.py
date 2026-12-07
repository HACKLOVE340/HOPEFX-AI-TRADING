"""A registry lookup that raises during planning is logged, not swallowed.

``select_agents`` falls back to the synthetic ``agent-<division>`` id when the
registry cannot resolve one; before 2026-12-06 that fallback happened inside
``except Exception: pass``, so a broken registry looked exactly like an empty
one.
"""

from __future__ import annotations

import logging

from ai.nucleus.planner import select_agents


class _BrokenRegistry:
    def resolve(self, agent_id):
        raise RuntimeError("registry unavailable")


def test_a_raising_registry_falls_back_and_is_logged(caplog):
    with caplog.at_level(logging.WARNING, logger="ai.nucleus.planner"):
        plan = select_agents("business strategy and marketing pricing", registry=_BrokenRegistry())
    assert plan, "the request should select at least one division"
    assert all(a.agent_id.startswith("agent-") for a in plan)  # fallback still applies
    assert any("registry unavailable" in r.getMessage() for r in caplog.records)
