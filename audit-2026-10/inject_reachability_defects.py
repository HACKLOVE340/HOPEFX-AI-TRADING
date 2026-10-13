#!/usr/bin/env python3
"""Deliberate-defect control for the write-route reachability measurement.

  python audit-2026-10/inject_reachability_defects.py [--keep]

The measurement answers a question the audit had only ever asserted a number for:
which mutating routes can a screen reach. A measurement that has never been shown
able to go wrong is a number, not a measurement — so each entry below weakens one
property of it and names the control that must notice.

Mutations are applied to a throwaway ``git worktree`` of HEAD; the working tree is
never touched, and an interrupted run cannot leave a defective tool behind.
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
WORKTREE = Path(tempfile.gettempdir()) / "reachability-injection-worktree"
TEST_FILE = "tests/unit/test_write_route_reachability_is_measured.py"
NEW_FILES = [
    "audit-2026-10/write_route_reachability.py",
    "audit-2026-10/source/write-route-reachability.json",
    TEST_FILE,
]

AUTH_RULE = '(r"^/api/(v\\d+/)?auth/(login|logout|register|refresh|password|verify|token)"'
AUTH_RULE_BROAD = '(r"^/api/(v\\d+/)?auth/(login|logout|register|refresh|2fa/|password|verify|token)"'

# (label, file, old, new, [expected failing tests])
INJECTIONS: list[tuple[str, str, str, str, list[str]]] = [
    (
        "a comment is counted as a call site",
        "audit-2026-10/write_route_reachability.py",
        '            if CALL_TOKENS.search(window):\n'
        '                return location, "call"\n'
        "            if first_mention is None:\n"
        '                first_mention = (location, "mention")',
        '            return location, "call"',
        [
            "test_it_can_find_a_call_site_and_can_say_no",
            "test_a_comment_is_not_a_call_site",
            "test_the_live_scan_reports_mentions_at_all",
        ],
    ),
    (
        "the matcher matches every path it is given",
        "audit-2026-10/write_route_reachability.py",
        "    suffix = route_suffix(path)",
        '    return re.compile(r"/")\n    suffix = route_suffix(path)',
        ["test_it_can_find_a_call_site_and_can_say_no"],
    ),
    (
        "a broad auth rule swallows the 2FA enrolment gap again",
        "audit-2026-10/write_route_reachability.py",
        AUTH_RULE,
        AUTH_RULE_BROAD,
        ["test_the_rules_do_not_swallow_the_two_factor_enrolment_gap"],
    ),
    (
        "an unreferenced route is dropped from every bucket",
        "audit-2026-10/write_route_reachability.py",
        "        else:\n            unreferenced.append(row)",
        "        else:\n            pass",
        ["test_the_buckets_account_for_every_route"],
    ),
    (
        "a route is classified headless with no stated reason",
        "audit-2026-10/write_route_reachability.py",
        '            headless.append({**row, "rule": rule})',
        '            headless.append({**row, "rule": ""})',
        ["test_headless_routes_are_named_with_their_reason"],
    ),
    (
        "the committed artifact disagrees with a live run",
        "audit-2026-10/source/write-route-reachability.json",
        '  "unreferenced_anywhere": 181,',
        '  "unreferenced_anywhere": 155,',
        ["test_the_committed_artifact_matches_a_live_run"],
    ),
    (
        "the scan stops reading the front-end tree",
        "audit-2026-10/write_route_reachability.py",
        '    return [\n        path\n        for path in sorted(FRONTEND_SRC.rglob("*"))',
        '    return []\n    return [\n        path\n        for path in sorted(FRONTEND_SRC.rglob("*"))',
        [
            "test_the_measurement_reads_the_app_and_the_front_end_tree",
            "test_it_can_find_a_call_site_and_can_say_no",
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
    failed = [
        line.split("::")[-1].split(" ")[0].strip() for line in proc.stdout.splitlines() if line.startswith("FAILED ")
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
            "harness": "audit-2026-10/inject_reachability_defects.py",
            "suite": TEST_FILE,
            "at": datetime.now(UTC).isoformat(),
            "worktree": str(WORKTREE),
            "injected": len(INJECTIONS),
            "survived": survived,
            "bad": len(survived),
            "verdict": "PASS" if not survived else "FAIL",
            "injections": results,
        }
        evidence = ROOT / "audit-2026-10" / "design" / "reachability-injected-defects.json"
        evidence.write_text(json.dumps(payload, indent=2))
        print(f"\ninjected {len(INJECTIONS)} defects, survived {len(survived)}, bad: {len(survived)}")
        print(f"evidence: {evidence.relative_to(ROOT)}")
        return 1 if survived else 0
    finally:
        if not args.keep:
            git("worktree", "remove", "--force", str(WORKTREE))


if __name__ == "__main__":
    sys.exit(main())
