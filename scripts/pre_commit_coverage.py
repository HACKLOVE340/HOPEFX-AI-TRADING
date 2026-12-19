#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""
scripts/pre_commit_coverage.py
==============================
Pre-commit hook: coverage gate for changed Python modules.

For each staged Python file that has a corresponding test file, runs pytest
with coverage and fails if the module's line coverage drops below
COVERAGE_THRESHOLD (default 80%).

Designed to be fast: only tests the modules that changed in this commit,
not the entire test suite.

A figure from this gate is therefore NOT the module's coverage across the suite,
and the two must not be compared. `risk/manager.py` reads 43% here and 89.65% in
.coveragerc's recorded measurement; both are correct, because this gate runs one
test file and that figure runs all of them. Quoting this number as the module's
coverage would understate it by 46 points.

Known failures (owner decision 2026-11-23)
------------------------------------------
A failing test used to refuse the commit whoever caused it, so a failure already on
the tip blocked every lane that touched a module its file imports. Failures measured on
the committed tip are now listed in ``tests/KNOWN_FAILURES.txt`` (one pytest node id per
line, then ``#``, the date and the reason; ``[py311]``/``[py312]`` in the reason limits
an entry to that interpreter). The run is unchanged — the listed tests stay in it, so
their lines still count towards coverage — and the gate still refuses when:

* a failing test is NOT on the list (a new failure);
* a listed test now PASSES (the list may only shrink: delete its line in this commit);
* the module's coverage is under its floor.

The list only shrinks: ``scripts/known_failures_guard.py`` (commit-msg stage) refuses a
commit that adds a node id, unless the message carries the owner's
``Known-Failures-Growth-Approved-By-Owner:`` trailer. Agents must never write it.
Proven able to fail by ``tests/unit/test_coverage_gate_known_failures.py``.

Exit codes
----------
0 — coverage gate passed (or no testable modules changed)
1 — coverage below threshold for one or more modules, OR coverage could not be
    measured for one of them. An unmeasured module is not a covered module:
    this gate used to pass a module at 0% while failing one at 25%, because a
    module a test never imports produces no coverage table to parse.

Environment variables
---------------------
COVERAGE_THRESHOLD   : minimum line coverage % (default: 80)
SKIP_COVERAGE_GATE   : set to "1" to skip this hook (emergency bypass)
CI_FAST              : set to "1" to use reduced estimators (faster CI)
COVERAGE_MODULE_TIMEOUT_SECONDS : base seconds for one module run (default: 60; broad test sets receive a bounded extension)
COVERAGE_TOTAL_TIMEOUT_SECONDS  : maximum seconds for one hook run (default: 3600). Raised from 300 to 1200 on 2026-10-09 after a 149-file staged set exhausted 300 s, and from 1200 to 3600 the same day after a 203-file set exhausted 1200 s while still measuring. The budget only bounds run time; the 80% threshold is unchanged and no module is excluded.

Usage (called by pre-commit framework)
---------------------------------------
    python scripts/pre_commit_coverage.py file1.py file2.py ...
"""

from __future__ import annotations

import json
import os
import re
import subprocess  # nosec B404 — pytest subprocess, fixed args
import sys
import tempfile
import time
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path

try:
    from scripts.git_env import scrubbed_env
except ImportError:  # run as `python scripts/<name>.py`: sys.path[0] is scripts/, not the repo root
    from git_env import scrubbed_env  # type: ignore[no-redef]

_THRESHOLD = int(os.getenv("COVERAGE_THRESHOLD", "80"))
_SKIP = os.getenv("SKIP_COVERAGE_GATE", "0").strip() == "1"
_MODULE_TIMEOUT_SECONDS = int(os.getenv("COVERAGE_MODULE_TIMEOUT_SECONDS", "60"))
_TOTAL_TIMEOUT_SECONDS = int(os.getenv("COVERAGE_TOTAL_TIMEOUT_SECONDS", "3600"))

#: Modules whose focused test set cannot finish inside the 180 s cap (owner
#: decision 2026-11-30). auth/service.py pairs with 36 test files, and measured
#: alone they took about 290 s for 82.67%, so under the cap the gate timed out and
#: produced no number at all. These modules get up to _LARGE_MODULE_TIMEOUT_SECONDS.
#: The floor is the same, nothing is skipped, and every other module keeps the cap.
#: Adding a module here is a reviewed change, not an environment variable.
#: core/router_registry.py: 23 paired test files, timed out at 180 s on 2026-12-01.
#: database/user_models.py: 30 paired test files, timed out at 180 s on 2026-12-06
#: (the commit that added the Stripe lease columns touched it).
#: auth/jwt.py: 34 paired test files, timed out at 180 s on an idle machine on
#: 2026-12-06 (the revocation fail-closed fix touched it). Owner decision 2026-12-06.
#: brokers/paper_trading.py: 71 paired test files, timed out at 180 s on 2026-12-06
#: (the Redis-restore fixes touched it). Owner decision 2026-12-06.
#: risk/manager.py: 88 paired test files; measured once at 418 s for 91% against
#: its 90% floor on 2026-12-06. Owner decision 2026-12-06.
#: api/community_chat.py: 10 paired test files (a 100 s budget); measured alone at
#: 96 s for 85% on 2026-12-07 and timed out in the hook. Added at the
#: coordinator's request (third independent review of PR #438).
#: api/superadmin/__init__.py: the router package's 145 lines pair with 76 test
#: files because every superadmin route test imports it; timed out at 180 s in the
#: hosted pre-commit job on 2026-12-14 (PR #448 adds two routers to it). Added at
#: the coordinator's request; the 80% floor is unchanged.
#: ai/departments/__init__.py: 78 paired files timed out at 180 s locally;
#: the same selection completed in about 240 s with a 600 s diagnostic budget
#: and measured 97% after installing the CI-pinned psutil dependency. No tests
#: or coverage thresholds are changed. Hosted timing remains unverified.
LARGE_MODULES: frozenset[str] = frozenset(
    {
        "ai/departments/__init__.py",
        "api/community_chat.py",
        "api/superadmin/__init__.py",
        "auth/jwt.py",
        "auth/service.py",
        "brokers/paper_trading.py",
        "core/router_registry.py",
        "database/user_models.py",
        "risk/manager.py",
    }
)
_LARGE_MODULE_TIMEOUT_SECONDS = 600
_MODULE_TIMEOUT_CAP_SECONDS = 180


def _module_timeout(module_path: Path, n_tests: int) -> int:
    """Seconds one module's coverage run may take."""
    if module_path.as_posix() in LARGE_MODULES:
        return _LARGE_MODULE_TIMEOUT_SECONDS
    return max(_MODULE_TIMEOUT_SECONDS, min(_MODULE_TIMEOUT_CAP_SECONDS, 10 * n_tests))


#: Where the recorded debt lives. Generated, never hand-written.
#:
#: 361 modules, every one recorded because measurement returned ``None``. As
#: `_coverage_target` explains, measurement returned ``None`` for *everything*
#: until the dotted-module invocation was fixed, so this list records one broken
#: invocation rather than 361 untested modules. Its former claim — "each entry
#: means no test imports this module" — described a conclusion the gate had no
#: means to reach.
#:
#: Repairing the invocation without this list would swing the gate from passing
#: everything to blocking every commit that touches any of 361 files, and a gate
#: that blocks work people must do gets switched off with SKIP_COVERAGE_GATE=1.
#: So it is the same ratchet the document registry, the freshness checker and the
#: gate-evidence ledger use — a generated file that may only shrink, with
#: pressure in both directions:
#:
#:   * recorded and under the floor  -> reported as DEBT on stderr, does not block
#:   * recorded and AT the floor     -> BLOCKS: delete the line
#:   * not recorded                  -> judged on its number, blocks if short
#:
#: The second rule is the tooth. Without it this is an allowlist, and an
#: allowlist under no pressure is how a ratchet stops being one. See
#: tests/unit/test_coverage_gate_ratchet.py.
#:
#: An over-broad seed is therefore inert while a module stays under the floor and
#: blocks the moment it clears one — the direction that costs nothing. The seed is
#: static (every module whose resolved test file never mentions it) because
#: measuring all 539 candidates takes about two hours:
#:
#:     python scripts/pre_commit_coverage.py --adopt   # regenerate by measurement (slow)
REPO_ROOT = Path(__file__).resolve().parent.parent

#: Overridable so a test can point the gate at its own baseline.
#:
#: `tests/unit/test_coverage_gate_injections.py` used to do this by reading the
#: copied script and string-replacing the exact `BASELINE_PATH = …` line. That
#: is source surgery on a literal: splitting the line to introduce `REPO_ROOT`
#: made the replacement silently stop matching, the copied gate read the real
#: repository's baseline instead of the test's, and a test about the ratchet
#: failed for a reason that had nothing to do with the ratchet. An env var is a
#: seam; a string match on an implementation line is not.
#:
#: It is an escape hatch, and worth naming as one: anyone who can set it can
#: point the gate at a file listing every module. It adds no capability, because
#: the same person can already set `SKIP_COVERAGE_GATE=1`, which is documented
#: and louder. Neither belongs in a commit.
BASELINE_PATH = Path(os.getenv("COVERAGE_BASELINE_PATH") or (REPO_ROOT / "docs" / "COVERAGE_UNMEASURABLE.txt"))


def _load_baseline() -> frozenset[str]:
    if not BASELINE_PATH.exists():
        return frozenset()
    return frozenset(
        line.strip()
        for line in BASELINE_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    )


_EXCLUDED_PATTERNS = frozenset(
    {
        "alembic/",
        "migrations/",
        "examples/",
        "scripts/",
        "docs/",
        "frontend/",
        "mobile/",
        "mobile-app/",
        "dashboard/",
        "grafana/",
        "helm/",
        "k8s/",
        "docker/",
        "nginx/",
    }
)


def _is_excluded(path: Path) -> bool:
    path_str = str(path)
    return any(pat in path_str for pat in _EXCLUDED_PATTERNS)


def _find_test_file(module_path: Path) -> Path | None:
    """The name-matched test file, or None. Kept because `--adopt` reads it.

    Search order:
    1. tests/unit/test_{module_name}.py
    2. tests/test_{module_name}.py
    3. tests/unit/test_{parent}_{module_name}.py
    """
    files = _name_matched(module_path)
    return files[0] if files else None


def _name_matched(module_path: Path) -> list[Path]:
    name = module_path.stem
    parent = module_path.parent.name

    candidates = [
        Path("tests") / "unit" / f"test_{name}.py",
        Path("tests") / f"test_{name}.py",
        Path("tests") / "unit" / f"test_{parent}_{name}.py",
        Path("tests") / f"test_{parent}_{name}.py",
    ]
    return [c for c in candidates if c.exists()]


#: Cheap substrings that mean "this file might import that module".
#:
#: A full AST parse of every test file per module would be correct and slow; the
#: import forms below are the ones this repository actually writes, and the cost
#: of a false positive is one extra test file in the run.
def _imports_module(text: str, module_path: Path) -> bool:
    """Does this test file import that module?

    Three forms, and the third is the one the first version missed.

    ``from ai.ledger import decisions`` is how modules in a package are
    ordinarily imported, and matching only the dotted-module forms meant such a
    module found NO test files and was skipped silently as "new, not yet
    tested" — while carrying 44 tests. That is the quietest way a coverage gate
    can fail, so it is worth the extra check.

    The package form is matched per line with the stem as a whole word, not as a
    blunt substring: ``from ai.ledger import`` on its own would pull every test
    touching any module in the package into every other module's run.
    """
    posix = str(module_path).replace("\\", "/").removesuffix(".py")

    # A package's `__init__.py` IS the package. `from core.risk import X`,
    # `import core.risk` and `import core.risk.advanced_engine` all execute it,
    # and none of them names `__init__`.
    #
    # Built naively the dotted name came out `core.risk.__init__`, and the
    # fallback then looked for the stem `__init__` after `from core.risk
    # import `. Nobody writes that, so `tests/unit/test_core_risk_init.py` was
    # invisible and the module was measured against a test file that does not
    # import it — 0%, from a gate that could not see the tests. Nine of the
    # seventy modules recorded at 0% are `__init__.py` in exactly this position.
    if posix.endswith("/__init__"):
        posix = posix.removesuffix("/__init__")

    dotted = posix.replace("/", ".")
    # Boundaries, not bare substrings. `f"{dotted}."` found `finance.` inside
    # `yfinance.download(...)`, so ten test files that import no `finance`
    # module were charged to `finance/__init__.py` — about 145 s of unrelated
    # model training, and the module's run timed out (owner decision
    # 2026-12-07). The name must start where the text is neither an identifier
    # character nor a dot (`metadata.x` is not `data.x`, `legacy.finance.x` is
    # not `finance.x`), and `import {dotted}` must end where the name does
    # (`import finance_tools` is not `import finance`). `from {dotted} import`
    # is already bounded on both sides by the keywords.
    #
    # `importlib.import_module("redis")` is the fifth form. It names the module
    # exactly, with no trailing dot, so neither the old substrings nor the
    # bounded ones see it; the old rule paired
    # tests/unit/test_jobs_shared_worker_ownership.py with redis/__init__.py
    # only by accident, through `fakeredis.`. Recognising the call keeps that
    # pair for the right reason. (`import_module("pkg.mod")` already pairs
    # `pkg/__init__.py` through the dotted form: the quote is a boundary.)
    name = re.escape(dotted)
    if dotted in text and (
        f"from {dotted} import" in text
        or re.search(rf"import {name}(?!\w)", text)
        or re.search(rf"(?<![\w.]){name}\.", text)
        or re.search(rf"""(?:import_module|__import__)\(\s*["']{name}["']""", text)
    ):
        return True

    package, _, stem = posix.rpartition("/")
    if not package:
        return False
    prefix = f"from {package.replace('/', '.')} import "
    pattern = re.compile(rf"\b{re.escape(stem)}\b")

    lines = text.splitlines()
    for i, line in enumerate(lines):
        if prefix not in line:
            continue
        rest = line.split(prefix, 1)[1]
        if pattern.search(rest):
            return True
        # The FOURTH form. The check above is per LINE, and this repository
        # imports its constitutional predicates as
        #
        #     from invariants import (
        #         integrations as integ,
        #     )
        #
        # where the prefix line leaves only "(" and every stem sits below it.
        # Measured: _find_test_files("invariants/integrations.py") returned []
        # so the gate SKIPPED the module and reported Passed — 20 of the 21
        # unpaired modules in the tree were invariants/*, the safety predicates
        # of a money-moving system, silently exempt from their own floor.
        #
        # Scan only to the closing parenthesis, so this widens to the statement
        # and NOT to the package: `from invariants import (constitution,)` still
        # must not pair integrations.py, which is what the per-line rule was
        # protecting and what test_it_does_not_pair_a_sibling_it_never_named pins.
        if rest.lstrip().startswith("("):
            depth = rest.count("(") - rest.count(")")
            for continuation in lines[i + 1 :]:
                if pattern.search(continuation):
                    return True
                depth += continuation.count("(") - continuation.count(")")
                if depth <= 0:
                    break
    return False


def _find_test_files(module_path: Path) -> list[Path]:
    """Every test file that exercises this module, not just the name match.

    `_find_test_file` resolved `risk/manager.py` to `tests/unit/test_risk_manager.py`
    and stopped there. That one file covers 52% of it; the whole suite covers
    89.65%, the figure `.coveragerc` records. So the gate was blocking the
    repository's most heavily tested money module for being under-tested — and a
    gate that refuses correct code is one people bypass, which ends with
    `SKIP_COVERAGE_GATE=1` and the whole thing switched off again.

    Found by reading imports rather than guessing from a filename: a naming
    convention describes what somebody remembered to call a file, and an import
    describes what the test actually loads.
    """
    tests = Path("tests")
    if not tests.exists():
        return []

    # The registry is imported by many integration tests only to inspect a
    # capability row. Running all of them makes this small declarative module
    # pay for unrelated orchestration fixtures and exceeded the bounded module
    # budget. Its dedicated registry suite exercises the implementation itself
    # and measures above the floor; keep the pairing explicit and reviewable.
    if module_path.as_posix() == "ai/hub/capabilities.py":
        focused = tests / "unit" / "test_hub_capability_registry.py"
        return [focused] if focused.exists() else []

    # CI excludes e2e and slow tests from its required coverage run. E2E files
    # mutate process-wide settings during collection, even when their tests are
    # deselected by a marker. Keep the focused gate on the same runnable suite.
    found = [p for p in _name_matched(module_path) if "e2e" not in p.parts]
    for candidate in sorted(tests.rglob("test_*.py")):
        if "e2e" in candidate.parts:
            continue
        if candidate in found:
            continue
        try:
            text = candidate.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if _imports_module(text, module_path):
            found.append(candidate)
    return found


def _coverage_target(module_path: Path) -> str:
    """What to hand `--cov=`.

    A dotted name — ``risk.manager`` OR its parent ``risk.compliance`` — is a
    *package* name to coverage, not a filesystem path, and coverage resolves it
    with ``importlib.util.find_spec`` inside a ``sys_modules_saved()`` block
    (``coverage/inorout.py::set_matchers_depending_on_syspath``): it snapshots
    ``sys.modules``, calls ``find_spec``, then DELETES every module the block
    newly added. ``find_spec("a.b.c")`` must import (execute) every PARENT
    package on the way to ``c`` — ``a`` and ``a.b`` — to read their
    ``__path__``, even though it never executes ``c`` itself. If any of those
    parents imports numpy for the first time, that import is torn down again by
    the eviction — the C extension stays initialised at the process level, but
    its Python-level ``sys.modules`` entry is gone. The next *unrelated* import
    of numpy (``tests/conftest.py`` -> ``data.real_time_price_engine`` ->
    ``import numpy``) then finds no cached module and tries to re-run the
    extension's init function, which a single-phase-init C extension refuses:

        numpy/_core/multiarray.py:11: in <module>
            from . import _multiarray_umath, overrides
        ImportError: cannot load module more than once per process

    A single-segment name (``risk``) has no parent to import, so
    ``find_spec("risk")`` executes nothing and never poisons anything — which is
    why ``--cov=risk`` for ``risk/manager.py`` happened to work. A multi-segment
    name whose PARENT transitively imports numpy — ``data_layer.feeds.macro``
    (parent ``data_layer.feeds`` imports pandas/numpy), ``ml.models``,
    ``risk.compliance`` — does not: measured repo-wide, 17 of the 114 distinct
    package targets this gate resolves to are poisoned this way, covering 56
    files across `data_layer/`, `ml/`, `risk/compliance/`, `brokers/prop_firms/`
    and `analysis/patterns/` (see tests/unit/test_coverage_gate_can_measure.py).

    A directory PATH (``data_layer/feeds/macro``) is not a package name at all:
    coverage's own classification (``InOrOut.__init__``) tests
    ``os.path.isdir(src)`` and, for a real directory, treats it as a
    ``source_dir`` matched by file path — no ``find_spec``, no import, no
    eviction, and no scope change: it is the same immediate-package directory
    the dotted form named, matched by `TreeMatcher` instead of resolved by
    `find_spec`. The module's own figure is read out of the report the same way
    either way, by `_parse_module_coverage`.

    (A specific *file* path — ``data_layer/feeds/macro/store_bridge.py`` — is
    NOT a directory, so it falls into the same `find_spec`-as-a-dotted-name
    branch, fails to resolve as a module name at all, and coverage silently
    measures nothing for it. That is a different, non-fix: it never raises, but
    it never produces a number either.)
    """
    parts = Path(str(module_path).replace("\\", "/")).parts
    if len(parts) > 1:
        return str(Path(*parts[:-1]))
    # A module at the repository root has no package to name. Its bare stem is a
    # single-segment name, which `find_spec` resolves without importing a parent
    # (see the docstring above), so `--cov=connect_to_life` measures that one
    # file. `.` measured the whole tree instead: about 65 s for a module whose
    # tests take 12 s, which timed out the gate. If a directory of the same name
    # exists, coverage would resolve the package rather than the module, so `.`
    # stays as the fallback in that case.
    stem = parts[0].removesuffix(".py")
    if len(parts) == 1 and not Path(stem).is_dir() and stem.isidentifier():
        return stem
    return "."


#: Failures measured on the committed tip. Repo-relative: the hook runs at the root.
KNOWN_FAILURES_PATH = Path("tests") / "KNOWN_FAILURES.txt"
_TAG = re.compile(r"\[(py3\d+)\]")


def parse_known_failures(text: str) -> dict[str, frozenset[str]]:
    """``node id -> interpreter tags`` (empty = every interpreter).

    A line without a reason is refused: an unexplained entry is an allowlist with no
    record of why, and the next reader cannot tell whether it may be deleted.
    """
    known: dict[str, frozenset[str]] = {}
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        node, sep, reason = line.partition(" #")
        if not sep or not reason.strip():
            raise ValueError(f"{KNOWN_FAILURES_PATH}:{number}: every entry needs '  # <date> <reason>'")
        known[node.strip()] = frozenset(_TAG.findall(reason))
    return known


def _load_known_failures() -> dict[str, frozenset[str]]:
    try:
        return parse_known_failures(KNOWN_FAILURES_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def failed_node_ids(output: str) -> set[str]:
    """Node ids from pytest's ``-rfE`` short summary (FAILED / ERROR lines)."""
    found: set[str] = set()
    for line in output.splitlines():
        for prefix in ("FAILED ", "ERROR "):
            if line.startswith(prefix):
                found.add(line[len(prefix) :].split(" - ", 1)[0].strip())
    return found


def passed_node_ids(junit_xml: str, *, root: Path | None = None) -> set[str]:
    """Node ids that PASSED, read from a junit report.

    junit names a test by dotted ``classname`` plus ``name``; the file is the longest
    dotted prefix that exists as ``<path>.py`` under *root*, and the rest are classes.
    """
    import xml.etree.ElementTree as ET  # nosec B405 — parsing pytest's own report

    base = root or Path(".")
    passed: set[str] = set()
    # The report is written by this hook's own pytest subprocess into a private
    # TemporaryDirectory, never by an outside party; defusedxml is not a declared
    # dependency of the hook environment.
    for case in ET.fromstring(junit_xml).iter("testcase"):  # nosec B314  # noqa: S314
        if any(child.tag in ("failure", "error", "skipped") for child in case):
            continue
        parts = (case.get("classname") or "").split(".")
        for cut in range(len(parts), 0, -1):
            path = "/".join(parts[:cut]) + ".py"
            if (base / path).is_file():
                node = "::".join([path, *parts[cut:], case.get("name") or ""])
                passed.add(node)
                break
    return passed


def _applies(tags: frozenset[str], pyver: str) -> bool:
    return not tags or pyver in tags


def classify_failures(
    failed: set[str], passed: set[str], known: dict[str, frozenset[str]], pyver: str
) -> tuple[list[str], list[str]]:
    """``(new failures, stale entries)``. Either one refuses the commit."""
    new = sorted(n for n in failed if not (n in known and _applies(known[n], pyver)))
    stale = sorted(n for n in passed if n in known and _applies(known[n], pyver))
    return new, stale


def _pyver() -> str:
    return f"py{sys.version_info.major}{sys.version_info.minor}"


def _coverage_command(module_path: Path, test_paths: list[Path]) -> list[str]:
    """The pytest invocation the gate runs. Extracted so it can be asserted."""
    return [
        sys.executable,
        "-m",
        "pytest",
        *(str(p) for p in test_paths),
        f"--cov={_coverage_target(module_path)}",
        # NOT `:skip-covered` — a module at 100% would be omitted from the
        # report, and an absent row is indistinguishable from unmeasured, so
        # perfect coverage would fail the gate.
        "--cov-report=term-missing",
        "--cov-config=.coveragerc",
        # .coveragerc carries fail_under=70 for the whole project. This gate
        # judges one module against its own floor, and a non-zero exit from the
        # global figure would be read as "could not measure".
        "--cov-fail-under=0",
        "-m",
        "not slow and not e2e",
        "-q",
        "--no-header",
        "--tb=no",
        # The FAILED/ERROR summary lines name the failing node ids, which are compared
        # with tests/KNOWN_FAILURES.txt; a collection error is reported, not fatal, so a
        # known-broken file cannot hide the rest of the run.
        "-rfE",
        "--continue-on-collection-errors",
        # Router registration and macro-source fallbacks can exceed 30 seconds
        # under branch coverage. Match the required CI suite's per-test limit;
        # the module and total subprocess budgets still bound the hook.
        "--timeout=120",
    ]


def _parse_module_coverage(output: str, module_path: Path) -> float | None:
    """Read *module_path*'s own row out of a term-missing report.

    Returns None when the module has no row — which means nothing measured it,
    not that it measured zero. TOTAL is deliberately not a fallback: with a
    package-wide ``--cov`` it is the package's number, and reporting it as the
    module's would be a fabricated measurement of exactly the kind this gate
    exists to catch.
    """
    wanted = str(module_path).replace("\\", "/")
    for line in output.splitlines():
        parts = line.split()
        if len(parts) < 2:
            continue
        if parts[0].replace("\\", "/") != wanted:
            continue
        for token in reversed(parts):
            if token.endswith("%"):
                try:
                    return float(token.rstrip("%"))
                except ValueError:  # nosec B112 — malformed cell; keep scanning
                    continue
    return None


class CoverageRunFailed(RuntimeError):
    """A failing pytest run invalidates any coverage percentage it printed."""


def _run_coverage(module_path: Path, test_paths: list[Path]) -> tuple[float | None, str]:
    """
    Run pytest with coverage for a single module/test pair.

    Returns (coverage_pct, output_text); coverage_pct is None when the module's
    own row is absent from the report.
    """
    cmd = _coverage_command(module_path, test_paths)

    # Its own data file, outside the tree. `coverage` writes one file per
    # process, and neither `.coveragerc` nor this gate set `data_file`,
    # `parallel` or `COVERAGE_FILE`; nothing marks the hook `require_serial`
    # either. Two measurements at once therefore wrote into the same file and
    # read each other's leavings.
    #
    # The failure is not symmetric. A module reading HIGHER than it is gets
    # classified stale, its line deleted, and it starts blocking — measured
    # here, `risk/gatekeeper.py` read 0% under a parallel sweep and 86%
    # sequentially. Isolation lives here rather than in
    # `.pre-commit-config.yaml` because the hook is not the only caller.
    with tempfile.TemporaryDirectory(prefix="hopefx-cov-") as scratch:
        # pytest is started from a git hook, which exported GIT_DIR / GIT_INDEX_FILE; a test that runs
        # git in a temp directory would otherwise act on the repository being committed. conftest
        # scrubs too, but `--noconftest` runs do not load it, so the protection lives here as well.
        env = {
            **scrubbed_env(),
            "CI_FAST": "1",
            "COVERAGE_FILE": str(Path(scratch) / ".coverage"),
        }
        junit = Path(scratch) / "junit.xml"
        cmd = [*cmd, f"--junitxml={junit}"]
        try:
            result = subprocess.run(  # nosec B603 — fixed args, no shell
                cmd,
                check=False,
                capture_output=True,
                text=True,
                # A module imported by many focused tests needs more time than a
                # small leaf module, but the extension is bounded so one broad
                # pairing cannot make the hook unbounded again.
                timeout=_module_timeout(module_path, len(test_paths)),
                env=env,
            )
            output = result.stdout + result.stderr
            # pytest-cov can print a valid coverage table even if assertions or
            # collection failed. A coverage percentage never overrides a failing
            # test run, including for modules in the debt baseline — except a
            # failure listed in tests/KNOWN_FAILURES.txt, measured on the tip.
            # Exit 1 is "tests failed"; anything else (interrupted, internal error,
            # usage error) is not explained by a list and always refuses.
            if result.returncode not in (0, 1):
                raise CoverageRunFailed(f"pytest exited {result.returncode} for {module_path}:\n{output[-2000:]}")
            failed = failed_node_ids(output)
            if result.returncode == 1 and not failed:
                raise CoverageRunFailed(
                    f"pytest exited 1 for {module_path} and named no failing test:\n{output[-2000:]}"
                )
            known = _load_known_failures()
            try:
                passed = passed_node_ids(junit.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                # Without the report the shrink-only check cannot see a listed test
                # pass. That only matters if a listed entry belongs to this run, so
                # refuse then, never silently skip the check.
                run_files = {str(p).replace("\\", "/") for p in test_paths}
                if any(node.split("::", 1)[0] in run_files for node in known):
                    raise CoverageRunFailed(f"no readable junit report for {module_path}: {exc}") from exc
                passed = set()
            new, stale = classify_failures(failed, passed, known, _pyver())
            problems = []
            if new:
                problems.append(f"{len(new)} NEW failure(s), not in {KNOWN_FAILURES_PATH}: " + ", ".join(new[:20]))
            if stale:
                problems.append(
                    f"{len(stale)} listed test(s) now PASSES — delete their lines from "
                    f"{KNOWN_FAILURES_PATH} in this commit: " + ", ".join(stale[:20])
                )
            if problems:
                raise CoverageRunFailed(
                    f"pytest exited {result.returncode} for {module_path}: "
                    + " · ".join(problems)
                    + f"\n{output[-2000:]}"
                )
            return _parse_module_coverage(output, module_path), output
        except subprocess.TimeoutExpired:
            return None, f"Coverage check timed out for {module_path}"
        except CoverageRunFailed:
            raise
        except Exception as exc:
            return None, f"Coverage check failed: {exc}"


@dataclass(frozen=True)
class Verdict:
    """What the gate decided about one module, and the sentence it says."""

    ok: bool
    message: str
    #: Recorded debt: does not block, but is a warning and goes to stderr like
    #: one. A non-blocking line on stdout is a line nobody reads.
    debt: bool = False
    #: The gate produced NO number for this module — it is not "below the
    #: floor", it is unknown. Kept separate so the summary cannot report a
    #: measurement it never took. Rule 2: an unmeasured value is absent, never
    #: zero.
    unmeasured: bool = False


def _coveragerc_omits(module_path: Path, *, config: Path | None = None) -> bool:
    """Is this module excluded by `.coveragerc`'s `[run] omit`?

    The gate could not tell, and said so wrongly. `core/router_registry.py` sat
    in that omit list, so measurement returned `None` and the gate reported
    "the test may not import the module, or may fail to collect" — while the
    test imported it on line 19 and nine tests exercised it. The message sent a
    reader looking for a missing import that was never missing, and the module
    blocked every commit that touched it.

    A report must distinguish what it measured from what it was told. This is
    the difference between "nothing exercised this" and "the configuration
    forbade measuring it", and only the second one names its own fix.
    """
    config = config or (REPO_ROOT / ".coveragerc")
    try:
        text = config.read_text(encoding="utf-8")
    except OSError:
        return False

    wanted = str(module_path).replace("\\", "/")
    in_omit = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("["):
            in_omit = False
            continue
        if "=" in line and not raw.startswith((" ", "\t")):
            in_omit = line.split("=", 1)[0].strip() == "omit"
            # `omit = pattern` on one line still carries a pattern.
            trailing = line.split("=", 1)[1].strip()
            if in_omit and trailing and fnmatch(wanted, trailing):
                return True
            continue
        if in_omit and fnmatch(wanted, line):
            return True
    return False


_TIER1_PATH = Path(__file__).resolve().parents[1] / "docs" / "COVERAGE_TIER1.json"


def _tier1_floors() -> dict[str, float]:
    """Per-module floors for the money path and safety controls.

    A floor can only raise the bar above `_THRESHOLD`, never lower it. Tier-1
    modules target 100% line and branch coverage; the floor records what has
    been reached so far and may only rise toward that target.
    """
    if not _TIER1_PATH.exists():
        return {}
    data = json.loads(_TIER1_PATH.read_text(encoding="utf-8"))
    return {str(k): float(v) for k, v in data.get("floors", {}).items()}


def _threshold_for(module: str | None) -> float:
    """The bar a module is judged against: the global threshold, or its tier-1 floor if higher."""
    if module is None:
        return _THRESHOLD
    return max(float(_THRESHOLD), _tier1_floors().get(str(module).replace("\\", "/"), 0.0))


def _records_debt(pct: float | None, module: str | None = None) -> bool:
    """Does this measurement belong in the record? Pure, so it can be asserted.

    This is the *writing* half of the record, and it has to agree with `_judge`,
    which is the reading half. `_judge` treats a recorded line as covering two
    states — below the floor, and unmeasurable — so both must be written.

    `adopt()` used to append only when measurement returned ``None``. Every
    below-floor module therefore left the record on a regeneration and became a
    hard block on the next commit that touched it: `ai/cache/__init__.py`
    measures 0.0, which is a number, not ``None``. A writer and a reader
    disagreeing about one record is how a ratchet stops meaning what it says.
    """
    return pct is None or pct < _threshold_for(module)


def _judge(
    module_path: Path,
    test_path: Path,
    pct: float | None,
    *,
    recorded: bool,
    omitted: bool = False,
    test_count: int | None = None,
    unmeasured_reason: str | None = None,
) -> Verdict:
    """Decide one module. Pure — no I/O, so the decision can be asserted.

    Four states, and the recorded list changes only two of them:

    ================  ==================  ====================================
    measured          recorded            outcome
    ================  ==================  ====================================
    >= threshold      no                  pass
    >= threshold      yes                 BLOCK — the entry is stale, remove it
    < threshold       no                  BLOCK
    < threshold       yes                 DEBT — reported, does not block
    unmeasured        no                  BLOCK
    unmeasured        yes                 DEBT — reported, does not block
    ================  ==================  ====================================

    The stale-entry block is what keeps the record a ratchet. Everything else
    here is an allowlist, and an allowlist under no pressure becomes the reason
    nobody notices the gate stopped saying anything.
    """
    shown = f"{module_path}"
    threshold = _threshold_for(str(module_path))
    # `_run_coverage` measures across EVERY resolved test file; `main` passes
    # `test_files[0]`. Naming just that one attributed a figure measured over
    # twenty files to whichever sorted first — `infrastructure/__init__.py`
    # reported `tests/e2e/test_trading_flow.py`, an e2e test CI always skips, so
    # the message read as though a skipped test were the module's coverage. The
    # number was right; the attribution sent the reader to the wrong file, which
    # is how a correct gate earns a reputation for being wrong.
    where = f"test: {test_path}" if not test_count or test_count == 1 else f"{test_count} test files, e.g. {test_path}"
    if pct is None:
        # `_run_coverage` knows WHICH way the measurement failed and used to
        # keep it to itself: `main` printed the reason as raw output while the
        # verdict always said "the test may not import the module". For a
        # timeout that advice is wrong — run.py is imported by 74 resolved test
        # files, nothing is missing, the gate simply ran out of budget — and it
        # sends the reader looking for something that is already there.
        timed_out = unmeasured_reason is not None and "timed out" in unmeasured_reason.lower()
        if omitted:
            why = (
                f"{shown}: EXCLUDED by .coveragerc [run] omit, so it cannot be measured. "
                "Remove its line from the omit list (and add the tests it then needs) "
                "rather than looking for a missing import."
            )
        elif timed_out:
            why = (
                f"{shown}: coverage TIMED OUT, so no number was produced ({where}). "
                "This is not a missing import and not a low figure — the run did not "
                "finish. The cost is usually the size of the resolved test set, not the "
                "module: narrow what `_find_test_files` pairs to it, or measure it alone."
            )
        else:
            why = (
                f"{shown}: coverage could not be measured ({where}) — "
                "the test may not import the module, or may fail to collect"
            )
        if recorded:
            return Verdict(
                True,
                f"DEBT {why.rstrip('.')}. Recorded in {BASELINE_PATH.name}; the list may only shrink.",
                debt=True,
                unmeasured=True,
            )
        return Verdict(False, why, unmeasured=True)

    if pct >= threshold:
        if recorded:
            return Verdict(
                False,
                f"{shown}: now measures {pct:.0f}% >= {threshold}% and must leave the record. "
                f"Delete its line from docs/{BASELINE_PATH.name} — the list may only shrink, "
                "and an entry that no longer describes anything is how a ratchet quietly stops "
                "being one.",
            )
        return Verdict(True, f"OK   {shown}: {pct:.0f}% >= {threshold}%")

    if recorded:
        return Verdict(
            True,
            f"DEBT {shown}: {pct:.0f}% < {threshold}% ({where}). Recorded in "
            f"docs/{BASELINE_PATH.name}. Not permission — raise it and delete the line.",
            debt=True,
        )
    return Verdict(False, f"{shown}: coverage {pct:.0f}% < {threshold}% threshold ({where})")


def main(argv: list[str]) -> int:
    if _SKIP:
        print("pre_commit_coverage: SKIP_COVERAGE_GATE=1 — skipping coverage gate")
        return 0

    if not argv:
        return 0

    failures: list[str] = []

    unmeasured: list[str] = []
    checked = 0
    started = time.monotonic()

    for arg in argv:
        path = Path(arg)
        if path.suffix != ".py":
            continue
        if not path.exists():
            continue
        if _is_excluded(path):
            continue
        # Skip test files themselves
        if path.name.startswith("test_") or "tests/" in str(path):
            continue

        test_files = _find_test_files(path)
        if not test_files:
            # No test file found — skip silently (new module, not yet tested)
            continue

        elapsed = time.monotonic() - started
        if elapsed >= _TOTAL_TIMEOUT_SECONDS:
            message = (
                f"coverage gate time budget exhausted after {elapsed:.1f}s while checking {path}; "
                "increase COVERAGE_TOTAL_TIMEOUT_SECONDS or run a narrower staged change"
            )
            failures.append(message)
            unmeasured.append(message)
            print(f"pre_commit_coverage: FAIL {message}", file=sys.stderr)
            break

        test_file = test_files[0]

        checked += 1
        try:
            coverage_pct, output = _run_coverage(path, test_files)
        except CoverageRunFailed as exc:
            message = str(exc)
            failures.append(message)
            print(f"pre_commit_coverage: FAIL {message}", file=sys.stderr)
            continue
        verdict = _judge(
            path,
            test_file,
            coverage_pct,
            recorded=str(path).replace("\\", "/") in _load_baseline(),
            omitted=_coveragerc_omits(path),
            test_count=len(test_files),
            unmeasured_reason=output if coverage_pct is None else None,
        )

        if verdict.ok:
            print(f"pre_commit_coverage: {verdict.message}", file=sys.stderr if verdict.debt else sys.stdout)
            continue

        failures.append(verdict.message)
        if verdict.unmeasured:
            unmeasured.append(verdict.message)
        print(f"pre_commit_coverage: FAIL {verdict.message}", file=sys.stderr)
        if coverage_pct is None:
            print(output[:500], file=sys.stderr)

    if not checked:
        return 0

    if failures:
        # Counted apart. Saying "N below 80%" about a module nobody measured is
        # the gate telling exactly the kind of lie it exists to catch.
        below = len(failures) - len(unmeasured)
        parts = []
        if below:
            parts.append(
                f"{below} module(s) below their coverage threshold "
                f"({_THRESHOLD}% general; tier-1 floors in docs/COVERAGE_TIER1.json)"
            )
        if unmeasured:
            parts.append(f"{len(unmeasured)} module(s) whose coverage could not be measured")
        print(f"\npre_commit_coverage: {' · '.join(parts)}:", file=sys.stderr)
        for f in failures:
            print(f"  {f}", file=sys.stderr)
        print(
            "\nAdd tests or set SKIP_COVERAGE_GATE=1 to bypass (not recommended).",
            file=sys.stderr,
        )
        return 1

    return 0


def adopt() -> int:
    """Regenerate the baseline by running the gate's own measurement.

    Slow on purpose: it is the only way to produce a set that agrees exactly
    with what the gate does at commit time. The committed seed is a static
    approximation; this replaces it with the measured truth.
    """
    import subprocess as _sp

    repo = Path(__file__).resolve().parent.parent
    listed = _sp.run(  # nosec B603 — fixed args, no shell
        ["git", "ls-files", "*.py"], cwd=repo, capture_output=True, text=True, check=False
    ).stdout.split()

    candidates = [
        Path(f)
        for f in listed
        if not _is_excluded(Path(f)) and not Path(f).name.startswith("test_") and "tests/" not in f
    ]
    candidates = [p for p in candidates if _find_test_files(p)]

    print(f"measuring {len(candidates)} modules — this takes a while", flush=True)
    debt: list[str] = []
    for i, module in enumerate(candidates, 1):
        test_files = _find_test_files(module)
        assert test_files  # nosec B101 — filtered above
        try:
            pct, _ = _run_coverage(module, test_files)
        except CoverageRunFailed as exc:
            print(f"pre_commit_coverage: FAIL cannot adopt failed test run: {exc}", file=sys.stderr)
            return 1
        if _records_debt(pct):
            debt.append(str(module).replace("\\", "/"))
        if i % 50 == 0:
            print(f"  {i}/{len(candidates)} — {len(debt)} in debt", flush=True)

    # The header is the record's meaning; regenerating must not revert it to
    # the pre-repair wording, which described a measurement that never ran.
    header = [ln for ln in BASELINE_PATH.read_text(encoding="utf-8").splitlines() if ln.startswith("#")]
    header.append("")

    BASELINE_PATH.write_text("\n".join(header + sorted(debt)) + "\n", encoding="utf-8")
    print(f"wrote {BASELINE_PATH.name}: {len(debt)} of {len(candidates)} in debt")
    return 0


if __name__ == "__main__":
    if "--adopt" in sys.argv[1:]:
        sys.exit(adopt())
    sys.exit(main(sys.argv[1:]))
