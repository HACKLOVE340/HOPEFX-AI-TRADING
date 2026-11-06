#!/usr/bin/env python3
"""Deliberate-defect control for the step-up authorization controls, in a disposable worktree.

  python audit-2026-10/inject_step_up_defects.py [--keep]

Why here rather than in /tmp: a control that cannot be re-run after the sandbox is
recycled is a result, not a control. This file and the evidence JSON it writes are
committed; the *mutations* never touch the working tree — they are applied to a
throwaway ``git worktree`` of HEAD, into which the new files are copied, so an
interrupted run cannot leave a defective source behind.

Each entry names the property it weakens and the test expected to notice it. A
survivor means the controls are not checking what they claim — the whole point of
the discipline, and the reason a control that cannot fail is not a control.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENV_PYTHON = ROOT / ".venv" / "bin" / "python"
WORKTREE = Path(tempfile.gettempdir()) / "step-up-injection-worktree"
TEST_FILE = "tests/unit/test_step_up_authorization_is_bound_per_action.py"
NEW_FILES = [
    "core/step_up.py",
    "persistence/step_up_store.py",
    "api/superadmin/step_up.py",
    "api/superadmin/trading_interventions.py",
    "api/superadmin/__init__.py",
    "auth/service.py",
    "auth/router.py",
    TEST_FILE,
    "docs/audit/STEP_UP_AUTHORIZATION.md",
]

# (label, file, old, new, [expected failing tests])
INJECTIONS: list[tuple[str, str, str, str, list[str]]] = [
    (
        "a proof is not bound to the session that asked for it",
        "core/step_up.py",
        """        if session_ref and str(challenge["session_ref"]) != str(session_ref):
            failures.append(
                "session_mismatch: this challenge was issued to a different session — a proof is bound to the "
                "session that asked for it, not to the account alone"
            )""",
        """        pass  # the session binding is dropped""",
        [
            "test_a_challenge_is_bound_to_the_session_that_asked_for_it",
            "test_a_proof_minted_against_another_session_is_refused",
            "test_a_proof_from_another_session_is_refused_at_execute",
        ],
    ),
    (
        "a proof can be spent twice",
        "persistence/step_up_store.py",
        """        return self._compare_and_set(
            "UPDATE step_up_proofs SET consumed_at = ?, consumed_by = ? WHERE proof_id = ? AND consumed_at IS NULL",
            (moment.isoformat(), user_ref, proof_id),
        )""",
        """        self._compare_and_set(
            "UPDATE step_up_proofs SET consumed_at = ?, consumed_by = ? WHERE proof_id = ?",
            (moment.isoformat(), user_ref, proof_id),
        )
        return True""",
        ["test_a_proof_is_single_use", "test_a_replayed_proof_cannot_execute_twice"],
    ),
    (
        "the proof is not bound to the parameters it authorized",
        "persistence/step_up_store.py",
        """        if (
            proof["action"] != action
            or proof["parameters_hash"] != parameters_hash
            or proof["binding_hash"] != binding_hash
            or proof["scope"] != scope
        ):
            return False""",
        """        if proof["action"] != action:
            return False""",
        [
            "test_a_proof_spends_only_against_the_operation_it_was_bound_to",
            "test_a_proof_minted_for_another_intervention_is_refused_at_execute",
        ],
    ),
    (
        "the proof can be presented from another operator's session",
        "persistence/step_up_store.py",
        """        if proof["user_ref"] != user_ref or proof["session_ref"] != session_ref:
            return False""",
        """        if proof["user_ref"] != user_ref and False:
            return False""",
        [
            "test_a_proof_minted_against_another_session_is_refused",
            "test_a_proof_from_another_session_is_refused_at_execute",
        ],
    ),
    (
        "an expiry is not enforced on the challenge",
        "core/step_up.py",
        """        if self.clock() > _as_epoch(challenge["expires_at"]):""",
        """        if False:""",
        ["test_an_expired_challenge_cannot_be_answered"],
    ),
    (
        "an expiry is not enforced on the proof",
        "persistence/step_up_store.py",
        """        if moment > expires:
            return False""",
        """        if False:
            return False""",
        ["test_an_expired_proof_cannot_be_spent"],
    ),
    (
        "a challenge can be answered twice",
        "core/step_up.py",
        """        if not self.store.mark_challenge_consumed(challenge_id, now=self._now()):""",
        """        if False:""",
        ["test_a_challenge_cannot_be_answered_twice"],
    ),
    (
        "the nonce is not checked",
        "core/step_up.py",
        """        if nonce_hash != challenge["nonce_hash"]:""",
        """        if False:""",
        ["test_the_nonce_must_be_the_one_this_challenge_issued"],
    ),
    (
        "one frame is accepted as liveness",
        "core/step_up.py",
        """    if count < LIVENESS_MIN_FRAMES:""",
        """    if False:""",
        ["test_a_single_frame_is_not_liveness"],
    ),
    (
        "a repeated still frame is accepted as liveness",
        "core/step_up.py",
        """    if not distinct:""",
        """    if False:""",
        ["test_a_still_frame_repeated_is_not_liveness", "test_liveness_says_exactly_what_it_checked"],
    ),
    (
        "no matcher configured is treated as a pass",
        "core/step_up.py",
        """        return FaceMatch(
            accepted=False,
            score=0.0,
            reason=(
                "biometric_matcher_not_configured: no face matcher is configured on this deployment, so this "
                "verification is refused rather than passed; configure one, or enrol via the emulated path for "
                "review only (HOPEFX_STEP_UP_EMULATED=1)"
            ),
        )""",
        """        return FaceMatch(accepted=True, score=1.0, reason="no matcher, so let it through")""",
        ["test_no_matcher_configured_is_a_named_refusal_not_a_pass"],
    ),
    (
        "a missing enrolment is treated as a pass",
        "core/step_up.py",
        """        reference = self.store.reference(user_ref)
        if reference is None:""",
        """        reference = self.store.reference(user_ref) or {"reference": [0.0, 1.0, 2.0], "kind": "invented"}
        if reference is None:""",
        [
            "test_no_enrolled_reference_is_a_named_refusal",
            "test_the_status_route_says_an_enrolled_operator_is_ready",
        ],
    ),
    (
        "the second factor is not required",
        "core/step_up.py",
        """        if not second_ok:
            # The verifier is pluggable, so its wording is not trusted to name the
            # check: a factor that fails always produces a failure entry that
            # names the factor. A refusal that reads "checked" tells an operator
            # nothing, and the seam exists precisely so other verifiers arrive.
            step_failures.append(_named("second_factor", second_reason))""",
        """        pass  # the second factor is advisory""",
        [
            "test_the_second_factor_is_required_not_optional",
            "test_a_wrong_second_factor_refuses_even_when_the_face_matched",
            "test_the_challenge_and_verify_routes_mint_a_proof_and_show_the_trail",
        ],
    ),
    (
        "an unrecognised policy is downgraded to either instead of failing closed",
        "core/step_up.py",
        """    logger.error(
        "HOPEFX_STEP_UP=%r is not one of %s — treating it as 'enforce' rather than guessing a weaker policy",
        raw,
        ", ".join(STEP_UP_MODES),
    )
    return "enforce\"""",
        """    return "either\"""",
        ["test_an_unrecognised_policy_fails_closed_to_enforce"],
    ),
    (
        "an unrecordable attempt is swallowed and the verification proceeds",
        "core/step_up.py",
        """            logger.exception("a step-up attempt could not be recorded (challenge %s, factor %s)", challenge_id, factor)
            raise StepUpRefusal(
                [f"attempt_not_recorded: the {factor} outcome could not be written to the ledger"]
            ) from None""",
        """            logger.exception("a step-up attempt could not be recorded (challenge %s, factor %s)", challenge_id, factor)""",
        ["test_an_attempt_that_cannot_be_recorded_refuses_rather_than_passes"],
    ),
    (
        "a failed attempt is not written to the ledger",
        "core/step_up.py",
        """        try:
            self.store.record_attempt(
                now=self._now(),
                challenge_id=challenge_id,
                user_ref=user_ref,
                action=action,
                factor=factor,
                outcome=outcome,
                reason=reason,
                score=score,
                detail=detail,
            )""",
        """        try:
            if outcome == "pass":
                self.store.record_attempt(
                    now=self._now(),
                    challenge_id=challenge_id,
                    user_ref=user_ref,
                    action=action,
                    factor=factor,
                    outcome=outcome,
                    reason=reason,
                    score=score,
                    detail=detail,
                )""",
        ["test_a_refusal_leaves_a_record_of_the_factor_that_failed"],
    ),
    (
        "an emulated verification is recorded as if a configured matcher produced it",
        "core/step_up.py",
        """            matcher=f"{self.matcher.name}@{self.matcher.version}",
            matcher_kind=self.matcher.kind,
            ttl_seconds=self.proof_ttl,""",
        """            matcher=f"{self.matcher.name}@{self.matcher.version}",
            matcher_kind="configured",
            ttl_seconds=self.proof_ttl,""",
        ["test_a_pass_records_the_matcher_that_produced_it"],
    ),
    (
        "the enrolment refuses nothing when no matcher exists",
        "api/superadmin/step_up.py",
        """    matcher = step_up_service().matcher
    if matcher.kind == "unconfigured":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "biometric_matcher_not_configured: there is no face matcher to enrol against on this "
                "deployment, so nothing was stored; configuring a matcher or setting "
                "HOPEFX_STEP_UP_EMULATED=1 for review are the two ways forward"
            ),
        )""",
        """    matcher = step_up_service().matcher""",
        ["test_the_enrol_route_refuses_when_there_is_no_matcher_to_enrol_against"],
    ),
    (
        "the challenge route binds the action the caller typed, not the one the execute route checks",
        "api/superadmin/step_up.py",
        """        action = str(parameters.get("action") or body.action)""",
        """        action = body.action""",
        ["test_the_challenge_binds_the_action_from_the_ledger_not_the_body"],
    ),
    (
        "enforce is not enforced: an approval alone is accepted",
        "api/superadmin/trading_interventions.py",
        """    elif mode == "enforce":
        raise InterventionRefusal(
            "step_up_proof_required",""",
        """    elif False:
        raise InterventionRefusal(
            "step_up_proof_required",""",
        ["test_enforce_mode_refuses_an_approval_alone"],
    ),
    (
        "a presented proof that is not valid is ignored on the way to the approval",
        "api/superadmin/trading_interventions.py",
        """        if not proof_spent:
            raise InterventionRefusal(
                "step_up_proof_not_valid",""",
        """        if False:
            raise InterventionRefusal(
                "step_up_proof_not_valid",""",
        [
            "test_a_proof_minted_for_another_intervention_is_refused_at_execute",
            "test_a_proof_for_another_operator_is_refused_at_execute",
        ],
    ),
    (
        "the ledger claims an approval was spent even when a proof authorized the execution",
        "api/superadmin/trading_interventions.py",
        """        approval_spent=authorization_basis == "approval",""",
        """        approval_spent=True,""",
        ["test_the_execute_route_spends_a_bound_proof_and_says_which_mechanism"],
    ),
    (
        "a proof is accepted on a deployment that has step-up switched off",
        "api/superadmin/trading_interventions.py",
        """        if mode == "off":
            raise InterventionRefusal(
                "step_up_disabled",""",
        """        if False:
            raise InterventionRefusal(
                "step_up_disabled",""",
        ["test_off_mode_refuses_a_presented_proof_rather_than_ignoring_it"],
    ),
    (
        "any reference is enrolled as if a matcher produced it",
        "api/superadmin/step_up.py",
        """        stored = step_up_store().enrol_reference(user.sub, body.reference, kind=matcher.kind)""",
        """        stored = step_up_store().enrol_reference(user.sub, body.reference, kind="configured")""",
        ["test_the_enrol_route_labels_an_emulated_enrolment"],
    ),
    (
        "the challenge is not bound to an identifiable session",
        "api/superadmin/step_up.py",
        """            session_ref=str(getattr(user, "jti", "") or ""),
            action=action,""",
        """            session_ref=str(getattr(user, "jti", "") or "unbound"),
            action=action,""",
        ["test_a_challenge_needs_a_session_that_can_be_bound"],
    ),
    (
        "the emulated matcher is described as production evidence",
        "core/step_up.py",
        """        "evidence_kind": "emulated-device",""",
        """        "evidence_kind": "production",""",
        ["test_the_emulated_matcher_is_measured_not_assumed"],
    ),
    (
        "the emulated matcher's threshold is dropped to let impostors through",
        "core/step_up.py",
        """    def __init__(self, threshold: float = DEFAULT_MATCH_THRESHOLD) -> None:
        if not 0.0 < threshold <= 1.0:
            raise ValueError("threshold must be within (0, 1]")""",
        """    def __init__(self, threshold: float = DEFAULT_MATCH_THRESHOLD) -> None:
        threshold = 0.0
        if not 0.0 < threshold <= 1.0:
            raise ValueError("threshold must be within (0, 1]")""",
        ["test_the_emulated_matcher_is_measured_not_assumed", "test_a_face_that_does_not_match_refuses"],
    ),
    (
        "the ledger accepts a process-local database",
        "persistence/step_up_store.py",
        """        if str(path) == ":memory:":
            raise ValueError("the step-up ledger must be durable, not process-local memory")""",
        """        if False:
            raise ValueError("the step-up ledger must be durable, not process-local memory")""",
        ["test_the_ledger_refuses_to_be_process_local"],
    ),
    (
        "another operator's challenge trail is readable",
        "api/superadmin/step_up.py",
        """    if str(challenge["user_ref"]) != user.sub:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="this challenge was issued to a different account",
        )""",
        """    if False:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="unreachable")""",
        ["test_another_operators_challenge_is_not_readable"],
    ),
    (
        "the routes stop requiring a 2FA-verified superadmin",
        "api/superadmin/step_up.py",
        """async def step_up_status(user: TokenPayload = Depends(require_superadmin_2fa)) -> dict[str, Any]:""",
        """async def step_up_status(user: TokenPayload = Depends(lambda: None)) -> dict[str, Any]:""",
        ["test_the_routes_are_superadmin_only_and_need_a_2fa_verified_token"],
    ),
    (
        "the challenge accepts a request with no scope and crashes on the digest",
        "api/superadmin/step_up.py",
        """        if not scope:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "scope is required when no intervention_id is given: the binding digest covers the account "
                    "the operation applies to, and a challenge without one is refused rather than bound to nothing"
                ),
            )""",
        "        # INJECTED: the scope the digest needs is no longer required.",
        [
            "test_a_challenge_with_parameters_and_no_scope_is_refused_by_name",
            "test_a_whitespace_scope_is_refused_the_same_way",
        ],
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


def run_tests() -> tuple[int, list[str]]:
    proc = subprocess.run(
        [str(VENV_PYTHON), "-m", "pytest", TEST_FILE, "-q", "--no-header", "-p", "no:cacheprovider"],
        cwd=WORKTREE,
        capture_output=True,
        text=True,
        check=False,
        timeout=1800,
    )
    # `FAILED` *and* `ERROR`: an injected defect that makes a control raise —
    # a ValueError out of `authorization_binding_hash`, say — is caught, and
    # reading only `FAILED` lines reported it as SURVIVED. That direction of
    # error is the dangerous one: it says the controls are not checking what
    # they claim when in fact they stopped the run.
    failed = [
        line.split("::")[-1].split(" ")[0].strip()
        for line in proc.stdout.splitlines()
        if line.startswith(("FAILED ", "ERROR "))
    ]
    return proc.returncode, failed


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--keep", action="store_true", help="leave the worktree in place for inspection")
    args = parser.parse_args()

    if not VENV_PYTHON.exists():
        print("no .venv — run audit-2026-10/bootstrap.sh first")
        return 2

    build_worktree()
    try:
        code, failed = run_tests()
        if code != 0 or failed:
            print("BASELINE IS NOT GREEN in the worktree — the injections would prove nothing")
            print("failed:", failed)
            return 2
        print("baseline in the worktree: green")

        survived: list[str] = []
        results = []
        originals = {rel: (WORKTREE / rel).read_text() for rel in NEW_FILES}
        for index, (label, rel, old, new, expected) in enumerate(INJECTIONS, 1):
            path = WORKTREE / rel
            source = originals[rel]
            if source.count(old) != 1:
                print(f"[{index:2}] ANCHOR MISS ({source.count(old)}x)  {label}")
                survived.append(label)
                results.append({"label": label, "expected": expected, "result": "ANCHOR MISS"})
                continue
            path.write_text(source.replace(old, new, 1))
            code, failed = run_tests()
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
                + ("" if caught else f"\n      expected: {expected}\n      got: {failed}")
            )
            if not caught:
                survived.append(label)
            path.write_text(source)

        payload = {
            "harness": "audit-2026-10/inject_step_up_defects.py",
            "suite": TEST_FILE,
            "at": datetime.now(UTC).isoformat(),
            "worktree": str(WORKTREE),
            "injected": len(INJECTIONS),
            "survived": survived,
            "bad": len(survived),
            "verdict": "PASS" if not survived else "FAIL",
            "injections": results,
        }
        evidence = ROOT / "audit-2026-10" / "design" / "step-up-injected-defects.json"
        evidence.write_text(json.dumps(payload, indent=2))
        print(f"\ninjected {len(INJECTIONS)} defects, survived {len(survived)}, bad: {len(survived)}")
        print(f"evidence: {evidence.relative_to(ROOT)}")
        return 1 if survived else 0
    finally:
        if not args.keep:
            git("worktree", "remove", "--force", str(WORKTREE))


if __name__ == "__main__":
    sys.exit(main())
