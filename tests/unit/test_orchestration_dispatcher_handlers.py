# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Behaviour of the orchestration event dispatcher and its pipeline handlers.

Each test pins one thing the fabric promises: a failing handler never stops the
others, a pipeline never claims a verification that no handler performed,
synthesis is withheld from unverified evidence, and cancellation only touches
the named task.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from ai.orchestration.dispatcher import EventDispatcher, EventType, OrchestrationEvent
from ai.orchestration.handlers import (
    handle_cancellation,
    handle_synthesis_requested,
    handle_task_completed,
    handle_task_failed,
    handle_verification_requested,
    register_pipeline_handlers,
)

pytestmark = pytest.mark.unit


def _event(event_type: EventType = EventType.TASK_COMPLETED, **payload: Any) -> OrchestrationEvent:
    return OrchestrationEvent(event_id="e1", event_type=event_type, task_id="t1", payload=dict(payload))


# --------------------------------------------------------------------------- dispatcher


class TestDispatcher:
    def test_failing_handler_is_logged_and_does_not_stop_the_next_one(self, caplog):
        d = EventDispatcher()
        seen: list[str] = []

        def boom(_e):
            raise RuntimeError("handler exploded")

        d.register(EventType.TASK_CREATED, boom)
        d.register(EventType.TASK_CREATED, lambda e: seen.append(e.task_id))

        with caplog.at_level("WARNING", logger="ai.orchestration.dispatcher"):
            event = d.emit(EventType.TASK_CREATED, "t1")

        assert seen == ["t1"]
        assert "handler exploded" in caplog.text
        # The second handler succeeded, so the event is marked processed.
        assert event.processed is True
        assert event.processed_at is not None

    def test_event_with_only_a_failing_handler_is_not_marked_processed(self):
        d = EventDispatcher()

        def boom(_e):
            raise ValueError("no")

        d.register(EventType.TASK_FAILED, boom)
        event = d.emit(EventType.TASK_FAILED, "t1")
        assert event.processed is False
        assert event.processed_at is None

    def test_event_store_is_bounded_and_keeps_the_newest(self):
        d = EventDispatcher()
        d._max_events = 3
        ids = [d.emit(EventType.TASK_CREATED, f"t{i}").event_id for i in range(5)]
        kept = [e.event_id for e in d.history(limit=10)]
        assert len(kept) == 3
        assert set(kept) == set(ids[-3:])
        # Per-task ordering is still recorded for every task ever emitted.
        assert d.stats()["tasks"] == 5

    def test_pipeline_without_handlers_reports_verification_as_pending(self):
        d = EventDispatcher()
        events = d.emit_task_pipeline("t1", division="research", evidence={"claim": "x"})

        assert list(events) == [
            "created",
            "started",
            "evidence",
            "completed",
            "verification",
            "synthesis",
            "synthesis_done",
        ]
        # Nothing verified the evidence, so synthesis must not say it was.
        assert events["synthesis"].payload == {"verified": False, "verification_status": "pending"}
        assert events["synthesis_done"].payload["verification_status"] == "pending"
        assert events["verification"].division == "quality"
        assert events["synthesis"].division == "executive"

    def test_pipeline_without_evidence_skips_the_evidence_event(self):
        d = EventDispatcher()
        events = d.emit_task_pipeline("t1")
        assert "evidence" not in events
        assert events["verification"].payload == {"evidence": {}, "status": "pending"}

    def test_pipeline_synthesis_only_reads_verified_when_a_handler_says_passed(self):
        d = EventDispatcher()

        def verifier(e: OrchestrationEvent) -> None:
            e.payload["status"] = "passed"

        d.register(EventType.VERIFICATION_REQUESTED, verifier)
        events = d.emit_task_pipeline("t1", evidence={"a": 1})
        assert events["synthesis"].payload == {"verified": True, "verification_status": "passed"}

    def test_pipeline_carries_a_failed_verification_into_synthesis(self):
        d = EventDispatcher()
        d.register(EventType.VERIFICATION_REQUESTED, lambda e: e.payload.update(status="failed"))
        events = d.emit_task_pipeline("t1", evidence={"a": 1})
        assert events["synthesis"].payload["verified"] is False
        assert events["synthesis"].payload["verification_status"] == "failed"

    def test_history_filters_by_task_orders_newest_first_and_limits(self):
        d = EventDispatcher()
        first = d.emit(EventType.TASK_CREATED, "a")
        d.emit(EventType.TASK_CREATED, "b")
        third = d.emit(EventType.TASK_STARTED, "a")
        # Force a deterministic order independent of clock resolution.
        first.created_at = 1.0
        third.created_at = 2.0

        only_a = d.history("a")
        assert [e.event_id for e in only_a] == [third.event_id, first.event_id]
        assert len(d.history(limit=2)) == 2

    def test_stats_counts_events_handlers_and_tasks(self):
        d = EventDispatcher()
        d.register(EventType.TASK_CREATED, lambda e: None)
        d.register(EventType.TASK_CREATED, lambda e: None)
        d.emit(EventType.TASK_CREATED, "a")
        d.emit(EventType.TASK_CREATED, "b")
        d.emit(EventType.TASK_STARTED, "a")

        stats = d.stats()
        assert stats["total_events"] == 3
        assert stats["events_by_type"] == {"task_created": 2, "task_started": 1}
        assert stats["registered_handlers"] == {"task_created": 2}
        assert stats["tasks"] == 2

    def test_cancel_marks_only_the_named_tasks_pending_events(self):
        d = EventDispatcher()
        mine_pending = d.emit(EventType.TASK_CREATED, "mine")
        mine_done = d.emit(EventType.TASK_CREATED, "mine")
        mine_done.processed = True
        other = d.emit(EventType.TASK_CREATED, "other")

        cancelled = d.cancel("mine")

        assert cancelled == 1
        assert mine_pending.processed is True
        assert mine_pending.processed_at is not None
        assert other.processed is False
        cancellations = [e for e in d.history("mine") if e.event_type == EventType.CANCELLATION]
        assert len(cancellations) == 1
        assert cancellations[0].payload == {"cancelled": 1}

    def test_cancel_with_nothing_pending_reports_zero(self):
        d = EventDispatcher()
        assert d.cancel("ghost") == 0

    def test_to_dict_serialises_the_event(self):
        e = _event(EventType.ESCALATION, why="x")
        as_dict = e.to_dict()
        assert as_dict["event_type"] == "escalation"
        assert as_dict["payload"] == {"why": "x"}
        assert as_dict["processed"] is False
        assert as_dict["processed_at"] is None


# --------------------------------------------------------------------------- simple handlers


class TestLifecycleHandlers:
    def test_completed_failed_and_cancelled_record_themselves(self):
        done = _event(EventType.TASK_COMPLETED)
        failed = _event(EventType.TASK_FAILED)
        cancelled = _event(EventType.CANCELLATION)

        assert handle_task_completed(done) == {"status": "completed", "task_id": "t1"}
        assert handle_task_failed(failed) == {"status": "failed", "task_id": "t1"}
        assert handle_cancellation(cancelled) == {"status": "cancelled", "task_id": "t1"}

        assert done.payload["completion_recorded"] is True
        assert failed.payload["failure_recorded"] is True
        assert cancelled.payload["cancellation_recorded"] is True
        assert done.processed and failed.processed and cancelled.processed


# --------------------------------------------------------------------------- verification


class _Workspace:
    def __init__(self, entries):
        self._entries = entries
        self.calls: list[str] = []

    def read(self, *, task_id):
        self.calls.append(task_id)
        return self._entries


class _FullVerifier:
    def __init__(self, result):
        self._result = result
        self.seen_entries = None

    def verify_all(self, *, entries):
        self.seen_entries = entries
        return self._result


class _HeuristicVerifier:
    """No ``verify_all``: the handler must fall back to ``check_entry``."""

    def __init__(self, statuses):
        self._statuses = list(statuses)

    def check_entry(self, _entry):
        status = self._statuses.pop(0)
        return SimpleNamespace(to_dict=lambda s=status: {"status": s})


class TestVerificationHandler:
    def test_no_verifier_is_unmeasured_not_passed(self):
        e = _event(EventType.VERIFICATION_REQUESTED, evidence={"a": 1})
        out = handle_verification_requested(e)
        assert out["status"] == "unmeasured"
        assert e.payload["status"] == "unmeasured"
        assert e.payload["details"] == "No verifier available"

    def test_evidence_with_no_workspace_entries_is_unmeasured(self):
        e = _event(EventType.VERIFICATION_REQUESTED, evidence={"a": 1})
        out = handle_verification_requested(e, workspace=_Workspace([]), verifier=_FullVerifier({}))
        assert out["status"] == "unmeasured"
        assert out["details"] == "No entries found for task"

    def test_full_verifier_result_and_contradictions_are_reported(self):
        verifier = _FullVerifier(
            {"overall_status": "warning", "total_checked": 3, "contradictions": [{"a": 1}, {"b": 2}]}
        )
        ws = _Workspace([object(), object(), object()])
        e = _event(EventType.VERIFICATION_REQUESTED, evidence={"a": 1})

        out = handle_verification_requested(e, workspace=ws, verifier=verifier)

        assert ws.calls == ["t1"]
        assert len(verifier.seen_entries) == 3
        assert out["status"] == "warning"
        assert "Evidence-verified 3 entries" in out["details"]
        assert out["details"].endswith("; 2 contradictions")
        assert e.payload["status"] == "warning"

    def test_full_verifier_without_contradictions_has_no_suffix(self):
        verifier = _FullVerifier({"overall_status": "passed", "total_checked": 1})
        e = _event(EventType.VERIFICATION_REQUESTED, evidence={"a": 1})
        out = handle_verification_requested(e, workspace=_Workspace([object()]), verifier=verifier)
        assert out["status"] == "passed"
        assert "contradictions" not in out["details"]

    @pytest.mark.parametrize(
        ("statuses", "expected"),
        [
            (["passed", "failed", "warning"], "failed"),
            (["passed", "warning"], "warning"),
            (["passed", "passed"], "passed"),
        ],
    )
    def test_heuristic_fallback_takes_the_worst_status(self, statuses, expected):
        e = _event(EventType.VERIFICATION_REQUESTED, evidence={"a": 1})
        out = handle_verification_requested(
            e,
            workspace=_Workspace([object()] * len(statuses)),
            verifier=_HeuristicVerifier(statuses),
        )
        assert out["status"] == expected
        assert out["details"] == f"Heuristic-verified {len(statuses)} entries"

    def test_heuristic_fallback_accepts_plain_mapping_results(self):
        class Plain:
            def check_entry(self, _entry):
                return {"status": "failed"}

        e = _event(EventType.VERIFICATION_REQUESTED, evidence={"a": 1})
        out = handle_verification_requested(e, workspace=_Workspace([object()]), verifier=Plain())
        assert out["status"] == "failed"

    def test_empty_evidence_with_a_full_verifier_checks_zero_entries(self):
        verifier = _FullVerifier({"overall_status": "unmeasured"})
        e = _event(EventType.VERIFICATION_REQUESTED, evidence={})
        out = handle_verification_requested(e, workspace=_Workspace([object()]), verifier=verifier)
        assert verifier.seen_entries == []
        assert out["status"] == "unmeasured"
        assert out["details"] == "Verified evidence payload"

    def test_payload_verifier_object_status_is_read(self):
        class PayloadVerifier:
            def verify(self, evidence):
                return SimpleNamespace(status="passed")

        e = _event(EventType.VERIFICATION_REQUESTED, evidence={})
        out = handle_verification_requested(e, verifier=PayloadVerifier())
        assert out["status"] == "passed"

    def test_payload_verifier_mapping_status_is_read(self):
        class PayloadVerifier:
            def verify(self, evidence):
                return {"status": "warning"}

        e = _event(EventType.VERIFICATION_REQUESTED, evidence={})
        out = handle_verification_requested(e, verifier=PayloadVerifier())
        assert out["status"] == "warning"

    def test_a_crashing_verifier_fails_closed(self, caplog):
        class Crashing:
            def verify_all(self, *, entries):
                raise RuntimeError("verifier down")

        e = _event(EventType.VERIFICATION_REQUESTED, evidence={"a": 1})
        with caplog.at_level("WARNING", logger="ai.orchestration.handlers"):
            out = handle_verification_requested(e, workspace=_Workspace([object()]), verifier=Crashing())

        assert out["status"] == "failed"
        assert "verifier down" in out["details"]
        assert "verifier down" in caplog.text


# --------------------------------------------------------------------------- synthesis


class _Nucleus:
    def __init__(self, result=None, error: Exception | None = None):
        self._result = result
        self._error = error
        self.kwargs: dict[str, Any] = {}

    def _synthesize(self, **kwargs):
        self.kwargs = kwargs
        if self._error:
            raise self._error
        return self._result


class TestSynthesisHandler:
    @pytest.mark.parametrize("status", ["pending", "failed", "warning", "unresolved"])
    def test_unverified_evidence_is_withheld(self, status):
        nucleus = _Nucleus(result="should not be called")
        e = _event(EventType.SYNTHESIS_REQUESTED, verification_status=status)
        out = handle_synthesis_requested(e, nucleus=nucleus, workspace=_Workspace([object()]))
        assert out["status"] == "unverified"
        assert status in out["reason"]
        assert nucleus.kwargs == {}

    def test_missing_default_status_is_treated_as_pending(self):
        e = _event(EventType.SYNTHESIS_REQUESTED)
        out = handle_synthesis_requested(e)
        assert out["status"] == "unverified"
        assert "'pending'" in out["reason"]

    def test_passed_but_no_nucleus_or_workspace_is_unmeasured(self):
        e = _event(EventType.SYNTHESIS_REQUESTED, verification_status="passed")
        assert handle_synthesis_requested(e)["status"] == "unmeasured"
        assert handle_synthesis_requested(e, nucleus=_Nucleus())["status"] == "unmeasured"
        assert handle_synthesis_requested(e, workspace=_Workspace([]))["status"] == "unmeasured"

    def test_passed_with_empty_workspace_is_unmeasured(self):
        e = _event(EventType.SYNTHESIS_REQUESTED, verification_status="passed")
        out = handle_synthesis_requested(e, nucleus=_Nucleus(), workspace=_Workspace([]))
        assert out["status"] == "unmeasured"
        assert out["reason"] == "No workspace entries for synthesis"

    def test_passed_with_entries_returns_the_nucleus_synthesis(self):
        entries = [object()]
        nucleus = _Nucleus(result={"answer": "ok"})
        ws = _Workspace(entries)
        e = _event(EventType.SYNTHESIS_REQUESTED, verification_status="passed")

        out = handle_synthesis_requested(e, nucleus=nucleus, workspace=ws)

        assert out == {"status": "ready", "task_id": "t1", "synthesis": {"answer": "ok"}}
        assert nucleus.kwargs["verification_record"] is entries
        assert nucleus.kwargs["workspace"] is ws
        assert nucleus.kwargs["results"]["t1"]["status"] == "succeeded"

    def test_a_crashing_nucleus_reports_failed(self, caplog):
        nucleus = _Nucleus(error=RuntimeError("synth broke"))
        e = _event(EventType.SYNTHESIS_REQUESTED, verification_status="passed")
        with caplog.at_level("WARNING", logger="ai.orchestration.handlers"):
            out = handle_synthesis_requested(e, nucleus=nucleus, workspace=_Workspace([object()]))
        assert out["status"] == "failed"
        assert "synth broke" in out["reason"]
        assert "synth broke" in caplog.text


# --------------------------------------------------------------------------- registration


class TestRegistration:
    def test_register_pipeline_handlers_wires_every_stage_to_shared_context(self):
        d = EventDispatcher()
        verifier = _FullVerifier({"overall_status": "passed", "total_checked": 1})
        ws = _Workspace([object()])
        nucleus = _Nucleus(result="synthesised")

        register_pipeline_handlers(d, workspace=ws, verifier=verifier, nucleus=nucleus)

        assert set(d.stats()["registered_handlers"]) == {
            "task_completed",
            "task_failed",
            "cancellation",
            "verification_requested",
            "synthesis_requested",
        }

        events = d.emit_task_pipeline("t1", evidence={"a": 1})
        # The verification handler really ran, so synthesis is verified.
        assert events["verification"].payload["status"] == "passed"
        assert events["synthesis"].payload["verified"] is True
        assert events["completed"].payload["completion_recorded"] is True
        # Read once by verification and once by synthesis.
        assert ws.calls == ["t1", "t1"]
        assert verifier.seen_entries is not None

    def test_registered_pipeline_without_a_verifier_never_claims_verified(self):
        d = EventDispatcher()
        register_pipeline_handlers(d)
        events = d.emit_task_pipeline("t1", evidence={"a": 1})
        assert events["verification"].payload["status"] == "unmeasured"
        assert events["synthesis"].payload["verified"] is False
        assert events["synthesis"].payload["verification_status"] == "unmeasured"
