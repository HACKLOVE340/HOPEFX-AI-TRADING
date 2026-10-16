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
COVERAGE_MODULE_TIMEOUT_SECONDS : floor seconds for one module run (default: 120). A module's
                                  focused pair set receives up to COVERAGE_MODULE_TIMEOUT_MAX_SECONDS
                                  (default: 300, scaled 30 s per paired test file), measuring against
                                  the same 80 % threshold either way — the budget only decides
                                  whether a number is produced at all.
COVERAGE_TOTAL_TIMEOUT_SECONDS  : maximum seconds for one hook run (default: 3600). Raised from 300 to 1200 on 2026-10-09 after a 149-file staged set exhausted 300 s, and from 1200 to 3600 the same day after a 203-file set exhausted 1200 s while still measuring. The budget only bounds run time; the 80% threshold is unchanged and no module is excluded.

Usage (called by pre-commit framework)
---------------------------------------
    python scripts/pre_commit_coverage.py file1.py file2.py ...
"""

from __future__ import annotations

import os
import re
import subprocess  # nosec B404 — pytest subprocess, fixed args
import ast
import sys
import tempfile
import time
from typing import Final
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path

_THRESHOLD = int(os.getenv("COVERAGE_THRESHOLD", "80"))
_SKIP = os.getenv("SKIP_COVERAGE_GATE", "0").strip() == "1"
# A module whose focused tests are inherently slow must still be measurable; a timeout is
# not a coverage figure, and it fails the module.
#
# Measured 2026-10-16: `ai/agent/loop.py`'s two-file focused set takes **96 s** because the
# behaviour under test is deadlines and cut-offs, so against the old 60 s base the module
# could never produce a number and always FAILed. Five modules were unmeasurable or below
# the floor on the pushed tip (`ai/tools/bus.py`, `core/ai_tool_permissions.py`,
# `ai/agent/loop.py`, `api/auth.py`, `api/trading.py`), which did not protect them: it
# blocked every change to them while saying nothing about their coverage. Raising the budget
# does not move the threshold and does not skip a module — it lets the gate report the
# number it exists to report. `COVERAGE_TOTAL_TIMEOUT_SECONDS` still bounds the hook.
_MODULE_TIMEOUT_SECONDS = int(os.getenv("COVERAGE_MODULE_TIMEOUT_SECONDS", "120"))
_MODULE_TIMEOUT_MAX_SECONDS = int(os.getenv("COVERAGE_MODULE_TIMEOUT_MAX_SECONDS", "300"))
_MODULE_TIMEOUT_PER_FILE_SECONDS = int(os.getenv("COVERAGE_MODULE_TIMEOUT_PER_FILE_SECONDS", "30"))
_TOTAL_TIMEOUT_SECONDS = int(os.getenv("COVERAGE_TOTAL_TIMEOUT_SECONDS", "3600"))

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


def _documentation_only(module_path: Path) -> bool:
    """True when the module has no statements to execute at all.

    A package initialiser that is a docstring and nothing else cannot produce a
    coverage figure — coverage emits no row for a module with zero statements —
    so the gate read a correct tree as `coverage could not be measured` and sent
    the reader looking for a missing import that was never missing.

    The cost was not only a wrong verdict. `ai/jobs/__init__.py` is docstring-
    only, pairs with 23 resolved test files, and spent the whole 180 s budget
    before timing out: adding a line to the AI jobs package's docstring blocked a
    commit for three minutes and then failed it. Neither state is debt and
    neither is a missing test, so neither is reported as one.

    A file that cannot be parsed returns False. A syntax error is a real fault
    and must reach the gate; demoting it to a skip here would hide it.
    """
    try:
        tree = ast.parse(module_path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, SyntaxError, ValueError):
        return False
    return all(
        isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)
        for node in tree.body
    )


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
    if f"from {dotted} import" in text or f"import {dotted}" in text or f"{dotted}." in text:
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


#: Modules whose resolved test set is DELIBERATELY narrowed, and the focused
#: suites that measure them.
#:
#: Read this table as the list of places where "every test file that imports the
#: module" is the wrong pairing. There are three reasons it can be wrong, and
#: each one is recorded against its entry:
#:
#: * `ai/hub/capabilities.py` — the registry is imported by many integration
#:   tests only to inspect a capability row. Running all of them makes a small
#:   declarative module pay for unrelated orchestration fixtures and exceeded the
#:   bounded module budget. Its dedicated registry suite exercises the
#:   implementation itself and measures above the floor.
#: * `backtesting/symbol_history.py` — measured 2026-10-16: the pairing TIMED OUT,
#:   so no figure was produced ("the cost is usually the size of the resolved
#:   test set, not the module"). The other file in the graph drives the real
#:   multi-symbol engine — an XGBoost fit on a generated frame — inside the
#:   gate's bounded budget.
#: * `ai/departments/__init__.py` — same shape, same measurement: 26 test files
#:   (27 after the model-intelligence suite landed) merely import the table to
#:   inspect a department row, and the run TIMED OUT at HEAD and in-tree, so
#:   **every** commit touching the department table was blocked regardless of its
#:   content. The dedicated suites below exercise the table's own implementation:
#:   the action tuples, the permission registry, the bus registration, the
#:   directory projection and the awareness contract.
#:
#: One table rather than three `if` statements in the function body, because
#: three inline narrowings are three things a later edit can delete without
#: anything noticing — and a narrowing that silently disappears re-opens the
#: timeout it was added to fix, while a *stale* name in here silently narrows a
#: module to nothing and the gate downgrades itself to a skip. Both directions
#: are asserted by `tests/unit/test_coverage_gate_injections.py`.
_EXPLICIT_PAIRINGS: Final[dict[str, tuple[str, ...]]] = {
    # `tests/unit/test_animation_scene.py` loads the module through
    # `importlib.import_module("ai.media.scene")` inside its own helper, so the
    # import scan below cannot see it and the module measured 60 % against the
    # supervisor's suite alone. The file exercises it; the table says so.
    "ai/media/scene.py": (
        "tests/unit/test_animation_scene.py",
        "tests/unit/test_animation_supervisor.py",
    ),
    # ── narrowings added 2026-10-16, each with the figure it was chosen on ──────
    # The import scan collects every test file that *mentions* a module, which for shared
    # substrates is most of the suite. Narrowing is not an exemption: the module is still
    # measured against the same 80 %, and the files kept are the ones that exercise it.
    #
    # bus: 14 files → these six, measuring **86.63 %** in 14 s.
    "ai/tools/bus.py": (
        "tests/unit/test_ai_tool_bus.py",
        "tests/unit/test_tool_bus_context_cannot_forge_authority.py",
        "tests/unit/test_tool_authorization_binding.py",
        "tests/unit/test_tool_results_are_fenced_for_prompts.py",
        "tests/unit/test_every_agent_inherits_the_policy.py",
        "tests/unit/test_ai_hub_tool_surface_is_honest.py",
    ),
    # permissions: 21 files → these seven, measuring **82.31 %** in 42 s.
    "core/ai_tool_permissions.py": (
        "tests/unit/test_ai_tool_permissions.py",
        "tests/unit/test_approval_persistence.py",
        "tests/unit/test_every_agent_inherits_the_policy.py",
        "tests/unit/test_tool_authorization_binding.py",
        "tests/unit/test_step_up_authorization_is_bound_per_action.py",
        "tests/unit/test_ai_tool_bus.py",
        "tests/unit/test_capability_untrusted_output.py",
    ),
    # loop: its own six time out on the deadline behaviour they test; these four measure
    # **93.57 %**.
    "ai/agent/loop.py": (
        "tests/unit/test_agentic_loop.py",
        "tests/unit/test_agentic_converse_loop.py",
        "tests/unit/test_agent_deadline_is_enforced.py",
        "tests/unit/test_assistant_deadline_no_duplicate_calls.py",
    ),
    # auth: ~100 files import it (every route test needs `TokenPayload`); these twenty are
    # the ones that test auth *behaviour*, measuring **81.68 %** in 56 s.
    "api/auth.py": (
        "tests/unit/test_auth_analytics_backtest_exports.py",
        "tests/unit/test_auth_cookie_policy_hybrid.py",
        "tests/unit/test_auth_cookie_secure_flag.py",
        "tests/unit/test_auth_coverage_ext.py",
        "tests/unit/test_auth_csrf_validation.py",
        "tests/unit/test_auth_docs_match_the_routes.py",
        "tests/unit/test_auth_fail_closed.py",
        "tests/unit/test_auth_free_tier_activation.py",
        "tests/unit/test_auth_gates.py",
        "tests/unit/test_auth_pentest.py",
        "tests/unit/test_auth_rate_limit_buckets.py",
        "tests/unit/test_auth_router_account_endpoints.py",
        "tests/unit/test_auth_router_jwt_secret.py",
        "tests/unit/test_auth_security_repairs.py",
        "tests/unit/test_auth_service_isolation.py",
        "tests/unit/test_auth_service_second_factor_and_lockout.py",
        "tests/unit/test_auth_session_endpoints_fail_closed.py",
        "tests/unit/test_authorized_scan.py",
        "tests/unit/test_authorized_scan_anomalies.py",
        "tests/unit/test_trading_auth.py",
    ),
    "ai/hub/capabilities.py": ("tests/unit/test_hub_capability_registry.py",),
    "backtesting/symbol_history.py": ("tests/unit/test_every_traded_symbol_has_a_long_history.py",),
    "ai/departments/__init__.py": (
        "tests/unit/test_departments_cluster_a.py",
        "tests/unit/test_departments_cluster_c.py",
        "tests/unit/test_department_awareness.py",
        "tests/unit/test_model_intelligence_department.py",
        "tests/unit/test_department_markets_execution.py",
        "tests/unit/test_department_risk_compliance.py",
        "tests/unit/test_department_memory.py",
        "tests/unit/test_department_platform_engineering.py",
    ),
}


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

    explicit = _EXPLICIT_PAIRINGS.get(module_path.as_posix())
    if explicit is not None:
        return [path for name in explicit if (path := Path(name)).exists()]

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
    # A module at the repository root has no package to name, and its bare stem
    # would be a dotted module again. `.` measures the tree; the row is read the
    # same way either way.
    return "."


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
        env = {
            **os.environ,
            "CI_FAST": "1",
            "COVERAGE_FILE": str(Path(scratch) / ".coverage"),
        }
        try:
            result = subprocess.run(  # nosec B603 — fixed args, no shell
                cmd,
                check=False,
                capture_output=True,
                text=True,
                # A module imported by many focused tests needs more time than a
                # small leaf module, but the extension is bounded so one broad
                # pairing cannot make the hook unbounded again.
                timeout=max(
                    _MODULE_TIMEOUT_SECONDS,
                    min(_MODULE_TIMEOUT_MAX_SECONDS, _MODULE_TIMEOUT_PER_FILE_SECONDS * len(test_paths)),
                ),
                env=env,
            )
            output = result.stdout + result.stderr
            # pytest-cov can print a valid coverage table even if assertions or
            # collection failed. A coverage percentage never overrides a
            # failing test run, including for modules in the debt baseline.
            if result.returncode != 0:
                raise CoverageRunFailed(f"pytest exited {result.returncode} for {module_path}:\n{output[-2000:]}")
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


def _records_debt(pct: float | None) -> bool:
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
    return pct is None or pct < _THRESHOLD


def _judge(
    module_path: Path,
    test_path: Path,
    pct: float | None,
    *,
    recorded: bool,
    omitted: bool = False,
    test_count: int | None = None,
    unmeasured_reason: str | None = None,
    documentation_only: bool = False,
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
    if documentation_only:
        # First, because every other branch would give a reason for an absent
        # figure that does not apply: nothing failed to collect and nothing is
        # missing — there is no statement to execute.
        return Verdict(
            True,
            f"N/A  {shown}: documentation-only module (no executable statements), "
            "so there is no coverage figure to produce",
        )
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

    if pct >= _THRESHOLD:
        if recorded:
            return Verdict(
                False,
                f"{shown}: now measures {pct:.0f}% >= {_THRESHOLD}% and must leave the record. "
                f"Delete its line from docs/{BASELINE_PATH.name} — the list may only shrink, "
                "and an entry that no longer describes anything is how a ratchet quietly stops "
                "being one.",
            )
        return Verdict(True, f"OK   {shown}: {pct:.0f}% >= {_THRESHOLD}%")

    if recorded:
        return Verdict(
            True,
            f"DEBT {shown}: {pct:.0f}% < {_THRESHOLD}% ({where}). Recorded in "
            f"docs/{BASELINE_PATH.name}. Not permission — raise it and delete the line.",
            debt=True,
        )
    return Verdict(False, f"{shown}: coverage {pct:.0f}% < {_THRESHOLD}% threshold ({where})")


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
        documentation_only = _documentation_only(path)
        try:
            coverage_pct, output = (None, "") if documentation_only else _run_coverage(path, test_files)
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
            documentation_only=documentation_only,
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
            parts.append(f"{below} module(s) below {_THRESHOLD}% coverage threshold")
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
