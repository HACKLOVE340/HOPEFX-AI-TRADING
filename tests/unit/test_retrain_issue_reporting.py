# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Retrain outcomes go on one rolling issue per kind, and a refusal is not a fault.

Measured 2026-12-13: both retrain workflows opened a new issue for every failed
run (ten open, #183 to #391) and promised each would "be closed automatically
when the next retrain succeeds". Nothing closed them. A run whose readiness gate
refused a weak candidate would have been filed exactly like a crash.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from scripts.ci import retrain_issue as ri

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[2]
_CTX = ri.RunContext(
    repo="o/r", run_id="42", server_url="https://github.com", event="schedule", ref="refs/heads/main", when="now"
)


class FakeApi:
    def __init__(self, jobs: list[dict[str, Any]], issues: list[dict[str, Any]] | None = None):
        self.jobs = jobs
        self.issues = issues or []
        self.calls: list[tuple[str, str, Any]] = []

    def __call__(self, method: str, path: str, body: Any) -> Any:
        self.calls.append((method, path, body))
        if method == "GET" and "/jobs" in path:
            return {"jobs": self.jobs}
        if method == "GET" and path.startswith("repos/o/r/issues?"):
            label = path.split("labels=")[1].split("&")[0]
            return [i for i in self.issues if label in {x["name"] for x in i["labels"]} and i["state"] == "open"]
        if method == "POST" and path == "repos/o/r/issues":
            return {"number": 900}
        return None

    def writes(self) -> list[tuple[str, str, Any]]:
        return [c for c in self.calls if c[0] != "GET"]


def _job(name: str, conclusion: str, failed_steps: tuple[str, ...] = ()) -> dict[str, Any]:
    return {
        "name": name,
        "conclusion": conclusion,
        "steps": [{"name": s, "conclusion": "failure"} for s in failed_steps],
    }


def _issue(number: int, *labels: str) -> dict[str, Any]:
    return {"number": number, "state": "open", "labels": [{"name": n} for n in ("ml", "automated", *labels)]}


FULL = "Full clean-window retrain candidate (6Y, 2Y OOS)"
GATE = "Candidate promotion-readiness gate"


def test_a_crash_in_training_is_a_fault():
    failures = ri.failed_jobs([_job("Smoke validate retrain pipeline", "success"), _job(FULL, "failure", ("Train",))])
    assert ri.classify(failures) == "fault"


def test_a_job_that_never_reached_a_step_is_a_fault():
    assert ri.classify(ri.failed_jobs([_job("Smoke validate retrain pipeline", "failure")])) == "fault"


def test_only_a_readiness_gate_failing_is_a_refusal():
    assert ri.classify(ri.failed_jobs([_job(FULL, "failure", (GATE,))])) == "refused"
    gate_m = "Gate M — general ML pipeline edge regression"
    assert ri.classify(ri.failed_jobs([_job("Full quarterly clean-window candidate", "failure", (gate_m,))])) == (
        "refused"
    )


def test_nothing_failed_is_nothing_to_classify():
    assert ri.classify(ri.failed_jobs([_job(FULL, "success")])) is None


def test_a_fault_comments_on_the_open_issue_instead_of_opening_another():
    api = FakeApi([_job(FULL, "failure", ("Train",))], [_issue(183, "retrain-failure"), _issue(391, "retrain-failure")])
    ri.run(api, _CTX, ri.WORKFLOWS["weekly"], full_result="failure")
    assert api.writes() == [("POST", "repos/o/r/issues/391/comments", api.writes()[0][2])]
    assert "broke before it could judge" in api.writes()[0][2]["body"]


def test_a_fault_with_no_open_issue_opens_one_rolling_issue():
    api = FakeApi([_job(FULL, "failure", ("Train",))])
    ri.run(api, _CTX, ri.WORKFLOWS["weekly"], full_result="failure")
    [(method, path, body)] = api.writes()
    assert (method, path) == ("POST", "repos/o/r/issues")
    assert body["title"] == "[ML Retrain] Pipeline is failing"
    assert body["labels"] == ["ml", "automated", "retrain-failure"]


def test_a_refusal_goes_on_its_own_issue_and_closes_the_fault_issue():
    api = FakeApi([_job(FULL, "failure", (GATE,))], [_issue(391, "retrain-failure")])
    ri.run(api, _CTX, ri.WORKFLOWS["weekly"], full_result="failure")
    writes = api.writes()
    opened = writes[0]
    assert opened[1] == "repos/o/r/issues"
    assert opened[2]["labels"] == ["ml", "automated", "retrain-refused"]
    assert "candidate was refused" in opened[2]["body"]
    assert ("PATCH", "repos/o/r/issues/391", {"state": "closed", "state_reason": "completed"}) in writes


def test_a_full_pass_closes_fault_and_refusal_issues():
    api = FakeApi(
        [_job(FULL, "success")],
        [_issue(391, "retrain-failure"), _issue(500, "retrain-refused")],
    )
    ri.run(api, _CTX, ri.WORKFLOWS["weekly"], full_result="success")
    patched = [c[1] for c in api.writes() if c[0] == "PATCH"]
    assert patched == ["repos/o/r/issues/391", "repos/o/r/issues/500"]


def test_a_smoke_only_push_run_closes_nothing():
    api = FakeApi([_job("Smoke validate retrain pipeline", "success")], [_issue(391, "retrain-failure")])
    assert ri.run(api, _CTX, ri.WORKFLOWS["weekly"], full_result="skipped") == ["nothing to report"]
    assert api.writes() == []


def test_weekly_and_quarterly_issues_stay_apart():
    api = FakeApi(
        [_job(FULL, "failure", ("Train",))],
        [_issue(184, "retrain-failure", "quarterly")],
    )
    ri.run(api, _CTX, ri.WORKFLOWS["weekly"], full_result="failure")
    assert api.writes()[0][1] == "repos/o/r/issues"  # opened a weekly issue, did not touch #184

    api = FakeApi(
        [_job("Full quarterly clean-window candidate", "failure", ("Train",))],
        [_issue(184, "retrain-failure", "quarterly")],
    )
    ri.run(api, _CTX, ri.WORKFLOWS["quarterly"], full_result="failure")
    assert api.writes()[0][1] == "repos/o/r/issues/184/comments"


@pytest.mark.parametrize("workflow,key", [("retrain.yml", "weekly"), ("quarterly_retrain.yml", "quarterly")])
def test_workflows_report_through_the_rolling_issue_script(workflow, key):
    text = (_ROOT / ".github" / "workflows" / workflow).read_text(encoding="utf-8")
    job = yaml.safe_load(text)["jobs"]["notify-failure"]
    runs = "\n".join(step.get("run", "") for step in job["steps"])
    assert f"scripts/ci/retrain_issue.py --workflow {key}" in runs
    assert job["permissions"]["issues"] == "write"
    assert job["permissions"]["actions"] == "read"
    # No step may open one issue per run any more.
    assert "issues.create" not in text
