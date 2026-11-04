# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""BOPS row 7: memory per workspace, following the person across channels.

The reference behaviour has two halves and the tests here fail separately:

*   **per workspace** — two workspaces belonging to one operator must not see
    each other's memory. The operator was already the dictionary key; a workspace
    narrower than an operator is the case that was not representable, so a read
    that ignored the workspace returned both.
*   **across channels** — the same workspace read from the chat must answer with
    what was told on the voice line, and must say so. A merged answer with no
    attribution is the shape that looks like memory and reads as invention.

Each test asserts the failure it is meant to catch, because a scoping test that
passes when the scoping is removed is documentation with a green tick.
"""

from __future__ import annotations

import pytest

from ai.departments import memory_ops
from ai.memory import tiers


@pytest.fixture(autouse=True)
def _clean_tiers():
    """Each test writes into the process-global tier store, so clear what it wrote."""
    before = {
        tier: list(tiers.recall(tier, operator="op-a", limit=tiers.LIMITS[tier]))
        for tier in tiers.TIERS
    }
    yield
    for tier in tiers.TIERS:
        kept = {entry["id"] for entry in before[tier]}
        bucket = tiers._ENTRIES.get(("op-a", tier))
        if bucket is not None:
            # A deque, so no slice assignment; clear and refill keeps the same
            # object the module holds a reference to.
            survivors = [entry for entry in bucket if entry["id"] in kept]
            bucket.clear()
            bucket.extend(survivors)
    for operator in ("op-b", "op-c"):
        for tier in tiers.TIERS:
            tiers._ENTRIES.pop((operator, tier), None)


def _remember(operator: str, workspace: str | None, channel: str, value: object) -> dict:
    return tiers.remember(
        "project",
        operator=operator,
        kind="position_thesis",
        value=value,
        source="tests/unit/test_memory_is_scoped_to_a_workspace.py",
        workspace_id=workspace,
        channel=channel,
    )


# --------------------------------------------------------------------------
# The entry carries the scope
# --------------------------------------------------------------------------


def test_an_entry_records_the_workspace_and_the_channel_it_arrived_on():
    entry = _remember("op-a", "desk-live", "voice", {"thesis": "long"})

    assert entry["workspace_id"] == "desk-live"
    assert entry["channel"] == "voice"


def test_the_workspace_defaults_to_the_operator_rather_than_to_nobody():
    """Defaulting to a shared '' would make every unscoped write readable by all."""
    entry = _remember("op-a", None, "app", {"thesis": "flat"})

    assert entry["workspace_id"] == "op-a"


def test_a_blank_workspace_is_refused_rather_than_treated_as_shared():
    with pytest.raises(ValueError, match="blank scope is a shared one"):
        _remember("op-a", "   ", "app", {"thesis": "flat"})


def test_a_blank_channel_is_refused():
    with pytest.raises(ValueError, match="attributed to a channel"):
        _remember("op-a", "desk-live", "  ", {"thesis": "flat"})


# --------------------------------------------------------------------------
# Reads are narrowed
# --------------------------------------------------------------------------


def test_one_workspace_does_not_read_another():
    _remember("op-a", "desk-live", "app", {"thesis": "live"})
    _remember("op-a", "desk-research", "app", {"thesis": "research"})

    live = tiers.recall("project", operator="op-a", workspace_id="desk-live")
    research = tiers.recall("project", operator="op-a", workspace_id="desk-research")

    assert [row["value"]["thesis"] for row in live] == ["live"]
    assert [row["value"]["thesis"] for row in research] == ["research"]


def test_a_workspace_this_operator_does_not_have_reads_empty_not_everything():
    _remember("op-a", "desk-live", "app", {"thesis": "live"})

    assert tiers.recall("project", operator="op-a", workspace_id="desk-someone-else") == []


def test_a_read_that_forgets_the_workspace_still_never_crosses_operators():
    """The old contract, kept: the default read is the operator's whole memory."""
    _remember("op-a", "desk-live", "app", {"thesis": "live"})
    _remember("op-b", "desk-live", "app", {"thesis": "not-mine"})

    values = [row["value"]["thesis"] for row in tiers.recall("project", operator="op-a")]

    assert "live" in values
    assert "not-mine" not in values


def test_a_channel_filter_narrows_inside_the_workspace():
    _remember("op-a", "desk-live", "voice", {"said": "by phone"})
    _remember("op-a", "desk-live", "chat", {"said": "by chat"})

    voice = tiers.recall("project", operator="op-a", workspace_id="desk-live", channel="voice")

    assert [row["value"]["said"] for row in voice] == ["by phone"]


def test_recall_all_forwards_the_workspace_so_review_and_deletion_agree():
    _remember("op-a", "desk-live", "app", {"thesis": "live"})
    _remember("op-a", "desk-research", "app", {"thesis": "research"})

    by_tier = tiers.recall_all(operator="op-a", workspace_id="desk-live")

    assert [row["value"]["thesis"] for row in by_tier["project"]] == ["live"]


# --------------------------------------------------------------------------
# Cross-channel recall
# --------------------------------------------------------------------------


def test_cross_channel_recall_answers_with_every_channel_and_names_them():
    _remember("op-a", "desk-live", "voice", {"said": "by phone"})
    _remember("op-a", "desk-live", "chat", {"said": "by chat"})
    _remember("op-a", "desk-live", "email", {"said": "by mail"})

    found = tiers.recall_across_channels(operator="op-a", workspace_id="desk-live")

    assert found["channels"] == ["chat", "email", "voice"]
    assert found["total"] == 3
    assert [row["value"]["said"] for row in found["entries"]["voice"]] == ["by phone"]


def test_cross_channel_recall_does_not_reach_into_another_workspace():
    _remember("op-a", "desk-live", "voice", {"said": "by phone"})
    _remember("op-a", "desk-research", "chat", {"said": "by chat"})

    found = tiers.recall_across_channels(operator="op-a", workspace_id="desk-live")

    assert found["channels"] == ["voice"]
    assert found["total"] == 1


def test_an_entry_written_before_workspaces_existed_is_attributed_to_its_operator():
    """Legacy rows carry no workspace; presenting them under another one invents an attribution."""
    entry = _remember("op-a", "desk-live", "app", {"thesis": "old"})
    entry.pop("workspace_id")

    assert tiers.recall("project", operator="op-a", workspace_id="op-a") == []


# --------------------------------------------------------------------------
# The department forwards, and refuses to guess
# --------------------------------------------------------------------------


def test_the_department_tool_returns_the_workspace_grouped_by_channel():
    _remember("op-a", "desk-live", "voice", {"said": "by phone"})

    found = memory_ops.recall_workspace(operator="op-a", workspace_id="desk-live")

    assert found["available"] is True
    assert found["workspace_id"] == "desk-live"
    assert found["channels"] == ["voice"]
    assert found["empty"] is False


def test_an_empty_workspace_says_empty_rather_than_saying_unavailable():
    found = memory_ops.recall_workspace(operator="op-a", workspace_id="desk-nothing")

    assert found["available"] is True
    assert found["empty"] is True
    assert found["channels"] == []


def test_the_department_refuses_a_recall_with_no_operator():
    found = memory_ops.recall_workspace(operator="  ", workspace_id="desk-live")

    assert found["available"] is False
    assert "operator" in found["reason"]


def test_the_department_refuses_a_blank_workspace():
    found = memory_ops.recall_workspace(operator="op-a", workspace_id="")

    assert found["available"] is False
    assert "blank workspace" in found["reason"]


def test_recall_memory_echoes_the_scope_it_used():
    _remember("op-a", "desk-live", "app", {"thesis": "live"})

    found = memory_ops.recall_memory(operator="op-a", workspace_id="desk-live", channel="app")

    assert found["workspace_id"] == "desk-live"
    assert found["channel"] == "app"
    assert [row["value"]["thesis"] for row in found["tiers"]["project"]] == ["live"]


def test_recall_memory_still_answers_an_unscoped_caller():
    _remember("op-a", "desk-live", "app", {"thesis": "live"})

    found = memory_ops.recall_memory(operator="op-a")

    assert found["available"] is True
    assert found["workspace_id"] == "op-a"
    assert found["channel"] is None


def test_the_tool_is_registered_as_a_read():
    """A memory read that could write would be a different control entirely."""
    from ai.departments import action_by_name

    action = action_by_name("memory_ops.recall_workspace")

    assert action.risk.value == "read_only"
