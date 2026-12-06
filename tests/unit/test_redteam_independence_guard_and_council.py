# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Independence guarantees of ``ai.redteam.independence``.

The Red Team may not share Redis namespaces or import code with the agents it
reviews, and a finding may not be reviewed by the person who reported it.
Redis is never contacted and no real database is used: the council is handed a
fake session.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from ai.redteam.independence import (
    FORBIDDEN_REDIS_PREFIXES,
    RED_TEAM_REDIS_PREFIX,
    IndependenceGuard,
    IndependenceViolation,
    RedTeamCouncil,
)

pytestmark = pytest.mark.unit


class TestRedisNamespace:
    @pytest.mark.parametrize("prefix", sorted(FORBIDDEN_REDIS_PREFIXES))
    def test_every_forbidden_namespace_is_refused(self, prefix):
        with pytest.raises(IndependenceViolation) as exc:
            IndependenceGuard.check_redis_key(f"{prefix}something")
        assert prefix in str(exc.value)

    def test_assert_independent_redis_is_the_same_hard_guard(self):
        with pytest.raises(IndependenceViolation):
            IndependenceGuard.assert_independent_redis("agent:memory:1")
        # Inside the namespace nothing is raised.
        IndependenceGuard.assert_independent_redis(f"{RED_TEAM_REDIS_PREFIX}findings")

    def test_own_namespace_is_silent(self, caplog):
        with caplog.at_level("WARNING", logger="ai.redteam.independence"):
            IndependenceGuard.check_redis_key("redteam:finding:1")
        assert caplog.records == []

    def test_unrelated_key_is_allowed_but_warns(self, caplog):
        with caplog.at_level("WARNING", logger="ai.redteam.independence"):
            IndependenceGuard.check_redis_key("cache:prices")
        assert "outside its namespace: cache:prices" in caplog.text


class TestImportScanning:
    @pytest.mark.parametrize(
        "line",
        [
            "import ai.nucleus",
            "from ai.departments import build_tool_bus",
            "    from ai.orchestration import dispatcher",
            "from ai.tools.bus",
            "import execution.engine as eng",
        ],
    )
    def test_each_import_form_of_a_forbidden_module_is_reported(self, tmp_path: Path, line: str):
        mod = tmp_path / "bad.py"
        mod.write_text(f"{line}\n")
        violations = IndependenceGuard.check_module_imports(str(mod))
        assert len(violations) == 1
        assert "imports forbidden module" in violations[0]
        assert str(mod) in violations[0]

    def test_clean_module_has_no_violations(self, tmp_path: Path):
        mod = tmp_path / "clean.py"
        mod.write_text("import json\nfrom ai.redteam.learning import SecurityMemory\n")
        assert IndependenceGuard.check_module_imports(str(mod)) == []

    def test_mention_in_a_comment_or_string_is_not_an_import(self, tmp_path: Path):
        mod = tmp_path / "doc.py"
        mod.write_text('# import ai.nucleus would be forbidden\nTEXT = "from ai.agent import x"\n')
        assert IndependenceGuard.check_module_imports(str(mod)) == []

    def test_missing_file_reports_nothing(self, tmp_path: Path):
        assert IndependenceGuard.check_module_imports(str(tmp_path / "nope.py")) == []

    def test_unreadable_file_is_logged_and_reports_nothing(self, tmp_path: Path, caplog):
        mod = tmp_path / "binary.py"
        mod.write_bytes(b"\xff\xfe\x00 not utf-8 \x80\x81")
        with caplog.at_level("WARNING", logger="ai.redteam.independence"):
            assert IndependenceGuard.check_module_imports(str(mod)) == []
        assert "Failed to check module imports" in caplog.text


class TestDirectoryVerification:
    def test_missing_directory_is_an_error_not_clean(self, tmp_path: Path):
        report = IndependenceGuard.verify_red_team_directory(str(tmp_path / "absent"))
        assert report["status"] == "error"
        assert report["checked_modules"] == 0
        assert "does not exist" in report["violations"][0]

    def test_clean_directory_reports_clean_and_counts_modules(self, tmp_path: Path):
        (tmp_path / "a.py").write_text("import json\n")
        (tmp_path / "b.py").write_text("x = 1\n")
        (tmp_path / "notes.txt").write_text("import ai.nucleus\n")  # not a module
        report = IndependenceGuard.verify_red_team_directory(str(tmp_path))
        assert report == {"status": "clean", "violations": [], "checked_modules": 2}

    def test_one_bad_module_makes_the_directory_a_violation(self, tmp_path: Path):
        (tmp_path / "ok.py").write_text("import json\n")
        (tmp_path / "leak.py").write_text("from ai.agent import loop\n")
        report = IndependenceGuard.verify_red_team_directory(str(tmp_path))
        assert report["status"] == "violation"
        assert report["checked_modules"] == 2
        assert len(report["violations"]) == 1
        assert "leak.py" in report["violations"][0]

    def test_the_shipped_red_team_package_is_independent(self):
        # Run from the repository root, as the test suite does.
        report = IndependenceGuard.verify_red_team_directory("ai/redteam")
        assert report["status"] == "clean", report["violations"]
        assert report["checked_modules"] > 0


class _Query:
    def __init__(self, result: Any):
        self._result = result

    def filter(self, *_a, **_k):
        return self

    def first(self):
        return self._result


class _Session:
    def __init__(self, finding: Any = None, query_error: Exception | None = None):
        self._finding = finding
        self._query_error = query_error
        self.committed = 0
        self.rolled_back = 0
        self.closed = 0

    def query(self, *_a, **_k):
        if self._query_error:
            raise self._query_error
        return _Query(self._finding)

    def commit(self):
        self.committed += 1

    def rollback(self):
        self.rolled_back += 1

    def close(self):
        self.closed += 1


def _finding(reported_by: str = "alice") -> Any:
    return SimpleNamespace(reported_by=reported_by, reviewed_by=None, review_decision=None, review_notes=None)


class TestCouncilReview:
    def test_a_different_reviewer_is_recorded_and_committed(self):
        finding = _finding("alice")
        session = _Session(finding)
        council = RedTeamCouncil(session_factory=lambda: session)

        out = council.review_finding("F-1", reviewer="bob", decision="accepted", notes="ok")

        assert out == {
            "finding_id": "F-1",
            "reviewer": "bob",
            "decision": "accepted",
            "notes": "ok",
            "reported_by": "alice",
        }
        assert finding.reviewed_by == "bob"
        assert finding.review_decision == "accepted"
        assert finding.review_notes == "ok"
        assert finding.reviewed_at is not None
        assert (session.committed, session.rolled_back, session.closed) == (1, 0, 1)

    def test_the_reporter_cannot_review_their_own_finding(self):
        finding = _finding("alice")
        session = _Session(finding)
        council = RedTeamCouncil(session_factory=lambda: session)

        with pytest.raises(IndependenceViolation, match="reviewer 'alice' is the reporter"):
            council.review_finding("F-1", reviewer="alice", decision="accepted")

        # Nothing was written, and the session was rolled back and closed.
        assert finding.reviewed_by is None
        assert finding.review_decision is None
        assert (session.committed, session.rolled_back, session.closed) == (0, 1, 1)

    def test_unknown_finding_is_refused(self):
        session = _Session(None)
        council = RedTeamCouncil(session_factory=lambda: session)
        with pytest.raises(IndependenceViolation, match="Finding not found: F-9"):
            council.review_finding("F-9", reviewer="bob", decision="accepted")
        assert (session.committed, session.rolled_back, session.closed) == (0, 1, 1)

    def test_database_errors_are_wrapped_not_leaked(self):
        session = _Session(query_error=RuntimeError("db down"))
        council = RedTeamCouncil(session_factory=lambda: session)
        with pytest.raises(IndependenceViolation, match="Failed to review finding: db down") as exc:
            council.review_finding("F-1", reviewer="bob", decision="accepted")
        assert isinstance(exc.value.__cause__, RuntimeError)
        assert (session.rolled_back, session.closed) == (1, 1)

    def test_default_session_comes_from_the_database_layer(self, monkeypatch):
        session = _Session(_finding("alice"))
        from database import connection

        monkeypatch.setattr(connection, "SessionLocal", lambda: session)
        out = RedTeamCouncil().review_finding("F-1", reviewer="bob", decision="rejected")
        assert out["decision"] == "rejected"
        assert session.closed == 1
