"""Shard failure summaries disclose identifiers, not logs or traceback content."""

from pathlib import Path

import pytest

from scripts.ci.summarize_junit import MAX_FAILURES, summarize

pytestmark = pytest.mark.unit


def test_summarizes_failure_and_error_without_captured_details(tmp_path: Path) -> None:
    report = tmp_path / "results.xml"
    report.write_text(
        '<testsuites><testsuite><testcase classname="tests.test_file" name="test_ok"/>'
        '<testcase classname="tests.test_file" name="test_fail"><failure message="SECRET">'
        "PRIVATE TRACEBACK</failure><system-out>PRIVATE OUTPUT</system-out></testcase>"
        '<testcase classname="tests.test_other" name="test_setup"><error>PRIVATE ERROR</error></testcase>'
        "</testsuite></testsuites>",
        encoding="utf-8",
    )
    summary = summarize(report)
    assert "Reported test cases: 3; cases with errors/failures: 2" in summary
    assert "tests.test_file::test_fail" in summary
    assert "tests.test_other::test_setup" in summary
    assert "test_ok" not in summary
    assert all(secret not in summary for secret in ("SECRET", "PRIVATE", "TRACEBACK", "OUTPUT"))
    assert "Diagnostic only" in summary


@pytest.mark.parametrize("contents", [None, "<invalid", "<not-junit/>"])
def test_missing_or_bad_report_is_unmeasured(tmp_path: Path, contents: str | None) -> None:
    path = tmp_path / "result.xml"
    if contents is not None:
        path.write_text(contents, encoding="utf-8")
    assert "UNMEASURED" in summarize(path)


def test_identifiers_are_escaped_and_results_are_bounded(tmp_path: Path) -> None:
    report = tmp_path / "results.xml"
    test = '<testcase classname="&lt;tag&gt;" name="a&#96;b[PRIVATE_VALUE]"><failure/></testcase>'
    report.write_text(f"<testsuite>{test * (MAX_FAILURES + 1)}</testsuite>", encoding="utf-8")
    summary = summarize(report)
    assert "_tag_::a_b" in summary
    assert "<tag>" not in summary
    assert "PRIVATE_VALUE" not in summary
    assert summary.count("- `") == MAX_FAILURES
    assert "1 additional cases omitted" in summary


def test_ci_summary_is_diagnostic_only_and_keeps_all_pytest_gates() -> None:
    import yaml

    workflow = Path(__file__).resolve().parents[2] / ".github/workflows/ci.yml"
    config = yaml.safe_load(workflow.read_text(encoding="utf-8"))
    steps = config["jobs"]["test"]["steps"]
    tests = next(step for step in steps if step.get("name", "").startswith("Run tests with coverage"))
    run = tests["run"]
    assert '--junitxml="$RUNNER_TEMP/hopefx-shard-results.xml"' in run
    assert "--shard-count 8" in run and "--shard-manifest" in run
    assert "--cov-config=.coveragerc" in run and "--timeout=120" in run
    assert "|| true" not in run and "continue-on-error" not in tests
    summary = next(step for step in steps if step.get("name") == "Summarize shard test failures")
    assert summary["if"] == "always()"
    assert "summarize_junit.py" in summary["run"] and "$GITHUB_STEP_SUMMARY" in summary["run"]
