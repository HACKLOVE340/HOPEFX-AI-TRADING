"""SafePlatformState: revision checks, all-or-nothing commits and rollback, against a fake shared store."""

from __future__ import annotations

import copy
import logging

import pytest

import api.state_store as ss
from api.state_store import SafePlatformState, StaleStateError, StateUnavailableError

pytestmark = pytest.mark.unit


class _Store:
    """Values are copied in and out, as a JSON-serialising store (Redis/DB) does."""

    def __init__(self):
        self.data: dict = {}
        self.fail_keys: set = set()
        self.fail_staging = False
        self.fail_delete = False

    def get(self, key, default=None):
        return copy.deepcopy(self.data.get(key, default))

    def set(self, key, value, changed_by=""):
        if key.startswith("safe_platform:staging:") and self.fail_staging:
            return False
        if key in self.fail_keys:
            return False
        self.data[key] = copy.deepcopy(value)
        return True

    def delete(self, key):
        if self.fail_delete:
            raise ConnectionError("redis gone")
        self.data.pop(key, None)


@pytest.fixture
def store(monkeypatch):
    s = _Store()
    monkeypatch.setattr(ss, "config_store", s)
    return s


def _staging_keys(store):
    return [k for k in store.data if k.startswith("safe_platform:staging:")]


def test_each_write_bumps_the_revision_and_leaves_no_staging_key(store):
    st = SafePlatformState()
    assert st.get_revision() == 0
    assert st.add_proposal({"id": "p1"}, "alice") == 1
    assert st.add_approval({"proposal_id": "p1", "by": "bob"}, "bob") == 2
    assert st.get_proposals() == [{"id": "p1"}]
    assert st.get_approvals_for_proposal("p1") == [{"proposal_id": "p1", "by": "bob"}]
    assert _staging_keys(store) == []


def test_a_write_against_a_stale_revision_changes_nothing(store):
    st = SafePlatformState()
    st.add_task({"id": "t1", "created_by": "a"}, "a")
    with pytest.raises(StaleStateError):
        st.update_task("t1", {"state": "done"}, "a", expected_revision=0)
    assert st.get_task("t1")["created_by"] == "a" and "state" not in st.get_task("t1")
    assert st.get_revision() == 1


def test_a_failed_staging_write_is_unavailable_and_commits_nothing(store):
    st = SafePlatformState()
    store.fail_staging = True
    with pytest.raises(StateUnavailableError, match="staging"):
        st.add_task({"id": "t1"}, "a")
    assert st.get_tasks() == [] and st.get_revision() == 0


def test_a_mid_commit_failure_rolls_back_the_keys_already_written(store):
    st = SafePlatformState()
    st.add_task({"id": "t1"}, "a")  # revision 1, tasks = [t1]
    store.fail_keys = {SafePlatformState.KEY_REVISION}  # revision is written after the tasks key
    with pytest.raises(StateUnavailableError, match="transactional commit failed"):
        st.add_task({"id": "t2"}, "a")
    assert st.get_tasks() == [{"id": "t1"}]  # restored
    assert st.get_revision() == 1
    assert _staging_keys(store) == []


def test_a_staging_key_that_cannot_be_deleted_is_logged(store, caplog):
    store.fail_delete = True
    with caplog.at_level(logging.WARNING, logger="api.state_store"):
        SafePlatformState().set_routes([{"model": "m"}], "a")
    assert "not deleted" in caplog.text


def test_update_of_an_unknown_record_raises_keyerror(store):
    st = SafePlatformState()
    for call in (
        lambda: st.update_proposal("nope", {}, "a"),
        lambda: st.update_task("nope", {}, "a"),
        lambda: st.update_integration("nope", {}, "a"),
    ):
        with pytest.raises(KeyError):
            call()


def test_integration_secrets_are_never_persisted(store):
    store.data[SafePlatformState.KEY_INTEGRATIONS] = [{"id": "i1", "name": "x"}]
    st = SafePlatformState()
    st.update_integration("i1", {"access_token": "s3cr3t", "secret": "x", "enabled": True}, "a")
    saved = st.get_integration("i1")
    assert saved == {"id": "i1", "name": "x", "enabled": True}
    assert st.get_integration("missing") is None


def test_evidence_is_trimmed_to_the_most_recent_entries(store):
    st = SafePlatformState()
    for i in range(5):
        st.append_evidence({"run_id": f"r{i}"}, "a", limit=3)
    assert [e["run_id"] for e in st.get_evidence()] == ["r2", "r3", "r4"]
    assert st.get_evidence_for_run("r4") == {"run_id": "r4"}
    assert st.get_evidence_for_run("r0") is None


def test_get_task_respects_the_owner_filter(store):
    st = SafePlatformState()
    st.add_task({"id": "t1", "created_by": "alice"}, "alice")
    assert st.get_task("t1", created_by="alice")["id"] == "t1"
    assert st.get_task("t1", created_by="mallory") is None


def test_an_unreadable_revision_counts_as_zero(store):
    store.data[SafePlatformState.KEY_REVISION] = "garbage"
    assert SafePlatformState().get_revision() == 0


def test_a_single_key_write_failure_is_reported(store, caplog):
    store.fail_keys = {"k"}
    with caplog.at_level(logging.ERROR, logger="api.state_store"):
        assert SafePlatformState()._write("k", 1, "a") is False
    assert "failed to write k" in caplog.text
