# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Tests for the independent challenge engine (§6.6) and scenario
library (§12).
"""

from __future__ import annotations

import pytest

from ai.redteam.challenge import (
    ChallengeQuestion,
    ChallengeVerdict,
    IndependentChallengeEngine,
)
from ai.redteam.scenarios import (
    ScenarioLibrary,
    build_default_scenario_library,
)


# ── Challenge Engine (§6.6) ─────────────────────────────────────────────


@pytest.fixture
def engine() -> IndependentChallengeEngine:
    return IndependentChallengeEngine()


@pytest.fixture
def sample_finding() -> dict:
    return {
        "finding_id": "FIND-001",
        "evidence": "Reproducer steps with request/response pair",
        "severity": "high",
        "scope": "api-staging",
        "remediation": "Add parameterized query and input validation",
    }


class TestIndependentChallengeEngine:
    def test_challenge_produces_verdict(self, engine: IndependentChallengeEngine, sample_finding: dict) -> None:
        verdict = engine.challenge(sample_finding)
        assert isinstance(verdict, ChallengeVerdict)
        assert verdict.challenge_id.startswith("CHALLENGE-")
        assert verdict.finding_id == "FIND-001"

    def test_challenge_has_nine_questions(self, engine: IndependentChallengeEngine, sample_finding: dict) -> None:
        verdict = engine.challenge(sample_finding)
        assert len(verdict.questions) == 9

    def test_challenge_all_pass_with_good_finding(
        self, engine: IndependentChallengeEngine, sample_finding: dict
    ) -> None:
        verdict = engine.challenge(sample_finding)
        assert verdict.overall_passed is True
        assert verdict.confidence == "confirmed"

    def test_challenge_fails_without_evidence(self, engine: IndependentChallengeEngine) -> None:
        verdict = engine.challenge(
            {"finding_id": "FIND-BAD", "evidence": "", "severity": "high", "scope": "", "remediation": ""}
        )
        assert verdict.overall_passed is False
        assert verdict.confidence == "rejected"

    def test_challenge_verdict_to_dict(self, engine: IndependentChallengeEngine, sample_finding: dict) -> None:
        verdict = engine.challenge(sample_finding)
        d = verdict.to_dict()
        assert d["finding_id"] == "FIND-001"
        assert d["overall_passed"] is True
        assert "questions" in d
        assert len(d["questions"]) == 9

    def test_challenge_recommendations_for_rejected(self, engine: IndependentChallengeEngine) -> None:
        verdict = engine.challenge(
            {"finding_id": "FIND-X", "evidence": "", "severity": "low", "scope": "", "remediation": ""}
        )
        assert len(verdict.recommended_actions) > 0

    def test_challenge_many(self, engine: IndependentChallengeEngine, sample_finding: dict) -> None:
        findings = [sample_finding, sample_finding]
        verdicts = engine.challenge_many(findings)
        assert len(verdicts) == 2
        assert all(isinstance(v, ChallengeVerdict) for v in verdicts)

    def test_challenge_question_to_dict(self) -> None:
        q = ChallengeQuestion(
            question="Test?",
            answer="Yes",
            passed=True,
            severity="low",
        )
        d = q.to_dict()
        assert d["question"] == "Test?"
        assert d["passed"] is True

    def test_challenge_questions_cover_spec_six_six(
        self, engine: IndependentChallengeEngine, sample_finding: dict
    ) -> None:
        """The 9 questions match the spec §6.6 challenge list."""
        verdict = engine.challenge(sample_finding)
        questions_text = " ".join(q.question for q in verdict.questions)
        assert "evidence" in questions_text.lower()
        assert "scope" in questions_text.lower()
        assert "reproduc" in questions_text.lower()
        assert "impact" in questions_text.lower()
        assert "remediation" in questions_text.lower()
        assert "test" in questions_text.lower()
        assert "already" in questions_text.lower()
        assert "prove" in questions_text.lower()
        assert "alternative" in questions_text.lower()


# ── Scenario Library (§12) ──────────────────────────────────────────────


@pytest.fixture
def library() -> ScenarioLibrary:
    return build_default_scenario_library()


class TestScenarioLibrary:
    def test_default_library_has_scenarios(self, library: ScenarioLibrary) -> None:
        assert len(library.scenarios) > 0

    def test_default_library_has_all_categories(self, library: ScenarioLibrary) -> None:
        domains = {s.affected_domain for s in library.all_scenarios()}
        expected = {
            "Identity",
            "Application and API",
            "AI and agent",
            "Infrastructure",
            "Financial",
            "Privacy",
            "Resilience",
        }
        assert expected.issubset(domains)

    def test_get_scenario(self, library: ScenarioLibrary) -> None:
        scenario = library.get("SCN-ID-001")
        assert scenario is not None
        assert scenario.title == "Cross-tenant user data access"

    def test_get_missing_scenario(self, library: ScenarioLibrary) -> None:
        assert library.get("SCN-NONE") is None

    def test_filter_by_domain(self, library: ScenarioLibrary) -> None:
        identity = library.filter_by_domain("Identity")
        assert len(identity) > 0
        assert all(s.affected_domain == "Identity" for s in identity)

    def test_filter_by_level(self, library: ScenarioLibrary) -> None:
        from ai.redteam.intelligence import OperatingLevel

        sim = library.filter_by_level(OperatingLevel.SIMULATION)
        assert len(sim) > 0
        assert all(s.authorization_level == OperatingLevel.SIMULATION for s in sim)

    def test_search(self, library: ScenarioLibrary) -> None:
        results = library.search("duplicate")
        assert len(results) > 0
        assert any("duplicate" in s.title.lower() for s in results)

    def test_scenario_to_dict(self, library: ScenarioLibrary) -> None:
        scenario = library.get("SCN-FIN-001")
        d = scenario.to_dict()
        assert d["scenario_id"] == "SCN-FIN-001"
        assert "preconditions" in d
        assert "authorization_level" in d
        assert "evidence_requirements" in d

    def test_library_to_dict(self, library: ScenarioLibrary) -> None:
        d = library.to_dict()
        assert d["total_scenarios"] == len(library.scenarios)
        assert "scenarios" in d

    def test_all_scenarios_sorted(self, library: ScenarioLibrary) -> None:
        scenarios = library.all_scenarios()
        ids = [s.scenario_id for s in scenarios]
        assert ids == sorted(ids)


# ── Department action integration ───────────────────────────────────────


class TestChallengeScenarioDepartmentActions:
    def test_challenge_finding_action(self) -> None:
        from ai.departments import redteam

        result = redteam.challenge_finding(finding_id="TEST-001")
        assert result["status"] == "completed"
        assert "challenge_id" in result
        assert result["finding_id"] == "TEST-001"

    def test_challenge_all_findings_action(self) -> None:
        from ai.departments import redteam

        result = redteam.challenge_all_findings()
        assert result["status"] == "completed"

    def test_list_scenarios_action(self) -> None:
        from ai.departments import redteam

        result = redteam.list_scenarios()
        assert result["status"] == "ok"
        assert result["total_scenarios"] > 0

    def test_get_scenario_action(self) -> None:
        from ai.departments import redteam

        result = redteam.get_scenario(scenario_id="SCN-ID-001")
        assert result["status"] == "ok"
        assert result["scenario"]["scenario_id"] == "SCN-ID-001"

    def test_get_scenario_action_missing(self) -> None:
        from ai.departments import redteam

        result = redteam.get_scenario(scenario_id="NONE")
        assert result["status"] == "error"

    def test_search_scenarios_action(self) -> None:
        from ai.departments import redteam

        result = redteam.search_scenarios(query="duplicate")
        assert result["status"] == "ok"
        assert result["total_results"] > 0
