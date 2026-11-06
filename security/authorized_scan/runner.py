# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The scan runner: the last place a scan can be stopped.

Approval, scope and the kill switch are all checked **again** here, at run time,
even though the API layer has already checked them. That is not redundancy — it
is the difference between a check and a race:

* a host can be de-registered after approval and before the run starts;
* a kill switch can be flipped after the run starts;
* an approval can be consumed by a concurrent run on another pod.

So the order inside :func:`run_scan` is deliberate and is the whole design:

1. kill switch — refuse if scanning is stopped;
2. approval — refuse unless it is approved, unexpired and unused;
3. scope — refuse unless the host is *still* registered and still in the
   deployment allowlist;
4. **consume the approval, persist it, and only then open a socket.**

Step 4 is the one that matters. Consuming first means the approval is spent
before any traffic is generated, so a run that crashes halfway cannot leave a
still-valid approval behind for someone to retry. It also means a replayed run
request finds a consumed approval and refuses, rather than scanning twice on one
approval.

Everything the runner could not complete is returned in ``unmeasured``, named
per check with a reason. A report that says "two of five checks did not finish"
is usable; a report that silently omits them is not.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from . import approvals, findings as findings_mod, scope
from .checks import BUILTIN_CHECKS, Budget, CheckResult, Probe, ProbeStopped, available_checks, run_external_profile

UTC = timezone.utc


class ScanRefused(Exception):
    """A scan was refused by the kill switch, by scope, or by approval state."""


def _now() -> datetime:
    return datetime.now(UTC)


def run_scan(
    store: Any,
    *,
    approval_id: str,
    actor: str,
    checks: list[str] | None = None,
    budget: Budget | None = None,
) -> dict[str, Any]:
    """Execute one authorised scan. Refuses rather than degrades.

    Raises :class:`ScanRefused` for anything that makes the scan unauthorised,
    and :class:`scope.OutOfScopeError` for a target that is no longer in scope.
    The caller should surface both as 403/409 rather than retrying.
    """
    # 1. Kill switch — persisted, so this is the deployment's decision, not the
    #    process's memory of it.
    if store.kill_switch_enabled():
        raise ScanRefused("The security scan kill switch is on; no scan can start.")

    # 2. Approval — still approved, unexpired, and unused?
    record = approvals.get_approval(store, approval_id)
    if record is None:
        raise ScanRefused("Approval not found.")
    usable, reason = approvals.usability(record)
    if not usable:
        raise ScanRefused(reason)

    host = str(record.get("host", ""))
    # 3. Scope — re-checked at run time, because registration may have changed
    #    since the approval was granted.
    scope.assert_in_scope(store, host)

    requested = list(checks or record.get("checks") or [])
    runnable = [name for name in requested if name in available_checks()]
    unknown = [name for name in requested if name not in available_checks()]

    run_id = str(uuid.uuid4())
    now = _now()
    run = {
        "id": run_id,
        "host": host,
        "approval_id": approval_id,
        "requested_by": record.get("requested_by"),
        "approved_by": record.get("approved_by"),
        "started_by": actor,
        "started_at": now.isoformat(),
        "status": "running",
        "requested_checks": requested,
        "unknown_checks": unknown,
    }
    store.set_runs([r for r in store.runs() if r.get("id") != run_id] + [run])

    # 4. Consume the approval BEFORE any network traffic. From here the run is
    #    committed: a crash leaves a spent approval, never a reusable one.
    approvals.consume(store, approval_id, actor, run_id)
    store.audit(actor, "scan_started", {"run_id": run_id, "host": host, "checks": runnable})

    probe = Probe(store, host, budget or Budget())
    results: list[CheckResult] = []
    stopped_reason = ""

    for name in runnable:
        started = datetime.now(UTC)
        try:
            result = BUILTIN_CHECKS[name](probe) if name in BUILTIN_CHECKS else run_external_profile(name, host)
        except ProbeStopped as exc:
            stopped_reason = str(exc)
            results.append(
                CheckResult(
                    name,
                    "unmeasured",
                    reason=f"Probe stopped: {exc}",
                    duration_s=(datetime.now(UTC) - started).total_seconds(),
                )
            )
            # A stop is terminal: the remaining checks did not run at all, and
            # saying so is more useful than reporting them as clean.
            remaining = [n for n in runnable[runnable.index(name) + 1 :]]
            for skipped in remaining:
                results.append(CheckResult(skipped, "unmeasured", reason=f"Not run: probe stopped ({stopped_reason})."))
            break
        except Exception as exc:
            results.append(
                CheckResult(
                    name,
                    "unmeasured",
                    reason=f"Check raised {type(exc).__name__}: {exc}",
                    duration_s=(datetime.now(UTC) - started).total_seconds(),
                )
            )
        else:
            results.append(result)

    # 5. Fold findings into the tracker.
    existing = store.findings()
    now = _now()
    recorded: list[dict[str, Any]] = []
    # Keyed off ``result.check`` rather than zipping against ``runnable``: a
    # stopped run appends placeholder results for checks that never ran, so the
    # two lists are not the same length and a zip would silently mispair them.
    draft_findings = [(result.check, draft) for result in results if result.measured for draft in result.findings]
    for check_name, draft in draft_findings:
        finding = findings_mod.new_finding(
            host=host,
            check=check_name,
            title=str(draft.get("title", "finding")),
            detail=str(draft.get("detail", "")),
            severity=str(draft.get("severity", "medium")),
            fix=draft.get("fix") or _fix_for(check_name),
            run_id=run_id,
            now=now,
        )
        recorded.append(findings_mod.merge_finding(existing, finding, now=now))
    store.set_findings(existing)

    unmeasured = [
        {"check": result.check, "reason": result.reason or "not measured"} for result in results if not result.measured
    ]

    finished = _now()
    run["status"] = "stopped" if stopped_reason else "completed"
    run["stopped_reason"] = stopped_reason or None
    run["finished_at"] = finished.isoformat()
    run["duration_s"] = round((finished - now).total_seconds() + 0.0, 3)
    run["measured_checks"] = [r.check for r in results if r.measured]
    run["unmeasured_checks"] = unmeasured
    run["new_findings"] = len(recorded)
    run["requests"] = probe.budget.requests
    store.set_runs([r for r in store.runs() if r.get("id") != run_id] + [run])

    store.audit(
        actor,
        "scan_finished",
        {
            "run_id": run_id,
            "host": host,
            "status": run["status"],
            "measured": [r.check for r in results if r.measured],
            "unmeasured": [u["check"] for u in unmeasured],
        },
    )

    return {
        "run": run,
        "host": host,
        "findings": recorded,
        "unmeasured": unmeasured,
        "unknown_checks": unknown,
        "summary": findings_mod.summarise(recorded, now=finished),
        "stopped_reason": stopped_reason or None,
    }


def _fix_for(check_name: str) -> str:
    from .checks import FIX_GUIDANCE

    return FIX_GUIDANCE.get(check_name, "Triage this finding and record the remediation.")
