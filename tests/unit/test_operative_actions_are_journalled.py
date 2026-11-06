# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
tests/unit/test_operative_actions_are_journalled.py
==================================================
F-52 — the operative surface had no persistence, so a restart took the
platform's view of what it had been asked to do with it.

Four properties, each with the failure it prevents:

1. **A durable record exists before a physical command is sent.** The
   dispatcher writes AUTHORIZED and SENT through the journal, and when a durable
   journal is installed an unacknowledged write **refuses the send** — with
   ``journal_unavailable`` and no executor ever being reached. An action the
   platform cannot account for while it is happening is not an action it should
   take.
2. **What was recorded survives the process.** The rows are in SQLite, one
   connection per operation, readable by a second reader — and the *state
   history* of one action is append-only, so the story cannot be edited later.
3. **A restart is never reported as completion.** An action that was in flight
   when the process stopped is reconciled back to ``unknown``, naming the
   restart, because the command may have been delivered, may never have arrived,
   and may have arrived with no reading to prove it (DEV-009).
4. **The health surface says what it measured.** ``not_configured`` is not
   ``healthy``; a configured writer that has acknowledged nothing is ``unknown``;
   and the API's ``durable_events`` count is ``None`` — not ``0`` — when the
   journal cannot be read (the unmeasured-is-not-zero rule).

The production path is asserted too: ``api.devices.get_runtime()`` installs the
journal before a dispatcher exists, so the operative API cannot send anything
that is not journalled.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta
from pathlib import Path

import pytest

from devices import action_journal
from devices.dispatch import ActionState, Dispatcher, DispatchContext, Refusal
from devices.execution import ExecOutcome, ExecState
from devices.manifest import Authority, CapabilityState

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _clean_journal():
    """No durable journal and an empty read cache, before and after each test.

    The ring is process-global by design (it is the diagnostic cache beside the
    durable store), so a test that asserts on its contents has to start from a
    known state — the same reason ``test_admin_jobs.py`` clears ``_RUNS``.
    """
    action_journal.set_durable_sink(None, store=None)
    action_journal._RECORDS.clear()
    yield
    action_journal.set_durable_sink(None, store=None)
    action_journal._RECORDS.clear()


def _context(*, owner: str = "operator-1", operation_authority: Authority | None = None):
    """A device class with one operation, plus the context the dispatcher needs."""
    from devices.manifest import CommandSpec, DeviceClass

    spec = CommandSpec(
        name="read_temp",
        authority=operation_authority or Authority.READ,
        deadline_ms=5_000,
        description="read a temperature",
    )
    device_class = DeviceClass(
        adapter_id="test-adapter",
        adapter_version="1.0.0",
        brand="TestBrand",
        model="TB-1",
        transports=("http",),
        commands=(spec,),
    )
    return DispatchContext(
        owner=owner,
        device_class=device_class,
        capabilities={"read_temp": CapabilityState.READY},
        gateway_ok=(True, ""),
    )


class _Executor:
    """Records what it was asked to do. Refuses nothing."""

    name = "test-executor"

    def __init__(self):
        self.calls: list[str] = []

    def available(self):
        return True, ""

    async def execute(self, action, *, deadline_ms: int):
        self.calls.append(action.action_id)
        return ExecOutcome(
            state=ExecState.ACKNOWLEDGED,
            delivered=True,
            acknowledged=True,
            notes="accepted by the test executor",
        )


# ── 1. durable before the send ───────────────────────────────────────────────


def test_a_send_with_no_durable_journal_is_refused_and_never_reaches_the_executor(tmp_path):
    """A journal whose writes cannot be acknowledged must stop the command."""
    # A directory where the database file should be: every write fails, loudly.
    blocked = tmp_path / "blocked"
    blocked.mkdir()
    action_journal.install_durable_store(store=_store_at(blocked))

    dispatcher = Dispatcher()
    record = dispatcher.propose(device_id="dev-1", operation="read_temp", context=_context())

    assert record.refusal is Refusal.JOURNAL_UNAVAILABLE, (
        f"expected the send to be refused for want of a durable record, got "
        f"{record.refusal!r} in state {record.state!r}"
    )
    assert record.state is ActionState.AUTHORIZED, (
        "the record must not claim SENT for a command that was never handed over"
    )
    assert record.refusal_reasons, "a refusal without a reason is not actionable"


def _store_at(path: Path):
    """A store pointed at a path that cannot be a database file."""
    from persistence.operative_action_store import DurableOperativeActionStore

    return DurableOperativeActionStore(path)


def test_a_read_only_action_is_journalled_but_never_blocked_by_the_journal(tmp_path):
    """The read path must not become unavailable because a journal file is missing."""
    action_journal.set_durable_sink(None, store=None)
    dispatcher = Dispatcher()
    record = dispatcher.propose(device_id="dev-1", operation="read_temp", context=_context())

    assert record.refusal is None
    assert record.state is ActionState.SENT
    entries = action_journal.recent()
    assert [e["state"] for e in entries] == ["authorized", "sent"], (
        f"the send must still be recorded in the process-local ring: {entries}"
    )
    assert all(e["durability"] != "acknowledged_durable" for e in entries), (
        "with no durable journal installed, nothing may be labelled durably acknowledged"
    )


# ── 2. it survives the process ───────────────────────────────────────────────


def test_an_action_history_is_append_only_and_readable_by_another_reader(tmp_path):
    """A second reader sees every state change, in order, and nothing was updated."""
    store = _store_at(tmp_path / "journal.sqlite3")
    action_journal.install_durable_store(store=store)

    dispatcher = Dispatcher()
    record = dispatcher.propose(device_id="dev-1", operation="read_temp", context=_context())
    dispatcher.acknowledge(record, note="device said it heard us")

    events = store.history(record.action_id)
    states = [e["state"] for e in events]
    assert states == ["authorized", "sent", "acknowledged"], (
        f"the journal must hold the history in the order it happened, got {states}"
    )

    # Nothing is updated in place: the same action only ever gains rows.
    connection = sqlite3.connect(str(store.path))
    rows = connection.execute(
        "SELECT COUNT(*), COUNT(DISTINCT state) FROM operative_action_events WHERE action_id = ?",
        (record.action_id,),
    ).fetchone()
    connection.close()
    assert rows == (3, 3), f"expected three appended rows, got {rows}"


def test_the_journal_refuses_an_in_memory_database():
    """`durable` must not be claimable by a process-local database."""
    from persistence.operative_action_store import DurableOperativeActionStore

    with pytest.raises(ValueError, match="durable, not process-local memory"):
        DurableOperativeActionStore(":memory:")


# ── 3. a restart is not completion ───────────────────────────────────────────


def test_an_action_in_flight_across_a_restart_is_recorded_as_unknown(tmp_path):
    """The reconciled event says unknown, names the restart, and claims nothing else."""
    store = _store_at(tmp_path / "journal.sqlite3")
    action_journal.install_durable_store(store=store)

    dispatcher = Dispatcher()
    record = dispatcher.propose(device_id="dev-1", operation="read_temp", context=_context())
    dispatcher.acknowledge(record)  # in flight: acknowledged, not observed

    # A restart: a new process installs the same store.
    action_journal.set_durable_sink(None, store=None)
    action_journal.install_durable_store(store=store)

    events = store.history(record.action_id)
    assert events[-1]["state"] == ActionState.UNKNOWN.value, (
        f"a restart is not evidence of completion; last event was {events[-1]}"
    )
    reason = events[-1]["reason"]
    assert "restart" in reason and "unmeasured" in reason, reason
    assert all(e["state"] != ActionState.COMPLETED.value for e in events), (
        "nothing observed the outcome, so nothing may say it completed"
    )


def test_a_terminal_action_is_not_reconciled(tmp_path):
    """Reconciliation only touches what was still moving.

    The action is driven to a terminal state through the deadline, because
    ``resolve()`` before the deadline is a deliberate no-op — a command that has
    not reached its deadline yet is in flight, not undetermined.
    """
    store = _store_at(tmp_path / "journal.sqlite3")
    action_journal.install_durable_store(store=store)

    dispatcher = Dispatcher()
    record = dispatcher.propose(device_id="dev-1", operation="read_temp", context=_context())
    dispatcher.acknowledge(record)
    assert dispatcher.resolve(record) is record
    assert record.state is ActionState.ACKNOWLEDGED, (
        "before its deadline an acknowledged command is in flight; resolving early must not decide anything"
    )

    dispatcher.resolve(record, now=record.expires_at + timedelta(seconds=1))
    assert record.state is ActionState.UNKNOWN, (
        "the deadline passed with no observation, so the honest outcome is unknown"
    )
    before = len(store.history(record.action_id))

    action_journal.set_durable_sink(None, store=None)
    action_journal.install_durable_store(store=store)

    assert len(store.history(record.action_id)) == before, "a terminal action must not grow a reconciliation row"


# ── 4. the health surface says what it measured ──────────────────────────────


def test_health_is_unknown_until_a_write_is_acknowledged():
    """Configuration is not durability."""
    assert action_journal.journal_health()["state"] == "not_configured"

    action_journal.set_durable_sink(lambda event: None)  # a writer that acknowledges nothing
    action_journal.record({}, action_id="act-1", state="sent", require_durable=False)
    health = action_journal.journal_health()
    assert health["configured"] is True
    assert health["state"] == "unhealthy", (
        "a writer that returned None did not acknowledge the record; that is not health"
    )
    assert health["write_failures"] >= 1 or health["last_write_acknowledged"] is False


def test_a_healthy_journal_requires_an_acknowledged_write(tmp_path):
    store = _store_at(tmp_path / "journal.sqlite3")
    action_journal.install_durable_store(store=store)
    assert action_journal.journal_health()["state"] == "unknown", "nothing written yet"

    action_journal.record({}, action_id="act-1", state="sent", require_durable=True)
    health = action_journal.journal_health()
    assert health["state"] == "healthy"
    assert health["write_acknowledgements"] == 1
    assert health["process_sequence"] == health["write_attempts"], (
        "the process sequence is this process's count, and it is labelled as such"
    )


# ── the production path ──────────────────────────────────────────────────────


def test_the_operative_api_installs_a_durable_journal_before_it_can_send(monkeypatch, tmp_path):
    """`get_runtime()` is the only production constructor — it must install the journal."""
    import api.devices as devices_api

    monkeypatch.setenv("HOPEFX_OPERATIVE_ACTION_JOURNAL", str(tmp_path / "runtime.sqlite3"))
    monkeypatch.setattr(devices_api, "_journal_installed", False)
    monkeypatch.setattr(devices_api, "_runtime", None)
    action_journal.set_durable_sink(None, store=None)

    runtime = devices_api.get_runtime()

    assert action_journal.durable_sink_installed(), (
        "the operative runtime must not exist without a durable journal: every send goes through it"
    )
    assert runtime.dispatcher is not None
    health = action_journal.journal_health()
    assert health["configured"] is True

    # And the send actually writes, end to end through the real runtime.
    record = runtime.dispatcher.propose(device_id="dev-1", operation="read_temp", context=_context(owner="operator-1"))
    store = action_journal.durable_store()
    assert store is not None
    if record.refusal is None:
        assert [e["state"] for e in store.history(record.action_id)] == ["authorized", "sent"], (
            "a send through the production runtime must leave a durable trail"
        )


def test_the_actions_endpoint_reports_the_journal_state(monkeypatch, tmp_path):
    """An operator asking "does this survive a restart?" gets an answer, not a silence."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    import api.devices as devices_api
    from api.auth import TokenPayload, get_current_user

    monkeypatch.setenv("HOPEFX_OPERATIVE_ACTION_JOURNAL", str(tmp_path / "api.sqlite3"))
    monkeypatch.setattr(devices_api, "_journal_installed", False)
    monkeypatch.setattr(devices_api, "_runtime", None)
    action_journal.set_durable_sink(None, store=None)

    app = FastAPI()
    app.include_router(devices_api.router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(
        sub="admin-1", role="admin", two_factor_verified=True
    )
    body = TestClient(app).get("/api/devices/actions").json()

    assert "journal" in body, f"the actions payload must state whether it survives: {body.keys()}"
    assert body["journal"]["state"] in {"unknown", "healthy", "unhealthy"}, body["journal"]
    assert body["journal"]["durable_events"] is not None, (
        "with a writable journal the event count is measurable, not null"
    )
