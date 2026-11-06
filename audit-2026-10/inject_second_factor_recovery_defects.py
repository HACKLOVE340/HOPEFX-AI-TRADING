#!/usr/bin/env python3
"""Deliberate-defect control for the lost-second-factor recovery path.

  python audit-2026-10/inject_second_factor_recovery_defects.py [--keep]

`tests/unit/test_a_lost_second_factor_can_be_cleared.py` pins a recovery path that
exists because a deployment had no way back in: a regenerated
`CONFIG_ENCRYPTION_KEY` made an enrolled secret undecryptable, and the API offers
no route out (login wants a code, setup wants a session, disable wants a code from
the factor that is gone). A recovery path is the most dangerous kind of code to
add — it removes a control by design — so each entry below re-breaks one of the
promises that keeps it from becoming a bypass:

  1. `--reset` clears the factor too, so rotating a password silently downgrades
     an administrator to a single factor;
  2. the environment guard stops refusing outside development;
  3. the clearing is no longer audited;
  4. an account with nothing enrolled reports success, so a no-op reads as a
     removal;
  5. the recovery changes the password hash while it is in there.

Mutations are applied to a throwaway ``git worktree`` of HEAD with the working
tree's versions overlaid; the working tree is never touched.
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
WORKTREE = Path(tempfile.gettempdir()) / "second-factor-recovery-injection-worktree"
TEST_FILE = "tests/unit/test_a_lost_second_factor_can_be_cleared.py"
SCRIPT = "scripts/create_superadmin.py"
SKIP_PARTS = {".venv", "node_modules", "__pycache__", "static", "dist", "build", "logs", ".git"}

# (label, file, old, new, [expected failing tests])
INJECTIONS: list[tuple[str, str, str, str, list[str]]] = [
    (
        "--reset clears the second factor as well",
        SCRIPT,
        "    if args.clear_2fa:\n",
        "    if args.clear_2fa or args.reset:\n",
        ["test_reset_alone_never_clears_a_second_factor"],
    ),
    (
        "the environment guard stops refusing outside development",
        SCRIPT,
        '        if env not in ("development", "test") and not args.force:',
        '        if False:',
        [
            "test_it_fails_closed_outside_development[production]",
            "test_it_fails_closed_outside_development[staging]",
            "test_it_fails_closed_outside_development[None]",
        ],
    ),
    (
        "the clearing is no longer written to the audit chain",
        SCRIPT,
        "        session.add(\n            AuditLogEntry(",
        "        _unused = (\n            AuditLogEntry(",
        ["test_the_act_lands_in_the_audit_chain_with_its_reason"],
    ),
    (
        "an account with nothing enrolled reports success",
        SCRIPT,
        '        if not user.totp_enabled and not user.totp_secret:\n            return {"action": "not_enrolled", "user_id": str(user.id), "email": user.email}',
        '        if not user.totp_enabled and not user.totp_secret:\n            return {"action": "cleared", "user_id": str(user.id), "email": user.email, "had_secret": False, "audit_sequence": 0}',
        ["test_an_account_with_nothing_enrolled_is_reported_not_cleared"],
    ),
    (
        "the recovery changes the password while it is in there",
        SCRIPT,
        "        user.totp_enabled = False\n        user.totp_secret = None\n        session.flush()",
        "        user.totp_enabled = False\n        user.totp_secret = None\n        user.hashed_password = hash_password('Recovered-Locked-0ut-Password!')\n        session.flush()",
        ["test_the_recovery_leaves_the_password_alone"],
    ),
]


def git(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=ROOT, check=check, capture_output=True, text=True)


def _overlay_paths() -> list[str]:
    out = git("status", "--porcelain").stdout
    paths: list[str] = []
    for line in out.splitlines():
        rel = line[3:].strip().strip('"')
        if not rel or rel.endswith("/"):
            continue
        if any(part in SKIP_PARTS for part in Path(rel).parts):
            continue
        if (ROOT / rel).is_file():
            paths.append(rel)
    return sorted(set(paths))


def _discard_worktree() -> None:
    git("worktree", "remove", "--force", str(WORKTREE), check=False)
    git("worktree", "prune", check=False)
    if WORKTREE.exists():
        shutil.rmtree(WORKTREE, ignore_errors=True)


def build_worktree() -> None:
    _discard_worktree()
    git("worktree", "add", "--detach", str(WORKTREE), "HEAD")
    for rel in sorted({SCRIPT, TEST_FILE} | set(_overlay_paths())):
        source = ROOT / rel
        if not source.is_file():
            continue
        target = WORKTREE / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)


def run_tests() -> tuple[int, list[str]]:
    proc = subprocess.run(
        [str(VENV_PYTHON), "-m", "pytest", TEST_FILE, "-q", "--no-header", "-p", "no:cacheprovider"],
        cwd=WORKTREE,
        capture_output=True,
        text=True,
        check=False,
        timeout=1800,
    )
    failed = [
        line.split("::")[-1].split(" ")[0].strip() for line in proc.stdout.splitlines() if line.startswith("FAILED ")
    ]
    for line in proc.stdout.splitlines():
        if line.startswith("ERROR "):
            failed.append(line.split("::")[-1].split(" ")[0].strip())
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
        originals = {rel: (WORKTREE / rel).read_text() for rel in {SCRIPT, TEST_FILE}}
        for index, (label, rel, old, new, expected) in enumerate(INJECTIONS, 1):
            path = WORKTREE / rel
            source = originals[rel]
            hits = source.count(old)
            if hits != 1:
                print(f"[{index:2}] ANCHOR MISS ({hits}x)  {label}")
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
            "harness": "audit-2026-10/inject_second_factor_recovery_defects.py",
            "suite": TEST_FILE,
            "at": datetime.now(UTC).isoformat(),
            "worktree": str(WORKTREE),
            "injected": len(INJECTIONS),
            "survived": survived,
            "bad": len(survived),
            "verdict": "PASS" if not survived else "FAIL",
            "injections": results,
        }
        evidence = ROOT / "audit-2026-10" / "design" / "second-factor-recovery-injected-defects.json"
        evidence.write_text(json.dumps(payload, indent=2) + "\n")
        print(f"\ninjected {len(INJECTIONS)} defects, survived {len(survived)}, bad: {len(survived)}")
        print(f"evidence: {evidence.relative_to(ROOT)}")
        return 1 if survived else 0
    finally:
        if not args.keep:
            _discard_worktree()


if __name__ == "__main__":
    sys.exit(main())
