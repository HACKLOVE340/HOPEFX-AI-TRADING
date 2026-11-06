from __future__ import annotations

import threading
import time

import pytest

from ai.jobs.runner import JobRunner
from ai.jobs.store import InMemoryJobStore


@pytest.mark.parametrize("raises", [False, True])
def test_reaped_timeout_preserves_terminal_state_and_releases_slot(raises):
    store = InMemoryJobStore()
    runner = JobRunner(max_concurrent=1, store=store)
    entered = threading.Event()
    release = threading.Event()
    next_started = threading.Event()

    def work(report):
        entered.set()
        assert release.wait(2)
        report("late progress")
        if raises:
            raise RuntimeError("late failure")
        return "late result"

    try:
        first = runner.submit(prompt="first", operator="alice", work=work, timeout_s=10)
        assert entered.wait(1)
        second = runner.submit(prompt="second", operator="alice", work=lambda report: next_started.set())
        # Inject the expired deadline into the real read path, without sleeps.
        runner.get(first, operator="alice").deadline = time.monotonic() - 1
        assert runner.get(first, operator="alice").state == "timed_out"
        assert not next_started.is_set(), "a timeout cannot free a still-running physical worker"
        stored = store.read_for("alice")
        assert next(record for record in stored if record.id == first).state == "timed_out"
        release.set()
        runner._futures[first].result(timeout=1)
        assert next_started.wait(1), "a reaped timeout leaked its admission slot"
        runner._futures[second].result(timeout=1)
        assert runner.get(first, operator="alice").state == "timed_out"
        assert runner.get(first, operator="alice").result is None
        assert runner.get(first, operator="alice").progress == []
        assert runner._running == 0
    finally:
        release.set()
        runner.shutdown()


def test_queued_cancellation_frees_queue_capacity_without_starting_work():
    runner = JobRunner(max_concurrent=1, max_queued=1)
    entered = threading.Event()
    release = threading.Event()
    cancelled_started = threading.Event()

    def blocker(report):
        entered.set()
        assert release.wait(2)

    try:
        first = runner.submit(prompt="first", operator="alice", work=blocker)
        assert entered.wait(1)
        cancelled = runner.submit(prompt="cancelled", operator="alice", work=lambda report: cancelled_started.set())
        assert runner.cancel(cancelled, operator="bob") is False
        assert runner.cancel(cancelled, operator="alice") is True
        assert runner.get(cancelled, operator="alice").state == "cancelled"
        third = runner.submit(prompt="replacement", operator="alice", work=lambda report: "replacement")
        release.set()
        runner._futures[first].result(timeout=1)
        runner._futures[third].result(timeout=1)
        assert not cancelled_started.is_set()
        assert runner._running == 0
    finally:
        release.set()
        runner.shutdown()


def test_running_cancellation_does_not_become_failed_on_late_exception():
    runner = JobRunner(max_concurrent=1)
    entered = threading.Event()
    release = threading.Event()

    def work(report):
        entered.set()
        assert release.wait(2)
        raise RuntimeError("failure after cancellation")

    try:
        job = runner.submit(prompt="first", operator="alice", work=work)
        assert entered.wait(1)
        assert runner.cancel(job, operator="alice")
        release.set()
        runner._futures[job].result(timeout=1)
        assert runner.get(job, operator="alice").state == "cancelled"
        assert runner._running == 0
    finally:
        release.set()
        runner.shutdown()


def test_real_submissions_record_running_and_queued_work_for_restart_recovery():
    store = InMemoryJobStore()
    runner = JobRunner(max_concurrent=1, store=store)
    entered = threading.Event()
    release = threading.Event()

    def work(report):
        report("working")
        entered.set()
        assert release.wait(2)

    try:
        running = runner.submit(prompt="running", operator="alice", work=work)
        assert entered.wait(1)
        queued = runner.submit(prompt="queued", operator="alice", work=lambda report: None)
        records = {record.id: record for record in store.read_for("alice")}
        assert records[running].state == "running"
        assert records[running].progress == ["working"]
        assert records[queued].state == "queued"
        restarted = JobRunner(store=store)
        try:
            # A second worker is not a restart while the owner is alive.
            assert {record.id: record.state for record in restarted.recover("alice")} == {
                running: "running",
                queued: "queued",
            }
            runner.shutdown()
            assert {record.id: record.state for record in restarted.recover("alice")} == {
                running: "interrupted",
                queued: "interrupted",
            }
            assert restarted.recover("bob") == []
        finally:
            restarted.shutdown()
    finally:
        release.set()
        runner.shutdown()


@pytest.mark.parametrize("fails", [False, True])
def test_reaping_between_completion_check_and_finish_preserves_timeout(monkeypatch, fails):
    store = InMemoryJobStore()
    runner = JobRunner(max_concurrent=1, store=store)
    finishing = threading.Event()
    release = threading.Event()
    original_finish = runner._finish

    def paused_finish(job, state, **kwargs):
        finishing.set()
        assert release.wait(2)
        return original_finish(job, state, **kwargs)

    monkeypatch.setattr(runner, "_finish", paused_finish)

    def work(report):
        if fails:
            raise RuntimeError("late worker failure")
        return "late success"

    try:
        job_id = runner.submit(prompt="race", operator="alice", work=work, timeout_s=10)
        assert finishing.wait(1)
        runner.get(job_id, operator="alice").deadline = time.monotonic() - 1
        assert runner.get(job_id, operator="alice").state == "timed_out"
        release.set()
        runner._futures[job_id].result(timeout=1)
        job = runner.get(job_id, operator="alice")
        assert job.state == "timed_out"
        assert job.result is None
        assert job.error == "exceeded its 10s deadline"
        recorded = next(record for record in store.read_for("alice") if record.id == job_id)
        assert recorded.state == "timed_out"
        assert recorded.result is None
        assert runner._running == 0
    finally:
        release.set()
        runner.shutdown()
