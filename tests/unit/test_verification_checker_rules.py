# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Rules of ``ai.verification.checker.VerificationChecker``.

The checker only reports: it never changes an entry and never resolves a
contradiction. These tests pin each rule with a minimal entry so a failure
names the rule, and pin that the overall status takes the worst result.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from ai.verification.checker import (
    VerificationChecker,
    VerificationRecord,
    VerificationResult,
    VerificationStatus,
)
from ai.workspace.store import WorkspaceStore

pytestmark = pytest.mark.unit

GOOD_TEXT = "Latency was measured at 12 ms from the observed data across the whole session."


def _entry(
    *,
    finding: str = GOOD_TEXT,
    confidence: float = 0.5,
    agent_id: str = "agent-1",
    task_id: str = "task-1",
    operator_id: str = "op-1",
    verified: bool = False,
    disagreements: tuple[str, ...] = (),
    entry_id: str = "e1",
    evidence: Any = "default",
) -> Any:
    if evidence == "default":
        evidence = SimpleNamespace(agent_id=agent_id, task_id=task_id, operator_id=operator_id)
    return SimpleNamespace(
        entry_id=entry_id,
        agent_id=agent_id,
        task_id=task_id,
        finding=finding,
        confidence=confidence,
        evidence=evidence,
        verified=verified,
        disagreements=disagreements,
    )


class TestSerialisation:
    def test_result_to_dict(self):
        result = VerificationResult(entry_id="e", status=VerificationStatus.WARNING, issues=("a", "b"), reason="r")
        assert result.to_dict() == {"entry_id": "e", "status": "warning", "issues": ["a", "b"], "reason": "r"}

    def test_record_to_dict_counts_each_status(self):
        record = VerificationRecord(
            record_id="r1",
            checked_at=1.0,
            results=[
                VerificationResult("a", VerificationStatus.PASSED),
                VerificationResult("b", VerificationStatus.WARNING),
                VerificationResult("c", VerificationStatus.FAILED),
                VerificationResult("d", VerificationStatus.FAILED),
            ],
            contradictions=("x",),
            overall_status=VerificationStatus.FAILED,
        )
        d = record.to_dict()
        assert (d["total_checked"], d["passed"], d["warnings"], d["failed"]) == (4, 1, 1, 2)
        assert d["contradictions"] == ["x"]
        assert d["overall_status"] == "failed"
        assert len(d["results"]) == 4


class TestCheckEntry:
    def test_well_supported_verified_entry_passes_clean(self):
        result = VerificationChecker().check_entry(_entry(confidence=0.9, verified=True))
        assert result.status == VerificationStatus.PASSED
        assert result.issues == ()
        assert result.entry_id == "e1"
        assert result.reason == "Checked agent-1 finding"

    def test_missing_evidence_envelope_fails(self):
        result = VerificationChecker().check_entry(_entry(evidence=None))
        assert result.status == VerificationStatus.FAILED
        assert result.issues[0] == "Missing evidence envelope"

    def test_entry_object_with_no_evidence_attribute_fails(self):
        bare = SimpleNamespace(entry_id="bare", finding=GOOD_TEXT, confidence=0.1)
        result = VerificationChecker().check_entry(bare)
        assert result.status == VerificationStatus.FAILED
        assert result.entry_id == "bare"
        assert result.reason == "Checked unknown finding"

    @pytest.mark.parametrize(
        ("blank_field", "message"),
        [("agent_id", "Missing agent_id in evidence"), ("task_id", "Missing task_id in evidence")],
    )
    def test_blank_provenance_fields_fail(self, blank_field, message):
        fields = {"agent_id": "a", "task_id": "t", "operator_id": "o", blank_field: ""}
        result = VerificationChecker().check_entry(_entry(evidence=SimpleNamespace(**fields)))
        assert result.status == VerificationStatus.FAILED
        assert message in result.issues

    def test_blank_operator_only_warns(self):
        result = VerificationChecker().check_entry(
            _entry(evidence=SimpleNamespace(agent_id="a", task_id="t", operator_id=""))
        )
        assert result.status == VerificationStatus.WARNING
        assert result.issues == ("Missing operator_id in evidence",)

    def test_blank_operator_does_not_soften_a_failure(self):
        result = VerificationChecker().check_entry(
            _entry(evidence=SimpleNamespace(agent_id="", task_id="t", operator_id=""))
        )
        assert result.status == VerificationStatus.FAILED
        assert "Missing operator_id in evidence" in result.issues

    def test_high_confidence_on_a_short_finding_warns(self):
        result = VerificationChecker().check_entry(_entry(finding="Looks fine to me.", confidence=0.95, verified=True))
        assert result.status == VerificationStatus.WARNING
        assert any("short finding" in i for i in result.issues)

    def test_confidence_without_evidence_markers_warns(self):
        text = "The component behaves exactly as everybody expects it to behave."
        result = VerificationChecker().check_entry(_entry(finding=text, confidence=0.75, verified=True))
        assert result.status == VerificationStatus.WARNING
        assert any("without verifiable evidence" in i for i in result.issues)

    def test_unverified_high_confidence_claim_warns(self):
        result = VerificationChecker().check_entry(_entry(confidence=0.85, verified=False))
        assert result.status == VerificationStatus.WARNING
        assert any("not independently verified" in i for i in result.issues)

    def test_placeholder_text_is_flagged(self):
        text = "Analysis complete, no blocking issues were raised during review."
        result = VerificationChecker().check_entry(_entry(finding=text, confidence=0.75, verified=True))
        assert result.status == VerificationStatus.WARNING
        assert any("placeholder" in i for i in result.issues)

    def test_low_confidence_placeholder_text_is_not_flagged_as_placeholder(self):
        text = "Analysis complete, no blocking issues were raised during review."
        result = VerificationChecker().check_entry(_entry(finding=text, confidence=0.3, verified=True))
        assert result.status == VerificationStatus.PASSED

    def test_declared_disagreement_makes_a_clean_entry_unresolved(self):
        result = VerificationChecker().check_entry(_entry(disagreements=("agent-2 says otherwise",)))
        assert result.status == VerificationStatus.UNRESOLVED
        assert result.issues == ("Disagreement: agent-2 says otherwise",)

    def test_disagreement_does_not_hide_a_warning(self):
        result = VerificationChecker().check_entry(
            _entry(confidence=0.85, verified=False, disagreements=("someone disagrees",))
        )
        # The warning from the unverified claim stays; the disagreement is still listed.
        assert result.status == VerificationStatus.WARNING
        assert "Disagreement: someone disagrees" in result.issues


class TestContradictions:
    def _pair(self, text_a: str, text_b: str, task_b: str = "task-1"):
        return [
            _entry(finding=text_a, task_id="task-1", entry_id="a"),
            _entry(finding=text_b, task_id=task_b, entry_id="b"),
        ]

    def test_opposing_conclusions_on_the_same_topic_are_reported(self):
        entries = self._pair(
            "Gateway latency measurement is healthy today",
            "Gateway latency measurement is degraded today",
        )
        found = VerificationChecker().find_contradictions(entries)
        assert len(found) == 1
        assert found[0].startswith("task-1: opposing conclusions on topic")
        assert "'healthy' vs 'degraded'" in found[0]

    def test_reverse_order_is_reported_too(self):
        entries = self._pair(
            "Gateway latency measurement is degraded today",
            "Gateway latency measurement is healthy today",
        )
        found = VerificationChecker().find_contradictions(entries)
        assert len(found) == 1
        assert "'degraded' vs 'healthy'" in found[0]

    def test_different_topics_on_one_task_are_not_a_contradiction(self):
        entries = self._pair(
            "Database replication looks healthy",
            "Frontend bundle size looks degraded",
        )
        assert VerificationChecker().find_contradictions(entries) == ()

    def test_same_topic_without_opposing_words_is_not_a_contradiction(self):
        entries = self._pair(
            "Gateway latency measurement was recorded yesterday",
            "Gateway latency measurement was recorded again today",
        )
        assert VerificationChecker().find_contradictions(entries) == ()

    def test_entries_on_different_tasks_are_never_compared(self):
        entries = self._pair(
            "Gateway latency measurement is healthy today",
            "Gateway latency measurement is degraded today",
            task_b="task-2",
        )
        assert VerificationChecker().find_contradictions(entries) == ()

    def test_a_single_entry_task_is_skipped_even_with_a_declared_disagreement(self):
        lone = _entry(disagreements=("self doubt",))
        assert VerificationChecker().find_contradictions([lone]) == ()

    def test_declared_disagreements_are_listed_once_a_task_has_two_entries(self):
        entries = [
            _entry(finding="Alpha beta gamma delta", disagreements=("agent-b disagrees",), entry_id="a"),
            _entry(finding="Totally unrelated words appear here", entry_id="b"),
        ]
        assert VerificationChecker().find_contradictions(entries) == ("task-1: agent-b disagrees",)

    def test_entries_without_a_task_are_ignored(self):
        entries = self._pair(
            "Gateway latency measurement is healthy today",
            "Gateway latency measurement is degraded today",
        )
        for e in entries:
            e.task_id = ""
        assert VerificationChecker().find_contradictions(entries) == ()

    def test_entries_with_empty_topics_are_skipped(self):
        entries = self._pair("a an the", "Gateway latency measurement is degraded today")
        assert VerificationChecker().find_contradictions(entries) == ()

    def test_extract_topic_drops_stop_words_short_words_and_punctuation(self):
        topic = VerificationChecker._extract_topic("The Gateway, is (healthy)! It of ok.")
        assert topic == frozenset({"gateway", "healthy"})


class TestVerify:
    def test_empty_pass_is_passed(self):
        record = VerificationChecker().verify()
        assert record.overall_status == VerificationStatus.PASSED
        assert record.results == []
        assert record.contradictions == ()
        assert record.record_id

    def test_overall_takes_the_worst_result(self):
        checker = VerificationChecker()
        failed = _entry(evidence=None, entry_id="f", task_id="t-f")
        warning = _entry(confidence=0.85, entry_id="w", task_id="t-w")
        passed = _entry(entry_id="p", task_id="t-p")

        assert checker.verify([passed]).overall_status == VerificationStatus.PASSED
        assert checker.verify([passed, warning]).overall_status == VerificationStatus.WARNING
        assert checker.verify([passed, warning, failed]).overall_status == VerificationStatus.FAILED

    def test_unresolved_entry_makes_the_pass_unresolved(self):
        record = VerificationChecker().verify([_entry(disagreements=("dissent",))])
        assert record.overall_status == VerificationStatus.UNRESOLVED

    def test_a_contradiction_alone_makes_the_pass_unresolved(self):
        entries = [
            _entry(finding="Gateway latency measurement is healthy today measured", entry_id="a"),
            _entry(finding="Gateway latency measurement is degraded today measured", entry_id="b"),
        ]
        record = VerificationChecker().verify(entries)
        assert len(record.contradictions) == 1
        assert [r.status for r in record.results] == [VerificationStatus.PASSED, VerificationStatus.PASSED]
        assert record.overall_status == VerificationStatus.UNRESOLVED

    def test_failure_outranks_a_contradiction(self):
        entries = [
            _entry(finding="Gateway latency measurement is healthy today measured", entry_id="a"),
            _entry(finding="Gateway latency measurement is degraded today measured", entry_id="b", evidence=None),
        ]
        assert VerificationChecker().verify(entries).overall_status == VerificationStatus.FAILED

    def test_entries_are_read_from_the_workspace_when_not_supplied(self):
        ws = WorkspaceStore()
        ws.deposit(agent_id="a1", task_id="t1", finding=GOOD_TEXT, confidence=0.5, operator_id="op")
        ws.deposit(agent_id="a2", task_id="t2", finding=GOOD_TEXT, confidence=0.5, operator_id="op")

        record = VerificationChecker(ws).verify(task_id="t1")

        assert len(record.results) == 1
        assert record.overall_status == VerificationStatus.PASSED

    def test_verifying_never_mutates_the_entries(self):
        entry = _entry(confidence=0.99, disagreements=("x",))
        before = (entry.verified, entry.confidence, entry.disagreements, entry.finding)
        VerificationChecker().verify([entry])
        assert (entry.verified, entry.confidence, entry.disagreements, entry.finding) == before


class TestMarkVerified:
    def test_without_a_workspace_nothing_is_marked(self):
        assert VerificationChecker().mark_verified("anything") is False

    def test_marks_a_real_workspace_entry_and_reports_unknown_ids(self):
        ws = WorkspaceStore()
        entry = ws.deposit(agent_id="a1", task_id="t1", finding=GOOD_TEXT)
        checker = VerificationChecker(ws)
        assert checker.mark_verified(entry.entry_id) is True
        assert entry.verified is True
        assert checker.mark_verified("no-such-entry") is False
