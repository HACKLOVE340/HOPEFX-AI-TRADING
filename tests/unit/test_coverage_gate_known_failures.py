"""The coverage gate's known-failure list: pre-existing failures stop blocking, regressions do not.

Owner decision 2026-11-23. `scripts/pre_commit_coverage.py` refused any commit whose
module's test run had a failing test, including failures already on the tip, so one red
test anywhere blocked every lane that touched a module it imported. The list
`tests/KNOWN_FAILURES.txt` records those measured failures. The gate still refuses:

(a) a failing test that is not on the list (a new failure);
(b) a listed test that now passes (the list may only shrink);
(c) a commit that adds a line to the list (commit-msg guard), unless the owner's marker
    is present;
(d) coverage under the floor, with the listed tests still in the run.

The four injections at the bottom run real pytest in a scratch project, so they prove the
gate refuses, not just that a helper returns a value.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import known_failures_guard as guard
import pre_commit_coverage as pcc

PY = f"py{sys.version_info.major}{sys.version_info.minor}"
OTHER = "py399"


# ── parsing ──────────────────────────────────────────────────────────────────


def test_the_list_parses_ids_reasons_and_interpreter_tags():
    text = textwrap.dedent(
        f"""
        # comment lines and blanks are ignored

        tests/unit/test_a.py::test_x  # 2026-11-23 needs Redis
        tests/unit/test_b.py::TestC::test_y[p 1]  # 2026-11-23 [{OTHER}] fails on 3.99 only
        tests/unit/test_c.py  # 2026-11-23 collection error: optional dep
        """
    )
    known = pcc.parse_known_failures(text)
    assert set(known) == {
        "tests/unit/test_a.py::test_x",
        "tests/unit/test_b.py::TestC::test_y[p 1]",
        "tests/unit/test_c.py",
    }
    assert known["tests/unit/test_a.py::test_x"] == frozenset()
    assert known["tests/unit/test_b.py::TestC::test_y[p 1]"] == frozenset({OTHER})


def test_a_line_without_a_reason_is_rejected():
    with pytest.raises(ValueError, match="reason"):
        pcc.parse_known_failures("tests/unit/test_a.py::test_x\n")


def test_failed_ids_are_read_from_the_short_summary():
    out = textwrap.dedent(
        """
        ........F.E
        =========================== short test summary info ============================
        FAILED tests/unit/test_a.py::test_x - AssertionError: boom - with dash
        FAILED tests/unit/test_b.py::TestC::test_y[p 1] - x
        ERROR tests/unit/test_c.py::test_z - fixture
        ERROR tests/unit/test_d.py
        1 failed
        """
    )
    assert pcc.failed_node_ids(out) == {
        "tests/unit/test_a.py::test_x",
        "tests/unit/test_b.py::TestC::test_y[p 1]",
        "tests/unit/test_c.py::test_z",
        "tests/unit/test_d.py",
    }


def test_passed_ids_are_read_from_junit(tmp_path):
    (tmp_path / "tests" / "unit").mkdir(parents=True)
    (tmp_path / "tests" / "unit" / "test_a.py").write_text("")
    xml = textwrap.dedent(
        """<?xml version="1.0"?><testsuites><testsuite>
        <testcase classname="tests.unit.test_a" name="test_ok"/>
        <testcase classname="tests.unit.test_a.TestK" name="test_m[1]"/>
        <testcase classname="tests.unit.test_a" name="test_bad"><failure message="x"/></testcase>
        <testcase classname="tests.unit.test_a" name="test_skip"><skipped/></testcase>
        </testsuite></testsuites>"""
    )
    assert pcc.passed_node_ids(xml, root=tmp_path) == {
        "tests/unit/test_a.py::test_ok",
        "tests/unit/test_a.py::TestK::test_m[1]",
    }


# ── classification ───────────────────────────────────────────────────────────


def test_known_failures_do_not_block_and_new_ones_do():
    known = {"t.py::a": frozenset(), "t.py::b": frozenset()}
    new, stale = pcc.classify_failures({"t.py::a", "t.py::c"}, set(), known, PY)
    assert new == ["t.py::c"]
    assert stale == []


def test_a_listed_test_that_passes_is_stale():
    known = {"t.py::a": frozenset()}
    assert pcc.classify_failures(set(), {"t.py::a"}, known, PY) == ([], ["t.py::a"])


def test_an_entry_for_another_interpreter_neither_excuses_nor_goes_stale_here():
    known = {"t.py::a": frozenset({OTHER})}
    assert pcc.classify_failures({"t.py::a"}, set(), known, PY) == (["t.py::a"], [])
    assert pcc.classify_failures(set(), {"t.py::a"}, known, PY) == ([], [])


# ── growth guard ─────────────────────────────────────────────────────────────


def test_growth_is_measured_by_node_id_not_by_line_text():
    old = "t.py::a  # 2026-11-23 r\nt.py::b  # 2026-11-23 r\n"
    reworded = "t.py::a  # 2026-11-24 reason reworded\n"
    assert guard.added_entries(old, reworded) == []
    assert guard.added_entries(old, old + "t.py::c  # 2026-11-23 new\n") == ["t.py::c"]


def test_only_the_owner_marker_approves_growth():
    assert not guard.growth_approved("fix: something\n\nCo-Authored-By: x\n")
    assert not guard.growth_approved("mentions Known-Failures-Growth-Approved-By-Owner inline\n")
    assert guard.growth_approved("x\n\nKnown-Failures-Growth-Approved-By-Owner: owner@2026-11-23\n")


# ── injections: real pytest, real refusal ────────────────────────────────────


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A scratch repo shaped like this one: a module, its test file, a .coveragerc."""
    (tmp_path / "pkgx").mkdir()
    (tmp_path / "pkgx" / "__init__.py").write_text("")
    (tmp_path / "pkgx" / "mod.py").write_text(
        textwrap.dedent(
            """
            def used(x):
                return x + 1


            def unused(x):
                if x:
                    return 1
                return 2
            """
        )
    )
    (tmp_path / "tests").mkdir()
    (tmp_path / ".coveragerc").write_text("[run]\nbranch = False\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(pcc, "KNOWN_FAILURES_PATH", tmp_path / "tests" / "KNOWN_FAILURES.txt")

    def write_tests(body: str) -> list[Path]:
        p = tmp_path / "tests" / "test_mod.py"
        p.write_text("from pkgx.mod import used, unused\n\n" + textwrap.dedent(body))
        return [Path("tests/test_mod.py")]

    def write_list(text: str) -> None:
        pcc.KNOWN_FAILURES_PATH.write_text(text)

    return write_tests, write_list


GOOD = """
def test_used():
    assert used(1) == 2

def test_unused():
    assert unused(1) == 1 and unused(0) == 2
"""


def test_injection_a_a_newly_broken_test_is_refused(project):
    write_tests, write_list = project
    tests = write_tests(GOOD + "\ndef test_broken():\n    assert used(1) == 3\n")
    write_list("")
    with pytest.raises(pcc.CoverageRunFailed, match=r"NEW failure.*tests/test_mod.py::test_broken"):
        pcc._run_coverage(Path("pkgx/mod.py"), tests)


def test_injection_a_control_the_same_failure_listed_is_allowed(project):
    write_tests, write_list = project
    tests = write_tests(GOOD + "\ndef test_broken():\n    assert used(1) == 3\n")
    write_list("tests/test_mod.py::test_broken  # 2026-11-23 known\n")
    pct, _ = pcc._run_coverage(Path("pkgx/mod.py"), tests)
    assert pct == 100.0


def test_injection_b_a_listed_test_that_passes_must_be_removed(project):
    write_tests, write_list = project
    tests = write_tests(GOOD)
    write_list("tests/test_mod.py::test_used  # 2026-11-23 was failing\n")
    with pytest.raises(pcc.CoverageRunFailed, match=r"now PASSES.*tests/test_mod.py::test_used"):
        pcc._run_coverage(Path("pkgx/mod.py"), tests)


def test_injection_d_coverage_under_the_floor_is_still_refused(project):
    write_tests, write_list = project
    tests = write_tests(
        """
        def test_used():
            assert used(1) == 2

        def test_listed():
            assert used(2) == 99
        """
    )
    write_list("tests/test_mod.py::test_listed  # 2026-11-23 known\n")
    pct, _ = pcc._run_coverage(Path("pkgx/mod.py"), tests)
    assert pct is not None and pct < 80, "a known failure does not lift the module over its floor"
    verdict = pcc._judge(Path("pkgx/mod.py"), tests[0], pct, recorded=False)
    assert verdict.ok is False and "threshold" in verdict.message


def test_injection_c_adding_a_line_to_the_list_is_refused(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")

    def git(*args):
        subprocess.run(["git", *args], cwd=repo, env=env, check=True, capture_output=True)

    git("init", "-q")
    (repo / "tests").mkdir()
    listing = repo / "tests" / "KNOWN_FAILURES.txt"
    listing.write_text("t.py::a  # 2026-11-23 r\n")
    git("add", ".")
    git("commit", "-q", "-m", "base")
    listing.write_text("t.py::a  # 2026-11-23 r\nt.py::b  # 2026-11-23 grew\n")
    git("add", ".")
    msg = repo / "MSG"

    def run_guard(message: str) -> subprocess.CompletedProcess:
        msg.write_text(message)
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "known_failures_guard.py"), str(msg)],
            cwd=repo,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    refused = run_guard("add a known failure\n")
    assert refused.returncode == 1, refused.stdout + refused.stderr
    assert "t.py::b" in refused.stdout + refused.stderr
    approved = run_guard("add\n\nKnown-Failures-Growth-Approved-By-Owner: owner\n")
    assert approved.returncode == 0, approved.stdout + approved.stderr
    listing.write_text("")
    git("add", ".")
    assert run_guard("shrink\n").returncode == 0
