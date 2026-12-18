# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The correction-register gate must be able to refuse.

`docs/audit/CORRECTION_REGISTER.md` is the single list of outstanding work, and
its value rests entirely on its status column being measured rather than
remembered. The pre-commit hook `correction-register` is what enforces that. A
hook nobody has watched fail is not a hook — Group 2 Rule 1 — so each test below
introduces a specific way the register can go wrong and asserts `--check`
refuses it.

No test here writes to `docs/audit/CORRECTION_REGISTER.md`. The injections run
against a copy in `tmp_path`, reached through `HOPEFX_CORRECTION_REGISTER`.

This paragraph used to read "the register is restored after every test; none of
these mutate the tree that survives the run". That was true of every run that
*survived*, and it is why the real behaviour went unexamined: the tests did edit
the committed register, and one deleted it, restoring it in a fixture's
`finally`. `test_the_suite_leaves_the_committed_register_untouched` now asserts
the stronger claim this paragraph makes, so it cannot quietly stop being true.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "correction_register.py"
REGISTER = ROOT / "docs" / "audit" / "CORRECTION_REGISTER.md"

# One measured number driving both budgets, because the failure mode here is a timeout being read as a
# verdict about the register. Measured 2026-11-19, 159 findings, this sandbox: a full `--check` takes
# 157 s (173 s before the register memoized its witness runs), and most of that is pytest startup
# inside the probes — so a loaded CI box stretches it further. `pytest.ini`'s global per-test budget is
# 120 s, which is SHORTER than one honest `--check`, and that is how this file reported two red tests on
# a tree where `--check` exited 0 three times in a row. The subprocess gets 4x the measurement and each
# test's own marker gets that plus a minute, so the subprocess limit is what binds and its expiry is
# what gets reported. Raising the number buys nothing if `--check` keeps growing; the pairing is what
# `REGISTER-CHECK-BUDGET-MUST-TRACK-ITS-MEASURED-RUNTIME` holds, and only that — the growth itself is
# recorded there as unbounded, because a probe cannot time the run it is part of.
#
# Re-measured 2026-11-29 on the arena-merged tree, 252 findings, the same 4-core sandbox with other
# lanes running: two back-to-back `--check` runs took 174 s and 163 s. The larger is recorded.
#
# 2026-12-07, 252 findings, same sandbox under `nice -n 10` with other lanes running: `--check` took
# 99 s with the probes measured four at a time (`HOPEFX_REGISTER_WORKERS`, default min(4, cores)),
# against 233 s for a serial measurement in the same session. The number below is NOT lowered to the
# parallel figure: a hosted runner may have two cores, and `HOPEFX_REGISTER_WORKERS=1` is supported.
CHECK_SECONDS_MEASURED = 174
CHECK_SUBPROCESS_TIMEOUT = 4 * CHECK_SECONDS_MEASURED
CHECK_TEST_TIMEOUT = CHECK_SUBPROCESS_TIMEOUT + 60

# How this file spends measurements. Until 2026-12-07 almost every test here ran its own full
# `--check` — fourteen per file run, counting the nested suite — which is how one file took 45 minutes
# on a hosted runner, and how two tests with no timeout marker of their own (the §4 test and the
# owner-row injection) timed out at 120 s. Now:
#
# * one bare `--check` (the positive control) measures, and records its rows (`--rows-json`), which
#   the §4 test reads instead of measuring every finding again;
# * the PYTHONPATH test measures once more, with the root on the path, and compares;
# * `--selftest` measures once, because proving the gate can fail is a property of the CLI;
# * every injection the document's shape decides (wrong total, dropped heading, missing file, an
#   owner row naming no finding) goes through the real CLI, which refuses it before measuring;
# * the injections that need statuses (a moved split, a moved or swapped row, an outside-world row,
#   an owner row naming a real finding) are judged by the gate's own `cmd_check`, in process, on rows
#   that agree with the unmutated document — so the nested run below measures nothing at all.


def _env_without_pythonpath() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}


def _check(
    register: Path | None = None,
    *,
    env: dict[str, str] | None = None,
    rows_json: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run the gate, optionally against a register held somewhere else."""
    env = dict(os.environ if env is None else env)
    if register is not None:
        env["HOPEFX_CORRECTION_REGISTER"] = str(register)
    argv = [sys.executable, str(SCRIPT), "--check"]
    if rows_json is not None:
        argv += ["--rows-json", str(rows_json)]
    return subprocess.run(
        argv,
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=CHECK_SUBPROCESS_TIMEOUT,
        check=False,
        env=env,
    )


class Measured:
    """One real `--check` of the committed register, and the rows it measured."""

    def __init__(self, proc: subprocess.CompletedProcess[str], rows: list[dict]):
        self.proc = proc
        self.rows = rows


@pytest.fixture(scope="module")
def measured(tmp_path_factory) -> Measured:
    """The bare `--check` of the committed register, run once for the module.

    Bare means without PYTHONPATH, which is how pre-commit invokes the script;
    `test_the_verdict_does_not_depend_on_pythonpath` runs the other way and
    compares against it.
    """
    path = tmp_path_factory.mktemp("register-rows") / "rows.json"
    proc = _check(env=_env_without_pythonpath(), rows_json=path)
    assert path.exists(), f"--check --rows-json wrote no rows:\n{proc.stdout}\n{proc.stderr}"
    return Measured(proc, json.loads(path.read_text(encoding="utf-8")))


def _rows_for(cr, measured: Measured):
    """The measured rows as the gate's own `(Finding, status, evidence)` triples."""
    findings = {f.id: f for f in cr.FINDINGS}
    assert {r["id"] for r in measured.rows} == set(findings), (
        "the recorded rows do not cover exactly the findings this script tracks — they are from another tree"
    )
    rows = [(findings[r["id"]], r["status"], r["evidence"]) for r in measured.rows]
    rows.sort(key=lambda r: (cr._STATUS_ORDER[r[1]], r[0].priority, r[0].id))
    return rows


def _document_rows(cr, document: str):
    """Every tracked finding at the status the document records for it.

    For injections into the document itself: rows that agree with the
    unmutated document by construction, so the only disagreement the gate can
    find is the one the test injected — and nothing needs measuring. Whether the
    document agrees with the CODE is the positive control's question.
    """
    recorded = cr._recorded_statuses(document)
    missing = sorted(f.id for f in cr.FINDINGS if f.id not in recorded)
    assert not missing, f"the register records no status for {missing}"
    rows = [(f, recorded[f.id], "as recorded") for f in cr.FINDINGS]
    rows.sort(key=lambda r: (cr._STATUS_ORDER[r[1]], r[0].priority, r[0].id))
    return rows


def _judge(cr, rows, path: Path, capsys) -> tuple[int, str]:
    """The gate's own verdict function, in process, printing what it printed."""
    capsys.readouterr()
    rc = cr.cmd_check(rows, path=path)
    return rc, capsys.readouterr().out


@pytest.fixture
def register_copy(tmp_path: Path) -> tuple[Path, str]:
    """A scratch copy of the register, and its text. The committed file is not touched.

    This used to be `register_restored`, which handed back the real document's
    bytes, let the test edit `docs/audit/CORRECTION_REGISTER.md` in place, and
    put it back in a `finally`. That worked for every run that finished. It also
    meant the single list of outstanding work spent part of every test run in a
    deliberately broken state — and, in `test_a_missing_register_is_refused`,
    deleted outright. A `finally` does not run for `kill -9`, an OOM kill, or a
    container stopped mid-run, so the window was real.
    """
    copy = tmp_path / "CORRECTION_REGISTER.md"
    original = REGISTER.read_text()
    copy.write_text(original, encoding="utf-8")
    return copy, original


@pytest.mark.timeout(CHECK_TEST_TIMEOUT)
def test_the_gate_passes_on_the_committed_register(measured):
    """The positive control.

    Without this, every refusal below could be a script that refuses
    everything — which would pass the injections and prove nothing.
    """
    r = measured.proc
    assert r.returncode == 0, f"clean tree should pass:\n{r.stdout}\n{r.stderr}"
    assert "document agrees" in r.stdout


@pytest.mark.timeout(CHECK_TEST_TIMEOUT)
def test_a_wrong_headline_count_is_refused(register_copy):
    """The drift that made fifteen separate fix lists untrustworthy.

    A register whose counts no longer match the code is the checkbox problem in
    a new file. This is the case that fires when someone lands a fix and does
    not regenerate. A wrong TOTAL is refused before any probe runs.
    """
    copy, original = register_copy
    m = re.search(r"\*\*(\d+) tracked", original)
    assert m, "the register has no headline to check"
    copy.write_text(original.replace(m.group(0), f"**{int(m.group(1)) + 7} tracked", 1))

    r = _check(copy)
    assert r.returncode != 0, "a wrong count must not pass"
    assert "STALE" in r.stdout


@pytest.mark.timeout(CHECK_TEST_TIMEOUT)
def test_a_changed_status_count_is_refused(register_copy, capsys):
    """Not just the total — the OPEN/FIXED split is the part people read.

    A register that keeps the right total while calling an open item fixed is
    worse than one that is obviously stale, because it reads as current.

    Judged by the gate's own `cmd_check`, in process, on rows that agree with
    the unmutated document, because the split can only be refused by comparing
    against statuses. The real CLI refusing it after a real measurement is
    `test_selftest_proves_the_gate_can_fail_without_touching_the_committed_register`,
    whose `--selftest` now mutates exactly this split.
    """
    cr = _register_module()
    copy, original = register_copy
    rows = _document_rows(cr, original)

    rc, out = _judge(cr, rows, copy, capsys)
    assert rc == 0, f"the unmutated copy must pass, or the refusal below proves nothing:\n{out}"

    m = re.search(r"OPEN (\d+) · PARTIAL (\d+)", original)
    assert m, "the register has no status breakdown"
    copy.write_text(original.replace(m.group(0), f"OPEN {int(m.group(1)) - 1} · PARTIAL {int(m.group(2)) + 1}", 1))

    rc, out = _judge(cr, rows, copy, capsys)
    assert rc != 0, "a wrong OPEN/PARTIAL split must not pass"
    assert "STALE" in out


@pytest.mark.timeout(CHECK_TEST_TIMEOUT)
def test_a_dropped_finding_is_refused(register_copy):
    """Deleting an entry must not be a way to make the register agree.

    The counts alone would not catch this if someone edited both; the gate also
    asserts every tracked finding still has a section. It is refused before any
    probe runs, so a headline that a probe's environment moved cannot fire first
    and hide it — which is how this test failed on a hosted runner.
    """
    copy, original = register_copy
    m = re.search(r"^#### (\S+) ·", original, re.MULTILINE)
    assert m, "the register has no finding sections"
    heading = m.group(0)
    copy.write_text(original.replace(heading, "#### (removed) ·", 1))

    r = _check(copy)
    assert r.returncode != 0, f"a dropped finding must not pass:\n{r.stdout}"
    assert "absent from the register" in r.stdout


@pytest.mark.timeout(CHECK_TEST_TIMEOUT)
def test_a_missing_register_is_refused(register_copy):
    """Fail closed. Deleting the document must not read as 'nothing outstanding'."""
    copy, _ = register_copy
    copy.unlink()
    r = _check(copy)
    assert r.returncode != 0, "a missing register must not pass"
    assert "MISSING" in r.stdout


def test_an_undeclared_row_measured_differently_is_refused_and_named(register_copy, capsys):
    """Tolerating the outside world by name must not tolerate anything else.

    Flip one finding that is NOT in `OUTSIDE_WORLD_ROWS` to another status in
    the rows, keeping the document as it is: refused, and named. Then swap two
    findings' statuses, which keeps every count equal — the old gate compared
    counts only and passed that swap.
    """
    cr = _register_module()
    copy, original = register_copy
    rows = _document_rows(cr, original)
    target = next(i for i, r in enumerate(rows) if r[0].id not in cr.OUTSIDE_WORLD_ROWS and r[1] == cr.FIXED)
    other = next(i for i, r in enumerate(rows) if r[0].id not in cr.OUTSIDE_WORLD_ROWS and r[1] == cr.OPEN)

    rc, out = _judge(cr, rows, copy, capsys)
    assert rc == 0, f"the document's own statuses must pass, or the refusals below prove nothing:\n{out}"

    flipped = list(rows)
    flipped[target] = (rows[target][0], cr.OPEN, rows[target][2])
    rc, out = _judge(cr, flipped, copy, capsys)
    assert rc != 0, f"an undeclared row that moved FIXED -> OPEN was accepted:\n{out}"
    assert rows[target][0].id in out, f"the refusal did not name the row that moved:\n{out}"

    swapped = list(flipped)
    swapped[other] = (rows[other][0], cr.FIXED, rows[other][2])
    rc, out = _judge(cr, swapped, copy, capsys)
    assert rc != 0, f"two undeclared rows swapping statuses kept the counts and passed:\n{out}"
    assert rows[target][0].id in out and rows[other][0].id in out


def test_a_declared_outside_world_row_is_held_and_reported(register_copy, capsys):
    """The one tolerance: a declared row is judged at its recorded status, out loud.

    For each declared row, every other status is tried with everything else at
    the document's own status. The gate must pass and must print a NOTE naming
    the row and both statuses — never a silent pass.
    """
    cr = _register_module()
    copy, original = register_copy
    recorded = cr._recorded_statuses(original)
    rows = _document_rows(cr, original)
    assert cr.OUTSIDE_WORLD_ROWS, "nothing is declared, so this test would assert nothing"
    for declared in cr.OUTSIDE_WORLD_ROWS:
        assert declared in recorded, f"{declared} is declared but has no section in the register"
        index = next(i for i, r in enumerate(rows) if r[0].id == declared)
        for status in (cr.OPEN, cr.PARTIAL, cr.OWNER, cr.UNVERIFIED, cr.FIXED):
            if status == recorded[declared]:
                continue
            moved = list(rows)
            moved[index] = (rows[index][0], status, "measured elsewhere")
            rc, out = _judge(cr, moved, copy, capsys)
            assert rc == 0, f"{declared} measured {status} was not tolerated:\n{out}"
            assert f"NOTE {declared}: the document records {recorded[declared]}, this run measured {status}" in out
            assert "NOT re-verified" in out


def test_an_outside_world_name_that_tracks_nothing_is_refused(register_copy, capsys, monkeypatch):
    """A typo in the allowlist must fail closed, not tolerate nothing silently."""
    cr = _register_module()
    copy, original = register_copy
    rows = _document_rows(cr, original)
    monkeypatch.setattr(cr, "OUTSIDE_WORLD_ROWS", {**cr.OUTSIDE_WORLD_ROWS, "NO-SUCH-FINDING": "typo"})
    rc, out = _judge(cr, rows, copy, capsys)
    assert rc != 0, f"an allowlist entry naming no finding was accepted:\n{out}"
    assert "NO-SUCH-FINDING" in out


# `--selftest` runs `--check` internally, so this test is subject to the same measurement as the
# positive control — and its own subprocess budget (300 s) was set before `--check` cost what it
# does. It was the one `_check`-shaped test left unmarked in the first pass at this fix, and it failed
# on exactly the timeout it was supposed to be immune to.
@pytest.mark.timeout(2 * CHECK_SUBPROCESS_TIMEOUT + 60)
def test_selftest_proves_the_gate_can_fail_without_touching_the_committed_register():
    """`--selftest` must not vandalise the document to demonstrate the gate.

    It exists for a good reason — a gate nobody has watched fail is not a gate —
    and it proved that by writing a wrong headline into
    `docs/audit/CORRECTION_REGISTER.md`, running `--check` against it, and
    restoring the original in a `finally`. Same destructive window as the four
    injection tests that used to do this, and in the one command a contributor is
    actually invited to run by hand: between the two writes the register held a
    deliberately false headline, and a `kill -9`, an OOM kill or a closed
    terminal left it that way.

    Both halves are asserted. mtime, because a rewrite-and-restore leaves the
    bytes identical and a content check would pass against the defect. And exit
    0, because `--selftest` returns non-zero when `--check` accepts a wrong
    count — so a version that quietly stopped mutating anything at all, and
    therefore stopped proving anything, would fail here rather than read as a
    clean run.
    """
    before_bytes = REGISTER.read_bytes()
    before_mtime = REGISTER.stat().st_mtime_ns

    r = subprocess.run(
        [sys.executable, str(SCRIPT), "--selftest"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=2 * CHECK_SUBPROCESS_TIMEOUT,
        check=False,
    )

    assert r.returncode == 0, f"--selftest must still prove --check refuses a wrong count:\n{r.stdout}\n{r.stderr}"
    assert "refused a wrong count" in r.stdout
    assert REGISTER.exists(), "--selftest deleted the committed register"
    assert REGISTER.read_bytes() == before_bytes, "--selftest changed the committed register"
    assert REGISTER.stat().st_mtime_ns == before_mtime, (
        "--selftest wrote to the committed register and put it back — the bytes "
        "match, but the file was broken on disk in between"
    )


def _without_outside_world_notes(stdout: str) -> str:
    """Drop the NOTE lines the gate prints for declared outside-world rows.

    Those rows read GitHub's run history, which can change between the two runs
    below; that is a difference in time, not in PYTHONPATH. Everything else in
    the output must match byte for byte.
    """
    return "\n".join(line for line in stdout.splitlines() if not line.startswith("NOTE "))


@pytest.mark.timeout(2 * CHECK_SUBPROCESS_TIMEOUT + 60)
def test_the_verdict_does_not_depend_on_pythonpath(measured, tmp_path):
    """The same tree must measure the same way however the script is invoked.

    Two probes import `ml.inference_engine` to read the shipped model's age and
    provenance. Run as `python scripts/correction_register.py`, `sys.path[0]` is
    `scripts/`, so that import raised ModuleNotFoundError and both probes
    degraded to UNVERIFIED. Run with the repository root on PYTHONPATH — which
    is how an activated dev shell and this container both invoke it — the import
    succeeded and both resolved OWNER. Same commit, same code, two headlines,
    and `--check` passed or failed accordingly.

    That made the register's own gate a report on the reader's shell. Worse in
    one direction than the other: UNVERIFIED is what the register uses for
    "cannot honestly be called open or fixed", and here it was being produced by
    a measurement that never ran, on two findings that are squarely the owner's.

    Asserts stdout as well as the exit code: two runs that agree only on "exit
    0" could still be reporting different counts. And every row's status, which
    is stricter than stdout. The bare run is the module's positive control.
    """
    clean = _env_without_pythonpath()
    with_root = dict(clean, PYTHONPATH=str(ROOT))
    rooted_rows = tmp_path / "rooted.json"

    bare = measured.proc
    rooted = _check(env=with_root, rows_json=rooted_rows)

    assert _without_outside_world_notes(bare.stdout) == _without_outside_world_notes(rooted.stdout), (
        "the register measures differently depending on PYTHONPATH:\n"
        f"  without: {bare.stdout}\n  with:    {rooted.stdout}"
    )
    assert bare.returncode == rooted.returncode

    cr = _register_module()
    bare_status = {r["id"]: r["status"] for r in measured.rows if r["id"] not in cr.OUTSIDE_WORLD_ROWS}
    rooted_status = {
        r["id"]: r["status"]
        for r in json.loads(rooted_rows.read_text(encoding="utf-8"))
        if r["id"] not in cr.OUTSIDE_WORLD_ROWS
    }
    moved = sorted(k for k in bare_status if bare_status[k] != rooted_status.get(k))
    assert not moved, f"these rows measure differently with the root on PYTHONPATH: {moved}"

    # Two runs that agree only because BOTH went blind would satisfy the
    # assertion above, so the agreement needs a witness: with `ml/` on the tree
    # the model probes must have measured, not degraded.
    #
    # Conditioned on the tree actually carrying the provenance lookup, rather
    # than asserted outright. This test's subject is that the verdict does not
    # depend on PYTHONPATH; "the repository can measure a model's age" is a
    # different claim, and it is false on any tree cut for review where this
    # gate lands before the ML package (docs/audit/LANDING_PLAN.md). Asserting
    # it here made this file fail for the composition of the tree rather than
    # for the defect it watches.
    #
    # The witness is `_model_training_time`, not `ml/inference_engine.py`: the
    # module exists on `main` WITHOUT that function, so a file check reads as
    # "the capability is here" when it is not, and the probe then degrades to
    # UNVERIFIED for an honest reason. Read from source rather than imported,
    # so this stays a question about the tree and not about sys.path — which is
    # the very thing under test.
    # The witness reads the degradation REASON, not the UNVERIFIED count. The
    # first draft asserted the count was zero, which conflated two different
    # things: "the probes went blind because `ml.inference_engine` could not be
    # imported" and "a probe measured honestly and the answer is UNVERIFIED". The
    # second is a legitimate state of this tree — MODEL-PROVENANCE-DISAGREES and
    # MODEL-166-DAYS-OLD both measure UNVERIFIED because the registry's selected
    # entry does not describe the shipped artifact, which is an owner finding, not
    # a blindness. A control that fails whenever an owner finding is honestly
    # unmeasurable cannot distinguish the defect it watches from the work it is
    # supposed to report, so it fails red on a correct tree (verified at `7d45264`
    # and at `50a1c3c` with the register otherwise agreeing with itself).
    # `_ml_runtime()` names its own failure mode in the reason string it prints,
    # so the negative case is checkable directly, and it is checked in BOTH runs:
    # if either environment went blind, the verdict agreed for the wrong reason.
    _ie = ROOT / "ml" / "inference_engine.py"
    if _ie.exists() and "_model_training_time" in _ie.read_text(encoding="utf-8"):
        # Witness adopted from origin/arena/366e09af-hopefx-ai-trading a7df9228e: read the
        # degradation REASON, not the UNVERIFIED count. A count of 0 conflated "the probes
        # went blind (ml could not be imported)" with "a probe measured honestly and the
        # answer is UNVERIFIED" — e.g. a gitignored model sidecar absent from this checkout.
        for label, proc in (("without PYTHONPATH", bare), ("with PYTHONPATH", rooted)):
            assert "the ML runtime could not be imported" not in proc.stdout, (
                f"the model probes degraded in the {label} run — `ml/` is on this "
                "tree, so the import is failing again and the two verdicts agree "
                "only because both went blind"
            )


# The nested run measures nothing: every injection it re-runs is either refused by the CLI before
# any probe runs or judged in process on rows taken from the document. Until 2026-12-07 each of its five injections ran a full `--check`, five in a row
# without pytest-xdist (which requirements-ci.txt does not carry), so its budget had to be five
# `--check` budgets. One `--check` budget now covers collection plus a handful of cheap CLI runs.
_SUITE_SUBPROCESS_TIMEOUT = CHECK_SUBPROCESS_TIMEOUT


@pytest.mark.timeout(_SUITE_SUBPROCESS_TIMEOUT + 120)
def test_the_suite_leaves_the_committed_register_untouched():
    """The tests above must not write to the document they are about.

    They used to. `test_a_missing_register_is_refused` called `REGISTER.unlink()`
    on `docs/audit/CORRECTION_REGISTER.md` and relied on a fixture's `finally` to
    put it back; the other three rewrote it with a deliberately wrong headline.
    Every completed run restored it, so `git status` was clean afterwards and
    nothing ever reported a problem — which is exactly why this went unnoticed.
    A `finally` does not run for `kill -9`, an OOM kill, or a container stopped
    mid-run, and the register was observed mid-deletion during this audit:
    `git diff` reported 1,180 deletions and the path missing from the work tree.

    mtime is the assertion, not the bytes: a run that rewrites the file and
    restores it byte-for-byte leaves the content identical, so comparing content
    alone would pass against the defect this test exists to catch.

    Only the injection tests are re-run here (`-k refused`). None of them
    measures any more, so the run costs collection plus a few CLI refusals
    rather than five more full measurements.
    """
    before_bytes = REGISTER.read_bytes()
    before_mtime = REGISTER.stat().st_mtime_ns

    r = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            str(Path(__file__)),
            "-q",
            "-p",
            "no:cacheprovider",
            "-k",
            "refused",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=_SUITE_SUBPROCESS_TIMEOUT,
        check=False,
    )

    # 0 = all passed, 1 = some failed. Anything else (2 interrupted, 3 internal
    # error, 4 usage, 5 nothing collected) means the inner run did not execute
    # the injections, and a register left alone by a run that never happened
    # proves nothing — the harness has to be live before its result counts.
    #
    # Whether those injections PASS is deliberately not asserted here; each is
    # asserted where it is defined. This test's subject is the file on disk.
    assert r.returncode in (0, 1), f"the injection tests did not run:\n{r.stdout[-3000:]}\n{r.stderr[-2000:]}"
    assert re.search(r"\b[1-9]\d* (passed|failed)", r.stdout), (
        f"the inner run reports no executed test:\n{r.stdout[-3000:]}"
    )
    assert REGISTER.exists(), "the run deleted the committed register"
    assert REGISTER.read_bytes() == before_bytes, "the run changed the committed register"
    assert REGISTER.stat().st_mtime_ns == before_mtime, (
        "the run wrote to the committed register and restored it — the bytes "
        "match, but the file was open for writing, which is the window"
    )


def test_a_probe_that_raises_does_not_report_the_finding_fixed():
    """A broken probe is UNVERIFIED, never FIXED.

    The failure mode this guards is the one the register exists to avoid: a
    measurement that cannot fail. If an exception inside a probe were swallowed
    into a passing status, the register would quietly report clean as the code
    moved out from under it.
    """
    sys.path.insert(0, str(ROOT))
    try:
        from scripts.correction_register import FIXED, UNVERIFIED, Finding

        def _boom() -> tuple[str, str]:
            raise RuntimeError("probe is broken")

        f = Finding("TEST", "t", "P3", "test", "src", "fix", "test first", "verify", _boom)
        status, evidence = f.measure()
        assert status == UNVERIFIED
        assert status != FIXED
        assert "RuntimeError" in evidence
    finally:
        sys.path.remove(str(ROOT))


# ── the evidence must be findable ─────────────────────────────────────────────
#
# `_grep` reports `path:line` and numbers the lines against `_code()`, which
# strips comments and docstrings so a probe cannot match the prose that
# EXPLAINS a defect. Stripping a triple-quoted block removed its newlines too,
# so every line number the register printed was short by however much prose sat
# above the hit. F206 reported monetization/stripe_integration.py:297; the code
# is at 329. Fifteen probes report locations this way.
#
# The register's whole proposition is "here is the evidence, go and look", and a
# coordinate that lands 32 lines away costs the reader the trust that makes the
# document worth keeping. Stripping must blank a region, never delete it.


def _register_module():
    """Import the register as a module so its helpers can be called directly.

    It must be registered in `sys.modules` BEFORE exec_module: the script
    defines dataclasses, and `dataclasses` resolves field types by looking its
    own module up in `sys.modules`. Without that the import raises
    AttributeError on None, which fails every test here for a reason that has
    nothing to do with what they assert.
    """
    import importlib.util

    name = "_cr_under_test"
    spec = importlib.util.spec_from_file_location(name, SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(name, None)
        raise
    return module


def test_code_stripping_preserves_line_numbers(tmp_path):
    """A line's number in the stripped body is its number in the file.

    This first used `monetization/stripe_integration.py` and the live
    `int(amount * 100)` truncation as its fixture — and then F206 fixed that
    truncation and the test failed, exactly as its own guard message predicted:
    "the fixture line vanished from the file; re-point this test". A test
    anchored to a defect is a test scheduled to break the day somebody fixes it,
    which is the shape this repository keeps finding in other people's suites.

    It now asserts the PROPERTY on a constructed file, and separately that the
    property holds across real modules — neither of which depends on any
    particular defect still being present.
    """
    cr = _register_module()

    sample = tmp_path / "sample.py"
    sample.write_text(
        'x = 1\n"""\na docstring\nspanning\nseveral lines\n"""\n# a comment\nTARGET = 2\n',
        encoding="utf-8",
    )
    cr_root = cr.ROOT
    try:
        cr.ROOT = tmp_path
        stripped = cr._code("sample.py")
        assert len(stripped.splitlines()) == 8, "stripping changed the line count"
        assert "a docstring" not in stripped, "the docstring survived; _code stopped stripping prose"
        target = [n for n, line in enumerate(stripped.splitlines(), 1) if "TARGET" in line]
        assert target == [8], f"TARGET is on line 8 of the file, reported {target}"
    finally:
        cr.ROOT = cr_root


def test_code_stripping_preserves_line_numbers_on_real_modules():
    """The same property on files that actually carry prose, live.

    Chosen because they are heavily documented — the more prose a file has, the
    further a deleted-docstring offset would push its line numbers — and because
    none of them is tied to an open finding.
    """
    cr = _register_module()
    for rel in ("scripts/correction_register.py", "brokers/base.py", "risk/manager.py"):
        real = (cr.ROOT / rel).read_text(encoding="utf-8", errors="replace")
        stripped = cr._code(rel)
        assert len(stripped.splitlines()) == len(real.splitlines()), (
            f"{rel}: stripping changed the line count, so every line number it reports is offset"
        )


def test_grep_reports_a_line_that_exists_in_the_file():
    """Every location the register prints must resolve in the real file.

    Anchored on `class` declarations rather than on any defect: a class exists
    for as long as the module does, so this cannot be broken by fixing a finding.
    """
    cr = _register_module()
    hits = cr._grep(r"^class \w+", *cr._tracked("brokers/*.py"))
    assert len(hits) > 5, "almost nothing matched; the assertion below would be vacuous"
    for hit in hits:
        rel, line_no, _ = hit.split(":", 2)
        actual = (cr.ROOT / rel).read_text(encoding="utf-8", errors="replace").splitlines()[int(line_no) - 1]
        assert actual.lstrip().startswith("class "), (
            f"{rel}:{line_no} does not point at the reported declaration: {actual!r}"
        )


def test_the_cent_truncation_probe_sees_a_dotted_expression(tmp_path):
    """`int(payment.amount * 100)` truncates exactly as `int(amount * 100)` does.

    The probe's pattern was anchored to the literal name `amount`, so a call site
    spelling it `payment.amount` was invisible and F206 could have reported FIXED
    with a live truncation still in `payments/`.

    THIS DRIVES `_p_f206` ITSELF against a constructed tree. The first version
    passed the widened regex to `_grep` as a literal argument and therefore
    tested a copy of the pattern rather than the probe's — it passed against the
    reverted, `amount`-anchored code, which is the whole defect class this file
    exists to catch, committed inside the file that catches it. Caught by
    injecting the old pattern back and watching the test stay green.
    """
    cr = _register_module()
    (tmp_path / "monetization").mkdir()
    (tmp_path / "monetization" / "gw.py").write_text("b = int(payment.amount * 100)\n", encoding="utf-8")

    root, tracked = cr.ROOT, cr._tracked
    try:
        cr.ROOT = tmp_path
        cr._tracked = lambda pat: ["monetization/gw.py"] if "monetization" in pat else []
        status, evidence = cr._p_f206()
    finally:
        cr.ROOT, cr._tracked = root, tracked

    assert status != cr.FIXED, (
        "the probe reported FIXED with `int(payment.amount * 100)` in the tree — "
        "a dotted call site is invisible to it, so fixing only what it can see "
        "would close F206 with a live truncation in the payment path"
    )
    assert "gw.py" in evidence, f"the truncation was not named in the evidence: {evidence}"


def test_the_never_asserts_probe_sees_mock_assertions(tmp_path):
    """A mock assertion is an assertion.

    `_p_f108` reported `tests/unit/test_signal_execution_score_contract.py` as a
    test file that asserts nothing. It asserts three times, and all three are
    mock assertions — `risk.assert_not_awaited()`, `execute.assert_not_awaited()`,
    `execute.assert_awaited_once()` — while the pattern knew only `self.assert*`.
    So the file read as silent, the probe said OPEN, and the register's generated
    headline disagreed with it.

    The probe was wrong and the register was right: `--check` passes untouched
    once the pattern recognises the form, and regenerating on the miscount would
    have written `OPEN 2 · FIXED 88` into the register as measured truth. That is
    the whole reason M8's instruction was to read the body before regenerating.

    Both directions are asserted, because widening a pattern to clear a false
    positive is exactly how a probe goes blind: a mock assertion must count, and
    a test with no assertion of any kind must still be refused.
    """
    cr = _register_module()
    root, tracked = cr.ROOT, cr._tracked
    (tmp_path / "tests" / "unit").mkdir(parents=True)
    scratch = tmp_path / "tests" / "unit" / "scratch.py"

    def drive(body: str):
        scratch.write_text(body, encoding="utf-8")
        cr.ROOT = tmp_path
        cr._tracked = lambda pat: ["tests/unit/scratch.py"]
        try:
            return cr._p_f108()
        finally:
            cr.ROOT, cr._tracked = root, tracked

    status, evidence = drive("def test_x(mock):\n    mock.assert_called_once()\n")
    assert status == cr.FIXED, f"a mock assertion was not recognised as one: {status} — {evidence}"

    status, evidence = drive("def test_x(mock):\n    mock.assert_not_awaited()\n")
    assert status == cr.FIXED, f"assert_not_awaited() was not recognised: {status} — {evidence}"

    status, evidence = drive("def test_x():\n    pass\n")
    assert status != cr.FIXED, "a test with no assertion of any kind was reported as asserting"
    assert "scratch.py" in evidence, f"the silent file was not named: {evidence}"


# ── no probe may report a clean result from a scan that found nothing ─────────
#
# Rule 2 — an unmeasured value is absent, never zero — applied to the register
# itself. Audited by execution on 2026-09-13, TEN of 75 probes decided
# `OPEN if hits else FIXED`, so an empty file list read as "no violations found"
# rather than "nothing was measured": _p_f97, _p_f119, _p_f149, _p_f150,
# _p_f180, _p_f201, _p_f205, _p_f206, _p_f210, _p_f223. A renamed package, a
# moved directory or a glob that stopped matching would have closed each of them
# silently, and `--check` would have agreed because the counts still tallied.
#
# _p_f180 was the worst of them: `len(classes) <= 1` returned the message
# "one SecureVault, in config/vault.py" on ZERO matches, so deleting the live
# credential store read as the fix.
#
# This test is the audit, kept, so the class cannot come back.


def _starved(cr):
    """Every file reader returns nothing, as if the tree had moved."""
    cr._read = lambda rel: ""
    cr._code = lambda rel: ""
    cr._grep = lambda *a, **k: []
    cr._tracked = lambda pat: []
    cr._glob = lambda pat: []
    cr._exists = lambda rel: False
    # The provenance probes read the model directory directly, not through the
    # tree readers above. Starve that too, or they measure the real artifact and
    # report what they found, which is a real result but not a starved one.
    import pathlib

    cr._model_path = lambda name: pathlib.Path("/nonexistent/starved-model-dir") / name
    # Probes added later read through `_read_source` and `ROOT / ...` directly, so the
    # five readers above never reached them: 18 probes measured the REAL tree while this
    # harness claimed it was starved. Starve those paths too.
    cr._read_source = lambda rel: None
    cr._read_committed = lambda rel: None
    cr.ROOT = pathlib.Path("/nonexistent/starved-root")
    return cr


def test_no_probe_reports_fixed_when_it_scanned_nothing(monkeypatch):
    cr = _starved(_register_module())
    # The provenance probes read the model directory through the runtime's own
    # `_SAVED` seam (`_active_artifact` resolves paths with `ie._saved` on
    # purpose — measuring bytes the platform never loads was the defect). The
    # readers above cannot reach that seam, so a real agreeing artifact on
    # disk would be measured right through the starvation and reported FIXED.
    # Point the seam at nothing, the same way _provenance_dir redirects it.
    import pathlib

    ie, why = cr._ml_runtime()
    if ie is not None:
        monkeypatch.setattr(ie, "_SAVED", pathlib.Path("/nonexistent/starved-model-dir"))
    probes = {n: f for n, f in vars(cr).items() if n.startswith("_p_") and callable(f)}
    assert len(probes) > 50, "almost no probes were collected; this assertion would be vacuous"

    reporting_clean = []
    for name, probe in sorted(probes.items()):
        try:
            status, _ = probe()
        except Exception:
            continue  # Finding.measure turns a raising probe into UNVERIFIED, which is fail-closed
        if status == cr.FIXED:
            reporting_clean.append(name)

    assert not reporting_clean, (
        f"{reporting_clean} report FIXED from a scan that matched nothing — "
        "an unmeasured value rendered as 'no defect found'"
    )


def test_an_absent_directory_is_not_an_absent_artifact(tmp_path):
    """`_p_no_rejected_evidence_artifact` wants the file ABSENT; absence needs a scan.

    Positive control first: a real `ml/saved_models` with no evidence file is FIXED.
    Then the injection: no such directory means nothing was scanned, so UNVERIFIED.
    """
    cr = _register_module()
    (tmp_path / "ml" / "saved_models").mkdir(parents=True)
    cr.ROOT = tmp_path
    assert cr._p_no_rejected_evidence_artifact()[0] == cr.FIXED
    cr.ROOT = tmp_path / "moved"
    assert cr._p_no_rejected_evidence_artifact()[0] == cr.UNVERIFIED


def test_the_starvation_harness_actually_starves():
    """The positive control.

    Without it, a typo in `_starved` leaves the readers live, every probe
    measures the real tree, and the assertion above passes while testing
    nothing — which is the defect it exists to catch, one level up.
    """
    cr = _starved(_register_module())
    assert cr._tracked("**/*.py") == []
    assert cr._code("scripts/correction_register.py") == ""
    assert cr._grep("anything", "some/file.py") == []
    assert cr._read_source("api/trading.py") is None
    assert not cr.ROOT.exists()


def test_section_four_lists_exactly_the_owner_findings(measured):
    """§4 must equal live OWNER findings plus only explicitly retained decisions.

    These four rows intentionally outlive their original finding statuses because
    the associated venue, deployment, or money-path choices remain owner-owned.
    The expected measured status is pinned so a change forces this rationale to
    be reviewed instead of silently broadening the exception.

    The statuses are the positive control's measurement, read from its rows,
    not a second serial measurement of every finding inside this test — which
    is what timed this test out at 120 s on a hosted runner.
    """
    import re
    from pathlib import Path

    cr = _register_module()
    status_by_id = {f.id: status for f, status, _ in _rows_for(cr, measured)}
    document = Path(cr.ROOT, "docs/audit/CORRECTION_REGISTER.md").read_text(encoding="utf-8")

    section = document.split("## 4. Owner decisions", 1)
    assert len(section) == 2, "the register has no §4 — it was dropped, not renamed"
    body = section[1].split("\n## ", 1)[0]
    listed = set(re.findall(r"^\|\s*\*\*([^*]+)\*\*\s*\|", body, re.M))
    assert listed, "§4's table is empty — this test would otherwise assert nothing"

    measured_owner = {fid for fid, status in status_by_id.items() if status == cr.OWNER}
    retained_owner_decisions = cr.RETAINED_OWNER_DECISIONS

    assert measured_owner - listed == set(), (
        f"owner findings missing from §4: {sorted(measured_owner - listed)} — the owner works their "
        "queue from this table, so a decision absent from it is a decision nobody is asked to make"
    )
    stale = listed - measured_owner
    expected_stale = set(retained_owner_decisions)
    assert stale == expected_stale, (
        f"§4 contains stale/unapproved owner rows: {sorted(stale - expected_stale)}; "
        f"missing explicitly retained rows: {sorted(expected_stale - stale)}"
    )
    for finding_id, (expected_status, rationale) in retained_owner_decisions.items():
        assert finding_id in status_by_id, f"retained decision {finding_id} no longer has a measured finding"
        actual_status = status_by_id[finding_id]
        assert actual_status == expected_status, (
            f"retained decision {finding_id} changed from {expected_status} to {actual_status}; "
            f"reassess its exception: {rationale}"
        )
    assert listed == measured_owner | expected_stale, "§4 has an unknown or unapproved row"


def test_production_cli_refuses_an_injected_unapproved_owner_row(register_copy):
    """The executable --check gate, not only this test, owns the §4 allowlist.

    A row naming no tracked finding is refused by the real CLI before any probe
    runs. The other half — a row naming a REAL finding that is neither OWNER nor
    retained — needs measured statuses and is the next test.
    """
    copy, original = register_copy
    heading = "## 4. Owner decisions"
    assert heading in original, "the source register must retain its owner section"
    injected = "| **INJECTED-UNAPPROVED** | test-only row that must never pass the gate |"
    copy.write_text(original.replace(heading, f"{heading}\n\n{injected}", 1), encoding="utf-8")

    result = _check(copy)
    assert result.returncode != 0, (
        "correction_register.py --check accepted an unapproved owner decision row; "
        f"stdout={result.stdout!r} stderr={result.stderr!r}"
    )
    assert "owner" in (result.stdout + result.stderr).lower()


def test_an_owner_row_naming_a_real_non_owner_finding_is_refused(register_copy, capsys):
    """§4 may not list a tracked finding that measures FIXED and is not a retained decision."""
    cr = _register_module()
    copy, original = register_copy
    rows = _document_rows(cr, original)
    rc, out = _judge(cr, rows, copy, capsys)
    assert rc == 0, f"the unmutated copy must pass, or the refusal below proves nothing:\n{out}"
    victim = next(f.id for f, status, _ in rows if status == cr.FIXED and f.id not in cr.RETAINED_OWNER_DECISIONS)
    heading = "## 4. Owner decisions"
    injected = f"| **{victim}** | test-only row: a FIXED finding is not an owner decision |"
    copy.write_text(original.replace(heading, f"{heading}\n\n{injected}", 1), encoding="utf-8")

    rc, out = _judge(cr, rows, copy, capsys)
    assert rc != 0, f"§4 listing {victim}, a FIXED finding, was accepted:\n{out}"
    assert victim in out and "owner" in out.lower()


def test_the_documents_prose_sections_survive_a_regeneration():
    """`--markdown > CORRECTION_REGISTER.md` deletes four of the six sections.

    The document is prose §1-§3, then the generated block, then prose §4-§6. The
    obvious regeneration command is a redirect, and a redirect writes only the
    block. It happened twice on 2026-09-13, and `--check` agreed both times,
    because it compares counts and the counts were right. Only
    `test_section_four_lists_exactly_the_owner_findings` above noticed, and only
    because the OWNER count had moved in the same window — had it not, the loss
    would have been silent.

    So `--write` splices, and this asserts the shape the splice preserves.
    """
    from pathlib import Path

    cr = _register_module()
    document = Path(cr.ROOT, "docs/audit/CORRECTION_REGISTER.md").read_text(encoding="utf-8")
    headings = [line for line in document.splitlines() if line.startswith("## ")]
    assert len(headings) >= 6, (
        f"the register has {len(headings)} top-level sections, expected 6 — a redirect over the "
        f"file leaves only the generated block. Regenerate with `--write`. Found: {headings}"
    )
    assert cr.GENERATED_MARKER in document, "the generated block's marker is gone, so --write cannot find it"


def test_the_splice_keeps_what_it_did_not_generate():
    cr = _register_module()
    document = "\n".join(
        [
            "# Title",
            "",
            "## 1. Prose before",
            "",
            "kept",
            "",
            cr.GENERATED_MARKER,
            "**stale counts**",
            "",
            "### OPEN — 9",
            "",
            "## 4. Prose after",
            "",
            "also kept",
            "",
        ]
    )
    spliced = cr.splice(document, cr.GENERATED_MARKER + "\n**fresh counts**\n")
    assert "kept" in spliced and "also kept" in spliced
    assert "## 1. Prose before" in spliced and "## 4. Prose after" in spliced
    assert "**fresh counts**" in spliced
    assert "**stale counts**" not in spliced and "### OPEN — 9" not in spliced


def test_the_splice_refuses_a_document_it_cannot_find_the_block_in():
    """Refusing is the point: the alternative is replacing prose with a table."""
    import pytest as _pytest

    cr = _register_module()
    with _pytest.raises(ValueError, match="no generated block"):
        cr.splice("## 1. Only prose here\n\nnothing generated\n", "body")


# ── training provenance: the probe measured on real files ───────────────────
#
# These fixtures write a real model directory and point the probe at it through
# ML_MODEL_DIR, the same seam the probe reads. They used to patch the engine's
# loaders, which the probe never calls, so the assertions were never reached.

_PROV_TRAINED = "2026-06-26T22:30:43.543760+00:00"
_PROV_OLD = "2026-04-01T05:24:23.051389+00:00"


def _provenance_dir(tmp_path, monkeypatch, meta: dict, *, selected_trained: str = _PROV_TRAINED):
    import hashlib
    import json

    import scripts.correction_register as cr

    model = b"isolated provenance fixture"
    (tmp_path / "advanced_oos.pkl").write_bytes(model)
    sha = hashlib.sha256(model).hexdigest()
    # The probe resolves the active artifact through `current.pkl` — the pointer
    # the runtime actually loads — not through a hardcoded filename. The fixture
    # has to provide that pointer, or it is describing a tree the platform never
    # serves. (It used to write only `advanced_oos.pkl`, which matched the old
    # hardcode and so pinned the bug the probe had.)
    (tmp_path / "current.pkl").symlink_to("advanced_oos.pkl")
    registry = {
        "active_version": "v3",
        "authoritative_version": "v3",
        "versions": {
            # The selected entry: the one the engine checks.
            "v3": {
                "sha256": sha,
                "file": "advanced_oos.pkl",
                "trained_at": selected_trained,
                "registered_at": selected_trained,
                "authoritative": True,
            },
            # A historical entry with the same bytes and an older date. It must not decide.
            "v1": {"sha256": sha, "file": "advanced_oos.pkl", "trained_at": _PROV_OLD, "registered_at": _PROV_OLD},
        },
    }
    (tmp_path / "registry.json").write_text(json.dumps(registry))
    # A sidecar must BIND the artifact by digest to be eligible for comparison.
    # Without this the probe correctly refuses to compare timestamps across two
    # different artifacts — which is the defect it was fixed to catch — so a
    # fixture that omitted the digest was pinning the looser old behaviour.
    meta = {**meta, "model_sha256": meta.get("model_sha256", sha)}
    (tmp_path / "advanced_oos_meta.json").write_text(json.dumps(meta))
    ie, why = cr._ml_runtime()
    assert ie is not None, why
    monkeypatch.setattr(ie, "_SAVED", tmp_path)
    return cr


def test_validation_timestamp_alone_cannot_close_training_provenance_finding(tmp_path, monkeypatch):
    """A matching validation date is not evidence of when the model was trained."""
    cr = _provenance_dir(tmp_path, monkeypatch, {"validated_at": _PROV_TRAINED})

    status, evidence = cr._p_meta_registry_agree()

    assert status == cr.UNVERIFIED, f"validated_at was treated as trained_at: {status} — {evidence}"
    assert "trained_at" in evidence


def test_training_provenance_probe_uses_trained_at_not_validation_time(tmp_path, monkeypatch):
    """A disagreeing validation date must not override matching training evidence.

    The historical v1 entry is older and has the same bytes. Only the selected
    entry may decide, so this must agree rather than report a 3-month gap.
    """
    cr = _provenance_dir(
        tmp_path,
        monkeypatch,
        {"trained_at": _PROV_TRAINED, "validated_at": "2025-01-01T00:00:00+00:00"},
    )

    status, evidence = cr._p_meta_registry_agree()

    assert status == cr.FIXED, f"trained_at agreement was not measured: {status} — {evidence}"
    assert "agree" in evidence


def test_meta_disagreeing_with_the_selected_entry_is_owner_work(tmp_path, monkeypatch):
    """A real disagreement with the selected entry is still measured, not hidden."""
    cr = _provenance_dir(tmp_path, monkeypatch, {"trained_at": _PROV_OLD})

    status, evidence = cr._p_meta_registry_agree()

    assert status == cr.OWNER, f"a real disagreement was not measured: {status} — {evidence}"


def test_malformed_training_timestamp_is_unverified(tmp_path, monkeypatch):
    """An invalid trained_at string is not accepted as provenance evidence."""
    cr = _provenance_dir(tmp_path, monkeypatch, {"trained_at": "not-a-timestamp"})

    status, evidence = cr._p_meta_registry_agree()

    assert status == cr.UNVERIFIED, f"malformed trained_at was accepted: {status} — {evidence}"
    assert "trained_at" in evidence


def test_the_balance_probe_needs_both_the_display_path_and_the_reconciliation():
    """BALANCE-SOURCE-SPLIT is closed by two halves that must both be present.

    The display half makes the wallet ledger authoritative; the reconciliation
    half makes it possible to seed existing balances. Marking the finding on
    either one alone would claim a user whose ledger has no history is safe when
    nothing can create that history — so the probe must report a distinct,
    weaker sentence when only one half is there.
    """
    cr = _register_module()
    real_read = cr._read
    billing_source = real_read("api/billing.py")
    assert "if ledger_mature:" in billing_source, "the probe is about to test a tree it does not understand"

    try:
        # Half the fix: the reconciliation module stands, the display path does
        # not prefer the ledger.
        cr._read = lambda rel: (
            billing_source.replace("if ledger_mature:", "if False:") if rel == "api/billing.py" else real_read(rel)
        )
        status, evidence = cr._p_balance_source_split()
    finally:
        cr._read = real_read

    assert status != cr.FIXED
    assert "one side only" in evidence, f"one half present read as the whole fix: {evidence!r}"


def test_the_balance_probe_stays_partial_until_the_operator_has_seeded_production():
    """A balance read no longer seeds, so the finding cannot close by itself.

    Owner decision 2026-11-24 replaced the read-path seeding of 2026-11-04: seeding
    is the audited admin action `POST /api/billing/wallet/seed`. The probe's FIXED
    branch required the read path to seed, so it is unreachable on purpose; the
    honest status is PARTIAL, and the evidence must say what remains.
    """
    cr = _register_module()
    status, evidence = cr._p_balance_source_split()

    assert status == cr.PARTIAL, evidence
    assert "idempotent" in evidence
    assert "wallet_reconciliation.py --readiness" in evidence, "the readiness gate is not named"
    assert "WITHDRAWAL_DEBITS_LEDGER" in evidence, "the remaining operator step is not named"


def test_the_balance_probe_still_reports_partial_when_the_second_half_is_missing():
    """FIXED must be reachable only with the whole change, not half of it."""
    cr = _register_module()
    real_read = cr._read
    try:
        # Everything in api/billing.py, nothing in api/payments.py: the read path
        # seeds but the money path still decides on the raw flag.
        cr._read = lambda rel: "" if rel == "api/payments.py" else real_read(rel)
        status, evidence = cr._p_balance_source_split()
    finally:
        cr._read = real_read

    assert status == cr.PARTIAL, evidence


def test_the_balance_probe_says_unverified_when_it_cannot_read_the_route():
    cr = _register_module()
    real_read = cr._read
    try:
        cr._read = lambda rel: ""
        status, evidence = cr._p_balance_source_split()
    finally:
        cr._read = real_read
    assert status == cr.UNVERIFIED, evidence


# ── The register must measure what a clean checkout holds ────────────────────
#
# F246 read `ml/saved_models/ab_baseline_report.json`, which `.gitignore` excludes.
# A tree that held an untracked copy measured FIXED; every clean checkout measured
# OPEN. The arena merge regenerated the document in such a tree, so the committed
# register said FIXED while `--check` on a clean clone said STALE. A status that
# depends on a file nobody can commit is not a measurement of the repository.


def _ignored_by_git(paths: list[str]) -> list[str] | None:
    """The subset of `paths` git would ignore, or None when git cannot answer."""
    try:
        r = subprocess.run(
            ["git", "check-ignore", "--stdin"],
            input="\n".join(paths),
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode not in (0, 1):  # 0 = some ignored, 1 = none ignored
        return None
    return sorted(set(r.stdout.split()))


def test_no_probe_reads_a_file_git_ignores():
    """Every literal path a probe reads must be one a commit can carry."""
    src = SCRIPT.read_text(encoding="utf-8")
    paths = sorted(set(re.findall(r'_read(?:_source)?\(\s*"([^"]+)"', src)))
    assert len(paths) > 50, f"the path scan found only {len(paths)} reads; the pattern no longer matches the script"
    ignored = _ignored_by_git(paths)
    if ignored is None:
        pytest.skip("git check-ignore is unavailable here")
    assert not ignored, (
        "these probes read files .gitignore excludes, so the register measures the "
        f"author's working tree rather than the repository: {ignored}. Read them with "
        "_read_committed, which answers only from tracked files."
    )


def test_f246_ignores_an_untracked_ab_report(tmp_path, monkeypatch):
    """A healthy report sitting untracked in the tree must not close F246."""
    import json
    import shutil

    cr = _register_module()
    for rel in ("ml/temporal_calibration.py", "ml/ab_baseline.py"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, tmp_path / rel)
    report = tmp_path / "ml" / "saved_models" / "ab_baseline_report.json"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(
        json.dumps(
            {
                "prediction_health": {"healthy": True, "up_share": 0.55, "distinct": 756, "summary": "ok"},
                "calibration": {"branch": "raw"},
            }
        ),
        encoding="utf-8",
    )
    # tmp_path is not a git work tree, so nothing in it is committed.
    monkeypatch.setattr(cr, "ROOT", tmp_path)

    status, evidence = cr._p_f246()

    assert status != cr.FIXED, (
        f"F246 closed on a report git does not track: {status} — {evidence}. A clean "
        "checkout would measure it OPEN, so the committed register would be stale there."
    )


def test_the_ordering_witness_does_not_read_a_database_left_by_an_earlier_run(monkeypatch):
    """TEST-FIXTURE-REPOINTS-... must measure the same on a fresh tree and on one a run left behind.

    Its witness runs tests/unit/test_superadmin.py then tests/integration/test_money_and_access_boundaries.py
    in one process. With no `hopefx.db` in the work tree that pair gives 8 errors (`no such table:
    users`); with the `hopefx.db` an earlier run created, it passes. Two `--check` runs back to back
    therefore disagreed (OPEN 27 vs 26), and the arena merge committed the second answer. The
    witness gets its own empty database, so the answer is the clean checkout's every time.
    """
    cr = _register_module()
    seen: list[dict[str, str]] = []

    class _Done:
        returncode = 0
        stdout = "1 passed"
        stderr = ""

    def _fake_run(argv, **kwargs):
        seen.append(dict(kwargs.get("env") or {}))
        return _Done()

    monkeypatch.setattr(cr.subprocess, "run", _fake_run)
    monkeypatch.setenv("DATABASE_URL", "sqlite:///hopefx.db")
    cr._p_test_fixture_restores_the_db_singleton()

    assert seen, "the probe never ran its witness"
    url = seen[-1].get("DATABASE_URL", "")
    assert url.startswith("sqlite:///"), f"the witness inherited {url!r}, a database an earlier run may have filled"
    db_path = Path(url.removeprefix("sqlite:///"))
    assert db_path.is_absolute() and ROOT not in db_path.parents, (
        f"the witness database {db_path} sits in the work tree, where a previous run's tables survive"
    )


# ---------------------------------------------------------------------------
# Concurrency and machine-independence of the measurement (2026-12-07).
#
# `_measure_all` now runs probes on a thread pool, every pytest witness runs in
# its own database away from this machine's Redis, and the gate judges each row
# rather than only the headline counts. Each test below pins one of those
# behaviours, and each was watched failing with its change reverted.
# ---------------------------------------------------------------------------

_HOSTILE_ENV = {
    "DATABASE_URL": "postgresql://203.0.113.9:5432/shared",
    "ASYNC_DATABASE_URL": "postgresql+asyncpg://203.0.113.9:5432/shared",
    "REDIS_URL": "redis://203.0.113.9:6379/15",
}


class _FakeDone:
    def __init__(self, stdout: str = "", stderr: str = "", returncode: int = 0):
        self.stdout, self.stderr, self.returncode = stdout, stderr, returncode


def test_every_witness_runs_isolated_from_the_ambient_database_and_redis(monkeypatch):
    """A witness must not read whatever database or Redis the machine running it points at.

    On the hosted runner the job exports a shared Postgres and Redis db 15; on a laptop the
    work tree holds a `hopefx.db` an earlier run filled. Before 2026-12-07 only one witness
    opted out of the ambient `DATABASE_URL`, and none out of `REDIS_URL` or
    `ASYNC_DATABASE_URL`, so the same witness could answer differently by machine — and two
    witnesses running at once could read each other's rows.
    """
    cr = _register_module()
    seen: list[dict[str, str]] = []

    def _fake_run(argv, **kwargs):
        seen.append(dict(kwargs.get("env") or {}))
        return _FakeDone(stdout="== 1 passed ==\n")

    for key, value in _HOSTILE_ENV.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(cr.subprocess, "run", _fake_run)

    cr._run_witness_test_uncached(("tests/unit/test_correction_register_gate.py",), False)
    cr._pytest_outcomes(("tests/unit/test_correction_register_gate.py::test_no_such_node",))

    assert len(seen) == 2, f"expected one witness and one outcome run, saw {len(seen)}"
    for env in seen:
        url = env.get("DATABASE_URL", "")
        assert url.startswith("sqlite:///") and "203.0.113.9" not in url, f"the run inherited {url!r}"
        assert Path(url.removeprefix("sqlite:///")).parent != ROOT, "the private database sits in the work tree"
        assert "ASYNC_DATABASE_URL" not in env, "the ambient async database URL reached the run"
        assert env.get("REDIS_URL") == cr._HERMETIC_PYTEST_ENV["REDIS_URL"], (
            f"the run reached the ambient Redis: {env.get('REDIS_URL')!r}"
        )


def test_a_witness_is_run_once_however_many_probes_ask_and_from_how_many_threads(monkeypatch):
    """The witness cache must hold under concurrency, and must not split on `fresh_database`.

    Isolation is now unconditional, so a witness asked for with and without
    `fresh_database` is the same run; keying the cache on that flag ran the same files twice.
    """
    import threading
    import time

    cr = _register_module()
    calls: list[tuple[str, ...]] = []
    lock = threading.Lock()

    def _slow(rels, fresh_database):
        with lock:
            calls.append(rels)
        time.sleep(0.05)
        return cr.FIXED, "ran"

    monkeypatch.setattr(cr, "_run_witness_test_uncached", _slow)
    rel = "tests/unit/test_correction_register_gate.py"
    results: list[tuple[str, str]] = []
    threads = [
        threading.Thread(target=lambda i=i: results.append(cr._run_witness_test(rel, fresh_database=bool(i % 2))))
        for i in range(8)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(results) == 8 and set(results) == {(cr.FIXED, "ran")}
    assert calls == [(rel,)], f"the witness ran {len(calls)} times for one set of files"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("1", 1), ("3", 3), ("0", 1), ("-2", 1), ("abc", 1), ("2.5", 1), (" 4 ", 4)],
)
def test_the_worker_count_fails_closed_to_serial(monkeypatch, raw, expected):
    """`HOPEFX_REGISTER_WORKERS` is honoured when it is a positive integer, and is serial otherwise."""
    cr = _register_module()
    monkeypatch.setenv("HOPEFX_REGISTER_WORKERS", raw)
    assert cr._measure_workers() == expected


def test_the_worker_count_defaults_to_at_most_four(monkeypatch):
    cr = _register_module()
    monkeypatch.delenv("HOPEFX_REGISTER_WORKERS", raising=False)
    assert 1 <= cr._measure_workers() <= 4


def test_a_parallel_measurement_returns_exactly_the_serial_rows(monkeypatch):
    """Threads may finish in any order; the rows, their pairing and their order may not change."""
    import random
    import time
    from types import SimpleNamespace

    cr = _register_module()
    rng = random.Random(7)
    statuses = [cr.OPEN, cr.PARTIAL, cr.OWNER, cr.UNVERIFIED, cr.FIXED]

    def _stub(i: int):
        status = statuses[i % len(statuses)]
        delay = rng.random() / 200

        def measure():
            time.sleep(delay)
            return status, f"evidence {i}"

        return SimpleNamespace(id=f"STUB-{i:03d}", priority=f"P{i % 3}", measure=measure)

    stubs = [_stub(i) for i in range(60)]
    monkeypatch.setattr(cr, "FINDINGS", stubs)

    monkeypatch.setenv("HOPEFX_REGISTER_WORKERS", "1")
    serial = [(f.id, s, e) for f, s, e in cr._measure_all()]
    monkeypatch.setenv("HOPEFX_REGISTER_WORKERS", "4")
    parallel = [(f.id, s, e) for f, s, e in cr._measure_all()]

    assert parallel == serial
    assert all(e == f"evidence {int(fid.split('-')[1])}" for fid, _, e in parallel), "a row lost its own evidence"


def test_a_shape_error_is_refused_before_any_probe_runs(monkeypatch, register_copy, capsys):
    """A document the code can see is wrong without measuring is refused without measuring.

    `_measure_all` is made to raise: a CLI that measured first would crash instead of
    answering STALE — the ordering that let a probe's environment hide "absent from the
    register" on a hosted runner.
    """
    cr = _register_module()
    copy, original = register_copy
    m = re.search(r"\*\*(\d+) tracked", original)
    assert m
    copy.write_text(original.replace(m.group(0), f"**{int(m.group(1)) + 1} tracked", 1), encoding="utf-8")

    def _no_measuring():
        raise AssertionError("measured before refusing a shape error")

    monkeypatch.setattr(cr, "_measure_all", _no_measuring)
    monkeypatch.setattr(cr, "REGISTER", copy)
    monkeypatch.setattr(sys, "argv", ["correction_register.py", "--check"])
    assert cr.main() == 1
    assert "STALE" in capsys.readouterr().out


def test_a_finding_with_no_recorded_status_is_refused(register_copy, capsys):
    """Every tracked finding must sit under a status heading, or its row is never compared.

    The shape check only asks that a `#### ID ·` line exists somewhere in the body. A
    heading moved out of the generated block passes that, and the per-row comparison then
    had no recorded status to compare with, so it judged the row at whatever was measured.
    """
    cr = _register_module()
    copy, original = register_copy
    rows = _document_rows(cr, original)
    victim = next(f.id for f, status, _ in rows if status == cr.FIXED and f.id not in cr.OUTSIDE_WORLD_ROWS)
    moved = original.replace(f"#### {victim} ·", f"#### {victim}-MOVED-AWAY ·", 1)
    moved = moved.replace(
        cr.GENERATED_MARKER, f"#### {victim} · parked above the generated block\n\n{cr.GENERATED_MARKER}", 1
    )
    copy.write_text(moved, encoding="utf-8")

    rc, out = _judge(cr, rows, copy, capsys)
    assert rc != 0, f"a finding with no recorded status was accepted:\n{out}"
    assert victim in out and "no recorded status" in out


def test_an_outside_world_row_says_so_in_the_document(register_copy):
    """The tolerance `--check` gives a declared row must be visible to a reader, on that row only."""
    import contextlib
    import io

    cr = _register_module()
    _, original = register_copy
    rows = _document_rows(cr, original)
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        cr.cmd_markdown(rows)
    rendered = buffer.getvalue()

    entries = re.split(r"^(?=#### )", rendered, flags=re.MULTILINE)
    marked = sorted(e.split(" ·", 1)[0].removeprefix("#### ") for e in entries if "- **Outside world**" in e)
    assert marked == sorted(cr.OUTSIDE_WORLD_ROWS), f"marker on {marked}, declared {sorted(cr.OUTSIDE_WORLD_ROWS)}"
    assert "- **Outside world**" in REGISTER.read_text(encoding="utf-8"), (
        "the committed register does not carry the marker — regenerate it with --write"
    )


def test_witness_evidence_is_pytests_summary_without_its_duration(monkeypatch):
    """Evidence must quote pytest's summary, not whatever a library wrote to stderr at exit.

    Measured 2026-12-07: with the probes on threads, the e2e witness's evidence read
    `redis.exceptions.ConnectionError: Error 111 connecting to 127.0.0.1:1` on a FIXED row,
    because stderr was appended after stdout and its last line won. The duration is dropped
    because it measures the machine's load and made every `--write` rewrite every witness row.
    """
    cr = _register_module()
    stdout = "....\n============================== 30 passed in 2.53s ==============================\n"
    stderr = "redis.exceptions.ConnectionError: Error 111 connecting to 127.0.0.1:1. Connection refused.\n"
    monkeypatch.setattr(cr.subprocess, "run", lambda argv, **kw: _FakeDone(stdout, stderr, 0))

    status, evidence = cr._witness_outcome("tests/x.py", ("tests/x.py",), {})
    assert status == cr.FIXED
    assert evidence.endswith("30 passed ==============================")
    assert "redis" not in evidence and "2.53s" not in evidence

    # Measured again under load: the same line can land in STDOUT after the summary.
    late = stdout + "redis.exceptions.ConnectionError: Error 111 connecting to 127.0.0.1:1.\n"
    monkeypatch.setattr(cr.subprocess, "run", lambda argv, **kw: _FakeDone(late, "", 0))
    status, evidence = cr._witness_outcome("tests/x.py", ("tests/x.py",), {})
    assert status == cr.FIXED and evidence.endswith("30 passed =============================="), evidence

    monkeypatch.setattr(cr.subprocess, "run", lambda argv, **kw: _FakeDone("", "ERROR: file not found\n", 4))
    status, evidence = cr._witness_outcome("tests/x.py", ("tests/x.py",), {})
    assert status == cr.UNVERIFIED and evidence.endswith("ERROR: file not found"), evidence


def test_witness_infrastructure_failures_are_not_reported_as_defects(monkeypatch):
    """An unusable pytest invocation proves neither a defect nor a successful fix."""
    cr = _register_module()
    for code in (2, 3, 4, 6):
        monkeypatch.setattr(
            cr.subprocess, "run", lambda argv, _code=code, **kw: _FakeDone("session starts\n", "usage error\n", _code)
        )
        status, evidence = cr._witness_outcome("tests/x.py", ("tests/x.py",), {})
        assert status == cr.UNVERIFIED, (code, status, evidence)
        assert f"exit {code}" in evidence and "usage error" in evidence

    for summary in ("1 xpassed in 0.1s", "1 skipped in 0.1s", "0 passed in 0.1s"):
        monkeypatch.setattr(cr.subprocess, "run", lambda argv, _summary=summary, **kw: _FakeDone(_summary, "", 0))
        status, evidence = cr._witness_outcome("tests/x.py", ("tests/x.py",), {})
        assert status == cr.UNVERIFIED, (summary, status, evidence)

    monkeypatch.setattr(cr.subprocess, "run", lambda argv, **kw: _FakeDone("1 passed, 1 skipped in 0.1s", "", 0))
    status, evidence = cr._witness_outcome("tests/x.py", ("tests/x.py",), {})
    assert status == cr.FIXED, evidence

    monkeypatch.setattr(cr.subprocess, "run", lambda argv, **kw: _FakeDone("FAILED tests/x.py::test_x\n", "", 1))
    status, evidence = cr._witness_outcome("tests/x.py", ("tests/x.py",), {})
    assert status == cr.OPEN and "1 failing case" in evidence

    # Pytest uses exit 1 for setup/teardown errors as well as assertion
    # failures. Missing test dependencies do not establish an open finding.
    for stdout in ("10 errors in 0.44s", "1 passed, 1 error in 0.1s", "process exited without summary"):
        monkeypatch.setattr(cr.subprocess, "run", lambda argv, _out=stdout, **kw: _FakeDone(_out, "", 1))
        status, evidence = cr._witness_outcome("tests/x.py", ("tests/x.py",), {})
        assert status == cr.UNVERIFIED, (stdout, status, evidence)


def test_tied_kinds_are_reported_in_one_order_whatever_the_hash_seed():
    """Two runs of one tree must write the same evidence, so ties may not fall to set order.

    `_p_parametrised_findings_are_being_repaired` counted kinds from a set and sorted by
    count alone, so `RANGE-OK-5XX 3` and `TAUTOLOGY 3` swapped places between processes.
    """
    code = (
        "import importlib.util, sys\n"
        f"spec = importlib.util.spec_from_file_location('_cr_seed', {str(SCRIPT)!r})\n"
        "m = importlib.util.module_from_spec(spec); sys.modules['_cr_seed'] = m; spec.loader.exec_module(m)\n"
        "print(m._p_parametrised_findings_are_being_repaired()[1])\n"
    )
    answers = set()
    for seed in ("0", "1", "2", "3", "4", "5"):
        env = dict(os.environ, PYTHONHASHSEED=seed)
        done = subprocess.run(
            [sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120, check=False
        )
        assert done.returncode == 0, done.stderr[-2000:]
        answers.add(done.stdout.strip())
    assert len(answers) == 1, f"the evidence depends on the hash seed: {sorted(answers)}"


def test_the_traceability_probe_reports_unmeasured_when_git_cannot_compare(monkeypatch):
    """A shallow clone does not hold the commit the matrix was measured at.

    `git diff <recorded>..HEAD` then fails with empty stdout, which the probe read as
    "nothing the matrix depends on moved" — a matrix of unknown age reported as current.
    """
    cr = _register_module()
    payload = json.dumps({"head": "0000000", "totals": {"requirements": 3, "p0_absent": []}})
    monkeypatch.setattr(cr, "_read", lambda rel: payload if rel == "artifacts/requirements_traceability.json" else "x")
    monkeypatch.setattr(cr, "_exists", lambda rel: True)

    def _git(argv, **kwargs):
        if "rev-parse" in argv:
            return _FakeDone(stdout="abc1234\n")
        return _FakeDone(stdout="", stderr="fatal: bad revision '0000000..abc1234'", returncode=128)

    monkeypatch.setattr(cr.subprocess, "run", _git)
    status, evidence = cr._p_requirements_traceability()
    assert status == cr.UNVERIFIED, f"{status}: {evidence}"
    assert "0000000" in evidence


def test_every_in_process_first_party_import_in_a_probe_holds_the_import_lock():
    """Probes run on threads; a first import of first-party code must not race another.

    Two threads doing the first import of packages that import each other can hand one a
    partially initialised module, which the probe reports as UNVERIFIED: a STALE with
    nothing wrong in the tree. Every function-level import of a first-party package, and
    every `exec_module`, must sit inside `with _IMPORT_LOCK:`.
    """
    import ast

    first_party = {"ai", "api", "core", "ml", "risk", "execution", "brokers", "data", "data_layer", "scripts"}
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    unguarded: list[str] = []

    def _walk(node, guarded: bool, in_function: bool):
        if isinstance(node, ast.With) and any(
            isinstance(item.context_expr, ast.Name) and item.context_expr.id == "_IMPORT_LOCK" for item in node.items
        ):
            guarded = True
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            in_function = True
        if in_function and not guarded:
            if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] in first_party:
                unguarded.append(f"line {node.lineno}: from {node.module} import ...")
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".")[0] in first_party:
                        unguarded.append(f"line {node.lineno}: import {alias.name}")
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "exec_module":
                unguarded.append(f"line {node.lineno}: exec_module")
        for child in ast.iter_child_nodes(node):
            _walk(child, guarded, in_function)

    _walk(tree, False, False)
    assert not unguarded, "first-party imports a probe performs outside `_IMPORT_LOCK`:\n" + "\n".join(unguarded)
