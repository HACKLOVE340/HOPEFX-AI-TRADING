# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""`requirements_traceability.py --check` can fail, and fails for the reasons that matter.

The release gates all clear this bar before being registered (46 of them, per
`docs/GATE_EVIDENCE.toml`), and a 47th is no exception: a checker nobody has seen go red is a
checker whose green means nothing. Two failure modes are worth proving, because they are the
two ways a traceability matrix goes wrong in practice rather than the one way it is designed to
fail:

1. the tree changed and the matrix did not — STALE, which means the document still reads
   current while describing an older repository;
2. a requirement *lost* its evidence — a test file renamed or deleted, so a route that was
   cited is now uncited and nothing in a normal test run notices, because the removed test
   passes by not existing.

These run on a small fake tree written into `tmp_path` and measured through the real
`generate`/`check` entry points, so the proof takes milliseconds rather than the ~120 seconds a
real measure of 1,765 test files costs. That is the point: the checker's logic is under test,
not the size of the repository — and a fake tree is the only way to get the *red* case, since
the real tree cannot be made to regress on demand.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "requirements_traceability.py"
GATE = ROOT / "scripts" / "ci" / "gate_requirements_traceability.py"

pytestmark = pytest.mark.unit


def _load():
    spec = importlib.util.spec_from_file_location("_req_trace_mod", SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    # Registered before exec: the module declares @dataclass, and dataclasses resolves
    # annotations through sys.modules[cls.__module__], which an unregistered importlib module is
    # absent from. Same trap the background-handle gate's tests recorded.
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _tree(tmp_path: Path, *, cited: bool = True) -> Path:
    """A miniature repository: one route, one invariant, one constraint, one gate.

    `cited=False` leaves the route with no test naming it, which is the shape the checker is
    supposed to go red on. Kept as a flag rather than a second builder so the two trees differ
    in exactly one respect — anything else drifting between them would make the red verdict
    ambiguous about which change caused it.
    """
    (tmp_path / "api").mkdir(parents=True, exist_ok=True)
    (tmp_path / "api" / "trading.py").write_text(
        "from fastapi import APIRouter\n"
        "router = APIRouter()\n\n"
        '@router.post("/orders")\n'
        "async def place_order():\n    return {}\n\n"
        '@router.get("/healthz")\n'
        "async def healthz():\n    return {}\n",
        encoding="utf-8",
    )
    (tmp_path / "database").mkdir(parents=True, exist_ok=True)
    (tmp_path / "database" / "models.py").write_text(
        "from sqlalchemy import CheckConstraint, UniqueConstraint\n"
        "CONSTRAINTS = [\n"
        '    UniqueConstraint("a", "b", name="uq_ledger_txn_idempotency"),\n'
        '    CheckConstraint("amount >= 0", name="ck_order_amount_nonneg"),\n'
        "]\n",
        encoding="utf-8",
    )
    (tmp_path / "invariants").mkdir(parents=True, exist_ok=True)
    (tmp_path / "invariants" / "risk.py").write_text(
        "def verify_order_within_limits(order):\n    return True\n", encoding="utf-8"
    )
    (tmp_path / "scripts" / "ci").mkdir(parents=True, exist_ok=True)
    (tmp_path / "scripts" / "ci" / "gate_demo.py").write_text("def gate_demo():\n    return 0\n", encoding="utf-8")
    tests = tmp_path / "tests" / "unit"
    tests.mkdir(parents=True, exist_ok=True)
    cited_tests = '    assert "ck_order_amount_nonneg"\n' if cited else ""
    (tests / "test_cites.py").write_text(
        '"""Cites /orders, the invariant and the constraint."""\n\n'
        "def test_orders():\n"
        '    assert "/orders"\n'
        "def test_the_invariant():\n"
        "    assert verify_order_within_limits\n"
        "def test_the_constraint():\n"
        f"{cited_tests}",
        encoding="utf-8",
    )
    return tmp_path


class TestTheCheckerCanFail:
    def test_a_current_matrix_passes(self, tmp_path) -> None:
        """The control that keeps every assertion below from passing on a broken checker."""
        mod = _load()
        tree = _tree(tmp_path)
        mod.generate(root=tree)
        code, message = mod.check(root=tree)
        assert code == 0, message

    def test_a_route_that_lost_its_test_is_a_regression(self, tmp_path) -> None:
        """The negative injection: cite `/orders`, generate, then remove the citation.

        This is the case a test run cannot catch. Deleting `test_orders` makes the suite *more*
        green, and the route it proved becomes unproven at the same moment — so the only thing
        that can notice is a checker comparing evidence between then and now.
        """
        mod = _load()
        tree = _tree(tmp_path)
        mod.generate(root=tree)
        assert mod.check(root=tree)[0] == 0
        # Remove the citations the way a developer would: repurpose the test file. Nothing in
        # the replacement may mention the requirement, not even in prose — the matrix reads the
        # whole file, so a docstring that says "used to cover /orders" keeps counting as
        # evidence. That is a real limitation of this tool (see "Reading this honestly" in
        # docs/TESTING_TRACEABILITY.md: a citation is a lead, not a proof of an assertion), and
        # it is the reason an injected tree must be written as carefully as a real one.
        (tree / "tests" / "unit" / "test_cites.py").write_text(
            "def test_something_else():\n    assert True\n",
            encoding="utf-8",
        )
        code, message = mod.check(root=tree)
        assert code == 1, f"an uncited P0 route must fail the gate; got {code}: {message}"
        assert "POST /orders" in message, message

    def test_a_new_route_makes_the_matrix_stale(self, tmp_path) -> None:
        """The fingerprint is the requirement count, so an undocumented addition is caught."""
        mod = _load()
        tree = _tree(tmp_path)
        mod.generate(root=tree)
        assert mod.check(root=tree)[0] == 0
        (tree / "api" / "trading.py").write_text(
            (tree / "api" / "trading.py").read_text(encoding="utf-8")
            + '\n@router.post("/withdrawals")\nasync def withdraw():\n    return {}\n',
            encoding="utf-8",
        )
        code, message = mod.check(root=tree)
        assert code == 1, f"a new route must make the matrix stale; got {code}: {message}"
        assert "STALE" in message, message

    def test_a_matrix_copied_from_a_smaller_tree_is_stale(self, tmp_path) -> None:
        """`head` alone is not the fingerprint, and this is the case that shows why.

        A matrix carried over from another tree can match on `head` — both fixtures report
        `unknown` when neither directory is a git checkout — and still describe fewer
        requirements. Counting requirements is what makes the word "current" mean something;
        comparing commit SHAs alone would let a copied document pass as fresh.
        """
        mod = _load()
        big = _tree(tmp_path / "big")
        (big / "api" / "trading.py").write_text(
            (big / "api" / "trading.py").read_text(encoding="utf-8")
            + '\n@router.post("/settlements")\nasync def settle():\n    return {}\n',
            encoding="utf-8",
        )
        small = _tree(tmp_path / "small")
        mod.generate(root=small)  # the stale document: measured on the smaller tree
        # Hand it to the bigger tree as if it had been generated there.
        (big / "artifacts").mkdir(parents=True, exist_ok=True)
        (big / "artifacts" / "requirements_traceability.json").write_text(
            (small / "artifacts" / "requirements_traceability.json").read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        code, message = mod.check(root=big)
        assert code == 1, f"a matrix from a smaller tree must not read as current; got {code}: {message}"
        assert "STALE" in message, message

    def test_an_unreadable_source_is_unmeasured_not_clean(self, tmp_path) -> None:
        """A missing `database/models.py` must exit 2 (UNMEASURED), never 0.

        Fail-closed matters more here than almost anywhere in the tool: the tempting fallback is
        "no constraints found", which reads as a clean matrix and reports the entire schema's
        guards as though they had never been enumerated.
        """
        mod = _load()
        tree = _tree(tmp_path)
        (tree / "database" / "models.py").unlink()
        with pytest.raises(mod.TraceabilityBroken):
            mod.generate(root=tree)

    def test_a_missing_artifact_is_refused(self, tmp_path) -> None:
        mod = _load()
        tree = _tree(tmp_path)
        code, message = mod.check(root=tree)
        assert code == 1, message
        assert "missing" in message.lower(), message


class TestTheGateScriptItself:
    """The wrapper must not be the weak link: it is what CI runs.

    A checker that returns 1 while the script that calls it returns 0 is a gate that is
    decoration, which is the failure mode this repository's whole gate inventory was written to
    end — `gate_evidence.py` exists because 46 gates were once registered on trust.
    """

    def _run(self, *argv: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, *argv], capture_output=True, text=True, check=False, cwd=ROOT)

    def test_the_gate_passes_on_the_real_repository(self) -> None:
        """The matrix in the tree is current, so the gate is green right now.

        If this fails, either the artifact is stale (run `--generate`) or a test file that used
        to cite a requirement was edited — which is precisely the signal the gate exists to
        give, and the reason it is checked into the test suite rather than only into CI.
        """
        result = self._run(str(GATE))
        assert result.returncode == 0, result.stdout + result.stderr
        assert "traceability:" in result.stdout

    def test_the_gate_exits_nonzero_when_the_checker_says_stale(self, tmp_path) -> None:
        tree = _tree(tmp_path)
        generated = self._run(str(SCRIPT), "--generate", "--root", str(tree))
        assert generated.returncode == 0, generated.stdout + generated.stderr
        (tree / "api" / "trading.py").write_text(
            (tree / "api" / "trading.py").read_text(encoding="utf-8")
            + '\n@router.delete("/ledger/{entry_id}")\nasync def kill_ledger():\n    return {}\n',
            encoding="utf-8",
        )
        result = self._run(str(GATE), "--root", str(tree))
        assert result.returncode == 1, (
            f"the gate returned {result.returncode} on a stale matrix — it is not wired to the "
            f"checker's verdict\nstdout: {result.stdout}\nstderr: {result.stderr}"
        )
        assert "STALE" in result.stdout + result.stderr

    def test_the_gate_reports_unmeasured_as_two(self, tmp_path) -> None:
        """Exit 2 is the repository's "not clean, not failed, cannot tell" code."""
        tree = _tree(tmp_path)
        # Generate while the tree is readable, then break it: with no artifact at all the gate
        # has a louder and more actionable complaint (run --generate), and that would mask the
        # UNMEASURED path this test is about.
        generated = self._run(str(SCRIPT), "--generate", "--root", str(tree))
        assert generated.returncode == 0, generated.stdout + generated.stderr
        (tree / "database" / "models.py").write_text("this is not python at all(", encoding="utf-8")
        result = self._run(str(GATE), "--root", str(tree))
        assert result.returncode == 2, (
            f"a tree the checker cannot read must not report PASS; got {result.returncode}\n"
            f"stdout: {result.stdout}\nstderr: {result.stderr}"
        )


class TestMountedUrlsAndTheGapRatchet:
    """A request to a route's mounted URL is evidence; the untested surface may only shrink."""

    def _mounted_tree(self, tmp_path: Path, test_body: str) -> Path:
        tree = _tree(tmp_path)
        (tree / "api" / "trading.py").write_text(
            "from fastapi import APIRouter\n"
            'router = APIRouter(prefix="/api/trading")\n\n'
            '@router.post("/orders")\n'
            "async def place_order():\n    return {}\n\n"
            '@router.get("/healthz")\n'
            "async def healthz():\n    return {}\n\n"
            '@router.delete("/orders/{order_id}")\n'
            "async def cancel_order(order_id):\n    return {}\n\n"
            '@router.get("/orders/history")\n'
            "async def order_history():\n    return {}\n",
            encoding="utf-8",
        )
        (tree / "docs").mkdir(parents=True, exist_ok=True)
        (tree / "docs" / "ROUTE_AUTH_MATRIX.json").write_text(
            '{"routes": {"POST /api/trading/orders": {}, "GET /api/trading/healthz": {},'
            ' "DELETE /api/trading/orders/{order_id}": {}, "GET /api/trading/orders/history": {}}}',
            encoding="utf-8",
        )
        (tree / "tests" / "unit" / "test_calls.py").write_text(test_body, encoding="utf-8")
        return tree

    def _status(self, mod, tree: Path) -> dict[str, str]:
        reqs = mod.collect(tree)
        evidence = mod.measure(tree)
        return {r.name: evidence[r.key].status for r in reqs if r.kind == "route"}

    def test_a_request_to_the_mounted_url_covers_a_parametrised_route(self, tmp_path) -> None:
        mod = _load()
        tree = self._mounted_tree(
            tmp_path,
            "def test_cancel(client):\n"
            '    r = client.delete(f"/api/trading/orders/{1}")\n'
            "    assert r.status_code == 200\n",
        )
        status = self._status(mod, tree)
        assert status["DELETE /orders/{order_id}"] == "COVERED"
        # the literal sibling is not credited by a request to the parametrised path
        assert status["GET /orders/history"] == "ABSENT"

    def test_a_literal_segment_beats_a_parameter(self, tmp_path) -> None:
        mod = _load()
        tree = self._mounted_tree(
            tmp_path,
            'def test_history(client):\n    assert client.get("/api/trading/orders/history").status_code == 200\n',
        )
        status = self._status(mod, tree)
        assert status["GET /orders/history"] == "COVERED"
        assert status["DELETE /orders/{order_id}"] == "ABSENT"

    def test_the_wrong_verb_is_not_evidence(self, tmp_path) -> None:
        mod = _load()
        tree = self._mounted_tree(
            tmp_path,
            'def test_get_one(client):\n    assert client.get("/api/trading/orders/abc").status_code == 405\n',
        )
        assert self._status(mod, tree)["DELETE /orders/{order_id}"] == "ABSENT"

    def test_a_url_without_an_assertion_is_weak(self, tmp_path) -> None:
        mod = _load()
        tree = self._mounted_tree(
            tmp_path,
            'def test_no_check(client):\n    client.delete("/api/trading/orders/abc")\n',
        )
        assert self._status(mod, tree)["DELETE /orders/{order_id}"] == "WEAK"

    def test_a_route_the_app_does_not_mount_is_listed_apart(self, tmp_path) -> None:
        mod = _load()
        tree = self._mounted_tree(tmp_path, "def test_nothing():\n    assert True\n")
        payload = mod.generate(root=tree)
        assert payload["totals"]["routes_not_mounted_at_import"] == []
        (tree / "docs" / "ROUTE_AUTH_MATRIX.json").write_text(
            '{"routes": {"POST /api/trading/orders": {}}}', encoding="utf-8"
        )
        payload = mod.generate(root=tree)
        assert "route:DELETE /orders/{order_id}" in payload["totals"]["routes_not_mounted_at_import"]
        assert "route:POST /orders" not in payload["totals"]["routes_not_mounted_at_import"]

    def test_a_weak_route_that_becomes_absent_trips_the_ratchet(self, tmp_path) -> None:
        """No COVERED row changes, so the regression check alone is silent; the ratchet is not."""
        mod = _load()
        tree = self._mounted_tree(
            tmp_path,
            "def test_handler():\n    assert order_history\n",  # names the handler only: WEAK
        )
        mod.generate(root=tree)
        assert mod.check(root=tree)[0] == 0
        assert self._status(mod, tree)["GET /orders/history"] == "WEAK"
        (tree / "tests" / "unit" / "test_calls.py").write_text("def test_other():\n    assert True\n", encoding="utf-8")
        code, message = mod.check(root=tree)
        assert code == 1, message
        assert "RATCHET" in message and "route ABSENT" in message, message
