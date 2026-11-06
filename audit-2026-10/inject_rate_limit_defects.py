#!/usr/bin/env python3
"""Deliberate-defect control for the rate-limit exemption (static assets are not work).

  python audit-2026-10/inject_rate_limit_defects.py [--keep]

The repair claims: a caller's 120-per-minute budget is spent on routes that do
work, and a file served from disk does not spend it — without the limiter
stopping to count anything at all. Each entry below breaks one half of that and
names the control that must notice, including the two that would otherwise go
unnoticed:

  * the exemption widened to "every path" (the limiter becomes decoration);
  * the limiter's refusal removed (every control that only checks a 200 passes).

Mutations are applied to a throwaway ``git worktree``; the working tree is never
touched, and an interrupted run cannot leave a defective limiter behind.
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
WORKTREE = Path(tempfile.gettempdir()) / "rate-limit-injection-worktree"
TEST_FILE = "tests/unit/test_the_rate_limit_meters_work_not_bytes.py"
MIDDLEWARE = "core/middleware.py"
NEW_FILES = [MIDDLEWARE, TEST_FILE]

EXEMPT_BRANCH = """        if (
            request.method == "OPTIONS"
            or path.startswith(_RL_EXEMPT_PREFIXES)
            or _is_static_asset(path)
        ):"""

REFUSAL = """        if not allowed:
            logger.info("Default rate limit exceeded: %s %s", request.method, path)
            return JSONResponse(
                status_code=429,
                content={"detail": f"Rate limit exceeded ({self._rate_str})"},
                headers={"Retry-After": str(self._window)},
            )"""

# (label, [(file, old, new), ...], [expected failing tests])
INJECTIONS: list[tuple[str, list[tuple[str, str, str]], list[str]]] = [
    (
        "the exemption is removed entirely",
        [(MIDDLEWARE, "            or _is_static_asset(path)\n", "")],
        [
            "test_a_static_asset_is_not_metered",
            "test_an_asset_shaped_path_inside_the_api_stays_metered",
        ],
    ),
    (
        "the exemption swallows every path",
        [(MIDDLEWARE, "    if path.startswith(\"/api/\") or path.startswith(\"/ws\"):\n        return False\n", "")],
        [
            "test_an_asset_shaped_path_inside_the_api_stays_metered",
            "test_a_document_route_is_still_metered",
            "test_the_rule_is_conservative_about_unknown_suffixes",
        ],
    ),
    (
        "the limiter stops refusing, so nothing is ever metered",
        [(MIDDLEWARE, REFUSAL, "        if False:\n            pass")],
        [
            "test_the_allowance_is_actually_spent",
            "test_an_asset_shaped_path_inside_the_api_stays_metered",
            "test_a_document_route_is_still_metered",
        ],
    ),
    (
        "the static rule becomes case-sensitive and misses real builds",
        [(MIDDLEWARE, "    lowered = path.lower()\n", "    lowered = path\n")],
        ["test_the_rule_is_conservative_about_unknown_suffixes"],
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
            "harness": "audit-2026-10/inject_rate_limit_defects.py",
            "suite": TEST_FILE,
            "at": datetime.now(UTC).isoformat(),
            "worktree": str(WORKTREE),
            "injected": len(INJECTIONS),
            "survived": survived,
            "bad": len(survived),
            "verdict": "PASS" if not survived else "FAIL",
            "injections": results,
        }
        evidence = ROOT / "audit-2026-10" / "design" / "rate-limit-injected-defects.json"
        evidence.write_text(json.dumps(payload, indent=2))
        print(f"\ninjected {len(INJECTIONS)} defects, survived {len(survived)}, bad: {len(survived)}")
        print(f"evidence: {evidence.relative_to(ROOT)}")
        return 1 if survived else 0
    finally:
        if not args.keep:
            git("worktree", "remove", "--force", str(WORKTREE))


if __name__ == "__main__":
    sys.exit(main())
