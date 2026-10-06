# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The operator's jobs screen includes durable history without crossing owners."""

from __future__ import annotations

import threading
import time

import pytest

from ai.jobs.priority import AgeingPriorityQueue
from ai.jobs.runner import JobRunner
from ai.jobs.store import InMemoryJobStore, JobRecord

pytestmark = pytest.mark.unit


def test_finished_jobs_appear_in_the_operators_snapshot_after_restart() -> None:
    store = InMemoryJobStore()
    first = JobRunner(store=store)
    try:
        job_id = first.submit(prompt="gold research", operator="alice", work=lambda _report: "private answer")
        deadline = time.monotonic() + 5
        while first.get(job_id).state != "succeeded" and time.monotonic() < deadline:
            time.sleep(0.01)
        assert first.get(job_id).state == "succeeded"
    finally:
        first.shutdown()

    second = JobRunner(store=store)
    try:
        jobs = second.snapshot(operator="alice")["jobs"]
        assert len(jobs) == 1
        assert jobs[0]["id"] == job_id
        assert jobs[0]["prompt"] == "gold research"
        assert jobs[0]["state"] == "succeeded"
        assert jobs[0]["result"] == "private answer"
        assert "private answer" not in repr(second.snapshot(operator="bob"))
    finally:
        second.shutdown()


def test_snapshot_uses_live_result_over_stale_persisted_state() -> None:
    store = InMemoryJobStore()
    runner = JobRunner(store=store)
    try:
        job_id = runner.submit(prompt="latest", operator="alice", work=lambda _report: "new result")
        deadline = time.monotonic() + 5
        while runner.get(job_id).state != "succeeded" and time.monotonic() < deadline:
            time.sleep(0.01)
        assert runner.get(job_id).state == "succeeded"
        store.write(JobRecord(id=job_id, operator="alice", prompt="old", state="failed", error="stale"))
        matching = [job for job in runner.snapshot(operator="alice")["jobs"] if job["id"] == job_id]
        assert len(matching) == 1
        assert matching[0]["state"] == "succeeded"
        assert matching[0]["result"] == "new result"
    finally:
        runner.shutdown()


def test_snapshot_keeps_an_orphaned_running_job_visible_as_interrupted() -> None:
    store = InMemoryJobStore()
    store.write(
        JobRecord(
            id="orphan",
            operator="alice",
            prompt="orphan",
            state="running",
            correlation_id="event-root",
        )
    )
    runner = JobRunner(store=store)
    try:
        snapshot = runner.snapshot(operator="alice")
        jobs = snapshot["jobs"]
        assert len(jobs) == 1
        assert jobs[0]["id"] == "orphan"
        assert jobs[0]["state"] == "interrupted"
        assert jobs[0]["error"]
        assert jobs[0]["correlation_id"] == "event-root"
        assert snapshot["running"] == 0
        assert snapshot["queued"] == 0
    finally:
        runner.shutdown()


def test_miskeyed_persisted_job_cannot_leak_its_prompt_or_result() -> None:
    store = InMemoryJobStore()
    store.put_raw(
        "alice",
        JobRecord(id="bob-id", operator="bob", prompt="bob private", state="succeeded", result="bob answer").as_dict(),
    )
    store.write(JobRecord(id="alice-id", operator="alice", prompt="alice", state="succeeded", result="alice"))
    runner = JobRunner(store=store)
    try:
        assert [record.id for record in runner.recover("alice")] == ["alice-id"]
        snapshot = runner.snapshot(operator="alice")
        assert [job["id"] for job in snapshot["jobs"]] == ["alice-id"]
        assert "bob private" not in repr(snapshot)
        assert "bob answer" not in repr(snapshot)
    finally:
        runner.shutdown()


def test_operator_queue_metrics_exclude_other_operators_waiting_work() -> None:
    queue = AgeingPriorityQueue()
    queue.push("bob", priority="critical", operator="bob", now=0.0)
    queue.push("alice", priority="background", operator="alice", now=40.0)
    assert queue.snapshot(operator="alice", now=100.0)["waiting"] == 1
    assert queue.snapshot(operator="alice", now=100.0)["by_priority"] == {"background": 1}
    assert queue.snapshot(operator="alice", now=100.0)["longest_wait_s"] == 60.0
    assert queue.snapshot(now=100.0)["waiting"] == 2


def test_runner_snapshot_does_not_expose_other_operators_queue_activity() -> None:
    release = threading.Event()
    runner = JobRunner(max_concurrent=1)
    try:
        runner.submit(prompt="bob running", operator="bob", work=lambda _report: release.wait(timeout=5))
        runner.submit(prompt="bob waiting", operator="bob", work=lambda _report: "done", priority="critical")
        alice = runner.snapshot(operator="alice")
        assert alice["waiting"] == 0
        assert alice["waiting_by_priority"] == {}
        assert alice["longest_wait_s"] == 0.0
        assert runner.snapshot()["waiting"] == 1
    finally:
        release.set()
        runner.shutdown()
