# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Transactional behaviour of ``api.state_store.SafePlatformState``.

The state store backs approvals, so the properties that matter are: a stale
writer is refused rather than overwriting, a failed write never leaves the
state half-updated, and a secret is never persisted. The shared config store is
replaced by an in-memory fake with switchable failures; Redis and the database
are never touched.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest

from api import state_store
from api.state_store import (
    SafePlatformState,
    StaleStateError,
    StateUnavailableError,
    safe_platform_state,
)

pytestmark = pytest.mark.unit


class FakeConfigStore:
    """In-memory stand-in for ``core.config_store.config_store``.

    Like the real store (which round-trips JSON), ``get`` hands out copies, so a
    caller that mutates what it read cannot change stored state by aliasing.
    """

    def __init__(self) -> None:
        self.data: dict[str, Any] = {}
        self.fail_set_for: set[str] = set()  # keys whose set() answers False
        self.raise_set_for: set[str] = set()  # keys whose set() raises
        self.fail_on_staging = False
        self.fail_delete = False
        self.deleted: list[str] = []
        self.writes: list[tuple[str, Any]] = []

    def get(self, key: str, default: Any = None) -> Any:
        return copy.deepcopy(self.data.get(key, default))

    def set(self, key: str, value: Any, changed_by: str = "") -> bool:
        if key in self.raise_set_for:
            raise OSError(f"redis gone while writing {key}")
        if key in self.fail_set_for or (self.fail_on_staging and key.startswith("safe_platform:staging:")):
            return False
        self.writes.append((key, copy.deepcopy(value)))
        self.data[key] = copy.deepcopy(value)
        return True

    def delete(self, key: str) -> bool:
        if self.fail_delete:
            raise OSError("delete failed")
        self.deleted.append(key)
        self.data.pop(key, None)
        return True


@pytest.fixture
def store(monkeypatch) -> tuple[SafePlatformState, FakeConfigStore]:
    fake = FakeConfigStore()
    monkeypatch.setattr(state_store, "config_store", fake)
    return SafePlatformState(), fake


class TestRevision:
    def test_a_fresh_store_is_at_revision_zero(self, store):
        state, _ = store
        assert state.get_revision() == 0

    @pytest.mark.parametrize("raw", ["", None, 0, "not-a-number", object()])
    def test_unreadable_or_empty_revision_reads_as_zero(self, store, raw):
        state, fake = store
        fake.data[state.KEY_REVISION] = raw
        assert state.get_revision() == 0

    def test_numeric_string_revision_is_accepted(self, store):
        state, fake = store
        fake.data[state.KEY_REVISION] = "7"
        assert state.get_revision() == 7

    def test_next_revision_is_current_plus_one_without_writing(self, store):
        state, fake = store
        fake.data[state.KEY_REVISION] = 4
        assert state._next_revision() == 5
        assert fake.data[state.KEY_REVISION] == 4
        assert fake.writes == []


class TestMutate:
    def test_a_write_bumps_the_revision_and_stores_the_values(self, store):
        state, fake = store
        new_rev = state.mutate({state.KEY_PROPOSALS: [{"id": "p1"}]}, "alice")
        assert new_rev == 1
        assert state.get_revision() == 1
        assert state.get_proposals() == [{"id": "p1"}]
        assert fake.data[state.KEY_REVISION] == 1

    def test_staging_key_is_removed_after_a_successful_commit(self, store):
        state, fake = store
        state.mutate({state.KEY_TASKS: []}, "alice")
        assert not [k for k in fake.data if k.startswith("safe_platform:staging:")]
        assert any(k.startswith("safe_platform:staging:") for k in fake.deleted)

    def test_a_stale_expected_revision_is_refused_and_writes_nothing(self, store):
        state, fake = store
        state.mutate({state.KEY_TASKS: [{"id": "t1"}]}, "alice")
        before = dict(fake.data)
        writes_before = len(fake.writes)

        with pytest.raises(StaleStateError, match="expected 0, current 1"):
            state.mutate({state.KEY_TASKS: [{"id": "evil"}]}, "mallory", expected_revision=0)

        assert fake.data == before
        assert len(fake.writes) == writes_before

    def test_matching_expected_revision_is_accepted(self, store):
        state, _ = store
        assert state.mutate({state.KEY_TASKS: []}, "a", expected_revision=0) == 1
        assert state.mutate({state.KEY_TASKS: []}, "a", expected_revision=1) == 2

    def test_staging_failure_aborts_before_any_state_key_changes(self, store):
        state, fake = store
        fake.data[state.KEY_PROPOSALS] = [{"id": "old"}]
        fake.fail_on_staging = True

        with pytest.raises(StateUnavailableError, match="staging write failed"):
            state.mutate({state.KEY_PROPOSALS: [{"id": "new"}]}, "alice")

        assert fake.data[state.KEY_PROPOSALS] == [{"id": "old"}]
        assert state.get_revision() == 0

    def test_staging_exception_is_reraised_after_cleanup(self, store):
        state, fake = store

        class Boom(FakeConfigStore):
            def set(self, key, value, changed_by=""):
                if key.startswith("safe_platform:staging:"):
                    raise OSError("staging exploded")
                return super().set(key, value, changed_by)

        boom = Boom()
        state_store.config_store = boom  # restored by the fixture's monkeypatch teardown
        with pytest.raises(OSError, match="staging exploded"):
            state.mutate({state.KEY_TASKS: []}, "alice")
        assert any(k.startswith("safe_platform:staging:") for k in boom.deleted)

    def test_a_mid_commit_failure_restores_keys_already_written(self, store):
        state, fake = store
        fake.data[state.KEY_PROPOSALS] = [{"id": "old"}]
        fake.data[state.KEY_TASKS] = [{"id": "old-task"}]
        # Values are promoted in insertion order; the revision key goes last and fails.
        fake.fail_set_for = {state.KEY_REVISION}

        with pytest.raises(StateUnavailableError, match="transactional commit failed") as exc:
            state.mutate(
                {state.KEY_PROPOSALS: [{"id": "new"}], state.KEY_TASKS: [{"id": "new-task"}]},
                "alice",
            )

        assert "Previous state restored for 2 keys" in str(exc.value)
        assert fake.data[state.KEY_PROPOSALS] == [{"id": "old"}]
        assert fake.data[state.KEY_TASKS] == [{"id": "old-task"}]
        assert not [k for k in fake.data if k.startswith("safe_platform:staging:")]

    def test_a_failed_rollback_is_logged_and_the_original_error_still_surfaces(self, store, caplog):
        state, fake = store
        fake.data[state.KEY_PROPOSALS] = [{"id": "old"}]

        class FailsOnRollback(FakeConfigStore):
            """Accept each key once, refuse the revision key, and raise when asked to restore."""

            def __init__(self, base: FakeConfigStore):
                super().__init__()
                self.data = base.data
                self.seen: set[str] = set()

            def set(self, key, value, changed_by=""):
                if key == "safe_platform:revision":
                    return False
                if key in self.seen:
                    raise OSError("cannot restore")
                if not key.startswith("safe_platform:staging:"):
                    self.seen.add(key)
                return super().set(key, value, changed_by)

        failing = FailsOnRollback(fake)
        state_store.config_store = failing
        with caplog.at_level("ERROR", logger="api.state_store"):
            with pytest.raises(StateUnavailableError, match="transactional commit failed"):
                state.mutate({state.KEY_PROPOSALS: [{"id": "new"}]}, "alice")
        assert "rollback failed for safe_platform:proposals" in caplog.text

    def test_cleanup_failure_after_success_does_not_fail_the_write(self, store):
        state, fake = store
        fake.fail_delete = True
        assert state.mutate({state.KEY_TASKS: [{"id": "t"}]}, "alice") == 1
        assert state.get_tasks() == [{"id": "t"}]

    def test_commit_exception_is_wrapped_as_unavailable(self, store):
        state, fake = store
        fake.raise_set_for = {state.KEY_TASKS}
        with pytest.raises(StateUnavailableError, match="redis gone while writing"):
            state.mutate({state.KEY_TASKS: []}, "alice")
        assert state.get_revision() == 0

    def test_state_unavailable_is_a_runtime_error_for_older_callers(self):
        assert issubclass(StateUnavailableError, RuntimeError)


class TestWriteHelper:
    def test_write_reports_failure_and_logs_it(self, store, caplog):
        state, fake = store
        fake.fail_set_for = {"k"}
        with caplog.at_level("ERROR", logger="api.state_store"):
            assert state._write("k", 1, "alice") is False
        assert "failed to write k" in caplog.text
        assert state._write("ok", 1, "alice") is True


class TestReads:
    def test_every_read_defaults_to_an_empty_list(self, store):
        state, fake = store
        for getter in (
            state.get_proposals,
            state.get_approvals,
            state.get_integrations,
            state.get_tasks,
            state.get_routes,
            state.get_evidence,
        ):
            assert getter() == []
        # A stored None also reads as empty, not as None.
        fake.data[state.KEY_ROUTES] = None
        assert state.get_routes() == []


class TestProposals:
    def test_add_then_update_a_proposal(self, store):
        state, _ = store
        assert state.add_proposal({"id": "p1", "status": "pending"}, "alice") == 1
        assert state.update_proposal("p1", {"status": "approved"}, "bob") == 2
        assert state.get_proposals() == [{"id": "p1", "status": "approved"}]

    def test_updating_an_unknown_proposal_raises_and_writes_nothing(self, store):
        state, fake = store
        with pytest.raises(KeyError, match="Proposal not found: nope"):
            state.update_proposal("nope", {"status": "x"}, "bob")
        assert fake.writes == []

    def test_update_with_a_stale_revision_is_refused(self, store):
        state, _ = store
        state.add_proposal({"id": "p1", "status": "pending"}, "alice")
        with pytest.raises(StaleStateError):
            state.update_proposal("p1", {"status": "approved"}, "bob", expected_revision=0)
        assert state.get_proposals()[0]["status"] == "pending"


class TestApprovals:
    def test_approvals_are_filtered_by_proposal(self, store):
        state, _ = store
        state.add_approval({"proposal_id": "p1", "by": "bob"}, "bob")
        state.add_approval({"proposal_id": "p2", "by": "carol"}, "carol")
        state.add_approval({"proposal_id": "p1", "by": "dave"}, "dave")
        assert [a["by"] for a in state.get_approvals_for_proposal("p1")] == ["bob", "dave"]
        assert state.get_approvals_for_proposal("none") == []
        assert state.get_revision() == 3


class TestTasks:
    def test_add_update_and_lookup_a_task(self, store):
        state, _ = store
        state.add_task({"id": "t1", "created_by": "alice", "state": "new"}, "alice")
        state.update_task("t1", {"state": "done"}, "alice")
        assert state.get_task("t1") == {"id": "t1", "created_by": "alice", "state": "done"}

    def test_lookup_can_be_scoped_to_the_creator(self, store):
        state, _ = store
        state.add_task({"id": "t1", "created_by": "alice"}, "alice")
        assert state.get_task("t1", created_by="alice") is not None
        assert state.get_task("t1", created_by="mallory") is None
        assert state.get_task("missing") is None

    def test_updating_an_unknown_task_raises_and_writes_nothing(self, store):
        state, fake = store
        with pytest.raises(KeyError, match="Task not found: ghost"):
            state.update_task("ghost", {}, "alice")
        assert fake.writes == []

    def test_update_with_a_stale_revision_is_refused(self, store):
        state, _ = store
        state.add_task({"id": "t1"}, "alice")
        with pytest.raises(StaleStateError):
            state.update_task("t1", {"x": 1}, "alice", expected_revision=0)


class TestRoutesAndEvidence:
    def test_set_routes_replaces_the_whole_list(self, store):
        state, _ = store
        state.set_routes([{"model": "a"}], "alice")
        state.set_routes([{"model": "b"}], "alice")
        assert state.get_routes() == [{"model": "b"}]

    def test_evidence_is_trimmed_to_the_newest_entries(self, store):
        state, _ = store
        for i in range(5):
            state.append_evidence({"run_id": f"r{i}"}, "alice", limit=3)
        assert [e["run_id"] for e in state.get_evidence()] == ["r2", "r3", "r4"]

    def test_evidence_is_found_by_run_id(self, store):
        state, _ = store
        state.append_evidence({"run_id": "r1", "ok": True}, "alice")
        assert state.get_evidence_for_run("r1") == {"run_id": "r1", "ok": True}
        assert state.get_evidence_for_run("r2") is None


class TestIntegrations:
    def test_lookup_by_id(self, store):
        state, fake = store
        fake.data[state.KEY_INTEGRATIONS] = [{"id": "i1", "name": "one"}]
        assert state.get_integration("i1") == {"id": "i1", "name": "one"}
        assert state.get_integration("i2") is None

    def test_secrets_are_stripped_before_persisting(self, store):
        state, fake = store
        fake.data[state.KEY_INTEGRATIONS] = [{"id": "i1", "name": "one"}]

        state.update_integration(
            "i1",
            {
                "name": "renamed",
                "secret": "s3",  # pragma: allowlist secret
                "token_value": "t",
                "access_token": "a",
                "refresh_token": "r",
            },
            "alice",
        )

        stored = fake.data[state.KEY_INTEGRATIONS]
        assert stored == [{"id": "i1", "name": "renamed"}]
        # Nothing secret reached any write, including the staging blob.
        assert all("s3" not in str(value) for _, value in fake.writes)

    def test_updating_an_unknown_integration_raises_and_writes_nothing(self, store):
        state, fake = store
        with pytest.raises(KeyError, match="Integration not found: i9"):
            state.update_integration("i9", {"name": "x"}, "alice")
        assert fake.writes == []


def test_module_singleton_is_a_safe_platform_state():
    assert isinstance(safe_platform_state, SafePlatformState)
