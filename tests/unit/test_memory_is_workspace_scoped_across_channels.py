# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""BOPS row 7 / domain 29: memory per workspace, recalled across channels.

Two properties, proved by execution on both the in-process store and the
durable SQL backend (SQLite in memory), through the real channel writers:

(a) memory written by user U in workspace W on one channel (web chat, a
    Telegram sender resolved through `ai/chat/policy.py`, voice) is recalled on
    another channel for the same U/W — keyed by identity + workspace, never by
    the channel's session id, with the channel kept as provenance;
(b) it is never visible to another user, nor to another workspace of U.

The long-term approval path is included because it is where scoping was lost:
a fact proposed in workspace W was approved into the operator's default
workspace, and the durable approval dropped workspace and channel altogether.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from ai.chat import policy
from ai.guardrails.output import GuardrailViolation, register_known_secret, reset_known_secrets
from ai.memory import conversation, governance, store, tiers
from ai.memory.operator_sql_backend import SqlOperatorMemoryBackend
from database.models import OperatorMemoryEntry, OperatorMemoryProposal

pytestmark = pytest.mark.unit

ALICE, BOB = "alice", "bob"
LIVE, RESEARCH = "ws-live", "ws-research"


def _durable_backend() -> SqlOperatorMemoryBackend:
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    OperatorMemoryEntry.__table__.create(engine)
    OperatorMemoryProposal.__table__.create(engine)
    return SqlOperatorMemoryBackend(sessionmaker(bind=engine))


@pytest.fixture(params=["in_process", "sql"])
def backend(request):
    store.reset_for_testing()
    governance.reset_for_testing()
    tiers.reset_for_testing()
    sql = _durable_backend() if request.param == "sql" else None
    tiers.set_backend(sql)
    yield sql
    governance.reset_for_testing()
    tiers.reset_for_testing()
    store.reset_for_testing()
    reset_known_secrets()


def _restart(sql):
    """Drop process caches, keeping the database, as a worker restart would.

    Only meaningful with a durable backend; the in-process store has no
    restart to survive, so it is left as is.
    """
    if sql is None:
        return
    governance.reset_for_testing()
    tiers.reset_for_testing()
    tiers.set_backend(sql)


def _values(found: dict) -> set:
    return {row["value"] for rows in found["entries"].values() for row in rows}


def _write_on_three_channels(operator: str, workspace: str) -> None:
    # Web chat: the session id is the browser tab, as api/chat.py builds it.
    conversation.remember_user_message(
        operator=operator,
        session_id=f"{operator}:tab-1",
        text=f"{operator}-{workspace}-web",
        source="api.chat",
        channel="chat",
        workspace_id=workspace,
    )
    # Telegram: the sender is resolved to an operator by the fail-closed
    # allowlist; the Telegram chat id is NOT the memory key.
    identity = policy.authorise(
        platform="telegram",
        sender_id=f"tg-{operator}",
        owners={f"telegram:tg-{operator}": operator},
    )
    tiers.remember(
        "project",
        operator=identity.operator,
        session_id=f"telegram:{identity.sender_id}",
        kind="note",
        value=f"{operator}-{workspace}-telegram",
        source="chat:telegram",
        channel="chat",
        workspace_id=workspace,
        sender=f"{identity.platform}:{identity.sender_id}",
    )
    # Voice: a third session id, again unrelated to the others.
    tiers.remember(
        "episodic",
        operator=operator,
        session_id="voice-call-77",
        kind="event",
        value=f"{operator}-{workspace}-voice",
        source="voice",
        channel="voice",
        workspace_id=workspace,
    )


# --- (a) cross-channel recall ------------------------------------------------


def test_memory_written_on_one_channel_is_recalled_on_every_other(backend):
    _write_on_three_channels(ALICE, LIVE)
    _restart(backend)

    found = tiers.recall_across_channels(operator=ALICE, workspace_id=LIVE)

    assert {"alice-ws-live-web", "alice-ws-live-telegram", "alice-ws-live-voice"} <= _values(found)
    assert {"chat", "voice"} <= set(found["channels"])


def test_recall_is_not_keyed_by_the_channel_session_id(backend):
    _write_on_three_channels(ALICE, LIVE)
    rows = tiers.recall("project", operator=ALICE, workspace_id=LIVE)
    # Read with no session at all, from a different channel's point of view.
    assert [r["value"] for r in rows] == ["alice-ws-live-telegram"]
    # The channel and session survive as provenance, not as a key.
    assert rows[0]["channel"] == "chat"
    assert rows[0]["session_id"] == "telegram:tg-alice"
    assert rows[0]["workspace_id"] == LIVE


# --- (b) never another user, never another workspace -------------------------


def test_nothing_crosses_users_or_workspaces(backend):
    _write_on_three_channels(ALICE, LIVE)
    _write_on_three_channels(ALICE, RESEARCH)
    _write_on_three_channels(BOB, LIVE)  # same workspace NAME, different user

    live = _values(tiers.recall_across_channels(operator=ALICE, workspace_id=LIVE))
    research = _values(tiers.recall_across_channels(operator=ALICE, workspace_id=RESEARCH))
    bob = _values(tiers.recall_across_channels(operator=BOB, workspace_id=LIVE))

    assert live and all(v.startswith("alice-ws-live-") for v in live)
    assert research and all(v.startswith("alice-ws-research-") for v in research)
    assert bob and all(v.startswith("bob-ws-live-") for v in bob)
    # The default workspace (the operator) is not a back door into a named one.
    assert _values(tiers.recall_across_channels(operator=ALICE)) == set()


def test_a_long_term_fact_is_approved_into_the_workspace_it_was_proposed_in(backend):
    proposal = governance.propose_long_term(
        operator=ALICE,
        kind="fact",
        value="research-only fact",
        source="voice",
        workspace_id=RESEARCH,
        channel="voice",
    )
    assert governance.approve_long_term(proposal["id"], by=ALICE) is True
    _restart(backend)

    in_research = tiers.recall("long_term", operator=ALICE, workspace_id=RESEARCH)
    assert [r["value"] for r in in_research] == ["research-only fact"]
    assert in_research[0]["channel"] == "voice"
    assert in_research[0]["approved_by"] == ALICE
    # Before the fix it landed in the operator's default workspace instead.
    assert tiers.recall("long_term", operator=ALICE, workspace_id=ALICE) == []
    assert tiers.recall("long_term", operator=ALICE, workspace_id=LIVE) == []
    assert tiers.recall("long_term", operator=BOB) == []


def test_another_user_still_cannot_approve_a_workspace_proposal(backend):
    proposal = governance.propose_long_term(
        operator=ALICE, kind="fact", value="x", source="chat", workspace_id=LIVE, channel="chat"
    )
    assert governance.approve_long_term(proposal["id"], by=BOB) is False
    assert tiers.recall("long_term", operator=BOB, workspace_id=LIVE) == []


def test_blank_workspace_on_a_proposal_is_refused(backend):
    with pytest.raises(ValueError):
        governance.propose_long_term(operator=ALICE, kind="fact", value="x", source="t", workspace_id="  ")


# --- retention, forget and the secret scanner still apply --------------------


def test_forget_clears_every_workspace_and_channel_for_that_user_only(backend):
    _write_on_three_channels(ALICE, LIVE)
    _write_on_three_channels(ALICE, RESEARCH)
    _write_on_three_channels(BOB, LIVE)

    result = governance.forget(operator=ALICE)
    _restart(backend)

    assert _values(tiers.recall_across_channels(operator=ALICE, workspace_id=LIVE)) == set()
    assert _values(tiers.recall_across_channels(operator=ALICE, workspace_id=RESEARCH)) == set()
    assert _values(tiers.recall_across_channels(operator=BOB, workspace_id=LIVE))
    assert result.removed or result.durable_rows


def test_end_session_on_one_channel_keeps_other_channels(backend):
    _write_on_three_channels(ALICE, LIVE)
    tiers.end_session(ALICE, session_id=f"{ALICE}:tab-1")
    values = _values(tiers.recall_across_channels(operator=ALICE, workspace_id=LIVE))
    assert "alice-ws-live-web" not in values
    assert {"alice-ws-live-telegram", "alice-ws-live-voice"} <= values


def test_secret_scanner_refuses_a_workspace_scoped_write_on_any_channel(backend):
    register_known_secret("fixture", "workspace-secret-9876543210")
    with pytest.raises(GuardrailViolation):
        tiers.remember(
            "project",
            operator=ALICE,
            kind="note",
            value="workspace-secret-9876543210",
            source="voice",
            channel="voice",
            workspace_id=LIVE,
        )
    with pytest.raises(GuardrailViolation):
        governance.propose_long_term(
            operator=ALICE,
            kind="fact",
            value="workspace-secret-9876543210",
            source="chat",
            workspace_id=LIVE,
            channel="chat",
        )
    assert tiers.recall_across_channels(operator=ALICE, workspace_id=LIVE)["total"] == 0
    assert governance.pending_long_term(operator=ALICE) == []
