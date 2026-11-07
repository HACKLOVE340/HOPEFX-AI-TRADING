#!/usr/bin/env python3
"""Deliberate-defect control for the engine's brain-counter reads (F-83).

  python audit-2026-10/inject_f83_defects.py [--keep]

The repair claims two things: a brain the engine cannot count is read as
*absent* rather than crashing, and it is reported as unmeasured rather than as a
zero. Each entry below breaks one half and names the control that must notice —
including the original defect verbatim, which is what makes this a control
rather than a restatement of the fix.

Mutations are applied to a throwaway ``git worktree``; the working tree is never
touched, and an interrupted run cannot leave a defective engine behind.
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
WORKTREE = Path(tempfile.gettempdir()) / "f83-injection-worktree"
TEST_FILE = "tests/unit/test_the_engine_reports_a_brain_it_cannot_count.py"
ENGINE = "hopefx_engine.py"
NEW_FILES = [ENGINE, TEST_FILE]

GUARD = """        brain = getattr(self, "_brain", None)
        if brain is None:
            return {}
        stats = getattr(brain, "stats", None)
        return stats if isinstance(stats, dict) else {}"""

COUNTER = """        value = self._brain_stats().get(name)
        return value if isinstance(value, int) and not isinstance(value, bool) else None"""

STOP_LINE = """        _signals = self._brain_counter("signal_count")
        logger.info(
            "HOPEFX Engine stopped — bars=%d signals=%s",
            self._bar_count,
            _signals if _signals is not None else "not measured (the injected brain exposes no signal counter)",
        )"""

# (label, [(file, old, new), ...], [expected failing tests])
INJECTIONS: list[tuple[str, list[tuple[str, str, str]], list[str]]] = [
    (
        "the original defect: the brain's counters are read unguarded",
        [(ENGINE, GUARD, "        return self._brain.stats")],
        [
            "test_a_brain_without_counters_reads_as_absent_not_zero",
            "test_the_status_snapshot_survives_a_brain_without_stats",
            "test_no_brain_at_all_is_not_an_error",
        ],
    ),
    (
        "absence is turned back into a zero",
        [(ENGINE, COUNTER, "        return self._brain_stats().get(name, 0)")],
        [
            "test_a_brain_without_counters_reads_as_absent_not_zero",
            "test_a_missing_key_is_absence_and_a_boolean_is_not_a_count",
            "test_no_brain_at_all_is_not_an_error",
        ],
    ),
    (
        "a boolean is reported as a count",
        [
            (
                ENGINE,
                "        return value if isinstance(value, int) and not isinstance(value, bool) else None",
                "        return value if isinstance(value, int) else None",
            )
        ],
        ["test_a_missing_key_is_absence_and_a_boolean_is_not_a_count"],
    ),
    (
        "the stop line goes back to printing an invented zero",
        [
            (
                ENGINE,
                STOP_LINE,
                '        logger.info("HOPEFX Engine stopped — bars=%d signals=%d", self._bar_count, 0)',
            )
        ],
        [
            "test_stopping_a_brain_that_cannot_be_counted_says_so_instead_of_raising",
            "test_stopping_reports_the_count_when_the_brain_has_one",
        ],
    ),
]


def git(*args: str) -> None:
    subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True)


def build_worktree() -> None:
    if WORKTREE.exists():
        git("worktree", "remove", "--force", str(WORKTREE))
    git("worktree", "prune")
    git("worktree", "add", "--detach", str(WORKTREE), "HEAD")
    for rel in NEW_FILES:
        target = WORKTREE / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, target)
    # The worktree has no `.env` (git-ignored), and the app's dev bootstrap reacts
    # to that by running `npm install && npm run build` inside the test process.
    env = ROOT / ".env"
    if env.exists():
        shutil.copy2(env, WORKTREE / ".env")
    stub = WORKTREE / "static" / "index.html"
    if not stub.exists():
        stub.parent.mkdir(parents=True, exist_ok=True)
        stub.write_text("<!doctype html><title>worktree stub</title>\n", encoding="utf-8")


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

            for rel in {rel for rel, _old, _new in edits}:
                (WORKTREE / rel).write_text(originals[rel])

        payload = {
            "harness": "audit-2026-10/inject_f83_defects.py",
            "suite": TEST_FILE,
            "at": datetime.now(UTC).isoformat(),
            "worktree": str(WORKTREE),
            "injected": len(INJECTIONS),
            "survived": survived,
            "bad": len(survived),
            "verdict": "PASS" if not survived else "FAIL",
            "injections": results,
        }
        evidence = ROOT / "audit-2026-10" / "design" / "f83-injected-defects.json"
        evidence.write_text(json.dumps(payload, indent=2))
        print(f"\ninjected {len(INJECTIONS)} defects, survived {len(survived)}, bad: {len(survived)}")
        print(f"evidence: {evidence.relative_to(ROOT)}")
        return 1 if survived else 0
    finally:
        if not args.keep:
            git("worktree", "remove", "--force", str(WORKTREE))


if __name__ == "__main__":
    sys.exit(main())
