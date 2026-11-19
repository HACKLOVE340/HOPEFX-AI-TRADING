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
import ast
import json
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterator

REPO = Path(__file__).resolve().parents[1]

#: Statuses that mean "the platform did not do the thing". A test that accepts one of these as a
#: pass is not testing the endpoint; it is testing that Python runs.
FAILURE_STATUSES = {400, 401, 403, 404, 422, 500, 501, 502, 503, 504}

#: Names whose import means the test touches the repository's own code.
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
NON_TEST_DECORATORS = ("fixture", "parametrize", "property", "setter", "getter", "validator", "model_validator")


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


def _has_assert(body_node: ast.AST) -> bool:
    for n in ast.walk(body_node):
        if isinstance(n, ast.Assert):
            return True
        if isinstance(n, ast.Call):
            f = n.func
            name = getattr(f, "attr", None) or getattr(f, "id", "")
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
            if name.startswith("assert") and "mock" in ast.unparse(n).lower():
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
            ".calls",
            "called_once",
            "mock_open",
            "magicmock",
            "magickmock",
        )
    )


def check_vacuous(file: str, tree: ast.AST) -> list[Finding]:
    out: list[Finding] = []
    for fn in _tests(tree):
        if _has_assert(fn):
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
SOURCE_DIRS = ("api", "core", "scripts", "risk", "ml", "agents", "ai", "database", "services",
               "security", "brokers", "monetization", "execution", "portfolio", "alembic", "frontend")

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


def check_no_production(file: str, tree: ast.AST) -> list[Finding]:
    roots = _imports(tree)
    if roots & set(PRODUCTION_ROOTS):
        return []
    tests = list(_tests(tree))
    if not tests:
        return []
    if launches_repo_source(tree):
        return []
    return [
        Finding(
            "NO-PRODUCTION",
            file,
            tests[0].lineno,
            f"{len(tests)} test(s)",
            ", ".join(sorted(roots - {"pytest", "os", "sys", "json", "pathlib", "typing"}))[:120],
            "the module imports no repository package and launches no source by path, so no production code path \"is exercised",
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
    "VACUOUS": (
        "def test_route_answers():\n"
        "    response = client.get('/audit')\n"
        "    print(response.status_code)\n"
    ),
    "RANGE-OK-5XX": (
        "def test_risk_metrics():\n"
        "    r = client.get('/risk/metrics')\n"
        "    assert r.status_code in (200, 503)\n"
    ),
    "RANGE-OK-4XX": (
        "def test_page_exists():\n"
        "    r = client.get('/dashboard')\n"
        "    assert r.status_code in [200, 404]\n"
    ),
    "TAUTOLOGY": (
        "def test_balance():\n"
        "    total = wallet.balance\n"
        "    assert total == total\n"
    ),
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
        if missing:
            print(f"DETECTORS BLIND TO THEIR OWN FIXTURE: {missing}", file=sys.stderr)
            return 1
        print(f"all {len(_SEEDS)} detectors catch their fixture snippet")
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
