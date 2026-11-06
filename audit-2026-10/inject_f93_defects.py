#!/usr/bin/env python3
"""Deliberate-defect control for F-93 — an advanced order that nothing holds.

  python audit-2026-10/inject_f93_defects.py [--keep]

The repair makes three claims, and each one has an injection named after it:

  * a submission into a manager that nothing monitors is **refused by name**,
    never filed as protection that does not exist;
  * the refusal reaches the operator as a **409 with the reason**, not a 500 and
    not a success;
  * when a native submission was attempted and the broker refused it, the
    broker's own words are **recorded on the order** rather than only logged.

Six mutations, each the plausible way this gets written wrong — including the
original defect verbatim (the split brain that made every submitted order
unmonitored) as the last entry.

Mutations are applied to a throwaway ``git worktree``; the working tree is never
touched, and an interrupted run cannot leave a defective manager behind.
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
WORKTREE = Path(tempfile.gettempdir()) / "f93-injection-worktree"
SUITE = "tests/unit/test_advanced_orders_report_custody.py"
MGR = "execution/advanced_orders.py"
API = "api/advanced_orders.py"
NEW_FILES = [MGR, API, SUITE, "tests/unit/test_advanced_orders_are_owner_scoped.py"]

MONITOR_RUNNING = """        monitor_running = bool(
            self._running and self._monitor_task is not None and not self._monitor_task.done()
        )"""
MONITOR_ALWAYS_TRUE = """        monitor_running = True"""

REFUSAL_GUARD = """        custody = self.custody()
        if custody["held_by"] == "none":
            raise AdvancedOrderRefused("no_custodian", custody["statement"])"""
REFUSAL_NEUTRALISED = """        custody = self.custody()
        _ = custody"""

OCO_GUARD_CALL = """        self._require_a_custodian()
        order_id = f"oco_{uuid.uuid4().hex[:12]}\""""
OCO_GUARD_GONE = """        order_id = f"oco_{uuid.uuid4().hex[:12]}\""""

# The one-line assignment alone appears three times (one per order type); the
# anchor is the whole OCO except-block, which is unique.
OCO_NATIVE_ERROR = (
    '                logger.warning("Native OCO submission failed, falling back to in-memory: %s", exc)\n'
    "                order.state = AdvancedOrderState.ACTIVE\n"
    "                order.native_broker_support = False\n"
    "                # Recorded on the order, not only in the log: the broker does not hold\n"
    "                # this order, and the operator is the one who needs to know (F-93).\n"
    '                order.native_error = f"{type(exc).__name__}: {exc}"\n'
)
OCO_NATIVE_ERROR_GONE = (
    '                logger.warning("Native OCO submission failed, falling back to in-memory: %s", exc)\n'
    "                order.state = AdvancedOrderState.ACTIVE\n"
    "                order.native_broker_support = False\n"
)

API_SUBMITTED_HELPER_CALL = """        return _submitted(
            manager,
            order_id,
            user.sub,
            "OCO order accepted: the stop-loss and take-profit are paired.",
        )"""
API_BARE_SUCCESS = """        return {
            "status": "success",
            "order_id": order_id,
            "message": "OCO order submitted successfully.",
        }"""

API_REFUSAL_HANDLER = """    except AdvancedOrderRefused as refused:
        logger.warning("OCO refused: %s", refused)
        raise _refused(refused) from refused
"""
API_REFUSAL_AS_500 = ""

API_LIST_CUSTODY = """        "custody": manager.custody(),\n"""
API_LIST_NO_CUSTODY = ""

SINGLETON_STARTED = """        started = getattr(app_state, "advanced_order_manager", None)
        if isinstance(started, AdvancedOrderManager):
            _manager = started
            return started"""
SINGLETON_IGNORED = """        pass"""

#: (label, [(file, old, new), ...], [tests that must go red])
INJECTIONS: list[tuple[str, list[tuple[str, str, str]], list[str]]] = [
    (
        "the custodian check is a no-op",
        [(MGR, REFUSAL_GUARD, REFUSAL_NEUTRALISED)],
        [
            "test_a_submission_nothing_holds_is_refused_by_name",
            "test_submitting_to_a_manager_nothing_monitors_is_refused",
        ],
    ),
    (
        "an unstarted manager is reported as monitoring",
        [(MGR, MONITOR_RUNNING, MONITOR_ALWAYS_TRUE)],
        [
            "test_the_manager_reports_no_custodian_when_it_never_started",
            "test_the_active_list_does_not_imply_protection",
        ],
    ),
    (
        "the OCO route stops asking whether anything holds the order",
        [(MGR, OCO_GUARD_CALL, OCO_GUARD_GONE)],
        [
            "test_a_submission_nothing_holds_is_refused_by_name",
            "test_submitting_to_a_manager_nothing_monitors_is_refused",
        ],
    ),
    (
        "the broker's refusal is logged and not recorded",
        [(MGR, OCO_NATIVE_ERROR, OCO_NATIVE_ERROR_GONE)],
        ["test_the_reason_the_broker_rejected_it_is_carried_on_the_order"],
    ),
    (
        "the reply goes back to a bare success",
        [(API, API_SUBMITTED_HELPER_CALL, API_BARE_SUCCESS)],
        ["test_a_started_manager_answers_with_the_custody_of_the_order"],
    ),
    (
        "a refusal nothing holds becomes a 500",
        [(API, API_REFUSAL_HANDLER, API_REFUSAL_AS_500)],
        ["test_a_submission_nothing_holds_is_refused_by_name"],
    ),
    (
        "the active list stops saying who holds the orders",
        [(API, API_LIST_CUSTODY, API_LIST_NO_CUSTODY)],
        ["test_the_active_list_does_not_imply_protection"],
    ),
    (
        "the original defect: the API decides the manager without asking the application",
        [(MGR, SINGLETON_STARTED, SINGLETON_IGNORED)],
        ["test_get_advanced_order_manager_prefers_the_started_instance"],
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
    env = ROOT / ".env"
    if env.exists():
        shutil.copy2(env, WORKTREE / ".env")
    stub = WORKTREE / "static" / "index.html"
    if not stub.exists():
        stub.parent.mkdir(parents=True, exist_ok=True)
        stub.write_text("<!doctype html><title>worktree stub</title>\n", encoding="utf-8")


def run_tests() -> tuple[int, list[str]]:
    proc = subprocess.run(
        [str(VENV_PYTHON), "-m", "pytest", SUITE, "-q", "--no-header", "-p", "no:cacheprovider"],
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

        # The worktree must be back to the bytes it started with before the round
        # is reported: a mutation that was not restored would make the next
        # injection's result meaningless.
        restored = all((WORKTREE / rel).read_text() == originals[rel] for rel in NEW_FILES)

        payload = {
            "harness": "audit-2026-10/inject_f93_defects.py",
            "suite": SUITE,
            "target": [MGR, API],
            "at": datetime.now(UTC).isoformat(),
            "worktree": str(WORKTREE),
            "injected": len(INJECTIONS),
            "survived": survived,
            "bad": len(survived) + (0 if restored else 1),
            "verdict": "PASS" if not survived and restored else "FAIL",
            "restored": restored,
            "injections": results,
        }
        evidence = ROOT / "audit-2026-10" / "design" / "f93-injected-defects.json"
        evidence.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"\ninjected {len(INJECTIONS)} · caught {len(INJECTIONS) - len(survived)} · survived {len(survived)}")
        print(f"worktree restored to its starting bytes: {restored}")
        print(f"evidence: {evidence.relative_to(ROOT)}")
        return 0 if not survived and restored else 1
    finally:
        if not args.keep:
            subprocess.run(["git", "worktree", "remove", "--force", str(WORKTREE)], cwd=ROOT, check=False)
            subprocess.run(["git", "worktree", "prune"], cwd=ROOT, check=False)


if __name__ == "__main__":
    sys.exit(main())
