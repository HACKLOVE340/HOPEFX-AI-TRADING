# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
tests/unit/test_tool_bus_records_handler_failures.py
====================================================
``ToolBus.invoke`` recorded ``allowed=True`` and then ran the handler with no
``try``. A handler that raised left only the "permission granted" entry, so the
audit trail read as though the action had run and simply produced no result.

The repaired contract: a raising handler leaves a terminal ``handler_failed``
outcome entry naming the exception TYPE only (never its message or traceback,
which can carry secrets), and the caller still receives the same exception.
"""

from __future__ import annotations

import pytest

from ai.tools.bus import ToolBus
from core.ai_tool_permissions import ToolPermission, ToolPermissionRegistry, ToolRisk

pytestmark = pytest.mark.unit


class _HandlerBoom(RuntimeError):
    pass


LEAK_MARKER = "marker-text-that-must-not-reach-the-audit"


def _bus() -> ToolBus:
    registry = ToolPermissionRegistry(
        [ToolPermission("read_positions", "v1", ToolRisk.READ_ONLY)],
        version="test-v1",
    )
    bus = ToolBus(registry=registry)

    def _raising(**_: object) -> dict:
        raise _HandlerBoom(f"upstream refused token {LEAK_MARKER}")

    bus.register("read_positions", _raising, allowed_actions={"read_positions"})
    return bus


def test_a_raising_handler_leaves_a_terminal_outcome_entry_and_still_raises():
    bus = _bus()
    with pytest.raises(_HandlerBoom) as caught:
        bus.invoke("read_positions", operator="op-1", allowed_actions={"read_positions"})
    assert LEAK_MARKER in str(caught.value), "the caller must receive the same exception as before"

    entries = [e for e in bus.audit() if e["tool"] == "read_positions"]
    assert [e.get("outcome") for e in entries][-1] == "handler_failed", entries
    outcome = entries[-1]
    assert outcome["error_type"] == "_HandlerBoom"
    assert outcome["operator"] == "op-1"
    assert "handler_failed" in outcome["reason_codes"]
    assert LEAK_MARKER not in repr(outcome), "exception text can carry secrets and must not be audited"
    # The permission decision is still recorded before the dispatch.
    assert entries[0]["allowed"] is True and entries[0].get("outcome") is None


def test_a_successful_handler_records_no_failure_outcome():
    registry = ToolPermissionRegistry([ToolPermission("read_positions", "v1", ToolRisk.READ_ONLY)], version="v")
    bus = ToolBus(registry=registry)
    bus.register("read_positions", lambda **_: {"positions": []}, allowed_actions={"read_positions"})
    bus.invoke("read_positions", operator="op-1", allowed_actions={"read_positions"})
    assert not [e for e in bus.audit() if e.get("outcome") == "handler_failed"]
