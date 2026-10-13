#!/usr/bin/env python3
"""Deliberate-defect control for F-77's controls, run in a disposable worktree.

  python audit-2026-10/inject_f77_defects.py [--keep]

Why here rather than in /tmp: a control that cannot be re-run after the sandbox
is recycled is a result, not a control. This file and the evidence JSON it
writes are committed; the *mutations* still never touch the working tree — they
are applied to a throwaway `git worktree` of HEAD, into which the new files are
copied, so an interrupted run cannot leave a defective source behind.

Each entry names the property it weakens and the test expected to notice. A
survivor means the tests are not checking what they claim.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import tempfile
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENV_PYTHON = ROOT / ".venv" / "bin" / "python"
WORKTREE = Path(tempfile.gettempdir()) / "f77-injection-worktree"
TEST_FILE = "tests/unit/test_a_refused_order_leaves_a_record.py"
NEW_FILES = [
    "persistence/risk_decision_store.py",
    "api/trading.py",
    TEST_FILE,
]

# (label, file, old, new, [expected failing tests])
INJECTIONS: list[tuple[str, str, str, str, list[str]]] = [
    (
        "a refusal leaves no record at all",
        "api/trading.py",
        """    try:
        return _record_decision(
            user_id,
            order,
            working,
            outcome="refused",
            refused_by=refused_by,
            request_ref=request_ref,
        )""",
        """    try:
        return ""
    except Exception:  # pragma: no cover
        return \"\"""",
        ["test_a_refusal_is_recorded_and_its_id_travels_on_the_response"],
    ),
    (
        "a refusal is re-attributed to whichever gate ran last",
        "api/trading.py",
        """    for gate in reversed(gates):
        if gate.get("decision") == "refuse":
            return str(gate.get("gate") or "") or None
    return None""",
        """    for gate in reversed(gates):
        return str(gate.get("gate") or "") or None
    return None""",
        [
            "test_the_refusing_gate_is_named_by_its_own_record_not_by_position",
            "test_a_refusal_is_recorded_and_its_id_travels_on_the_response",
        ],
    ),
    (
        "the order link is overwritten by the next decision",
        "persistence/risk_decision_store.py",
        """                existing = connection.execute(
                    "SELECT decision_id FROM risk_decision_links WHERE order_id = ?", (order_id,)
                ).fetchone()
                if existing is not None:
                    logger.warning(
                        "order %s is already linked to decision %s; %s was not linked",
                        order_id,
                        existing["decision_id"],
                        decision_id,
                    )
                    return False
                connection.execute(""",
        """                connection.execute(""",
        ["test_the_link_is_insert_once"],
    ),
    (
        "the ledger accepts a process-local database",
        "persistence/risk_decision_store.py",
        """        if str(path) == ":memory:":
            raise ValueError("the risk decision ledger must be durable, not process-local memory")""",
        """        if False:  # the durability rule removed
            raise ValueError("unreachable")""",
        ["test_the_ledger_refuses_to_be_process_local"],
    ),
    (
        "a refusal may be stored without naming its gate",
        "persistence/risk_decision_store.py",
        """        if outcome == "refused" and not refused_by:
            raise ValueError("a refusal must name the gate that refused it")""",
        """        if False:  # the attribution rule removed
            raise ValueError("unreachable")""",
        ["test_a_refusal_must_name_its_gate"],
    ),
    (
        "an unknown gate decision is stored anyway",
        "persistence/risk_decision_store.py",
        """            if decision not in GATE_DECISIONS:
                raise ValueError(f"unknown gate decision {decision!r} for gate {name!r}")""",
        """            if False:  # the closed set opened
                raise ValueError("unreachable")""",
        ["test_an_unknown_gate_decision_is_refused_at_write_time"],
    ),
    (
        "the order read answers 404 when the ledger is unreadable",
        "api/trading.py",
        """    except RiskDecisionStorageUnavailable as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "error": "risk_decision_ledger_unavailable",
                "message": (
                    "the pre-trade decision ledger could not be read — this is not a claim that no "
                    "decision was recorded"
                ),
                "reason": type(exc).__name__,
                "order_id": order_id,
            },
        ) from exc""",
        """    except RiskDecisionStorageUnavailable:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Order '{order_id}' not found.") from None""",
        ["test_an_unreadable_ledger_is_503_and_never_a_404"],
    ),
    (
        "an order with no link gets somebody's decision",
        "persistence/risk_decision_store.py",
        """                row = connection.execute(
                    "SELECT d.* FROM risk_decision_links l JOIN risk_decisions d ON d.decision_id = l.decision_id"
                    " WHERE l.order_id = ?",
                    (order_id,),
                ).fetchone()""",
        """                row = connection.execute(
                    "SELECT * FROM risk_decisions ORDER BY decided_at DESC LIMIT 1"
                ).fetchone()""",
        [
            "test_an_unlinked_order_reads_as_no_decision_rather_than_a_guess",
            "test_an_order_with_no_linked_decision_is_not_a_404_and_not_a_claim",
            "test_the_link_is_insert_once",
        ],
    ),
    (
        "an unrecordable permit is swallowed",
        "api/trading.py",
        """    record = risk_decision_ledger().record(
        user_ref=user_id,
        order=order.model_dump(),
        gates=gates,
        outcome=outcome,
        refused_by=refused_by,
        request_ref=request_ref,
    )
    return str(record["decision_id"])""",
        """    try:
        record = risk_decision_ledger().record(
            user_ref=user_id,
            order=order.model_dump(),
            gates=gates,
            outcome=outcome,
            refused_by=refused_by,
            request_ref=request_ref,
        )
        return str(record["decision_id"])
    except RiskDecisionStorageUnavailable:
        return ""  # an order that cannot be evidenced proceeds anyway""",
        ["test_an_unrecordable_permit_raises_rather_than_being_swallowed"],
    ),
    (
        "the gate recorder drops the gate's own words",
        "api/trading.py",
        """    try:
        result = call()
    except HTTPException as exc:
        gates.append({"gate": gate, "decision": "refuse", "reason": str(exc.detail)[:500]})
        raise
    gates.append({"gate": gate, "decision": "permit", "reason": _gate_reason(result)})
    return result""",
        """    try:
        result = call()
    except HTTPException:
        gates.append({"gate": gate, "decision": "refuse", "reason": "refused"})
        raise
    gates.append({"gate": gate, "decision": "permit", "reason": "ok"})
    return result""",
        [
            "test_the_sync_recorder_keeps_the_gates_own_words",
            "test_a_cvar_breach_records_the_refusal_and_the_reason_the_caller_sees",
        ],
    ),
    (
        "the decision-by-id read ignores its owner",
        "api/trading.py",
        """    if decision is None or str(decision.get("user_ref")) != str(user.sub):""",
        """    if decision is None:""",
        ["test_a_decision_id_lookup_is_scoped_to_its_owner"],
    ),
    (
        "a refusal response advertises a decision that was never written",
        "api/trading.py",
        """    if not decision_id:
        return exc
    headers = dict(exc.headers or {})""",
        """    headers = dict(exc.headers or {})""",
        ["test_a_refusal_that_cannot_be_written_still_refuses_without_a_bogus_header"],
    ),
    (
        "the stored hash claims to cover the account",
        "persistence/risk_decision_store.py",
        """        "sha256 over the submitted request fields \"""",
        """        "sha256 over the request fields, the account state and the market data: \"""",
        ["test_the_inputs_hash_covers_the_request_and_says_so"],
    ),
    (
        "the size gate records a summary instead of its arithmetic",
        "api/trading.py",
        """                    "reason": f"notional {notional:.2f} is within the per-position limit",""",
        """                    "reason": "within the limit",""",
        ["test_a_permitted_run_records_every_gate_in_order"],
    ),
    (
        "a gate's refusal is recorded but does not stop the sequence",
        "api/trading.py",
        """    try:
        result = await awaitable_call()
    except HTTPException as exc:
        gates.append({"gate": gate, "decision": "refuse", "reason": str(exc.detail)[:500]})
        raise""",
        """    try:
        result = await awaitable_call()
    except HTTPException as exc:
        gates.append({"gate": gate, "decision": "refuse", "reason": str(exc.detail)[:500]})
        return None""",
        ["test_the_async_recorder_records_then_propagates", "test_the_account_check_records_its_own_refusal"],
    ),
    (
        # Reachability, not resolution (X19): the path still exists, still
        # resolves in the route table, and no longer answers. Only an HTTP
        # assertion against the assembled app notices.
        "a read is moved one segment out of reach",
        "api/trading.py",
        '@router.get("/orders/{order_id}/risk-decision", summary="Why this order was permitted or refused")',
        '@router.get("/orders/{order_id}/risk-decision-v2", summary="Why this order was permitted or refused")',
        ["test_the_two_reads_are_reachable_in_the_assembled_app"],
    ),
]


def git(*args: str, cwd: Path = ROOT) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout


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
            "harness": "audit-2026-10/inject_f77_defects.py",
            "suite": TEST_FILE,
            "at": datetime.now(UTC).isoformat(),
            "worktree": str(WORKTREE),
            "injected": len(INJECTIONS),
            "survived": survived,
            "bad": len(survived),
            "verdict": "PASS" if not survived else "FAIL",
            "injections": results,
        }
        evidence = ROOT / "audit-2026-10" / "design" / "f77-injected-defects.json"
        evidence.write_text(json.dumps(payload, indent=2))
        print(f"\ninjected {len(INJECTIONS)} defects, survived {len(survived)}, bad: {len(survived)}")
        print(f"evidence: {evidence.relative_to(ROOT)}")
        return 1 if survived else 0
    finally:
        if not args.keep:
            git("worktree", "remove", "--force", str(WORKTREE))


if __name__ == "__main__":
    sys.exit(main())
