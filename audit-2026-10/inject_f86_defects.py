#!/usr/bin/env python3
"""Deliberate-defect control for F-86's repair, in a disposable worktree.

  python audit-2026-10/inject_f86_defects.py [--keep]

F-86 is the finding that a refreshed superadmin token silently lost its
`two_factor_verified` claim: the SPA rotates its access token on a timer, so a
superadmin who had *just* presented a valid TOTP code was answered 403 "log in
again with a valid TOTP code" by every nuclear route within minutes — and told to
do the one thing they had already done. The claim lived in the token and a
rotation replaces the token; the evidence now lives on the session the login
opened, and the rotation carries it.

Each entry below breaks one claim the fix makes, and the test expected to notice
is named beside it. Three directions matter, and each has an entry: the evidence
is not carried at all; it is *invented* by reading the account's settings instead
of the session's proof; and it is carried once but not re-recorded, so the second
rotation loses it.

Mutations are applied to a throwaway ``git worktree`` of HEAD with the
uncommitted files copied in, so the working tree is never touched. `FAILED` and
`ERROR` lines both count as caught: an injected defect that makes a control raise
is a defect the controls stopped, not one that slipped past them.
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
WORKTREE = Path(tempfile.gettempdir()) / "f86-injection-worktree"
TEST_FILE = "tests/unit/test_a_refreshed_token_keeps_its_second_factor_claim.py"
NEW_FILES = [
    "auth/service.py",
    "database/user_models.py",
    "alembic/versions/b0c9d8e7f6a5_record_session_second_factor_evidence.py",
    TEST_FILE,
]

# (label, file, old, new, [expected failing tests])
INJECTIONS: list[tuple[str, str, str, str, list[str]]] = [
    (
        "the rotation drops the session's second-factor evidence",
        "auth/service.py",
        "            access_token = self._create_access_token(user, two_factor_verified=session_two_factor)",
        "            access_token = self._create_access_token(user)  # INJECTED: the claim is dropped",
        ["test_rotating_the_token_keeps_the_claim"],
    ),
    (
        "the evidence is read from the account's settings instead of the session's proof",
        "auth/service.py",
        "            session_two_factor = bool(sess_row.two_factor_verified) and bool(user.totp_enabled)",
        "            session_two_factor = bool(user.totp_enabled)  # INJECTED: the account, not the session",
        ["test_a_session_that_never_proved_the_factor_is_not_promoted"],
    ),
    (
        "the rotated session stops recording what was proved",
        "auth/service.py",
        """                sess_row.device_info or "",
                session,
                two_factor_verified=session_two_factor,
            )""",
        """                sess_row.device_info or "",
                session,
            )""",
        ["test_the_second_rotation_keeps_it_too"],
    ),
    (
        "the login stops recording what it proved on the session it opens",
        "auth/service.py",
        "                two_factor_verified=_totp_verified,",
        "                # INJECTED: the login no longer records the evidence.",
        [
            "test_a_two_factor_login_records_the_evidence_on_the_session",
            "test_rotating_the_token_keeps_the_claim",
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
            "harness": "audit-2026-10/inject_f86_defects.py",
            "suite": TEST_FILE,
            "at": datetime.now(UTC).isoformat(),
            "worktree": str(WORKTREE),
            "injected": len(INJECTIONS),
            "survived": survived,
            "bad": len(survived),
            "verdict": "PASS" if not survived else "FAIL",
            "injections": results,
        }
        evidence = ROOT / "audit-2026-10" / "design" / "f86-injected-defects.json"
        evidence.write_text(json.dumps(payload, indent=2))
        print(f"\ninjected {len(INJECTIONS)} defects, survived {len(survived)}, bad: {len(survived)}")
        print(f"evidence: {evidence.relative_to(ROOT)}")
        return 1 if survived else 0
    finally:
        if not args.keep:
            git("worktree", "remove", "--force", str(WORKTREE))


if __name__ == "__main__":
    sys.exit(main())
