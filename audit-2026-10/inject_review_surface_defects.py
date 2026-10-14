#!/usr/bin/env python3
"""Deliberate-defect control for the in-app review surfaces.

  python audit-2026-10/inject_review_surface_defects.py [--keep]

The review surface makes a claim that is easy to fake: *"every number here is read
from the artifact it describes, and every link goes to a real file."* A claim like
that passes its own tests trivially if the tests only ever look at the happy path,
so each entry below breaks one property of the surface and names the control that
must notice:

  * the traversal guard, proven by an encoded climb out of the directory;
  * the numbers, proven by editing a copy of the register and watching them follow;
  * a link that no longer resolves;
  * the policy the review documents carry, and the application policy they must
    NOT change;
  * a prototype document that exists on disk and is not offered;
  * captured frames that are described but not served;
  * evidence JSON that cannot be parsed;
  * and the ordering trap this repository has been bitten by twice — the review
    routes mounted *after* the SPA catch-all, which returns 200 with the app shell
    and looks, from the outside, exactly like a working page.

Mutations are applied to a throwaway ``git worktree`` of HEAD; the working tree is
never touched, and an interrupted run cannot leave a defective page behind.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENV_PYTHON = ROOT / ".venv" / "bin" / "python"
WORKTREE = Path(tempfile.gettempdir()) / "review-surface-injection-worktree"
TEST_FILE = "tests/unit/test_review_surfaces_are_served_in_the_app.py"

SURFACES = "core/review_surfaces.py"
PAGES = "core/page_routes.py"
MIDDLEWARE = "core/middleware.py"

NEW_FILES = [SURFACES, PAGES, MIDDLEWARE, TEST_FILE]

# The page's own guard is a frontend control, so its injection round has to run
# vitest — a backend-only harness cannot prove a React page survives a shape it
# did not expect, and that defect (the register replaced by an error boundary) is
# exactly what this file now guards against.
PAGE_TSX = "frontend/src/pages/AuditProgress.tsx"
PAGE_TEST = "frontend/src/test/audit_progress_shows_the_artifacts.test.tsx"
FRONTEND_FILES = [PAGE_TSX, PAGE_TEST]
FRONTEND_TEST_NAME = "survives a run whose verdict arrives as an object"

EARLY_MOUNT = """    try:
        from core.review_surfaces import mount as _mount_review_surfaces

        _mount_review_surfaces(app, _root)
    except Exception:  # pragma: no cover — a review page must not stop the app booting
        logger.exception("the audit review surfaces could not be mounted; the application continues")
"""

SPA_MOUNT = """        app.mount(
            "/",
            _CachingStaticFiles(directory=str(_frontend_dist), html=True),
            name="frontend_spa",
        )"""

LATE_MOUNT = (
    SPA_MOUNT
    + """

        # INJECTED: mounted after the catch-all, where nothing can reach it.
        try:
            from core.review_surfaces import mount as _late_mount

            _late_mount(app, _root)
        except Exception:  # pragma: no cover
            logger.exception("late mount failed")
"""
)

# (label, [(file, old, new), ...], [expected failing tests])
INJECTIONS: list[tuple[str, list[tuple[str, str, str]], list[str]]] = [
    (
        "the path allowlist accepts a dot segment",
        [
            (
                SURFACES,
                "    if not segments or len(segments) > 6 or not all(_SEGMENT_RE.fullmatch(seg) for seg in segments):",
                "    if not segments:",
            ),
        ],
        [
            "test_a_dot_segment_is_refused_even_when_it_resolves_inside",
            "test_a_traversal_out_of_the_review_directories_is_refused",
        ],
    ),
    (
        # The WP-12 prototype directory was deleted by a later commit of this audit
        # ("absorbed"), which orphaned every evidence artifact naming it and made
        # its traversal round un-runnable. Nothing failed at the time; this is the
        # control that would have.
        "an evidence artifact is left naming a file that has been deleted",
        [
            (
                "docs/audit/prototypes/WP-12-alert-to-incident",
                "DELETE",
                "",
            ),
        ],
        ["test_every_path_an_evidence_artifact_names_still_exists"],
    ),
    (
        "the register's rows are answered from a constant instead of the file",
        [
            (
                SURFACES,
                "    register = root / REGISTER_FILE\n    if not register.exists():\n        return []",
                "    return [\n"
                '        {"rank": "1", "id": "F-1", "title": "t", "status": "confirmed", "summary": "s"}\n'
                "    ] * 29\n"
                "    register = root / REGISTER_FILE\n"
                "    if not register.exists():\n"
                "        return []",
            ),
        ],
        ["test_the_numbers_follow_the_artifact"],
    ),
    (
        "a verdict the file states as a mapping is passed through unnormalised",
        [
            # Both readers, with an anchor that is unique to each: the same line
            # appears in `_harnesses` and in `_runs`, and normalising only one of
            # them would leave the other reaching a renderer — the defect stayed
            # reachable through whichever call site was missed.
            (
                SURFACES,
                '                "bad": payload.get("bad"),\n'
                '                "verdict": _verdict_text(payload.get("verdict")),',
                '                "bad": payload.get("bad"),\n'
                '                "verdict": payload.get("verdict"),',
            ),
            (
                SURFACES,
                '            "verdict": _verdict_text(payload.get("verdict")),\n'
                '            "verdict_state": _verdict_state(payload.get("verdict")),\n'
                '            "injected": payload.get("injected"),',
                '            "verdict": payload.get("verdict"),\n'
                '            "verdict_state": _verdict_state(payload.get("verdict")),\n'
                '            "injected": payload.get("injected"),',
            ),
        ],
        [
            "test_no_value_the_page_renders_is_a_mapping",
            "test_a_verdict_stated_as_a_mapping_is_served_as_readable_text",
        ],
    ),
    (
        "a verdict that states no check is called a pass",
        [
            (
                SURFACES,
                '    leaves = _boolean_leaves(value)\n    if not leaves:\n        return "unstated"',
                '    leaves = _boolean_leaves(value)\n    if not leaves:\n        return "pass"',
            ),
        ],
        ["test_an_unstated_verdict_is_never_a_pass"],
    ),
    (
        "the review policy leaks onto every other path",
        [
            (
                MIDDLEWARE,
                'if header == "Content-Security-Policy" and path.startswith("/review/"):',
                'if header == "Content-Security-Policy" and path.startswith("/"):',
            ),
        ],
        ["test_the_review_pages_bring_their_own_policy"],
    ),
    (
        "a surface link is built from the file name and no longer resolves",
        [
            (
                SURFACES,
                '                "href": f"/review/surface/{path.relative_to(directory).as_posix()}",',
                '                "href": f"/review/surface/{path.name}",',
            ),
        ],
        ["test_every_link_the_page_renders_resolves"],
    ),
    (
        "the review routes are mounted after the SPA catch-all",
        [
            (PAGES, EARLY_MOUNT, "    # INJECTED: the early mount is gone.\n"),
            (PAGES, SPA_MOUNT, LATE_MOUNT),
        ],
        ["test_the_progress_page_is_served_by_the_assembled_app"],
    ),
    (
        "prototype documents in a subdirectory are not offered",
        [
            (
                SURFACES,
                '    for path in sorted(directory.rglob("*.html")):',
                '    for path in sorted(directory.glob("*.html")):',
            ),
        ],
        ["test_every_prototype_document_on_disk_is_offered"],
    ),
    (
        "the captured frames are not offered at all",
        [
            (
                SURFACES,
                'for path in sorted(directory.glob("*.png"))',
                'for path in sorted(directory.glob("*.jpg"))',
            )
        ],
        ["test_the_captured_frames_are_offered_as_images"],
    ),
    (
        "an evidence file is served truncated, so the raw link cannot be parsed",
        [
            (
                SURFACES,
                '                pretty = json.dumps(json.loads(file.read_text(encoding="utf-8")), indent=2)',
                '                pretty = file.read_text(encoding="utf-8")[:200]',
            ),
        ],
        ["test_the_evidence_json_is_served_parsable"],
    ),
    (
        # The removed heuristic, restored verbatim from b7cbac5^: a run of a
        # defective copy whose *file name* says "injected" was labelled a control
        # and its failures explained away as the control working. A name is not
        # evidence; a failing traversal must not be softened by what it is called.
        "a file name, not a stated accounting, decides that a run was a control",
        [
            (
                SURFACES,
                '''            row["kind"] = "browser traversal (defective copy, accounting unstated)"
            row["verdict_state"] = "unstated"''',
                '''            row["kind"] = "browser traversal (defective copy)"
            row["verdict"] = f"{row['verdict']} — on a deliberately defective copy; the failures are the control working"
            row["verdict_state"] = "control"''',
            ),
        ],
        ["test_only_a_stated_accounting_makes_a_run_a_control"],
    ),
]


def git(*args: str) -> None:
    subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True)


def _make_worktree_runnable() -> None:
    """Give the worktree the two ignored things the app's dev bootstrap reacts to.

    A fresh worktree has no `.env` and no `static/index.html` — both are
    git-ignored — and `app.py` reacts to each: the import-time dev bootstrap runs
    `bootstrap_dev.bootstrap()`, whose `build_frontend()` runs
    `npm install && npm run build` **inside the pytest process**, and the lifespan
    starts the same build again in a background thread. A harness that leaves that
    in place measures npm, not the suite: the first baseline run in a fresh
    worktree took 125 s for 10 tests and then hung at `TestClient` teardown, where
    the same suite takes 5 s in the main tree. The subprocess is what hangs —
    a test run must not start one.
    """
    env = ROOT / ".env"
    if env.exists():
        shutil.copy2(env, WORKTREE / ".env")
    stub = WORKTREE / "static" / "index.html"
    if not stub.exists():
        stub.parent.mkdir(parents=True, exist_ok=True)
        stub.write_text("<!doctype html><title>worktree stub</title>\n", encoding="utf-8")

def build_worktree() -> None:
    if WORKTREE.exists():
        git("worktree", "remove", "--force", str(WORKTREE))
    # `prune` first: a run that was killed (or a worktree removed by hand) leaves a
    # registration behind, and `worktree add` then refuses with exit 128 — the
    # harness would report "baseline not green" for a reason that has nothing to do
    # with the suite.
    git("worktree", "prune")
    git("worktree", "add", "--detach", str(WORKTREE), "HEAD")
    for rel in NEW_FILES + FRONTEND_FILES:
        target = WORKTREE / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, target)
    # vitest needs the installed dependencies; linking them keeps the worktree
    # disposable and avoids a second `npm ci` per run.
    modules = WORKTREE / "frontend" / "node_modules"
    source = ROOT / "frontend" / "node_modules"
    if source.is_dir() and not modules.exists():
        modules.symlink_to(source)
    _make_worktree_runnable()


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


def run_vitest() -> tuple[int, list[str], str]:
    """Run the page's own control file, reporting which tests fail *by name*.

    The exit code alone cannot say whether the injected defect was caught by the
    control written for it or by some unrelated breakage, and grepping the human
    output is ambiguous — vitest prints a passing test's name too. So the machine
    report is what is read: a test counts as failed only when the JSON says so.
    """
    report = Path(tempfile.gettempdir()) / "review-surface-vitest.json"
    if report.exists():
        report.unlink()
    proc = subprocess.run(
        [
            "npx",
            "vitest",
            "run",
            "src/test/audit_progress_shows_the_artifacts.test.tsx",
            "--reporter=default",
            "--reporter=json",
            f"--outputFile={report}",
        ],
        cwd=WORKTREE / "frontend",
        capture_output=True,
        text=True,
        check=False,
        timeout=900,
        env={**os.environ, "CI": "true"},
    )
    failed: list[str] = []
    try:
        payload = json.loads(report.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        payload = {}
    for file_result in payload.get("testResults", []) or []:
        for case in file_result.get("assertionResults", []) or []:
            if case.get("status") == "failed":
                failed.append(str(case.get("title", "")))
    return proc.returncode, failed, proc.stdout + proc.stderr


FRONTEND_INJECTIONS: list[tuple[str, str, str]] = [
    (
        "the page's guard is removed, so an object verdict reaches React",
        """  const raw =
    typeof text === 'string'
      ? text
      : text === null || text === undefined
        ? ''
        : typeof text === 'object'
          ? JSON.stringify(text)
          : String(text);
  return raw.replace(/\\*\\*/g, '').replace(/`/g, '');""",
        "  return String(text).replace(/\\*\\*/g, '').replace(/`/g, '');",
    ),
]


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
                if old == "DELETE":
                    # Whole-file deletion, because that is exactly how the WP-12
                    # prototype was orphaned: a commit removed the directory and
                    # every artifact naming it kept pointing at nothing.
                    if not path.exists():
                        print(f"[{index:2}] DELETE MISS (already gone)  {label}  [{rel}]")
                        survived.append(label)
                        results.append({"label": label, "expected": expected, "result": "DELETE MISS"})
                        applied = False
                        break
                    if path.is_dir():
                        shutil.rmtree(path)
                    else:
                        path.unlink()
                    continue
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
                if rel in originals:
                    (WORKTREE / rel).write_text(originals[rel])
                    continue
                source = ROOT / rel
                target = WORKTREE / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                if source.is_dir():
                    shutil.copytree(source, target, dirs_exist_ok=True)
                else:
                    shutil.copy2(source, target)

        # ── The page's own guard, which only vitest can prove ──────────────
        frontend_results = []
        originals_tsx = {rel: (WORKTREE / rel).read_text() for rel in FRONTEND_FILES}
        for label, old_src, new_src in FRONTEND_INJECTIONS:
            path = WORKTREE / PAGE_TSX
            source = path.read_text()
            if source.count(old_src) != 1:
                print(f"[FE ] ANCHOR MISS ({source.count(old_src)}x)  {label}")
                survived.append(label)
                frontend_results.append({"label": label, "result": "ANCHOR MISS"})
                continue
            path.write_text(source.replace(old_src, new_src, 1))
            code, failed_frontend, _output = run_vitest()
            caught = any(FRONTEND_TEST_NAME in name for name in failed_frontend)
            frontend_results.append(
                {
                    "label": label,
                    "result": "CAUGHT" if caught else "SURVIVED",
                    "expected": FRONTEND_TEST_NAME,
                    "failed_tests": failed_frontend,
                    "exit_code": code,
                }
            )
            print(f"[FE ] {'CAUGHT' if caught else 'SURVIVED':7}  {label}")
            if not caught:
                survived.append(label)
            for rel, content in originals_tsx.items():
                (WORKTREE / rel).write_text(content)

        payload = {
            "harness": "audit-2026-10/inject_review_surface_defects.py",
            "frontend_injections": frontend_results,
            "suite": TEST_FILE,
            "at": datetime.now(UTC).isoformat(),
            "worktree": str(WORKTREE),
            "injected": len(INJECTIONS) + len(FRONTEND_INJECTIONS),
            "survived": survived,
            "bad": len(survived),
            "verdict": "PASS" if not survived else "FAIL",
            "injections": results,
        }
        evidence = ROOT / "audit-2026-10" / "design" / "review-surface-injected-defects.json"
        evidence.write_text(json.dumps(payload, indent=2))
        print(
            f"\ninjected {len(INJECTIONS) + len(FRONTEND_INJECTIONS)} defects "
            f"({len(INJECTIONS)} backend, {len(FRONTEND_INJECTIONS)} frontend), "
            f"survived {len(survived)}, bad: {len(survived)}"
        )
        print(f"evidence: {evidence.relative_to(ROOT)}")
        return 1 if survived else 0
    finally:
        if not args.keep:
            git("worktree", "remove", "--force", str(WORKTREE))


if __name__ == "__main__":
    sys.exit(main())
