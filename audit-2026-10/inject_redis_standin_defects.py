#!/usr/bin/env python3
"""Deliberate-defect control for the emulated Redis stand-in's credentials.

  python audit-2026-10/inject_redis_standin_defects.py [--keep]

`tests/unit/test_the_emulated_redis_takes_the_deployments_password.py` exists
because the stand-in, started the way the bootstrap recipe documented, refused the
password the deployment's generated `.env` holds — and every Redis-backed control
in the running platform then failed closed with "invalid username-password pair
or user is disabled" while nothing was wrong with them. A control written after
an incident like that has to be shown able to notice the incident, so each entry
below re-breaks one property and names the test that must go red:

  1. the password is never configured on the server;
  2. the `--requirepass` default stops reading `$REDIS_PASSWORD`;
  3. the loopback guard reports success instead of refusing a public bind.

Mutations are applied to a throwaway ``git worktree`` of HEAD with the working
tree's versions overlaid; the working tree is never touched, and an interrupted
run cannot leave a defective stand-in behind.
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
WORKTREE = Path(tempfile.gettempdir()) / "redis-standin-injection-worktree"
TEST_FILE = "tests/unit/test_the_emulated_redis_takes_the_deployments_password.py"
STANDIN = "audit-2026-10/redis_protocol_standin.py"
SKIP_PARTS = {".venv", "node_modules", "__pycache__", "static", "dist", "build", "logs", ".git"}

# (label, file, old, new, [expected failing tests])
INJECTIONS: list[tuple[str, str, str, str, list[str]]] = [
    (
        "the stand-in never configures the password it was given",
        STANDIN,
        "    if requirepass:\n"
        "        # fakeredis checks AUTH against `requirepass` in the server's config",
        "    if False:\n"
        "        # fakeredis checks AUTH against `requirepass` in the server's config",
        ["test_the_deployments_own_password_is_accepted"],
    ),
    (
        "the --requirepass default stops reading the environment",
        STANDIN,
        '        default=os.environ.get("REDIS_PASSWORD", ""),',
        '        default="",',
        ["test_the_requirepass_default_comes_from_the_environment"],
    ),
    (
        "the loopback guard reports success instead of refusing a public bind",
        STANDIN,
        (
            '            f"Loopback only, not {args.host!r}.",\n'
            "            file=sys.stderr,\n"
            "        )\n"
            "        return 2\n"
        ),
        (
            '            f"Loopback only, not {args.host!r}.",\n'
            "            file=sys.stderr,\n"
            "        )\n"
            "        return 0\n"
        ),
        ["test_the_standin_still_refuses_to_bind_anything_but_loopback"],
    ),
]


def git(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=ROOT, check=check, capture_output=True, text=True)


def _overlay_paths() -> list[str]:
    """Every file the working tree has and HEAD does not (or has differently)."""
    out = subprocess.run(
        ["git", "status", "--porcelain"], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout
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
    """Remove the worktree whether or not git still considers it one.

    An interrupted run (Ctrl-C, a harness timeout) leaves the directory with the
    worktree registration already gone, and `git worktree remove` then exits 128
    instead of doing nothing — which crashed this harness's own cleanup the first
    time it ran that way. Cleanup must never be the thing that fails.
    """
    git("worktree", "remove", "--force", str(WORKTREE), check=False)
    git("worktree", "prune", check=False)
    if WORKTREE.exists():
        shutil.rmtree(WORKTREE, ignore_errors=True)


def build_worktree() -> None:
    _discard_worktree()
    git("worktree", "add", "--detach", str(WORKTREE), "HEAD")
    for rel in sorted({STANDIN, TEST_FILE} | set(_overlay_paths())):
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
        timeout=900,
    )
    failed = [
        line.split("::")[-1].split(" ")[0].strip() for line in proc.stdout.splitlines() if line.startswith("FAILED ")
    ]
    # An injected ERROR (a collection or fixture failure) is still the control
    # noticing, never a survival: a `FAILED`-only parser inverts the verdict (MC-17).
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
        originals = {rel: (WORKTREE / rel).read_text() for rel in {STANDIN, TEST_FILE}}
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
            "harness": "audit-2026-10/inject_redis_standin_defects.py",
            "suite": TEST_FILE,
            "at": datetime.now(UTC).isoformat(),
            "worktree": str(WORKTREE),
            "injected": len(INJECTIONS),
            "survived": survived,
            "bad": len(survived),
            "verdict": "PASS" if not survived else "FAIL",
            "injections": results,
        }
        evidence = ROOT / "audit-2026-10" / "design" / "redis-standin-injected-defects.json"
        evidence.write_text(json.dumps(payload, indent=2) + "\n")
        print(f"\ninjected {len(INJECTIONS)} defects, survived {len(survived)}, bad: {len(survived)}")
        print(f"evidence: {evidence.relative_to(ROOT)}")
        return 1 if survived else 0
    finally:
        if not args.keep:
            _discard_worktree()


if __name__ == "__main__":
    sys.exit(main())
