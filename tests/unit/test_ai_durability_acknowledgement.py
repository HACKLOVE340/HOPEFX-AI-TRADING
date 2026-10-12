# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Fail-closed durable acknowledgement contracts for consequential AI state."""

from __future__ import annotations

import time

import pytest

from ai.jobs.runner import JobPersistenceUnavailable, JobRunner
from ai.jobs.store import InMemoryJobStore, JobRecord
from ai.ledger import decisions, outcomes
from ai.memory import store, tiers

pytestmark = pytest.mark.unit


class _Backend:
    def __init__(self, acknowledgement=True, *, raises=False):
        self.acknowledgement = acknowledgement
        self.raises = raises
        self.entries = []

    def write(self, entry):
        if self.raises:
            raise ConnectionError("database unavailable")
        self.entries.append(entry)
        return self.acknowledgement

    def write_entry(self, entry):
        return self.write(entry)

    def update_entry(self, entry):
        return self.write(entry)


def _decision():
    return decisions.record(
        actor="router",
        actor_kind="system",
        authority_tier="propose",
        context="choose a model",
        options=("local", "gateway"),
        chosen="gateway",
        prediction="validation passes",
    )


@pytest.fixture(autouse=True)
def _reset_state():
    decisions.reset_for_testing()
    outcomes.reset_for_testing()
    store.reset_for_testing()
    tiers.reset_for_testing()
    yield
    decisions.reset_for_testing()
    outcomes.reset_for_testing()
    store.reset_for_testing()
    tiers.reset_for_testing()


@pytest.mark.parametrize("acknowledgement", [False, None, "ok"])
def test_strict_decision_write_requires_literal_true_acknowledgement(acknowledgement):
    decisions.set_backend(_Backend(acknowledgement))
    with pytest.raises(decisions.LedgerPersistenceUnavailable):
        _decision = decisions.record(
            actor="router",
            actor_kind="system",
            authority_tier="propose",
            context="choose a model",
            options=("local", "gateway"),
            chosen="gateway",
            prediction="validation passes",
            require_durable=True,
        )
    assert decisions.entries() == []


def test_strict_outcome_write_does_not_attach_when_backend_fails():
    entry = _decision()
    decisions.set_backend(_Backend(raises=True))
    with pytest.raises(decisions.LedgerPersistenceUnavailable):
        outcomes.observe(entry.id, observed="validation failed", held=False, require_durable=True)
    assert decisions.get(entry.id).outcome is None


def test_strict_department_memory_write_fails_closed_and_does_not_cache():
    store.set_backend(_Backend(False))
    with pytest.raises(store.MemoryPersistenceUnavailable):
        store.remember("risk_compliance", "note", {"ok": True}, require_durable=True)
    assert store.recall("risk_compliance", kind="note") == []


def test_strict_operator_memory_write_requires_acknowledgement():
    tiers.set_backend(_Backend(None))
    with pytest.raises(tiers.MemoryPersistenceUnavailable):
        tiers.remember(
            "project",
            operator="alice",
            kind="fact",
            value="durable",
            source="test",
            require_durable=True,
        )
    assert tiers._ENTRIES == {}


def test_strict_job_submission_fails_closed_without_acknowledgement():
    class _NoAck(InMemoryJobStore):
        def write(self, record: JobRecord) -> bool:
            return False

    runner = JobRunner(store=_NoAck(), require_durable=True)
    try:
        with pytest.raises(JobPersistenceUnavailable):
            runner.submit(prompt="durable job", operator="alice", work=lambda _report: "answer")
        assert runner.snapshot(operator="alice")["jobs"] == []
    finally:
        runner.shutdown()


def test_strict_job_submission_accepts_explicit_store_acknowledgement():
    runner = JobRunner(store=InMemoryJobStore(), require_durable=True)
    try:
        job_id = runner.submit(prompt="durable job", operator="alice", work=lambda _report: "answer")
        assert job_id
    finally:
        runner.shutdown()


def test_strict_job_becomes_terminal_when_store_fails_after_admission():
    class _FailsAfterAdmission(InMemoryJobStore):
        def __init__(self):
            super().__init__()
            self.writes = 0

        def write(self, record: JobRecord) -> bool:
            self.writes += 1
            if self.writes > 1:
                raise ConnectionError("database unavailable")
            return super().write(record)

    runner = JobRunner(store=_FailsAfterAdmission(), require_durable=True)
    try:
        job_id = runner.submit(prompt="durable job", operator="alice", work=lambda _report: "answer")
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            state = runner.get(job_id, operator="alice").state
            if state == "failed":
                break
            time.sleep(0.01)
        job = runner.get(job_id, operator="alice")
        assert job.state == "failed"
        assert "persistence" in job.error
    finally:
        runner.shutdown()
