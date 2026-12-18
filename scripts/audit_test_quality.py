#!/usr/bin/env python3
"""Test-quality audit: find the tests that cannot fail, or cannot tell a defect from a pass.

Phase 2 of the master testing blueprint asks for exactly this inventory — "tests without meaningful
assertions", "tests that rely excessively on mocks", skipped tests, false positives — and asks for it
by name because a large passing count is not evidence. A number of tests in this repository are
green for one of these reasons, and the only way to see that at platform scale is to read them
mechanically first and judge the list afterwards.

Six checks, all AST-based (a grep cannot tell `assert resp.status_code in [200, 500]` from
`assert resp.status_code == 200`, and cannot tell a real assertion from `assert True` inside a loop):

  VACUOUS        a test function with no assertion of any kind, and no `pytest.raises`/`pytest.fail`.
                 It can never fail, so it is not evidence for anything.

  RANGE-OK-5XX   `assert <status> in [200, 503]` — accepting a *server* error as a pass. The 5xx
                 member is what makes these dangerous rather than merely loose: a route that raises
                 on every request passes. Kept apart from the next class on purpose.
  RANGE-OK-4XX   the same shape accepting 400/401/403/404/422. Usually deliberate — "the route is
                 not mounted" is a legitimate outcome for a page smoke test — so it is reported as
                 weakness, never as a lie. Grading them together, as the first pass of this script
                 did, put a page-existence check in the same bin as a swallowed outage.

  TAUTOLOGY      `assert True`, `assert x == x`, `assert isinstance(x, object)`, `assert a or True`,
                 `assert path.exists()` as the only statement, and the `assert X not in text or True`
                 shape this repository has already had to delete once.

  MOCK-ONLY      the test's only assertions are about its own doubles (`mock.assert_called_once()`,
                 `assert fake.calls == [...]`) with no assertion on a value the production code
                 produced. A mock-only test proves the wiring was reached, not that the behaviour is
                 right — and it will keep passing when the collaborator's contract changes.

  NO-PRODUCTION  a test that imports no module from the repository at all (no `api.`, `core.`,
                 `risk.`, `db_store` …). Typically a test of its own fixture or of a string in a
                 file that was renamed.

  SKIP-INVENTORY every `skip` / `skipif` / `xfail` with its reason, so the count of what is *not*
  being run is in the report rather than buried in markers.

`--json` feeds the register; `--worst N` prints the classes with the most findings. Nothing here is
a judgement that a listed test should be deleted — most should be *extended*, and the file, line and
test name are given so a person can do that. See `docs/assurance/WEAK_TEST_REGISTER.md`.
"""

from __future__ import annotations

import argparse
from functools import lru_cache
import ast
import json
import sys
import textwrap
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterator

REPO = Path(__file__).resolve().parents[1]

#: Statuses that mean "the platform did not do the thing". A test that accepts one of these as a
#: pass is not testing the endpoint; it is testing that Python runs.
FAILURE_STATUSES = {400, 401, 403, 404, 422, 500, 501, 502, 503, 504}

#: Names whose import means the test touches the repository's own code.
#:
#: This list is a fast path, not the rule. It used to be the rule, and it had 20 entries in a
#: repository with ~90 importable top-level packages: `tests/unit/test_market_data_modules.py` imports
#: `market_data.*` in every test body and was reported as exercising no production code — with
#: `market_data` printed inside the finding's own snippet as the contradiction. `check_no_production`
#: therefore unions these names with `_product_roots()`, derived from the tree, so the hole cannot be
#: re-acquired the next time a package is added.
PRODUCTION_ROOTS = (
    "api",
    "core",
    "risk",
    "db_store",
    "brokers",
    "monetization",
    "ml",
    "agents",
    "ai",
    "auth",
    "database",
    "notifications",
    "security",
    "services",
    "data_layer",
    "cache",
    "config",
    "execution",
    "portfolio",
)


@dataclass
class Finding:
    kind: str
    file: str
    line: int
    test: str
    snippet: str
    note: str
    extra: dict = field(default_factory=dict)


#: Decorators that mean "this is not a test", however it is named. `tests/conftest.py` has a
#: `@pytest.fixture def test_config()` — a fixture whose name starts with `test` — and the first run
#: of this script reported it as a vacuous test, which is the kind of false positive that makes a
#: register untrustworthy within a day of being published.
#:
#: `parametrize` was in this list and does not belong there: `@pytest.mark.parametrize` decorates the
#: tests themselves, so the tuple was not excluding non-tests named like tests, it was excluding real
#: tests — 1,047 of them, 3.2% of the suite — from every rule and from the `test_functions` denominator
#: the register publishes ("bodies the auditor read" it says, and it had not read those). It also left
#: a way to dodge the register that has nothing to do with test quality: add a parameter table to a
#: vacuous test and it disappears from the count. Removing the entry surfaced 35 findings across 20
#: files (VACUOUS +12, RANGE-OK-4XX +8, MOCK-ONLY/TAUTOLOGY/RANGE-OK-5XX +4, NO-PRODUCTION +3), which
#: is why the ratchet ceilings moved that same day with the attribution written next to them: the count
#: went up because the instrument could see, not because a test got worse.
#: `tests/integration/test_test_quality_ratchet.py` carries the two-sided control — a parametrised
#: vacuous test must be flagged, and a `@pytest.fixture` named `test_*` must still not be.
NON_TEST_DECORATORS = ("fixture", "property", "setter", "getter", "validator", "model_validator")


def _is_test(fn: ast.AST) -> bool:
    if not (isinstance(fn, ast.FunctionDef) or isinstance(fn, ast.AsyncFunctionDef)):
        return False
    if not fn.name.startswith("test"):
        return False
    for dec in fn.decorator_list:
        target = dec.func if isinstance(dec, ast.Call) else dec
        name = getattr(target, "attr", "") or getattr(target, "id", "")
        if name in NON_TEST_DECORATORS:
            return False
    return True


def _tests(tree: ast.AST) -> Iterator[ast.AST]:
    for node in ast.walk(tree):
        if _is_test(node):
            yield node


def _imports(tree: ast.AST) -> set[str]:
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                roots.add(a.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module.split(".")[0])
    return roots


def _asserting_helpers(tree: ast.AST) -> set[str]:
    """Module-level functions whose own body asserts or raises — checks can be factored out.

    A test that delegates to a helper in the same file (`_answer(r, 200, "equity")`) *does* assert;
    it asserts through a function. Counting only `assert` statements lexically inside the test body
    pushes every suite toward pasting the same four lines 66 times, and it mislabels the readable
    version as vacuous — which is exactly what happened when `tests/integration/test_api_routing.py`
    was rewritten around `_answer`/`_refused`.

    Two restrictions keep the exemption from becoming an escape hatch: the callee must be defined in
    *this module* (an imported `check_ok` from a shared utility is not visible to the AST, so a test
    that trusts someone else's assertion stays flagged — the reader can go read that helper), and it
    must contain a real `assert` or `raise` in its own body, one level of indirection resolved.
    """
    direct: dict[str, ast.AST] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and _has_assert(node):
            direct[node.name] = node
    names = set(direct)
    for _ in range(2):  # a helper that delegates to another helper
        for name, node in direct.items():
            for call in ast.walk(node):
                f = call.func if isinstance(call, ast.Call) else None
                if isinstance(f, ast.Name) and f.id in names:
                    names.add(name)
    return names


def _has_assert(body_node: ast.AST, helpers: set[str] | None = None) -> bool:
    for n in ast.walk(body_node):
        if isinstance(n, ast.Assert):
            return True
        if isinstance(n, ast.Call):
            f = n.func
            name = getattr(f, "attr", None) or getattr(f, "id", "")
            if helpers and isinstance(f, ast.Name) and name in helpers:
                return True
            if name in (
                "fail",
                "raises",
                "warns",
                "deprecates",
                "assert_called",
                "assert_called_once",
                "assert_called_with",
                "assert_awaited",
                "assertEqual",
                "assertTrue",
                "pytest_fail",
            ):
                return True
            # Any `<obj>.assert_*()` / `self.assertX()` call can fail, so it is an assertion. It used
            # to count only when the text contained "mock": `broker.place_market_order.assert_not_called()`
            # was therefore VACUOUS ("cannot fail") *and* MOCK-ONLY ("every assertion is about a
            # double") at the same time — 76 tests carried both labels, which contradict each other.
            # Whether such an assertion checks anything real is MOCK-ONLY's question, not this one's.
            if isinstance(f, ast.Attribute) and name.startswith("assert"):
                return True
            if name.startswith("assert") and "mock" in ast.unparse(n).lower():
                return True
            if (
                helpers
                and isinstance(f, ast.Attribute)
                and isinstance(f.value, ast.Name)
                and f.value.id in ("self", "cls")
                and f"self.{name}" in helpers
            ):
                return True
    return False


def _is_mock_assertion(node: ast.AST) -> bool:
    """True when the statement only talks about a double."""
    text = ast.unparse(node)
    lowered = text.lower()
    return any(
        m in lowered
        for m in (
            "assert_called",
            "called_with",
            "call_count",
            "assert_awaited",
            "not_called",
            "not_awaited",
            "await_count",
            "awaited_with",
            ".calls",
            "called_once",
            "mock_open",
            "magicmock",
            "magickmock",
        )
    )


def _asserting_methods(cls: ast.ClassDef, module_helpers: set[str]) -> set[str]:
    """Non-test methods of one test class whose own body asserts, as `self.<name>` keys.

    The class-level twin of `_asserting_helpers`: `self._assert_refused(result, "equity:non_finite")`
    asserts five properties of a refused sizing, and the auditor reported every test that called it
    as VACUOUS because it only resolved module-level functions. The scope is the test's *own* class
    (a method of another class is not reachable through `self`), and the helper must contain a real
    assertion, one level of indirection resolved, exactly like the module rule.
    """
    direct = {
        node.name
        for node in cls.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and not _is_test(node)
        and _has_assert(node, module_helpers)
    }
    names = {f"self.{n}" for n in direct}
    for _ in range(2):
        for node in cls.body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) or _is_test(node):
                continue
            if _has_assert(node, module_helpers | names):
                names.add(f"self.{node.name}")
    return names


def check_vacuous(file: str, tree: ast.AST) -> list[Finding]:
    out: list[Finding] = []
    helpers = _asserting_helpers(tree)
    owner: dict[int, set[str]] = {}
    for cls in ast.walk(tree):
        if isinstance(cls, ast.ClassDef):
            methods = _asserting_methods(cls, helpers)
            for node in cls.body:
                if _is_test(node):
                    owner[id(node)] = methods
    for fn in _tests(tree):
        if _has_assert(fn, helpers | owner.get(id(fn), set())):
            continue
        out.append(
            Finding(
                "VACUOUS",
                file,
                fn.lineno,
                fn.name,
                ast.unparse(fn).split("\n")[0][:120],
                "no assertion, no pytest.raises, no fail — this test cannot fail",
            )
        )
    return out


def check_range_ok(file: str, tree: ast.AST) -> list[Finding]:
    out: list[Finding] = []
    for fn in _tests(tree):
        for node in ast.walk(fn):
            if not isinstance(node, ast.Compare) or not isinstance(node.ops[0], ast.In):
                continue
            if "status_code" not in ast.unparse(node.left) and "status" not in ast.unparse(node.left):
                continue
            comp = node.comparators[0]
            if not isinstance(comp, (ast.List, ast.Tuple, ast.Set)):
                continue
            values = {e.value for e in comp.elts if isinstance(e, ast.Constant) and isinstance(e.value, int)}
            accepted_failure = values & FAILURE_STATUSES
            if not accepted_failure:
                continue
            # Graded, because the two halves mean different things. Accepting a **5xx** means the
            # test passes when the platform could not do the thing at all — that is a false positive
            # in the strict sense, and `assert r.status_code in (200, 503)` on a route whose whole
            # job is to answer 503 when a dependency is down is not a weak test but an inverted one.
            # Accepting a **4xx** on the other hand is usually a deliberate "this may be missing or
            # forbidden" allowance on a page or an unauthenticated call: worth tightening, not a lie.
            severe = accepted_failure & {500, 501, 502, 503, 504}
            out.append(
                Finding(
                    "RANGE-OK-5XX" if severe else "RANGE-OK-4XX",
                    file,
                    node.lineno,
                    fn.name,
                    ast.unparse(node)[:140],
                    f"passing on {sorted(accepted_failure)}"
                    + (" — the route refusing to serve is counted as a success" if severe else ""),
                    {"statuses": sorted(values), "severe": sorted(severe)},
                )
            )
    return out


def check_tautology(file: str, tree: ast.AST) -> list[Finding]:
    out: list[Finding] = []
    for fn in _tests(tree):
        for node in ast.walk(fn):
            if not isinstance(node, ast.Assert):
                continue
            text = ast.unparse(node)
            test_src = ast.unparse(node.test)
            reason = ""
            if test_src in ("True", "1", "not False"):
                reason = "asserts a literal"
            elif isinstance(node.test, ast.BoolOp) and any(
                isinstance(v, ast.Constant) and v.value is True for v in getattr(node.test, "values", [])
            ):
                reason = "`assert X or True` is unconditionally true — this pattern has been deleted once already"
            elif (
                isinstance(node.test, ast.Compare)
                and isinstance(node.test.left, ast.Name)
                and isinstance(node.test.comparators[0], ast.Name)
            ):
                if node.test.left.id == node.test.comparators[0].id:
                    reason = "compares a name to itself"
            elif "isinstance" in test_src and "object)" in test_src:
                reason = "every value is an object"
            elif "not in" in test_src and " or True" in test_src:
                reason = "negation short-circuited by `or True`"
            elif test_src.startswith("Path(") and ".exists()" in test_src:
                reason = "asserts only that a file is on disk"
            if reason:
                out.append(Finding("TAUTOLOGY", file, node.lineno, fn.name, text[:140], reason))
        # A test whose only assertion is `assert something.exists()` on a path.
        asserts = [n for n in ast.walk(fn) if isinstance(n, ast.Assert)]
        if len(asserts) == 1 and ".exists()" in ast.unparse(asserts[0]) and "not" not in ast.unparse(asserts[0].test):
            out.append(
                Finding(
                    "TAUTOLOGY",
                    file,
                    asserts[0].lineno,
                    fn.name,
                    ast.unparse(asserts[0])[:140],
                    "the whole test is one existence check: it passes for an empty or wrong file",
                )
            )
    return out


def check_mock_only(file: str, tree: ast.AST) -> list[Finding]:
    out: list[Finding] = []
    for fn in _tests(tree):
        asserts = [n for n in ast.walk(fn) if isinstance(n, ast.Assert)]
        calls = [
            n
            for n in ast.walk(fn)
            if isinstance(n, ast.Call) and str(getattr(n.func, "attr", "")).startswith("assert_")
        ]
        statements = asserts + calls
        if not statements:
            continue
        if all(_is_mock_assertion(s) for s in statements):
            out.append(
                Finding(
                    "MOCK-ONLY",
                    file,
                    fn.lineno,
                    fn.name,
                    ast.unparse(statements[0])[:140],
                    f"all {len(statements)} assertion(s) are about a double; nothing checks a value the production code produced",
                    {"assertions": len(statements)},
                )
            )
    return out


#: Directory names whose source a test may reach *without importing it*.
SOURCE_DIRS = (
    "api",
    "core",
    "scripts",
    "risk",
    "ml",
    "agents",
    "ai",
    "database",
    "services",
    "security",
    "brokers",
    "monetization",
    "execution",
    "portfolio",
    "alembic",
    "frontend",
)

#: Calls that execute a file rather than import it.
_LAUNCHERS = ("run", "Popen", "check_output", "check_call", "call", "spec_from_file_location", "run_path")


def _module_paths(tree: ast.AST) -> dict[str, str]:
    """Module-level `NAME = <expr>` text, so a path hidden behind a constant can still be read.

    One level only, on purpose: `SCRIPT = ROOT / "scripts" / "create_superadmin.py"` then
    `subprocess.run([sys.executable, str(SCRIPT)])` is the shape these tests actually use, and
    chasing transitive aliases would turn a targeted rule into a data-flow engine nobody maintains.
    """
    out: dict[str, str] = {}
    for node in getattr(tree, "body", []):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            out[node.targets[0].id] = ast.unparse(node.value)
    return out


def launches_repo_source(tree: ast.AST) -> list[str]:
    """Which repository source directories this file runs by path (subprocess or a loader).

    NO-PRODUCTION is a claim about *imports*, and two honest shapes break it without any import:
    a CLI gate launched as `subprocess.run([sys.executable, "scripts/foo.py"])`, and an auditor
    loaded with `importlib.util.spec_from_file_location`. Both execute real code. 101 of the 433
    NO-PRODUCTION findings on this branch were of this shape — every ratchet test that keeps the
    registers honest, plus the recovery-CLI suite — so leaving them reported would have taught
    readers that the row means "suspicious" when it means "check how the code is reached".
    """
    consts = _module_paths(tree)
    hits: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        name = fn.attr if isinstance(fn, ast.Attribute) else (fn.id if isinstance(fn, ast.Name) else "")
        if name not in _LAUNCHERS:
            continue
        text = ast.unparse(node)
        for sub in ast.walk(node):
            if isinstance(sub, ast.Name) and sub.id in consts:
                text += f" {consts[sub.id]}"
        for d in SOURCE_DIRS:
            if d not in hits and any(m in text for m in (f'"{d}/', f"'{d}/", f'"{d}"', f"'{d}'", f"/{d}/")):
                hits.append(d)
    return hits


@lru_cache(maxsize=1)
def _product_roots() -> frozenset[str]:
    """Importable top-level packages of the product, read from the repository itself.

    Everything that is a directory of `.py` files at the repo root, except the places that are not the
    product: the test suite, the tooling that audits it, and the docs/artifacts they emit. `frontend`
    and `mobile` are excluded because a Python import cannot reach them, and a test that renders a
    React component is audited by whatever covers JavaScript, not by this rule.
    """
    skip = {
        "tests",
        "scripts",
        "docs",
        "artifacts",
        "evidence",
        "assets",
        "images",
        "templates",
        "deployment",
        "deployments",
        "docker",
        "helm",
        "k8s",
        "k6",
        "locust",
        "nginx",
        "grafana",
        "logs",
        "cache",
        "credentials",
        "frontend",
        "mobile",
        "mobile-app",
        "__pycache__",
        "audit-2026-10",
        "examples",
        "tutorials",
        "reports",
        "tooling",
        "nocode",
        "whitelabel",
    }
    out: set[str] = set()
    for entry in REPO.iterdir():
        if not entry.is_dir() or entry.name.startswith(".") or entry.name in skip:
            continue
        if any(entry.glob("*.py")) or (entry / "__init__.py").exists():
            out.add(entry.name)
    return frozenset(out)


def _module_import_line(tree: ast.AST) -> int:
    """Where the module's first top-level import sits, for a finding that is about module scope.

    The finding used to be parked on `tests[0].lineno`, which made a statement about the *file* look
    like a statement about a *test* — and the clean-list gate in
    `tests/integration/test_test_quality_ratchet.py` deliberately ignores module-scope findings ("a
    module-level finding would fail a file for style"), so the mislabelled line is what made a
    whole-module note fail one file's entry on that list. Reporting where the imports actually are is
    both more honest and self-consistent.
    """
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            return node.lineno
    return 1


#: Files at the repository root that are not product code although they sit beside it.
_NON_PRODUCT_ROOT_MODULES = frozenset({"conftest", "setup", "__init__"})


@lru_cache(maxsize=1)
def _root_modules() -> frozenset[str]:
    """Product modules that are single files at the repository root (`ollama_server.py`, `kill_switch.py`).

    `_product_roots` reads directories only, so `import ollama_server` — a module the server process
    runs — was reported as touching no repository code. The test suite's `conftest` and the packaging
    `setup` are not product and stay excluded.
    """
    return frozenset(p.stem for p in REPO.glob("*.py") if p.stem not in _NON_PRODUCT_ROOT_MODULES)


@lru_cache(maxsize=1)
def _script_modules() -> frozenset[str]:
    """Names importable from `scripts/` once that directory is on `sys.path` (files and packages)."""
    base = REPO / "scripts"
    if not base.is_dir():
        return frozenset()
    names = {p.stem for p in base.glob("*.py") if p.stem != "__init__"}
    names |= {d.name for d in base.iterdir() if d.is_dir() and (d / "__init__.py").exists()}
    return frozenset(names)


def _puts_scripts_on_path(tree: ast.AST) -> bool:
    """Does the module call `sys.path.insert(...)` / `sys.path.append(...)` with a path naming `scripts`?

    The path may sit behind a module constant (`ROOT / "scripts"` via `SCRIPTS = ...`), read one level
    deep like `launches_repo_source` does.
    """
    consts = _module_paths(tree)
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        if node.func.attr not in ("insert", "append") or ast.unparse(node.func.value) != "sys.path":
            continue
        text = ast.unparse(node)
        for sub in ast.walk(node):
            if isinstance(sub, ast.Name) and sub.id in consts:
                text += f" {consts[sub.id]}"
        if any(m in text for m in ('"scripts"', "'scripts'", '/scripts"', "/scripts'", '"scripts/', "'scripts/")):
            return True
    return False


def _absolute_imports(tree: ast.AST) -> set[str]:
    """Top-level names of ABSOLUTE imports only: `from .helpers import x` names a tests-local module."""
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            roots.add(node.module.split(".")[0])
    return roots


def imports_repo_tooling(tree: ast.AST, roots: set[str] | None = None) -> list[str]:
    """Repository modules this file IMPORTS that `_product_roots` does not list (owner decision 2026-12-06).

    `launches_repo_source` already counted `scripts/foo.py` launched by path as production code, while
    `from scripts import foo` — the same code, reached the more direct way — was reported as reaching
    none. The rule was inconsistent with itself. Three import shapes now count:

    * `import scripts.foo` / `from scripts import foo` / `from scripts.foo import x`;
    * `sys.path.insert(0, ".../scripts")` followed by `import foo`, ONLY when `scripts/foo.py` (or a
      package of that name) exists — a stdlib or unknown name after the insert is still reported;
    * a root-level product module such as `import ollama_server` (not `conftest`, not `setup`).
    """
    roots = _absolute_imports(tree) if roots is None else roots & _absolute_imports(tree)
    hits: list[str] = []
    if "scripts" in roots:
        hits.append("scripts")
    hits.extend(sorted(roots & _root_modules()))
    if _puts_scripts_on_path(tree):
        hits.extend(f"scripts/{name}" for name in sorted(roots & _script_modules()))
    return hits


def _tests_helper_modules(tree: ast.AST) -> set[str]:
    """Dotted `tests.*` modules this file imports, including `from tests.unit import _helper`."""
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods.update(a.name for a in node.names if a.name.split(".")[0] == "tests")
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            if node.module.split(".")[0] != "tests":
                continue
            mods.add(node.module)
            mods.update(f"{node.module}.{a.name}" for a in node.names)
    return mods


def imports_test_helper_that_reaches_production(tree: ast.AST) -> list[str]:
    """Tests-local helper modules imported here that themselves import repository code.

    `tests/unit/test_community_pending_invites_are_listed.py` builds its app through
    `tests/unit/_community.py`, which imports `api.community_store`, `api.community_chat` and
    `auth.jwt`; the test file names only `tests.unit._community`, so it was reported as reaching no
    repository code. One level is followed, the helper must be a real file under the repository,
    and it must import a product root itself — a helper that imports only the standard library, or
    a `tests.*` name with no file behind it, still leaves the test reported.
    """
    product = set(PRODUCTION_ROOTS) | set(_product_roots())
    hits: list[str] = []
    for dotted in sorted(_tests_helper_modules(tree)):
        rel = Path(*dotted.split("."))
        for candidate in (REPO / rel.with_suffix(".py"), REPO / rel / "__init__.py"):
            if not candidate.is_file():
                continue
            try:
                helper = ast.parse(candidate.read_text(encoding="utf-8", errors="replace"))
            except SyntaxError:
                continue
            if _imports(helper) & product:
                hits.append(dotted)
            break
    return hits


def _literal_python_source(node: ast.AST) -> str | None:
    """Read only a literal script, optionally wrapped in textwrap.dedent."""
    if isinstance(node, ast.Call) and ast.unparse(node.func) == "textwrap.dedent" and len(node.args) == 1:
        node = node.args[0]
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return textwrap.dedent(node.value)
    return None


def _inline_python_arg(call: ast.AST) -> ast.AST | None:
    """Recognize only subprocess launches of this interpreter with a literal -c flag."""
    if (
        not isinstance(call, ast.Call)
        or ast.unparse(call.func)
        not in {"subprocess.run", "subprocess.Popen", "subprocess.check_output", "subprocess.check_call"}
        or not call.args
    ):
        return None
    args = call.args[0]
    if not isinstance(args, (ast.List, ast.Tuple)) or len(args.elts) < 3:
        return None
    if ast.unparse(args.elts[0]) != "sys.executable":
        return None
    if not isinstance(args.elts[1], ast.Constant) or args.elts[1].value != "-c":
        return None
    return args.elts[2]


def inline_python_imports_repo(tree: ast.AST) -> bool:
    """Detect literal subprocess scripts importing repository modules, not arbitrary strings.

    Supports a local literal assignment and one module-local helper forwarding
    its first parameter to `subprocess.run([sys.executable, '-c', ...])`.
    This is static evidence of an import, not proof that the subprocess ran.
    """
    functions = {
        node.name: node
        for node in getattr(tree, "body", [])
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    helpers = set()
    for name, func in functions.items():
        if func.args.args:
            parameter = func.args.args[0].arg
            assigned = any(
                isinstance(node, ast.Name) and node.id == parameter and isinstance(node.ctx, (ast.Store, ast.Del))
                for node in ast.walk(func)
            )

            def forwards_parameter(node: ast.AST) -> bool:
                arg = _inline_python_arg(node)
                if isinstance(arg, ast.Call) and ast.unparse(arg.func) == "textwrap.dedent" and len(arg.args) == 1:
                    arg = arg.args[0]
                return isinstance(arg, ast.Name) and arg.id == parameter

            if not assigned and any(forwards_parameter(node) for node in ast.walk(func)):
                helpers.add(name)

    for func in functions.values():
        local_literals = {}
        stores: dict[str, int] = {}
        for node in ast.walk(func):
            if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
                stores[node.id] = stores.get(node.id, 0) + 1
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                value = _literal_python_source(node.value)
                if value is not None:
                    local_literals[node.targets[0].id] = value
        local_literals = {name: value for name, value in local_literals.items() if stores.get(name) == 1}
        for node in ast.walk(func):
            arg = _inline_python_arg(node)
            if (
                arg is None
                and isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in helpers
                and node.args
            ):
                arg = node.args[0]
            if arg is None:
                continue
            source = local_literals.get(arg.id) if isinstance(arg, ast.Name) else _literal_python_source(arg)
            if source is None:
                continue
            try:
                script = ast.parse(source)
            except SyntaxError:
                continue
            roots = _absolute_imports(script)
            if roots & (set(PRODUCTION_ROOTS) | set(_product_roots())) or imports_repo_tooling(script, roots):
                return True
    return False


def check_no_production(file: str, tree: ast.AST) -> list[Finding]:
    roots = _imports(tree)
    if roots & (set(PRODUCTION_ROOTS) | set(_product_roots())):
        return []
    tests = list(_tests(tree))
    if not tests:
        return []
    if launches_repo_source(tree):
        return []
    if imports_repo_tooling(tree, roots):
        return []
    if imports_test_helper_that_reaches_production(tree):
        return []
    if inline_python_imports_repo(tree):
        return []
    return [
        Finding(
            "NO-PRODUCTION",
            file,
            _module_import_line(tree),
            f"{len(tests)} test(s)",
            ", ".join(sorted(roots - {"pytest", "os", "sys", "json", "pathlib", "typing"}))[:120],
            "the module imports no repository package or module (product, root module or scripts/) and launches no source by path, so no repository code is exercised",
            {"roots": sorted(roots)},
        )
    ]


def check_skips(file: str, tree: ast.AST) -> list[Finding]:
    out: list[Finding] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        for dec in node.decorator_list:
            call = dec.func if isinstance(dec, ast.Call) else dec
            name = getattr(call, "attr", "")
            if name not in ("skip", "skipif", "xfail"):
                continue
            reason = ""
            if isinstance(dec, ast.Call):
                for kw in dec.keywords:
                    if kw.arg == "reason" and isinstance(kw.value, ast.Constant):
                        reason = str(kw.value.value)[:160]
                if not reason and dec.args and isinstance(dec.args[0], ast.Constant):
                    reason = str(dec.args[0].value)[:160]
            out.append(
                Finding(
                    f"SKIP-{name.upper()}",
                    file,
                    node.lineno,
                    node.name,
                    ast.unparse(dec)[:120],
                    reason or "no reason given",
                )
            )
    return out


CHECKS = (check_vacuous, check_range_ok, check_tautology, check_mock_only, check_no_production, check_skips)


def audit_source(rel: str, src: str) -> list[Finding]:
    """Every finding in one file. `scan` is this over a list; the seeds below are this over a string.

    Exposed as a function of *source text* rather than of a path so that the self-test can hand a
    detector a snippet without touching the filesystem — the same reason `scan` returns findings
    instead of printing them.
    """
    try:
        tree = ast.parse(src)
    except SyntaxError as exc:
        print(f"!! {rel}: {exc}", file=sys.stderr)
        return []
    findings: list[Finding] = []
    for check in CHECKS:
        findings.extend(check(rel, tree))
    return findings


def count_tests(paths: list[Path]) -> int:
    """Test functions the auditor could parse and look inside.

    Published in the artifact because "36,000 tests" is the sentence that gets said about this
    repository, and a test *count* is not evidence of anything except that collection worked. What
    the register can say is how many test bodies were read, which is the denominator every weak-finding
    count should be read against.
    """
    total = 0
    for p in paths:
        try:
            tree = ast.parse(p.resolve().read_text())
        except (SyntaxError, OSError):
            continue
        total += sum(1 for node in _tests(tree) if _is_test(node))
    return total


def scan(paths: list[Path]) -> list[Finding]:
    findings: list[Finding] = []
    for p in paths:
        # Resolve first: a caller passing a relative path (an editor, a subprocess with a different
        # cwd) must not die inside relative_to(), and a crash in the auditor reads as "no findings".
        rel = p.resolve().relative_to(REPO).as_posix()
        findings.extend(audit_source(rel, p.resolve().read_text()))
    return findings


#: One snippet per class, each written to be invisible to a human skimming the file and obvious to
#: the rule. The ratchet (`tests/integration/test_test_quality_ratchet.py`) fails if any of these
#: stops being reported: an auditor that silently finds nothing is worse than none, because the
#: register then reads as a clean bill of health. `_module_import` is deliberately absent — every
#: other class here is a *shape* that can be reproduced in a snippet, while NO-PRODUCTION is a
#: property of the whole file's imports, and faking it would test the fixture rather than the rule.
_SEEDS = {
    "VACUOUS": ("def test_route_answers():\n    response = client.get('/audit')\n    print(response.status_code)\n"),
    "RANGE-OK-5XX": (
        "def test_risk_metrics():\n    r = client.get('/risk/metrics')\n    assert r.status_code in (200, 503)\n"
    ),
    "RANGE-OK-4XX": (
        "def test_page_exists():\n    r = client.get('/dashboard')\n    assert r.status_code in [200, 404]\n"
    ),
    "TAUTOLOGY": ("def test_balance():\n    total = wallet.balance\n    assert total == total\n"),
    "MOCK-ONLY": (
        "from unittest.mock import MagicMock\n"
        "\n"
        "def test_halt_calls_manager():\n"
        "    mgr = MagicMock()\n"
        "    api.trading.halt_all(None)\n"
        "    assert mgr.emergency_halt.call_count == 1\n"
    ),
    "SKIP-SKIPIF": (
        "import pytest\n"
        "\n"
        "@pytest.mark.skipif(True, reason='needs a runner')\n"
        "def test_live_broker():\n"
        "    assert client.get('/x').status_code == 200\n"
    ),
}


def run_seeds() -> list[str]:
    """Class names whose detector failed to catch its own fixture."""
    missing = []
    for kind, src in _SEEDS.items():
        hits = audit_source("_seed.py", src)
        if not any(f.kind == kind for f in hits):
            missing.append(kind)
    return missing


# The `_asserting_helpers` exemption needs a negative control beside it, or the rule decays into
# "any call to any local function counts as a check". Both directions are pinned here and run under
# --self-test, so the exemption can be neither silently widened nor silently removed.
_NEGATIVE_CONTROLS: dict[str, tuple[str, str, bool]] = {
    # name -> (source, kind, should_be_flagged)
    # `@pytest.mark.parametrize` decorates *tests*, so a parametrised body has to be measured like
    # any other. The entry used to sit in `NON_TEST_DECORATORS`, where it was not excluding
    # non-tests: it excluded 1,047 real test functions from every rule in this file — and turned
    # "add a parameter table" into a way to delete a finding without changing an assertion. These two
    # controls are the two directions of that mistake: a table must not pardon a vacuous test, and a
    # fixture that happens to be named `test_config` must still not be treated as one.
    "parametrised_vacuous_test_is_still_flagged": (
        """
import pytest


@pytest.mark.parametrize("value", [1, 2])
def test_a_table_hides_nothing(value):
    result = call(value)
""",
        "VACUOUS",
        True,
    ),
    "a_fixture_named_like_a_test_is_still_not_one": (
        """
import pytest


@pytest.fixture
def test_config():
    return {}
""",
        "VACUOUS",
        False,
    ),
    "helper_without_assert_still_vacuous": (
        """
def _no_check(r):
    return r


def test_uses_a_helper_that_asserts_nothing():
    r = call()
    _no_check(r)
""",
        "VACUOUS",
        True,
    ),
    "helper_with_assert_counts": (
        """
def _answer(r, status):
    assert r.status_code == status, r.text


def test_delegates_its_check():
    _answer(get("/health"), 200)
""",
        "VACUOUS",
        False,
    ),
    # The class-method twin of the helper exemption, both directions.
    "class_helper_with_assert_counts": (
        """
class TestSizing:
    def _assert_refused(self, result):
        assert result.quantity == 0.0

    def test_nan_sizes_nothing(self):
        self._assert_refused(size(float("nan")))
""",
        "VACUOUS",
        False,
    ),
    "class_helper_without_assert_still_vacuous": (
        """
class TestSizing:
    def _build(self):
        return size(1.0)

    def test_builds(self):
        self._build()
""",
        "VACUOUS",
        True,
    ),
    "another_classes_helper_is_not_reachable": (
        """
class Helpers:
    def _check(self, r):
        assert r


class TestOther:
    def test_uses_a_name_it_cannot_reach(self):
        self._check(call())
""",
        "VACUOUS",
        True,
    ),
    # A mock assertion can fail, so it is not VACUOUS — it is MOCK-ONLY, which is the honest label.
    "a_lone_mock_assertion_is_mock_only_not_vacuous": (
        """
def test_order_does_not_reach_the_broker():
    run(broker)
    broker.place_market_order.assert_not_called()
""",
        "VACUOUS",
        False,
    ),
    "a_lone_mock_assertion_is_still_mock_only": (
        """
def test_order_does_not_reach_the_broker():
    run(broker)
    broker.place_market_order.assert_not_called()
""",
        "MOCK-ONLY",
        True,
    ),
    # Following one tests-local helper, both directions: a helper that imports product code counts;
    # a `tests.*` name with no file behind it does not.
    "a_tests_helper_that_imports_product_code_counts": (
        """
from tests.unit._community import ALICE


def test_alice_is_named():
    assert ALICE
""",
        "NO-PRODUCTION",
        False,
    ),
    "a_tests_name_with_no_file_still_reaches_nothing": (
        """
from tests.unit._no_such_helper_module import thing


def test_thing():
    assert thing
""",
        "NO-PRODUCTION",
        True,
    ),
    # The two sides of the generalised production-import rule. Without the first, the rule forgives a
    # test module that genuinely touches nothing; without the second, it forgives only the package names
    # someone remembered to list — which is the bug that reported `test_market_data_modules.py`, a file
    # importing `market_data.*` in every test body, as exercising no production code.
    "stdlib_only_module_is_still_reported": (
        """
def test_string_helper_is_lowercase():
    assert "AbC".lower() == "abc"
""",
        "NO-PRODUCTION",
        True,
    ),
    "an_unlisted_package_import_is_production": (
        """
from market_data.redis_cache import MarketDataCache


def test_cache_reads_the_key_it_writes():
    assert MarketDataCache is not None
""",
        "NO-PRODUCTION",
        False,
    ),
    # The two sides of the tooling-import rule (owner decision 2026-12-06): an imported `scripts.*`
    # module is repository code, as a launched one already was; a stdlib import placed after a
    # `sys.path` insert of `scripts/` is not.
    "an_imported_script_is_repository_code": (
        """
from scripts import ruff_ratchet


def test_the_ratchet_counts():
    assert ruff_ratchet is not None
""",
        "NO-PRODUCTION",
        False,
    ),
    "inline_python_import_counts": (
        """import subprocess, sys

def test_script():
    subprocess.run([sys.executable, "-c", "import app"])
    assert True
""",
        "NO-PRODUCTION",
        False,
    ),
    "unlaunched_inline_import_is_still_reported": (
        """import subprocess, sys

def test_script():
    source = "import app"
    subprocess.run([sys.executable, "-c", "print(1)"])
    assert source
""",
        "NO-PRODUCTION",
        True,
    ),
    "an_import_mentioned_inside_print_is_not_an_import": (
        """import subprocess, sys

def test_script():
    subprocess.run([sys.executable, "-c", "print('import app')"])
    assert True
""",
        "NO-PRODUCTION",
        True,
    ),
    "a_stdlib_import_after_a_scripts_path_insert_is_still_reported": (
        """
import sys

sys.path.insert(0, "scripts")

import json


def test_json_round_trips():
    assert json.loads("1") == 1
""",
        "NO-PRODUCTION",
        True,
    ),
}


def run_negative_controls() -> list[str]:
    """Controls the detectors got wrong — exemptions must be narrow in both directions.

    Every exemption added to this auditor (asserting-helper calls, derived product roots) ships with a
    pair of these: one snippet that must still be flagged, one that must not be. A control suite that
    only proves "the rule fires" lets an exemption decay into a pardon, which is how the NO-PRODUCTION
    rule reached 15 % false positives in its first pass.
    """
    wrong: list[str] = []
    for name, (src, kind, should_flag) in _NEGATIVE_CONTROLS.items():
        flagged = any(f.kind == kind for f in audit_source("_control.py", src))
        if flagged is not should_flag:
            wrong.append(
                f"{name} (expected {'flag' if should_flag else 'clean'}, got {'flag' if flagged else 'clean'})"
            )
    return wrong


SEVERITY = {
    "VACUOUS": 0,
    "RANGE-OK-5XX": 1,
    "TAUTOLOGY": 2,
    "MOCK-ONLY": 3,
    "NO-PRODUCTION": 4,
    "RANGE-OK-4XX": 5,
}


def _test_paths(root: Path) -> list[Path]:
    """The files under audit, in a stable order. The artifact stores this count so a stale register
    is detectable rather than merely plausible."""
    return [p for p in sorted(root.rglob("*.py")) if "__pycache__" not in p.parts and ".venv" not in p.parts]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="tests", help="directory to audit")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--write", metavar="PATH", help="write findings + counts to a JSON file")
    ap.add_argument("--worst", type=int, default=0, help="print the N files with the most findings")
    ap.add_argument("--self-test", action="store_true", help="check each detector still catches its fixture snippet")
    args = ap.parse_args(argv)

    if args.self_test:
        missing = run_seeds()
        wrong = run_negative_controls()
        if wrong:
            print(f"EXEMPTION MISUSED (negative control failed): {wrong}", file=sys.stderr)
            return 1
        if missing:
            print(f"DETECTORS BLIND TO THEIR OWN FIXTURE: {missing}", file=sys.stderr)
            return 1
        print(
            f"all {len(_SEEDS)} detectors catch their fixture snippet; "
            f"{len(_NEGATIVE_CONTROLS)} exemption controls hold"
        )
        return 0

    paths = _test_paths(REPO / args.root)
    findings = scan(paths)

    hard = [f for f in findings if not f.kind.startswith("SKIP-")]
    skips = [f for f in findings if f.kind.startswith("SKIP-")]

    if args.write:
        counts: dict[str, int] = {}
        for f in findings:
            counts[f.kind] = counts.get(f.kind, 0) + 1
        by_file: dict[str, int] = {}
        for f in hard:
            by_file[f.file] = by_file.get(f.file, 0) + 1
        Path(args.write).write_text(
            json.dumps(
                {
                    "audited_files": len(paths),  # must match `_test_paths`, see test_the_artifact_is_not_stale
                    "test_functions": count_tests(paths),
                    "counts": counts,
                    "findings": [
                        asdict(f) for f in sorted(hard, key=lambda f: (SEVERITY.get(f.kind, 9), f.file, f.line))
                    ],
                    "skips": [asdict(f) for f in skips],
                    "by_file": dict(sorted(by_file.items(), key=lambda kv: -kv[1])),
                },
                indent=1,
                sort_keys=True,
            )
            + "\n"
        )
        print(f"wrote {len(hard)} weak-test findings and {len(skips)} skip markers to {args.write}")

    if args.json:
        print(json.dumps([asdict(f) for f in findings], indent=1))
    else:
        counts = {}
        for f in findings:
            counts[f.kind] = counts.get(f.kind, 0) + 1
        print(
            f"{len(paths)} test modules audited under {args.root}/  ·  "
            + "  ".join(f"{k}={counts[k]}" for k in sorted(counts))
        )
        order = {**SEVERITY}
        for f in sorted(hard, key=lambda f: (order.get(f.kind, 9), f.file, f.line)):
            print(f"\n{f.kind}  {f.file}:{f.line}  {f.test}\n    {f.snippet}\n    → {f.note}")
        if args.worst:
            tally: dict[str, int] = {}
            for f in hard:
                tally[f.file] = tally.get(f.file, 0) + 1
            print(f"\n--- {args.worst} files with the most weak findings ---")
            for fname, n in sorted(tally.items(), key=lambda kv: -kv[1])[: args.worst]:
                print(f"{n:4}  {fname}")
    return 1 if any(f.kind == "VACUOUS" for f in findings) else 0


if __name__ == "__main__":
    raise SystemExit(main())
