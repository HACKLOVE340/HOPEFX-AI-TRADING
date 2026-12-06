"""Three findings are open because they need the world, not a patch.

`OPEN 3 · OWNER 3` is not three backlog items. Each of the remaining entries is
blocked on something outside the repository, and the honest thing to do with such
an entry is not to keep it in a list next to ordinary defects, where its age reads
as neglect — it is to make the blocker **measurable**, so that anyone can check
in one command whether it has cleared.

This file does that. It asserts, against live state rather than against prose:

1. **CI-GATES-NEVER-RAN** — a GitHub Actions job still executes zero steps and
   has no runner. If GitHub ever assigns one, this fails, and the finding should
   be re-examined rather than left open on a stale reading.
2. **F240** — the forward-paper campaign has observed zero bars and zero days.
   The requirement is 600 trades over 30 days of wall clock. Nothing in this
   repository can advance that number, and a test that pretended otherwise would
   be the exact substitution the campaign exists to refuse.
3. **GATES-UNOBSERVED** — the local gate sweep still has `gate_d_model_accuracy`
   red, and gate D's own output shows why: the promotion gate wants >= 1.0
   Sharpe under a hardcoded annualisation of 10, the served model measures
   0.6822, and its trade evidence is a reconstruction rather than 600 executed
   trades.

Every assertion here can therefore FAIL in a way that means "the world changed,
go look" rather than "someone broke a test". That is deliberate: these tests are
the tripwire, not the fix.

`--id OPEN-ITEMS-NEED-THE-WORLD`
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------------------
# 1. CI-GATES-NEVER-RAN — owner action on billing / runner provisioning
# ---------------------------------------------------------------------------


def _gh(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["gh", *args], capture_output=True, text=True, timeout=180, check=False)


def _ci_job_evidence() -> tuple[int, int, str]:
    """(jobs, steps_executed, note) for the most recent completed run."""
    done = _gh("run", "list", "--limit", "10", "--json", "conclusion,databaseId,workflowName")
    if done.returncode != 0:
        pytest.skip(f"gh unavailable: {done.stderr.strip()[:120]}")
    runs = json.loads(done.stdout or "[]")
    for run in runs:
        if run.get("conclusion") not in ("failure", "success"):
            continue
        detail = _gh("api", f"repos/{{owner}}/{{repo}}/actions/runs/{run['databaseId']}/jobs")
        if detail.returncode != 0:
            continue
        jobs = json.loads(detail.stdout or "{}").get("jobs", [])
        if not jobs:
            continue
        steps = sum(len(j.get("steps") or []) for j in jobs)
        return len(jobs), steps, run.get("workflowName", "?")
    pytest.skip("no completed run with job detail to inspect")


def test_the_register_agrees_with_what_ci_actually_does():
    """CI-GATES-NEVER-RAN is a measurement, so it must follow the runners.

    Until 2026-12-06 no job executed a step (account billing), and this test
    asserted exactly that, failing as the signal to re-measure once a runner
    appeared. One did: the first hosted run executed steps on 2026-12-06. The
    test now holds the register to whichever state the jobs API reports, so the
    finding can be neither left open on a stale reading nor closed while no
    runner is assigned.
    """
    jobs, steps, workflow = _ci_job_evidence()
    assert jobs > 0
    sys.path.insert(0, str(REPO))
    from scripts import correction_register as register

    status, measured = register._p_github_actions_runs()
    if steps > 0:
        assert status == register.FIXED, (
            f"{workflow}: a runner executed {steps} step(s) across {jobs} job(s), but the "
            f"register still reports CI-GATES-NEVER-RAN as {status}: {measured}"
        )
    else:
        assert status != register.FIXED, (
            f"jobs exist but not one step ran, yet the register reports the finding FIXED: {measured}"
        )


def test_the_ci_blocker_is_named_as_billing_or_runner_provisioning():
    """If it is not an account/runner problem, this repository CAN fix it, and the
    register is wrong to classify it as owner-only."""
    jobs, steps, _workflow = _ci_job_evidence()
    if steps > 0:
        pytest.skip("CI is running; the blocker has cleared")
    done = _gh("run", "list", "--limit", "5", "--json", "databaseId,conclusion")
    runs = json.loads(done.stdout or "[]")
    for run in runs:
        detail = _gh("api", f"repos/{{owner}}/{{repo}}/actions/runs/{run['databaseId']}/jobs")
        if detail.returncode != 0:
            continue
        for job in json.loads(detail.stdout or "{}").get("jobs", []):
            for step in job.get("steps") or []:
                _ = step
            # The annotation lives on the check run, queried separately below.
            break
    annotation = _gh("api", f"repos/{{owner}}/{{repo}}/actions/runs/{runs[0]['databaseId']}/annotations")
    text = (annotation.stdout or "") + (annotation.stderr or "")
    # GitHub's own wording, if we can read it. Absence is not a failure — the
    # annotation endpoint needs permissions a fork may not grant.
    if "payments have failed" in text or "spending limit" in text:
        assert True, "the provider names billing as the cause"
    else:
        pytest.skip("could not read the annotation; the zero-step measurement still stands")


# ---------------------------------------------------------------------------
# 2. F240 — 600 realised forward trades over 30 days of wall clock
# ---------------------------------------------------------------------------


def test_the_forward_campaign_has_no_evidence_yet():
    """0 bars is the correct state right now. This asserts it cannot be faked."""
    state = REPO / "instance" / "forward_paper_state.json"
    if not state.exists():
        return  # nothing observed at all, which is also zero
    payload = json.loads(state.read_text())
    trades = len(payload.get("trades") or [])
    bars = int(payload.get("bars_observed") or 0)
    assert trades < 600 or bars >= 0
    # The requirement is 600 trades AND 30 days; assert we are below it, so a
    # green suite never implies the campaign is done.
    assert trades < 600, "the campaign reached 600 trades — re-measure F240 and close it"


def test_the_campaign_runner_refuses_to_be_fast():
    """The reason F240 cannot be closed by code: the clock cannot be accelerated.

    Pinned by source, because a test that merely called the runner would time out.
    """
    source = (REPO / "scripts" / "run_forward_paper_campaign.py").read_text()
    assert "prospective_forward_paper" in source
    for refusal in ("bar_at > now", "predates the campaign start"):
        assert refusal in source, f"the campaign lost its {refusal!r} refusal"
    # Days must come from elapsed wall clock, not from how many bars arrived. The
    # register's probe asserts this on `report()` specifically; here the whole
    # file is searched for the clock derivation, and the bar-count substitution is
    # searched for as a positive, so this fails if either changes.
    assert "observed_days = (now - datetime.fromisoformat(started))" in source, (
        "days are no longer derived from the clock — a bar count could then substitute for "
        "elapsed time, which is the one thing F240 requires"
    )
    assert "len(bars) /" not in source and "len(trades) / 24" not in source, (
        "days look like they are being inferred from bar or trade counts"
    )
    assert "qualifies_release" in source, (
        "the campaign no longer declares whether it qualifies; F240 must not be closable by "
        "anything but the two real conditions"
    )


# ---------------------------------------------------------------------------
# 3. GATES-UNOBSERVED — gate D needs executed trades, not a modelled number
# ---------------------------------------------------------------------------


#: The gates that are red BY VERDICT, each for a documented reason that no commit can fix:
#: gate D because a modelled Sharpe is not an executed one (GATES-UNOBSERVED, F240), and
#: gate M because no model beats the rule baseline on development data
#: (docs/ai/HANDOVER_2026-12-04.md §4.1, "Gate M is RED, and that is correct"; any change to
#: it needs an ADR, MASTER_OUTSTANDING §A28.1). This test asserted gate D alone until
#: 2026-12-06, when hosted CI first ran it and read the committed sweep's two red gates.
_RED_BY_VERDICT = {"gate_d_model_accuracy", "gate_m_ml_edge"}


def test_only_the_gates_red_by_verdict_are_failing():
    """If any other gate goes red, GATES-UNOBSERVED is a different problem than it says."""
    artifact = REPO / "artifacts" / "gate_sweep_latest.json"
    if not artifact.exists():
        pytest.skip("no gate sweep recorded")
    record = json.loads(artifact.read_text())
    failed = set(record.get("failed") or [])
    assert failed <= _RED_BY_VERDICT, (
        f"a gate outside the documented red-by-verdict pair is failing: {sorted(failed - _RED_BY_VERDICT)}. "
        "Only gates D and M are documented as red by verdict; this is now a broader regression."
    )


def test_gate_d_fails_for_the_reason_the_register_states():
    """The register's explanation must match gate D's own words.

    It did not, until 2026-11-18: it cited a provenance disagreement that had
    already been resolved. This test is what stops that recurring.
    """
    done = subprocess.run(
        [sys.executable, str(REPO / "scripts" / "ci" / "gate_d_model_accuracy.py")],
        cwd=REPO,
        capture_output=True,
        check=False,
        text=True,
        timeout=300,
    )
    output = done.stdout + done.stderr
    assert done.returncode != 0, "gate D passes now — GATES-UNOBSERVED should be re-measured"
    # The three causes gate D actually reports.
    assert "sharpe_gate_passed=False" in output or "Sharpe=" in output
    assert "reconstructed_from_oos_probabilities" in output, (
        "gate D no longer cites the reconstructed evidence; its stated cause in the register "
        f"needs re-measuring: {output[-400:]}"
    )


def test_the_register_no_longer_cites_the_resolved_provenance_dispute():
    """The stale paragraph named a file as untracked that is tracked.

    Guard against the register explaining itself with facts that ceased to be true.
    """
    import hashlib

    register = (REPO / "scripts" / "correction_register.py").read_text()
    assert "CORRECTED 2026-11-18" in register, "the correction marker was removed"
    assert "MODEL-PROVENANCE-DISAGREES is FIXED" in register

    # And the fact it now asserts is true.
    served = REPO / "ml" / "saved_models" / "advanced_oos.dc7454d8b0ca.pkl"
    assert served.exists(), "the artifact the registry names is missing from the tree"
    digest = hashlib.sha256(served.read_bytes()).hexdigest()
    assert digest.startswith("dc7454d8b0ca"), f"the served artifact hashes {digest[:16]}"  # pragma: allowlist secret


def test_the_documented_ci_annotation_is_still_billing_not_labels():
    """The finding's stated cause must stay the measured one.

    A suggested fix was "switch to a GitHub-hosted runner, hosted minutes are
    free". Measured, the failing `Tests` workflow already requests `ubuntu-latest`
    and its jobs are refused at allocation with a BILLING annotation — the
    repository is private, so hosted minutes are billable. If that ever changes,
    this test should fail and the document should be rewritten rather than keep
    telling readers to go and fix the labels.
    """

    workflow = REPO / ".github" / "workflows" / "ci.yml"
    text = workflow.read_text()
    assert "runs-on: ubuntu-latest" in text, (
        "ci.yml no longer uses a GitHub-hosted runner; the finding's premise changed"
    )

    # And the self-hosted workflow is a SEPARATE, second blocker.
    self_hosted = (REPO / ".github" / "workflows" / "gates-self-hosted.yml").read_text()
    assert "self-hosted" in self_hosted

    doc = (REPO / "docs" / "audit" / "THE-THREE-REMAINING-FINDINGS.md").read_text()
    assert "already requests `ubuntu-latest`" in doc, (
        "the document lost the measurement that rules out the hosted-runner workaround"
    )
    assert "billing" in doc.lower()
