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
import re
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

#: Paths never overlaid from the working tree: build output, dependencies and
#: logs are large, are not read by the measurement, and would make the overlay
#: slower than the run it exists to isolate.
SKIP_PARTS = {".venv", "node_modules", "__pycache__", "static", "dist", "build", "logs", ".git"}

AUTH_RULE = '(r"^/api/(v\\d+/)?auth/(login|logout|register|refresh|password|verify|token)"'
AUTH_RULE_BROAD = '(r"^/api/(v\\d+/)?auth/(login|logout|register|refresh|2fa/|password|verify|token)"'

# (label, file, old, new, [expected failing tests])
INJECTIONS: list[tuple[str, str, str, str, list[str]]] = [
    (
        "a comment is counted as a call site",
        "audit-2026-10/write_route_reachability.py",
        "            if CALL_TOKENS.search(window):\n"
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
        # Found while measuring F-84: without the boundary, a call to a longer
        # path satisfies the shorter route inside it, and the instrument
        # overstates coverage. The control named below was written for it.
        "a call to a longer path counts as a call to its prefix",
        "audit-2026-10/write_route_reachability.py",
        '    return re.compile("".join(parts) + _PATH_BOUNDARY)',
        '    return re.compile("".join(parts))',
        ["test_a_call_to_a_longer_path_is_not_a_call_to_its_prefix"],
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
        'RE:^  "unreferenced_anywhere": \\d+,$',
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


def _overlay_paths() -> list[str]:
    """Every file the working tree has and HEAD does not (or has differently).

    The measurement reads the *working tree* — the tool, the artifact and every
    front-end source. A worktree of HEAD alone therefore measures a different
    tree than the one the artifact describes, which the baseline run correctly
    refuses (`test_the_committed_artifact_matches_a_live_run` went red the first
    time a front-end page was added under an uncommitted change). So the overlay
    is derived from git rather than from a hand-kept list that goes stale the
    moment a new file joins the measurement.
    """
    out = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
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


def _locate(source: str, old: str, new: str) -> tuple[int, str]:
    """Apply one edit; return (how many anchors matched, the mutated text).

    An anchor may be a literal, or `RE:<pattern>` for an edit whose subject
    changes as the repository does. The one such edit here flips a *count* in the
    committed artifact: pinned literally to `181`, it went ANCHOR MISS the first
    time the count moved to 177 — correctly reported rather than silently
    passing, but the harness then proved nothing about that injection. A count
    anchor is stale by design, so it is expressed as a pattern.
    """
    if old.startswith("RE:"):
        pattern = re.compile(old[3:], re.MULTILINE)
        mutated, hits = pattern.subn(new, source, count=1)
        return hits, mutated if hits else source
    hits = source.count(old)
    return hits, source.replace(old, new, 1) if hits == 1 else source


def build_worktree() -> None:
    if WORKTREE.exists():
        git("worktree", "remove", "--force", str(WORKTREE))
    git("worktree", "add", "--detach", str(WORKTREE), "HEAD")
    for rel in sorted(set(NEW_FILES) | set(_overlay_paths())):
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
            hits, mutated = _locate(source, old, new)
            if hits != 1:
                print(f"[{index:2}] ANCHOR MISS ({hits}x)  {label}")
                survived.append(label)
                results.append({"label": label, "expected": expected, "result": "ANCHOR MISS"})
                continue
            path.write_text(mutated)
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
