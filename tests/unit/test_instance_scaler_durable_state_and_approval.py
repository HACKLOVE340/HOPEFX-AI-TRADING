"""InstanceScaler: an injected store round-trips state, persistence failures are loud, approval gates start."""

from __future__ import annotations

import logging
from types import SimpleNamespace

import pytest

from ai.instances.scaler import InstanceScaler, InstanceStatus

pytestmark = pytest.mark.unit


class _Store:
    def __init__(self, data=None, fail_set=False):
        self.data = dict(data or {})
        self.fail_set = fail_set

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value):
        if self.fail_set:
            raise OSError("disk full")
        self.data[key] = value


def _spec(status="approved", purpose="Analyst"):
    return SimpleNamespace(purpose=purpose, tier="observe", max_budget=1.0, timeout_seconds=30.0, status=status)


class _Registry:
    def __init__(self, spec=None, exc=None):
        self.spec, self.exc = spec, exc

    def resolve(self, role_id):
        if self.exc:
            raise self.exc
        return self.spec


def test_state_written_by_one_scaler_is_restored_by_the_next():
    store = _Store()
    first = InstanceScaler(_Registry(_spec()), config_store=store)
    inst = first.spawn("analyst", workload="w1")
    second = InstanceScaler(_Registry(_spec()), config_store=store)
    restored = second.list_instances()
    assert [i.instance_id for i in restored] == [inst.instance_id]
    assert restored[0].workload == "w1"
    assert store.data["agent_scaler:role_budget_used"]["analyst"] == pytest.approx(0.1)


def test_unreadable_durable_state_is_logged_and_the_scaler_starts_empty(caplog):
    class _Broken(_Store):
        def get(self, key, default=None):
            raise RuntimeError("store offline")

    with caplog.at_level(logging.WARNING, logger="ai.instances.scaler"):
        s = InstanceScaler(config_store=_Broken())
    assert s.list_instances() == []
    assert "failed to load durable state" in caplog.text


def test_a_persistence_failure_is_logged_at_error(caplog):
    s = InstanceScaler(_Registry(_spec()), config_store=_Store(fail_set=True))
    with caplog.at_level(logging.ERROR, logger="ai.instances.scaler"):
        s.spawn("analyst")
    assert "failed to persist state" in caplog.text


def test_an_approved_role_starts_and_carries_its_spec():
    s = InstanceScaler(_Registry(_spec(purpose="Gold analyst")))
    inst = s.spawn("analyst")
    assert inst.role_purpose == "Gold analyst" and inst.timeout_seconds == 30.0
    assert s.start(inst.instance_id) is True
    assert s.list_instances()[0].status == InstanceStatus.RUNNING


def test_an_unapproved_role_is_refused_at_start():
    s = InstanceScaler(_Registry(_spec(status="pending")))
    inst = s.spawn("analyst")
    assert s.start(inst.instance_id) is False


def test_a_registry_that_raises_leaves_the_instance_unapproved(caplog):
    s = InstanceScaler(_Registry(exc=RuntimeError("registry down")))
    with caplog.at_level(logging.WARNING, logger="ai.instances.scaler"):
        inst = s.spawn("analyst")
        assert s.start(inst.instance_id) is False
    assert "Could not resolve role" in caplog.text
    assert "could not read approval status" in caplog.text


def test_start_refuses_an_unknown_or_already_started_instance():
    s = InstanceScaler(_Registry(_spec()))
    inst = s.spawn("analyst")
    assert s.start("nope") is False
    assert s.start(inst.instance_id) is True
    assert s.start(inst.instance_id) is False


def test_fail_and_terminate_release_the_reservation_once():
    s = InstanceScaler(_Registry(_spec()))
    a, b = s.spawn("analyst"), s.spawn("analyst")
    assert s.fail(a.instance_id, "boom") is True
    assert s.terminate(b.instance_id) is True
    assert s.terminate(b.instance_id) is True  # idempotent release
    assert s._role_budget_used["analyst"] == pytest.approx(0.0)
    assert s.fail("nope") is False and s.terminate("nope") is False


def test_scale_down_terminates_live_instances_and_keeps_completed_ones():
    s = InstanceScaler(_Registry(_spec()))
    live, done = s.spawn("analyst"), s.spawn("analyst")
    s.start(done.instance_id)
    s.complete(done.instance_id, "ok")
    assert s.scale_down("analyst") == 1
    statuses = {i.instance_id: i.status for i in s.list_instances()}
    assert statuses[live.instance_id] == InstanceStatus.TERMINATED
    assert statuses[done.instance_id] == InstanceStatus.COMPLETED
