# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The coverage gate could not measure anything that imports numpy.

`scripts/pre_commit_coverage.py` ran:

    pytest <test> --cov=risk.manager --cov-config=.coveragerc ...

and got:

    numpy/_core/multiarray.py:11: in <module>
        from . import _multiarray_umath, overrides
    ImportError: cannot load module more than once per process

Every module in scope imports numpy through `tests/conftest.py`, so the hook
could not measure a single one. It reported that as:

    "coverage could not be measured (test: ...) — the test may not import the
     module, or may fail to collect"

which reads like a problem with the test, and invites `SKIP_COVERAGE_GATE=1`.
A gate that cannot run, and blames the code for it, is worse than no gate: it
teaches people the bypass.

## What it actually was

Isolated by bisecting the pytest invocation:

    pytest <test>                        -> works
    pytest <test> --cov=risk.manager     -> ImportError    (dotted MODULE)
    pytest <test> --cov=risk             -> works          (PACKAGE)
    pytest <test> --cov=risk/manager.py  -> no ImportError, but collects nothing
                                            (.coveragerc `source` wins)

Nothing to do with numpy being broken — numpy imports fine under `coverage run`
on its own. Resolving a dotted *module* name makes coverage import it in a way
that initialises numpy's C extension twice.

So the hook measures the top-level package and reads the module's own row out
of the report, which is the number it wanted all along.
"""

from __future__ import annotations

import pathlib
import sys

import pytest

pytestmark = pytest.mark.unit

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))


@pytest.fixture(scope="module")
def hook():
    import importlib.util

    spec = importlib.util.spec_from_file_location("pre_commit_coverage", REPO / "scripts" / "pre_commit_coverage.py")
    module = importlib.util.module_from_spec(spec)
    # Register before exec: @dataclass resolves its own module out of
    # sys.modules, and an unregistered one fails with a bare AttributeError.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class TestItAsksCoverageForSomethingItCanResolve:
    def test_the_command_targets_a_package_not_a_dotted_module(self, hook) -> None:
        cmd = hook._coverage_command(pathlib.Path("risk/manager.py"), [pathlib.Path("tests/unit/test_risk_manager.py")])
        cov_args = [a for a in cmd if a.startswith("--cov=")]
        assert cov_args == ["--cov=risk"], (
            f"--cov must name the package; a dotted module makes coverage double-load numpy. Got {cov_args}"
        )

    def test_a_nested_module_targets_its_immediate_package(self, hook) -> None:
        cmd = hook._coverage_command(
            pathlib.Path("api/superadmin/ml_ai.py"), [pathlib.Path("tests/unit/test_superadmin.py")]
        )
        # A directory PATH, not a dotted name: a dotted `api.superadmin` is
        # resolved by coverage with `importlib.util.find_spec` inside a
        # sys.modules snapshot/restore, which imports (and then evicts) `api`'s
        # `__init__.py` to get its search path — poisoning numpy for any parent
        # package that imports it. A path is matched by directory tree instead,
        # with no import at all. See `_coverage_target`'s docstring and
        # `TestFindSpecCannotPoisonTheTarget` below.
        assert "--cov=api/superadmin" in cmd
        assert "--cov=api.superadmin" not in cmd

    def test_the_rcfile_fail_under_is_neutralised(self, hook) -> None:
        # .coveragerc sets fail_under=70 for the whole project. The hook judges a
        # single module against its own floor, so the global one must not turn a
        # successful measurement into a non-zero exit the parser reads as failure.
        cmd = hook._coverage_command(pathlib.Path("risk/manager.py"), [pathlib.Path("tests/unit/test_risk_manager.py")])
        assert "--cov-fail-under=0" in cmd

    def test_the_per_test_timeout_matches_the_required_suite(self, hook) -> None:
        cmd = hook._coverage_command(
            pathlib.Path("core/startup_factories.py"), [pathlib.Path("tests/unit/test_startup_factories.py")]
        )
        assert "--timeout=120" in cmd


class TestItReadsTheModulesOwnNumber:
    def test_it_parses_the_module_row_not_the_total(self, hook) -> None:
        report = (
            "Name                     Stmts   Miss Branch BrPart   Cover\n"
            "risk/drawdown_tracker.py   146     66     38     10  48.91%\n"
            "risk/manager.py           1088    563    276     47  43.26%\n"
            "-------------------------------------------------------------\n"
            "TOTAL                     4594   3467   1150     62  21.01%\n"
        )
        assert hook._parse_module_coverage(report, pathlib.Path("risk/manager.py")) == pytest.approx(43.26)

    def test_a_module_absent_from_the_report_is_none_not_zero(self, hook) -> None:
        # Rule 2 again: unmeasured is absent, never the worst case either. A 0.0
        # here would fail the gate for a module nothing measured, which is a
        # different problem from a module measured at 0%.
        report = "TOTAL   10  0  0  0  100.00%\n"
        assert hook._parse_module_coverage(report, pathlib.Path("risk/manager.py")) is None

    def test_a_genuine_zero_is_reported_as_zero(self, hook) -> None:
        report = "risk/stress_test.py   68   68   6   0   0.00%\nTOTAL  68  68  6  0  0.00%\n"
        assert hook._parse_module_coverage(report, pathlib.Path("risk/stress_test.py")) == 0.0


class TestItMeasuresEveryTestThatExercisesTheModule:
    """One name-matched test file is not the module's test suite.

    `_find_test_file` resolved `risk/manager.py` to `tests/unit/test_risk_manager.py`
    and stopped. That file covers 52% of it; the whole suite covers 89.65%, which
    is the figure `.coveragerc` records. The gate was therefore blocking the
    repository's most heavily tested money module for being under-tested.

    That is worse than a false positive. A gate that refuses correct code is one
    people bypass, and `SKIP_COVERAGE_GATE=1` is documented — so this defect ends
    with the gate switched off, which is exactly what §E20 repaired it from.

    The fix is to measure what actually exercises the module: every test file
    that imports it, found by reading the imports rather than by guessing from a
    filename.
    """

    def test_it_finds_more_than_the_name_match(self, hook) -> None:
        found = hook._find_test_files(pathlib.Path("risk/manager.py"))
        names = {p.name for p in found}
        assert "test_risk_manager.py" in names, "the name match must still be included"
        assert len(found) > 1, f"only found {names}; risk/manager.py is imported by many test files"

    def test_every_file_it_returns_exists(self, hook) -> None:
        for path in hook._find_test_files(pathlib.Path("risk/manager.py")):
            assert (REPO / path).exists(), path

    def test_it_finds_the_tests_that_import_the_module(self, hook) -> None:
        names = {p.name for p in hook._find_test_files(pathlib.Path("risk/manager.py"))}
        # Written this session, and each imports risk.manager directly.
        assert "test_risk_refusals_reach_the_ledger.py" in names

    def test_it_finds_a_from_package_import_module(self, hook) -> None:
        """`from ai.ledger import decisions` is the common form and was missed.

        The first matcher only looked for `from ai.ledger.decisions import`,
        `import ai.ledger.decisions` and `ai.ledger.decisions.` — so a module
        imported the ordinary way found no tests at all and was SKIPPED
        SILENTLY, which is the quietest possible failure for a coverage gate:
        the module reads as "new, not yet tested" while carrying 44 tests.
        """
        names = {p.name for p in hook._find_test_files(pathlib.Path("ai/ledger/decisions.py"))}
        assert "test_decision_ledger.py" in names, names

    def test_capability_registry_uses_its_focused_suite(self, hook) -> None:
        """Incidental registry imports must not make this coverage run unbounded."""
        found = hook._find_test_files(pathlib.Path("ai/hub/capabilities.py"))
        assert found == [pathlib.Path("tests/unit/test_hub_capability_registry.py")]

    def test_a_module_nothing_imports_returns_nothing(self, hook) -> None:
        assert hook._find_test_files(pathlib.Path("no/such/module.py")) == []

    def test_the_command_covers_every_file_found(self, hook) -> None:
        files = hook._find_test_files(pathlib.Path("risk/manager.py"))
        cmd = hook._coverage_command(pathlib.Path("risk/manager.py"), files)
        for path in files:
            assert str(path) in cmd


class TestItActuallyRuns:
    """The point of the exercise — end to end, against the real tree."""

    @pytest.mark.slow
    def test_it_measures_risk_manager_without_an_import_error(self, hook) -> None:
        pct, output = hook._run_coverage(
            pathlib.Path("risk/manager.py"), [pathlib.Path("tests/unit/test_risk_manager.py")]
        )
        assert "cannot load module more than once" not in output, "the numpy double-load is back:\n" + output[-2000:]
        assert pct is not None, "coverage still could not be measured:\n" + output[-2000:]
        assert 0.0 < pct <= 100.0


class TestNestedPackagesWhoseParentImportsNumpy:
    """`--cov=risk` is single-segment and was never the whole story.

    `find_spec("risk.manager")` never has to execute a parent, because `risk`
    has none — so the previous fix (dotted *package* name) happened to work for
    every module the earlier test class checked. It does not work for a module
    whose immediate package has a PARENT: `find_spec("data_layer.feeds.macro")`
    must import `data_layer` and `data_layer.feeds` to read their `__path__`,
    and `data_layer/feeds/__init__.py` imports pandas/numpy — so this is the
    exact defect this gate exists to catch: `data_layer/feeds/macro/`, one of
    17 distinct package targets (56 files, measured 2026-09-19 across
    `data_layer/`, `ml/`, `risk/compliance/`, `brokers/prop_firms/` and
    `analysis/patterns/`) that a dotted `--cov=` target could never measure.

    `test_the_dotted_form_is_the_disease_not_a_hypothesis` is the positive
    control: it proves the harness used below can actually observe the
    ImportError when it is really there, by deliberately asking coverage for
    the dotted form and watching it fail — so `test_it_measures_a_module_whose_
    *_parent_package_imports_numpy`'s green result means the fix, not a
    harness that never exercised the failure path.
    """

    MODULE = pathlib.Path("data_layer/feeds/macro/store_bridge.py")
    TEST_FILE = pathlib.Path("tests/unit/test_macro_bridge_staleness.py")

    def _run_with_target(self, hook, target: str) -> tuple[str, str]:
        """Run the gate's own subprocess plumbing against an explicit `--cov=` target.

        Reuses `_coverage_command`'s argument list (timeouts, isolation flags,
        report format) and only swaps the `--cov=` entry, so this differs from
        `_run_coverage` in exactly the one variable under test.
        """
        import os as _os
        import subprocess as _sp
        import tempfile as _tf

        cmd = hook._coverage_command(self.MODULE, [self.TEST_FILE])
        cmd = [f"--cov={target}" if a.startswith("--cov=") else a for a in cmd]
        with _tf.TemporaryDirectory(prefix="hopefx-cov-test-") as scratch:
            env = {**_os.environ, "CI_FAST": "1", "COVERAGE_FILE": str(pathlib.Path(scratch) / ".coverage")}
            result = _sp.run(cmd, check=False, capture_output=True, text=True, timeout=60, env=env)  # nosec B603
            return result.stdout, result.stderr

    @pytest.mark.slow
    def test_the_dotted_form_is_the_disease_not_a_hypothesis(self, hook) -> None:
        """Positive control: the OLD (dotted) target really does poison numpy.

        Without this, a green result below could mean either "fixed" or "this
        harness never actually ran the failing path" — indistinguishable from
        the outside, and this repository's most common defect shape (see
        `hopefx-dead-controls`).
        """
        dotted = ".".join(self.MODULE.parts[:-1])  # "data_layer.feeds.macro"
        stdout, stderr = self._run_with_target(hook, dotted)
        combined = stdout + stderr
        assert "cannot load module more than once per process" in combined, (
            f"expected the dotted target {dotted!r} to reproduce the numpy "
            f"double-load; the harness observed nothing, so it cannot be "
            f"trusted to prove the fix either:\n{combined[-2000:]}"
        )

    @pytest.mark.slow
    def test_it_measures_a_module_whose_parent_package_imports_numpy(self, hook) -> None:
        """The fix: `_coverage_target` now returns a directory path, and this
        exact reproduction from the finding (`--cov=data_layer.feeds.macro`
        crashing conftest collection) is gone.
        """
        pct, output = hook._run_coverage(self.MODULE, [self.TEST_FILE])
        assert "cannot load module more than once" not in output, (
            "the numpy double-load is back for a nested package:\n" + output[-2000:]
        )
        assert pct is not None, "coverage still could not be measured:\n" + output[-2000:]
        assert 0.0 < pct <= 100.0

    def test_the_target_is_a_path_not_a_dotted_name(self, hook) -> None:
        assert hook._coverage_target(self.MODULE) == "data_layer/feeds/macro"


class TestTheParenthesisedMultilineImport:
    """The fourth import form — and it silently exempted `invariants/`.

    `_imports_module`'s package-form check runs PER LINE:

        return any(prefix in line and pattern.search(line.split(prefix, 1)[1]) ...)

    For the form this repository actually uses for its constitutional predicates

        from invariants import (
            integrations as integ,
        )

    the line carrying the prefix is `from invariants import (`, and splitting on
    the prefix leaves `"("`. The stem is on a LATER line, so the search fails and
    the file is not paired.

    Measured before the fix:
      * `hook._imports_module(<test_invariants_platform.py>, invariants/integrations.py)` -> False
      * `_find_test_files(invariants/integrations.py)` -> [] — NO paired tests, so
        the gate skipped the module entirely and reported Passed. It was never
        measured; it did not pass a measurement.
      * 21 source modules were unpaired for this reason, 20 of them `invariants/*`
        — the safety predicates of a money-moving system, silently exempt.

    The docstring said "Three forms, and the third is the one the first version
    missed." This is the fourth.
    """

    def _platform_test_text(self) -> str:
        return (REPO / "tests" / "unit" / "test_invariants_platform.py").read_text()

    def test_the_form_this_repo_uses_for_invariants_is_recognised(self, hook):
        assert hook._imports_module(self._platform_test_text(), pathlib.Path("invariants/integrations.py"))

    def test_a_synthetic_parenthesised_import_is_recognised(self, hook):
        text = "from invariants import (\n    constitution,\n    integrations as integ,\n)\n"
        assert hook._imports_module(text, pathlib.Path("invariants/integrations.py"))

    def test_it_does_not_pair_a_sibling_it_never_named(self, hook):
        """The positive control that matters — the per-line rule exists to stop
        `from invariants import` pulling every test into every module's run.
        Widening to the block must not widen to the whole package."""
        text = "from invariants import (\n    constitution,\n)\n"
        assert not hook._imports_module(text, pathlib.Path("invariants/integrations.py"))

    def test_the_invariants_package_is_actually_paired_now(self, hook):
        """The blast radius, asserted rather than described."""
        unpaired = [
            p.as_posix()
            for p in sorted((REPO / "invariants").glob("*.py"))
            if p.name != "__init__.py" and not hook._find_test_files(pathlib.Path("invariants") / p.name)
        ]
        assert not unpaired, f"{len(unpaired)} invariants module(s) still have no paired test: {unpaired[:5]}"
