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
CHECK_SECONDS_MEASURED = 174
CHECK_SUBPROCESS_TIMEOUT = 4 * CHECK_SECONDS_MEASURED
CHECK_TEST_TIMEOUT = CHECK_SUBPROCESS_TIMEOUT + 60


def _check(register: Path | None = None) -> subprocess.CompletedProcess[str]:
    """Run the gate, optionally against a register held somewhere else."""
    env = dict(os.environ)
    if register is not None:
        env["HOPEFX_CORRECTION_REGISTER"] = str(register)
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=CHECK_SUBPROCESS_TIMEOUT,
        check=False,
        env=env,
    )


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
def test_the_gate_passes_on_the_committed_register():
    """The positive control.

    Without this, every refusal below could be a script that refuses
    everything — which would pass the injections and prove nothing.
    """
    r = _check()
    assert r.returncode == 0, f"clean tree should pass:\n{r.stdout}\n{r.stderr}"
    assert "document agrees" in r.stdout


@pytest.mark.timeout(CHECK_TEST_TIMEOUT)
def test_a_wrong_headline_count_is_refused(register_copy):
    """The drift that made fifteen separate fix lists untrustworthy.

    A register whose counts no longer match the code is the checkbox problem in
    a new file. This is the case that fires when someone lands a fix and does
    not regenerate.
    """
    copy, original = register_copy
    m = re.search(r"\*\*(\d+) tracked", original)
    assert m, "the register has no headline to check"
    copy.write_text(original.replace(m.group(0), f"**{int(m.group(1)) + 7} tracked", 1))

    r = _check(copy)
    assert r.returncode != 0, "a wrong count must not pass"
    assert "STALE" in r.stdout


@pytest.mark.timeout(CHECK_TEST_TIMEOUT)
def test_a_changed_status_count_is_refused(register_copy):
    """Not just the total — the OPEN/FIXED split is the part people read.

    A register that keeps the right total while calling an open item fixed is
    worse than one that is obviously stale, because it reads as current.
    """
    copy, original = register_copy
    m = re.search(r"OPEN (\d+) · PARTIAL (\d+)", original)
    assert m, "the register has no status breakdown"
    copy.write_text(original.replace(m.group(0), f"OPEN {int(m.group(1)) - 1} · PARTIAL {int(m.group(2)) + 1}", 1))

    r = _check(copy)
    assert r.returncode != 0, "a wrong OPEN/PARTIAL split must not pass"
    assert "STALE" in r.stdout


@pytest.mark.timeout(CHECK_TEST_TIMEOUT)
def test_a_dropped_finding_is_refused(register_copy):
    """Deleting an entry must not be a way to make the register agree.

    The counts alone would not catch this if someone edited both; the gate also
    asserts every tracked finding still has a section.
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


# `--selftest` runs `--check` internally, so this test is subject to the same measurement as the
# five above — and its own subprocess budget (300 s) was set before `--check` cost what it does. It
# was the one `_check`-shaped test left unmarked in the first pass at this fix, and it failed on
# exactly the timeout it was supposed to be immune to.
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
    assert REGISTER.exists(), "--selftest deleted the committed register"
    assert REGISTER.read_bytes() == before_bytes, "--selftest changed the committed register"
    assert REGISTER.stat().st_mtime_ns == before_mtime, (
        "--selftest wrote to the committed register and put it back — the bytes "
        "match, but the file was broken on disk in between"
    )


@pytest.mark.timeout(2 * CHECK_SUBPROCESS_TIMEOUT + 60)
def test_the_verdict_does_not_depend_on_pythonpath():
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
    0" could still be reporting different counts.
    """
    clean = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    with_root = dict(clean, PYTHONPATH=str(ROOT))

    def run(env: dict[str, str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--check"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
            env=env,
        )

    bare, rooted = run(clean), run(with_root)

    assert bare.stdout == rooted.stdout, (
        "the register measures differently depending on PYTHONPATH:\n"
        f"  without: {bare.stdout}\n  with:    {rooted.stdout}"
    )
    assert bare.returncode == rooted.returncode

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
    # first draft asserted `UNVERIFIED 0`, which conflated two different things:
    # "the probes went blind because `ml.inference_engine` could not be imported"
    # and "a probe measured honestly and the answer is UNVERIFIED". The second is
    # a legitimate state of this tree — MODEL-PROVENANCE-DISAGREES and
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


# The nested run declares `timeout=600` for its own subprocess, so the outer test needs at least
# that much wall clock or the inner run is killed before its result can be checked. Measured here:
# the inner selection takes 197 s on this sandbox — mostly collection, which imports the platform —
# and the file's `pytest.ini` budget is 120 s, so the assertion never got to run. Raising only this
# test's ceiling costs nothing in strictness (the assertion is about the register's mtime, and it
# holds) and stops the gate reporting a timeout as if it had found a write.
#
# 2026-11-29: the inner selection outgrew its fixed 600 s. `-k refused` selects five tests, and each
# runs one full `--check`. At 252 findings that is 5 x ~170 s serially, so it measured 600.09 s and
# was killed (194 s at 200 findings). The work is now spread over `_SUITE_WORKERS` processes, one
# per injection, so the wall clock is about one `--check` under contention instead of five in a
# row. Both budgets derive from the measured `--check` (CHECK_SUBPROCESS_TIMEOUT is 4x it) plus a
# fixed collection allowance, so the next growth shows up in that one number, not in a second
# literal here.
#
# pytest-xdist is in requirements-dev.txt but not in requirements-ci.txt. Without it the five run in
# a row, so the budget becomes five `--check` budgets rather than a `-n` the runner cannot parse.
_SUITE_WORKERS = 5
try:
    import xdist  # noqa: F401  (presence decides parallel vs serial)

    _SUITE_PARALLEL: list[str] = ["-n", str(_SUITE_WORKERS)]
    _SUITE_SUBPROCESS_TIMEOUT = CHECK_SUBPROCESS_TIMEOUT + 240
except ImportError:
    _SUITE_PARALLEL = []
    _SUITE_SUBPROCESS_TIMEOUT = _SUITE_WORKERS * CHECK_SUBPROCESS_TIMEOUT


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

    Only the injection tests are re-run here: the four that held the old fixture,
    plus the owner-row injection, which uses the same copy fixture. That avoids
    re-running the module's other probe-heavy cases. Each one is still a full
    `--check`, so they run in parallel. See `_SUITE_WORKERS`.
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
            *_SUITE_PARALLEL,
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
    # Whether those injections PASS is deliberately not asserted here. They are
    # sensitive to `PYTHONPATH`: with the repository root on it, `ml` imports,
    # two probes resolve OWNER instead of UNVERIFIED, and the gate reports STALE
    # against a register that is correct for the way pre-commit invokes it. That
    # is a real defect and it is recorded separately; binding it to this test
    # would mean this one goes red for a reason that has nothing to do with the
    # file it is watching.
    assert r.returncode in (0, 1), f"the injection tests did not run:\n{r.stdout[-3000:]}\n{r.stderr[-2000:]}"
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


def test_section_four_lists_exactly_the_owner_findings():
    """§4 must equal live OWNER findings plus only explicitly retained decisions.

    These four rows intentionally outlive their original finding statuses because
    the associated venue, deployment, or money-path choices remain owner-owned.
    The expected measured status is pinned so a change forces this rationale to
    be reviewed instead of silently broadening the exception.
    """
    import re
    from pathlib import Path

    cr = _register_module()
    document = Path(cr.ROOT, "docs/audit/CORRECTION_REGISTER.md").read_text(encoding="utf-8")

    section = document.split("## 4. Owner decisions", 1)
    assert len(section) == 2, "the register has no §4 — it was dropped, not renamed"
    body = section[1].split("\n## ", 1)[0]
    listed = set(re.findall(r"^\|\s*\*\*([^*]+)\*\*\s*\|", body, re.M))
    assert listed, "§4's table is empty — this test would otherwise assert nothing"

    measured = {f.id for f in cr.FINDINGS if f.measure()[0] == cr.OWNER}
    retained_owner_decisions = cr.RETAINED_OWNER_DECISIONS

    assert measured - listed == set(), (
        f"owner findings missing from §4: {sorted(measured - listed)} — the owner works their "
        "queue from this table, so a decision absent from it is a decision nobody is asked to make"
    )
    stale = listed - measured
    expected_stale = set(retained_owner_decisions)
    assert stale == expected_stale, (
        f"§4 contains stale/unapproved owner rows: {sorted(stale - expected_stale)}; "
        f"missing explicitly retained rows: {sorted(expected_stale - stale)}"
    )
    findings = {f.id: f for f in cr.FINDINGS}
    for finding_id, (expected_status, rationale) in retained_owner_decisions.items():
        assert finding_id in findings, f"retained decision {finding_id} no longer has a measured finding"
        actual_status = findings[finding_id].measure()[0]
        assert actual_status == expected_status, (
            f"retained decision {finding_id} changed from {expected_status} to {actual_status}; "
            f"reassess its exception: {rationale}"
        )
    assert listed == measured | expected_stale, "§4 has an unknown or unapproved row"


def test_production_cli_refuses_an_injected_unapproved_owner_row(register_copy):
    """The executable --check gate, not only this test, owns the §4 allowlist."""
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
