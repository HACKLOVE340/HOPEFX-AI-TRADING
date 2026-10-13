#!/usr/bin/env python3
"""Deliberate-defect control for F-33's repair (readiness must follow the auth store).

  python audit-2026-10/inject_f33_defects.py [--keep]

The repair makes three claims, and each one is cheap to fake:

  * readiness carries the revocation store's state as a **critical** component;
  * the store's own probe answers from a live round trip, honestly;
  * the 503 a refused client receives names the dependency, from one message.

A test suite for claims like these passes trivially if it only ever patches the
top of the stack, so each entry below breaks one layer of it and names the
control that must notice — including the two that matter most: the component
quietly becoming non-critical, and the check **failing open** (a token whose
revocation status is unknown being accepted).

Mutations are applied to a throwaway ``git worktree``; the working tree is never
touched, and an interrupted run cannot leave a defective repair behind.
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
WORKTREE = Path(tempfile.gettempdir()) / "f33-injection-worktree"
TEST_FILE = "tests/unit/test_readiness_follows_the_auth_store.py"

SERVICE = "auth/service.py"
HEALTH = "api/health.py"
BEARER = "api/auth.py"

# These files are uncommitted when the harness runs, so the worktree (a checkout
# of HEAD) gets the working-tree versions copied in before the baseline run.
NEW_FILES = [SERVICE, HEALTH, BEARER, TEST_FILE]

COMPONENT_BLOCK = """    return ComponentStatus(
        name="token_revocation",
        status="healthy" if ok else "down",
        critical=True,"""

GATHER = """    results = await asyncio.gather(
        _check_redis(),
        _check_token_revocation(),
        _check_database(),"""

GATHER_WITHOUT = """    results = await asyncio.gather(
        _check_redis(),
        _check_database(),"""

NAMES = """    names = [
        "redis",
        "token_revocation",
        "database","""

NAMES_WITHOUT = """    names = [
        "redis",
        "database","""

STATUS_BODY = """        try:
            self._redis.exists(f"revoked:{uuid.uuid4().hex}")
        except Exception as exc:
            return False, f"token revocation store connected but not answering: {exc}"
        return True, "store reachable\""""

BEARER_DENY = """            except TokenRevocationUnavailable as exc:
                logger.error("Token revocation status unavailable; rejecting request: %s", exc)
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=AUTH_STORE_UNAVAILABLE_DETAIL,
                ) from exc"""

BEARER_FAIL_OPEN = """            except TokenRevocationUnavailable as exc:
                # INJECTED: fail open — accept a token whose revocation status is
                # unknown. This is the one defect here that is a security hole,
                # not a usability one.
                logger.error("Token revocation status unavailable; accepting anyway: %s", exc)"""

# (label, [(file, old, new), ...], [expected failing tests])
INJECTIONS: list[tuple[str, list[tuple[str, str, str]], list[str]]] = [
    (
        "the readiness component stops being critical",
        [(HEALTH, COMPONENT_BLOCK, COMPONENT_BLOCK.replace("critical=True,", "critical=False,"))],
        [
            "test_readiness_goes_503_when_the_revocation_store_cannot_answer",
            "test_the_component_is_critical_even_in_development",
            "test_the_denied_state_and_the_readiness_state_are_the_same_state",
        ],
    ),
    (
        "the component is dropped from the readiness gather",
        [
            (HEALTH, GATHER, GATHER_WITHOUT),
            (HEALTH, NAMES, NAMES_WITHOUT),
        ],
        [
            "test_readiness_goes_503_when_the_revocation_store_cannot_answer",
            "test_readiness_reports_the_component_healthy_when_the_store_answers",
            "test_the_component_is_critical_even_in_development",
        ],
    ),
    (
        "the probe reports reachable without asking the store",
        [(SERVICE, STATUS_BODY, '        return True, "store reachable"')],
        [
            "test_status_reports_false_when_the_client_is_connected_but_not_answering",
            "test_status_reports_true_when_the_store_answers",
        ],
    ),
    (
        "the probe stops naming the consequence",
        [
            (
                SERVICE,
                '                "token revocation store unreachable — authenticated requests are "\n'
                '                "refused while revocation status is unknown"',
                '                "store unavailable"',
            )
        ],
        ["test_status_reports_false_when_the_store_cannot_be_reached"],
    ),
    (
        "the delegation answers from a constant",
        [(SERVICE, "    return _blacklist.status()\n", '    return (True, "store reachable")\n')],
        ["test_the_readiness_probe_delegates_to_the_live_blacklist"],
    ),
    (
        "the 503 stops naming the dependency",
        [
            (
                BEARER,
                "                    detail=AUTH_STORE_UNAVAILABLE_DETAIL,",
                '                    detail="Authentication service temporarily unavailable",',
            )
        ],
        ["test_the_503_a_client_receives_names_the_dependency"],
    ),
    (
        "the revocation check fails open",
        [(BEARER, BEARER_DENY, BEARER_FAIL_OPEN)],
        ["test_the_503_a_client_receives_names_the_dependency"],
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
    worktree took 125 s for 10 tests where the same suite takes 5 s in the main
    tree. A test run must not start a build.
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
    for rel in NEW_FILES:
        target = WORKTREE / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, target)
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
            "harness": "audit-2026-10/inject_f33_defects.py",
            "suite": TEST_FILE,
            "at": datetime.now(UTC).isoformat(),
            "worktree": str(WORKTREE),
            "injected": len(INJECTIONS),
            "survived": survived,
            "bad": len(survived),
            "verdict": "PASS" if not survived else "FAIL",
            "injections": results,
        }
        evidence = ROOT / "audit-2026-10" / "design" / "f33-injected-defects.json"
        evidence.write_text(json.dumps(payload, indent=2))
        print(f"\ninjected {len(INJECTIONS)} defects, survived {len(survived)}, bad: {len(survived)}")
        print(f"evidence: {evidence.relative_to(ROOT)}")
        return 1 if survived else 0
    finally:
        if not args.keep:
            git("worktree", "remove", "--force", str(WORKTREE))


if __name__ == "__main__":
    sys.exit(main())
