#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Report a retrain run's outcome on one rolling GitHub issue per kind of outcome.

Until 2026-12-13 both retrain workflows opened a NEW issue for every failed run
and promised in its body that it "will be closed automatically when the next
retrain succeeds". Nothing closed anything, so ten issues piled up, and a run
whose readiness gate correctly refused a weak candidate read exactly like a
crash.

This script keeps the refusal visible and separates it from a fault:

* ``fault`` -- something stopped the pipeline before it could judge a candidate
  (a crash, bad arguments, stale data, a dependency, a runner problem). It goes
  on the open ``retrain-failure`` issue for the workflow, or opens one.
* ``refused`` -- the pipeline ran end to end and a readiness gate (Gate M or
  the candidate gate) refused the candidate. Nothing was promoted, which is the
  gate working. It goes on the open ``retrain-refused`` issue, or opens one.

When the full retrain ran end to end (it passed, or only a refusal gate
stopped it), the open fault issues for that workflow are closed with a comment
naming the run. A full pass also closes the open refusal issue. The gates and
their exit codes are untouched: this script only decides where the report goes.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Iterable

# Steps whose failure means "a gate refused the candidate", not "the pipeline broke".
REFUSAL_STEPS = frozenset(
    {
        "Candidate promotion-readiness gate",
        "Candidate promotion-readiness gate for the complete bundle",
        "Gate M — general ML pipeline edge regression",
    }
)
FULL_JOB_PREFIXES = ("Full clean-window", "Full quarterly")
FAULT_LABEL = "retrain-failure"
REFUSED_LABEL = "retrain-refused"

Api = Callable[[str, str, "dict[str, Any] | None"], Any]


@dataclass(frozen=True)
class Workflow:
    key: str
    title_prefix: str
    extra_labels: tuple[str, ...]


WORKFLOWS = {
    "weekly": Workflow("weekly", "[ML Retrain]", ()),
    "quarterly": Workflow("quarterly", "[ML Quarterly Retrain]", ("quarterly",)),
}


@dataclass(frozen=True)
class FailedJob:
    name: str
    failed_steps: tuple[str, ...]


def failed_jobs(jobs: Iterable[dict[str, Any]]) -> list[FailedJob]:
    """Jobs of this run that concluded ``failure``, with the steps that failed."""
    result = []
    for job in jobs:
        if job.get("conclusion") != "failure":
            continue
        steps = tuple(
            str(step.get("name", "")) for step in job.get("steps") or () if step.get("conclusion") == "failure"
        )
        result.append(FailedJob(str(job.get("name", "")), steps))
    return result


def classify(failures: list[FailedJob]) -> str | None:
    """``refused`` when only refusal gates failed, ``fault`` for anything else, None when nothing failed.

    A failed job with no failed step (it never started, timed out or was cancelled
    by the runner) is a fault: no gate got to judge anything.
    """
    if not failures:
        return None
    for job in failures:
        if not job.failed_steps or not set(job.failed_steps) <= REFUSAL_STEPS:
            return "fault"
    return "refused"


def full_pipeline_ran(full_result: str, failures: list[FailedJob]) -> bool:
    """True when the full retrain reached its gates: it passed, or only a refusal gate stopped it."""
    if full_result == "success":
        return True
    return full_result == "failure" and classify(failures) == "refused"


def _is_issue_for(issue: dict[str, Any], workflow: Workflow, label: str) -> bool:
    if issue.get("pull_request"):
        return False
    names = {str(item.get("name")) for item in issue.get("labels") or ()}
    if label not in names:
        return False
    return ("quarterly" in names) == ("quarterly" in workflow.extra_labels)


def open_issues(api: Api, repo: str, workflow: Workflow, label: str) -> list[dict[str, Any]]:
    issues = api("GET", f"repos/{repo}/issues?state=open&labels={label}&per_page=100", None) or []
    return sorted((i for i in issues if _is_issue_for(i, workflow, label)), key=lambda i: int(i["number"]))


@dataclass(frozen=True)
class RunContext:
    repo: str
    run_id: str
    server_url: str
    event: str
    ref: str
    when: str

    @property
    def run_url(self) -> str:
        return f"{self.server_url}/{self.repo}/actions/runs/{self.run_id}"


def report_text(kind: str, ctx: RunContext, failures: list[FailedJob]) -> str:
    lines = [
        f"**Run:** [{ctx.run_id}]({ctx.run_url}) on {ctx.when}",
        f"**Triggered by:** {ctx.event} on `{ctx.ref}`",
        "",
    ]
    if kind == "refused":
        lines += [
            "**Outcome: the candidate was refused.** The pipeline ran end to end and a readiness gate "
            "refused the candidate it trained. Nothing was promoted and no registry state changed. "
            "This is the gate doing its job while no candidate beats its baseline; the reason is in the "
            "gate step's log and the run summary.",
        ]
    else:
        lines += [
            "**Outcome: the pipeline broke before it could judge a candidate.** This needs a fix. "
            "No candidate was judged and nothing was promoted.",
        ]
    lines += ["", "**Failed:**"]
    for job in failures:
        steps = ", ".join(job.failed_steps) if job.failed_steps else "no step failed (the job did not run to a step)"
        lines.append(f"- {job.name}: {steps}")
    return "\n".join(lines)


def report(api: Api, ctx: RunContext, workflow: Workflow, kind: str, failures: list[FailedJob]) -> str:
    label = REFUSED_LABEL if kind == "refused" else FAULT_LABEL
    text = report_text(kind, ctx, failures)
    existing = open_issues(api, ctx.repo, workflow, label)
    if existing:
        number = int(existing[-1]["number"])
        api("POST", f"repos/{ctx.repo}/issues/{number}/comments", {"body": text})
        return f"commented on #{number}"
    if kind == "refused":
        title = f"{workflow.title_prefix} Candidate refused by a readiness gate"
        intro = (
            "One rolling issue for retrain runs whose readiness gates refused the candidate. "
            "Each later refusal is added as a comment instead of a new issue. It is closed "
            "automatically when a full retrain passes every gate."
        )
    else:
        title = f"{workflow.title_prefix} Pipeline is failing"
        intro = (
            "One rolling issue for retrain runs that broke before a candidate could be judged. "
            "Each later failure is added as a comment instead of a new issue. It is closed "
            "automatically when a full retrain next runs end to end."
        )
    created = api(
        "POST",
        f"repos/{ctx.repo}/issues",
        {
            "title": title,
            "body": f"{intro}\n\n{text}",
            "labels": ["ml", "automated", label, *workflow.extra_labels],
        },
    )
    return f"opened #{created.get('number') if isinstance(created, dict) else '?'}"


def resolve(api: Api, ctx: RunContext, workflow: Workflow, *, include_refused: bool) -> list[int]:
    labels = [FAULT_LABEL] + ([REFUSED_LABEL] if include_refused else [])
    closed: list[int] = []
    for label in labels:
        for issue in open_issues(api, ctx.repo, workflow, label):
            number = int(issue["number"])
            if label == FAULT_LABEL:
                why = "the full retrain ran end to end"
            else:
                why = "the full retrain passed every readiness gate"
            api(
                "POST",
                f"repos/{ctx.repo}/issues/{number}/comments",
                {"body": f"Closing automatically: {why} in run [{ctx.run_id}]({ctx.run_url}) on {ctx.when}."},
            )
            api("PATCH", f"repos/{ctx.repo}/issues/{number}", {"state": "closed", "state_reason": "completed"})
            closed.append(number)
    return closed


def run(
    api: Api,
    ctx: RunContext,
    workflow: Workflow,
    *,
    full_result: str,
) -> list[str]:
    jobs = api("GET", f"repos/{ctx.repo}/actions/runs/{ctx.run_id}/jobs?per_page=100", None) or {}
    failures = failed_jobs(jobs.get("jobs", ()))
    full_failures = [job for job in failures if job.name.startswith(FULL_JOB_PREFIXES)]
    actions: list[str] = []
    kind = classify(failures)
    if kind is not None:
        actions.append(f"{kind}: {report(api, ctx, workflow, kind, failures)}")
    other_failures = [job for job in failures if job not in full_failures]
    if not other_failures and full_pipeline_ran(full_result, full_failures):
        closed = resolve(api, ctx, workflow, include_refused=full_result == "success")
        if closed:
            actions.append("closed " + ", ".join(f"#{n}" for n in closed))
    return actions or ["nothing to report"]


def gh_api(method: str, path: str, body: dict[str, Any] | None) -> Any:
    """Call the GitHub REST API through the ``gh`` CLI (token from GH_TOKEN)."""
    cmd = ["gh", "api", "-X", method, path]
    if body is not None:
        cmd += ["--input", "-"]
    completed = subprocess.run(  # nosec B603 B607 - fixed argv, no shell
        cmd,
        input=json.dumps(body) if body is not None else None,
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    return json.loads(completed.stdout) if completed.stdout.strip() else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workflow", choices=sorted(WORKFLOWS), required=True)
    parser.add_argument("--full-result", default="skipped", help="needs.full-retrain.result")
    args = parser.parse_args(argv)
    ctx = RunContext(
        repo=os.environ["GITHUB_REPOSITORY"],
        run_id=os.environ["GITHUB_RUN_ID"],
        server_url=os.environ.get("GITHUB_SERVER_URL", "https://github.com"),
        event=os.environ.get("GITHUB_EVENT_NAME", "unknown"),
        ref=os.environ.get("GITHUB_REF", "unknown"),
        when=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
    )
    for action in run(gh_api, ctx, WORKFLOWS[args.workflow], full_result=args.full_result):
        print(action)
    return 0


if __name__ == "__main__":
    sys.exit(main())
