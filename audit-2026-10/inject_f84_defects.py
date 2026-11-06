#!/usr/bin/env python3
"""Deliberate-defect control for F-84's repair (the biometric authorization's front end).

  python audit-2026-10/inject_f84_defects.py [--keep]

F-84 is the finding that the step-up mechanism — six backend routes, a store, a
service, a runbook — had **no caller**: the proof could not be minted from the
platform, so the mechanism authorized nothing. The page that fixes it makes
claims that are easy to fake, and each entry below breaks one of them:

  * the emulated matcher stops being labelled where the proof is shown;
  * the browser-side emulated frame source is offered even when the deployment
    never enabled it — the page forging presence;
  * a policy that could not be read is rendered as a policy (an outage answered
    as a fact);
  * a refusal is collapsed into a sentence instead of naming each failed check;
  * an unread ledger renders as a challenge with zero attempts;
  * the proof is presented as an `approval_ref`, silently changing the basis of
    the authorization the operator believed they were giving;
  * a refusal with no named check claims "0 check(s) failed" — reading as
    *nothing was wrong* about a refusal that was complete (found live);
  * the page asks for a challenge it has nothing to bind, sending the request the
    route answers 400 (found live);
  * the scope is dropped from the free-form binding, so the challenge binds a
    different tuple than the executing route re-derives (found live);
  * the ledger's `null` proof is read with `in`, which throws and takes the whole
    page down (found live, and the reason the fixture now carries the route's
    real `null`).

Mutations are applied inside a throwaway ``git worktree`` of HEAD, with the
uncommitted page and its controls copied in — the working tree is never touched,
and an interrupted run cannot leave a defective page behind. Results come from
vitest's JSON reporter, so a run that failed to *start* is reported as an anchor
miss or a harness failure rather than being read as "survived".
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKTREE = Path(tempfile.gettempdir()) / "f84-injection-worktree"
PAGE = "frontend/src/pages/StepUpAuthorization.tsx"
TEST = "frontend/src/test/step_up_authorization_page.test.tsx"
NEW_FILES = [PAGE, TEST]

# (label, [(file, old, new), ...], [expected failing test titles])
INJECTIONS: list[tuple[str, list[tuple[str, str, str]], list[str]]] = [
    (
        "the emulated matcher stops being labelled",
        [
            (
                PAGE,
                "                emulated matcher — a proof minted here is emulated evidence, not a production biometric verification\n",
                "",
            )
        ],
        ["renders the mode, the matcher and the enrolment state"],
    ),
    (
        "the emulated frame source is offered even where the deployment disabled it",
        [
            (
                PAGE,
                "          {status.emulated_path_enabled && (\n",
                "          {true && (\n",
            )
        ],
        ["does not offer a browser-side emulated frame source when the deployment disabled it"],
    ),
    (
        "frames are substituted from the emulated source regardless of the deployment flag",
        [
            (
                PAGE,
                "    if (!status?.emulated_path_enabled) return captureFromCamera(count);\n",
                "    // INJECTED: the flag no longer gates the fallback.\n",
            ),
            (
                PAGE,
                "      if (!status.emulated_path_enabled) throw err;\n",
                "      // INJECTED: the flag no longer gates the fallback.\n",
            ),
        ],
        ["refuses to capture frames when the emulated path is disabled and the host has no camera"],
    ),
    (
        "a refusal is collapsed into a sentence",
        [
            (
                PAGE,
                "  if (detail && typeof detail === 'object' && Array.isArray((detail as RefusalBody).failed_checks)) {\n    return detail as RefusalBody;\n  }\n",
                "  // INJECTED: the per-check structure is dropped on the floor.\n",
            )
        ],
        [
            "names each failed check and shows the ledger it wrote",
            "shows the backend’s refusal when no challenge is issued",
        ],
    ),
    (
        "an unread ledger renders as a challenge with zero attempts",
        [
            (
                PAGE,
                "      // A ledger that could not be read is not a challenge with no attempts.\n      setLedger(null);\n      setLedgerError(describeError(err, 'the attempt ledger could not be read'));",
                "      // INJECTED: an unread ledger is dressed up as an empty one.\n"
                "      setLedger({\n"
                "        challenge_id: challengeId,\n"
                "        action: '',\n"
                "        scope: '',\n"
                "        factors_required: [],\n"
                "        issued_at: '',\n"
                "        expires_at: '',\n"
                "        challenge_consumed_at: null,\n"
                "        attempts: [],\n"
                "        proof: {},\n"
                "        attempts_recorded: 0,\n"
                "      });\n"
                "      setLedgerError(null);",
            )
        ],
        ["renders an unread ledger as unread, never as zero attempts"],
    ),
    (
        "the proof is presented as an approval reference",
        [
            (
                PAGE,
                "        step_up_proof: proof.proof_id,",
                "        approval_ref: proof.proof_id,",
            )
        ],
        ["executes the approved operation with the proof reference it minted"],
    ),
    (
        "a policy that could not be read loses the reason",
        [
            (
                PAGE,
                "      setStatusError(describeError(err, 'the step-up policy could not be read'));",
                "      setStatusError(null);",
            )
        ],
        ["an unreachable policy is an outage, not an empty policy"],
    ),

    (
        "the refusal claims zero checks failed instead of saying no check ran",
        [
            (
                PAGE,
                "          {checks.length > 0\n"
                "            ? `Refused — ${checks.length} check(s) failed`\n"
                "            : 'Refused — no check ran: the request itself was rejected'}",
                "          {`Refused — ${checks.length} check(s) failed`}",
            )
        ],
        ["says no check ran when the request itself was refused, never “0 check(s) failed”"],
    ),
    (
        "the page asks for a challenge it has nothing to bind",
        [
            (
                PAGE,
                "  const canChallenge = status\n"
                "    ? status.mode !== 'off' && bindingGiven && action.trim() !== '' && scopeGiven\n"
                "    : false;",
                "  const canChallenge = status ? status.mode !== 'off' : false;",
            )
        ],
        ["will not ask for a challenge until the operation is bound"],
    ),
    (
        "the scope is dropped from the free-form binding",
        [
            (
                PAGE,
                "        : { action: action.trim(), scope, parameters: parsedParameters.value };",
                "        : { action: action.trim(), parameters: parsedParameters.value };",
            )
        ],
        ["sends the parameters when no intervention id is given"],
    ),
    (
        "the ledger's null proof is read with `in`, taking the page down",
        [
            (
                PAGE,
                "  const ledgerProofId = ledgerProof && 'proof_id' in ledgerProof ? String(ledgerProof.proof_id) : null;",
                "  const ledgerProofId =\n"
                "    ledger && 'proof_id' in (ledger.proof as Record<string, unknown>)\n"
                "      ? String((ledger.proof as { proof_id: unknown }).proof_id)\n"
                "      : null;",
            )
        ],
        ["renders a ledger whose proof field is null without taking the page down"],
    ),
]


def git(*args: str) -> None:
    subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True)


def build_worktree() -> None:
    if WORKTREE.exists():
        git("worktree", "remove", "--force", str(WORKTREE))
    git("worktree", "add", "--detach", str(WORKTREE), "HEAD")
    for rel in NEW_FILES:
        target = WORKTREE / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, target)
    # The worktree has no node_modules of its own (it is git-ignored and far too
    # large to copy), and vitest is run from it. Linked rather than copied.
    modules = WORKTREE / "frontend" / "node_modules"
    if not modules.exists():
        modules.symlink_to(ROOT / "frontend" / "node_modules", target_is_directory=True)


def run_tests() -> tuple[int, list[str], str]:
    """Run the page's controls; return (exit code, failing titles, raw tail)."""
    report = Path(tempfile.gettempdir()) / "f84-inject-report.json"
    report.unlink(missing_ok=True)
    proc = subprocess.run(
        [
            "npx",
            "vitest",
            "run",
            "src/test/step_up_authorization_page.test.tsx",
            "--reporter=json",
            f"--outputFile={report}",
        ],
        cwd=WORKTREE / "frontend",
        capture_output=True,
        text=True,
        check=False,
        timeout=1800,
        env={**os.environ, "CI": "true"},
    )
    if not report.exists():
        return proc.returncode or 1, [], (proc.stdout + proc.stderr)[-600:]
    payload = json.loads(report.read_text())
    failed: list[str] = []
    for suite in payload.get("testResults", []):
        for case in suite.get("assertionResults", []):
            if case.get("status") == "failed":
                failed.append(str(case.get("title")))
    return proc.returncode, failed, ""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--keep", action="store_true", help="leave the worktree in place for inspection")
    args = parser.parse_args()

    if not (ROOT / "frontend" / "node_modules").exists():
        print("no frontend/node_modules — run audit-2026-10/bootstrap.sh first")
        return 2

    build_worktree()
    try:
        code, failed, tail = run_tests()
        if code != 0 or failed:
            print("BASELINE IS NOT GREEN in the worktree — the injections would prove nothing")
            print("failed:", failed)
            print(tail)
            return 2
        print("baseline in the worktree: green")

        survived: list[str] = []
        results = []
        originals = {rel: (WORKTREE / rel).read_text() for rel in NEW_FILES}
        for index, (label, edits, expected) in enumerate(INJECTIONS, 1):
            applied = True
            for rel, old, new in edits:
                path = WORKTREE / rel
                source = path.read_text()
                if source.count(old) != 1:
                    print(f"[{index:2}] ANCHOR MISS ({source.count(old)}x)  {label}  [{rel}]")
                    survived.append(label)
                    results.append({"label": label, "expected": expected, "result": "ANCHOR MISS"})
                    applied = False
                    break
                path.write_text(source.replace(old, new, 1))

            if applied:
                _code, failed, tail = run_tests()
                caught = any(any(name in f for f in failed) for name in expected)
                results.append(
                    {
                        "label": label,
                        "expected": expected,
                        "result": "CAUGHT" if caught else "SURVIVED",
                        "failed_tests": failed,
                    }
                )
                print(
                    f"[{index:2}] {'CAUGHT' if caught else 'SURVIVED':7} ({len(failed)} red)  {label}"
                    + ("" if caught else f"\n      expected: {expected}\n      got: {failed or tail}")
                )
                if not caught:
                    survived.append(label)

            for rel in {rel for rel, _old, _new in edits}:
                (WORKTREE / rel).write_text(originals[rel])

        payload = {
            "harness": "audit-2026-10/inject_f84_defects.py",
            "suite": TEST,
            "at": datetime.now(UTC).isoformat(),
            "worktree": str(WORKTREE),
            "injected": len(INJECTIONS),
            "survived": survived,
            "bad": len(survived),
            "verdict": "PASS" if not survived else "FAIL",
            "injections": results,
        }
        evidence = ROOT / "audit-2026-10" / "design" / "f84-injected-defects.json"
        evidence.write_text(json.dumps(payload, indent=2))
        print(f"\ninjected {len(INJECTIONS)} defects, survived {len(survived)}, bad: {len(survived)}")
        print(f"evidence: {evidence.relative_to(ROOT)}")
        return 1 if survived else 0
    finally:
        if not args.keep:
            git("worktree", "remove", "--force", str(WORKTREE))


if __name__ == "__main__":
    sys.exit(main())
