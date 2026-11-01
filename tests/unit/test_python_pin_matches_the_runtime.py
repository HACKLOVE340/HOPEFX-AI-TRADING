"""The declared Python range must match the interpreter this project actually runs.

Written after a real install failure on a MacBook, 2026-09-19. The user's
`pip install -r requirements.txt` died like this:

    Collecting coincurve<21,>=20.0.0 (from hdwallet<4.0.0,>=3.6.1 ...)
      Using cached coincurve-20.0.0.tar.gz
      Getting requirements to build wheel ... error
      ERROR: Use build.verbose instead of cmake.verbose for scikit-build-core >= 0.10

That is not a code defect and not a broken machine. The chain, measured against
PyPI at the time:

  * requirements.txt:51 takes `hdwallet>=3.6.1,<4.0.0`, and hdwallet pins
    `coincurve<21,>=20.0.0`. 3.6.1 is the LATEST hdwallet, so no newer release
    lifts that pin.
  * coincurve 20.0.0 ships macOS arm64 wheels for cp38-cp312 only.
  * coincurve 21.0.0 does have a cp313 wheel — but hdwallet forbids >=21.

So on Python 3.13 pip has no wheel, falls back to the sdist, and the build dies
deep inside cmake. Nothing in this repository can fix that; the constraint is
upstream.

What this repository COULD do, and did not, is say so. `requires-python` was
">=3.10" with NO upper bound, advertising a 3.13 that demonstrably cannot
install — while the classifiers right beside it already stopped at 3.12. The
two disagreed, and the one pip reads was the wrong one.

The ceiling is not cosmetic. CLAUDE.md pins 3.12 because the committed .pkl
model artifacts are pickled on it, and a different interpreter produces bytes
that fail `ml/__init__.py::_verify_checksum`. A 3.13 environment that DID
install would break the model loader instead — a worse failure, because it is
silent until inference.

This test derives everything from the Dockerfile rather than repeating a
number, so changing the image's Python turns it red instead of letting the
pins rot.
"""

from __future__ import annotations

import ast
import re
import tomllib
from pathlib import Path
from urllib.parse import unquote

import pytest
from packaging.specifiers import SpecifierSet
from packaging.version import Version

_ROOT = Path(__file__).resolve().parents[2]


def _dockerfile_python() -> Version:
    """The interpreter production actually runs, read from the image tag."""
    text = (_ROOT / "Dockerfile").read_text()
    m = re.search(r"^FROM\s+python:(\d+)\.(\d+)", text, re.M)
    assert m, "no `FROM python:X.Y` in the Dockerfile — this test cannot anchor"
    return Version(f"{m.group(1)}.{m.group(2)}")


def _pyproject_requires() -> str:
    data = tomllib.loads((_ROOT / "pyproject.toml").read_text())
    spec = data["project"]["requires-python"]
    assert spec, "pyproject declares no requires-python"
    return spec


def _setup_py_requires() -> str:
    text = (_ROOT / "setup.py").read_text()
    m = re.search(r"python_requires\s*=\s*[\"']([^\"']+)[\"']", text)
    assert m, "no python_requires in setup.py"
    return m.group(1)


def _ci_matrix_versions() -> list[Version]:
    text = (_ROOT / ".github/workflows/ci.yml").read_text()
    m = re.search(r"python-version:\s*\[([^\]]+)\]", text)
    assert m, "no python-version matrix in ci.yml"
    return [Version(v.strip().strip("\"'")) for v in m.group(1).split(",")]


# ── positive controls: the harness read real things ──────────────────────────


def test_the_harness_found_every_source_it_anchors_on():
    """Without this, an unparsed file makes every assertion below vacuous."""
    assert _dockerfile_python() >= Version("3.10")
    assert _pyproject_requires().strip() != ""
    assert _setup_py_requires().strip() != ""
    assert len(_ci_matrix_versions()) >= 2


# ── the pins agree with each other ───────────────────────────────────────────


def test_setup_py_and_pyproject_declare_the_same_range():
    """Two files, one answer. pip reads one of them; both must say it."""
    assert _setup_py_requires() == _pyproject_requires()


# ── the range matches the runtime ────────────────────────────────────────────


def test_the_range_admits_the_interpreter_production_runs():
    spec = SpecifierSet(_pyproject_requires())
    docker = _dockerfile_python()
    assert docker in spec, f"the Dockerfile runs {docker}, which {spec} excludes"


def test_the_range_admits_every_version_ci_tests():
    spec = SpecifierSet(_pyproject_requires())
    for v in _ci_matrix_versions():
        assert v in spec, f"CI tests {v}, which {spec} excludes"


def test_the_range_has_a_CEILING_and_it_excludes_the_next_minor():
    """The fix. An open-ended floor advertises a Python that cannot install.

    Derived, not hard-coded: whatever the Dockerfile runs, the minor above it
    is unsupported until someone deliberately raises both.
    """
    spec_text = _pyproject_requires()
    spec = SpecifierSet(spec_text)
    assert any(s.operator in ("<", "<=", "==", "~=") for s in spec), (
        f"requires-python is {spec_text!r} — no upper bound, so pip will accept a "
        "Python this project cannot install on and fail deep in a cmake build"
    )
    docker = _dockerfile_python()
    next_minor = Version(f"{docker.major}.{docker.minor + 1}")
    assert next_minor not in spec, (
        f"{spec_text} admits {next_minor}, but hdwallet pins coincurve<21 and "
        f"coincurve 20.0.0 has no {next_minor} wheel — pip builds from sdist and fails"
    )


def test_the_classifiers_match_the_declared_range():
    """The classifiers already stopped at the Dockerfile's minor while
    python_requires ran past it. That disagreement is what this pins shut."""
    data = tomllib.loads((_ROOT / "pyproject.toml").read_text())
    spec = SpecifierSet(_pyproject_requires())
    classified = [
        Version(m.group(1))
        for c in data["project"].get("classifiers", [])
        if (m := re.fullmatch(r"Programming Language :: Python :: (\d+\.\d+)", c))
    ]
    assert classified, "no versioned Python classifiers to check"
    for v in classified:
        assert v in spec, f"classifier claims {v}, which {spec} excludes"


@pytest.mark.parametrize("path", ["setup.py", "pyproject.toml"])
def test_neither_file_claims_a_python_the_other_denies(path: str):
    spec = SpecifierSet(_pyproject_requires() if path == "pyproject.toml" else _setup_py_requires())
    docker = _dockerfile_python()
    assert docker in spec
    assert Version(f"{docker.major}.{docker.minor + 1}") not in spec


# ── The floor ────────────────────────────────────────────────────────────────
# Everything above guards the CEILING. The ceiling half of this defect was fixed
# on 2026-09-19; the floor half was not, and `requires-python = ">=3.10,<3.13"`
# went on advertising an interpreter the code cannot import on. Nothing caught
# it because this file never checked the floor — the guard was half a guard.
#
# So the floor is DERIVED from the code the same way the ceiling is derived from
# the Dockerfile: whatever 3.11-only names the shipped code imports with no
# fallback, the declared floor has to admit. Re-measured 2026-10-08: 13 such
# imports (core/, monetization/, scripts/, strategies/) and 31 more behind
# `try`/`except` fallbacks, which do not constrain the floor.

_PY311_ONLY = {
    "tomllib": "tomllib was added in 3.11",
    "StrEnum": "enum.StrEnum was added in 3.11",
    "ExceptionGroup": "builtin ExceptionGroup was added in 3.11",
    "TaskGroup": "asyncio.TaskGroup was added in 3.11",
    "Self": "typing.Self was added in 3.11",
}
_SCAN_SKIP = {".git", ".venv", "tests", "build", "dist", "node_modules", ".claude", "__pycache__"}


def _imported_names(node: ast.Import | ast.ImportFrom) -> set[str]:
    if isinstance(node, ast.Import):
        return {alias.name.split(".")[0] for alias in node.names}
    names = set()
    if node.module:
        names.add(node.module.split(".")[0])
    names |= {alias.name for alias in node.names}
    return names


def _walk_imports(
    node: ast.AST, guarded: bool = False
) -> list[tuple[ast.Import | ast.ImportFrom, bool]]:
    """Every import statement, flagged with whether a fallback could cover it."""
    found: list[tuple[ast.Import | ast.ImportFrom, bool]] = []
    if isinstance(node, ast.Try):
        for body_stmt in node.body:
            found.extend(_walk_imports(body_stmt, True))
        for handler_node in (*node.handlers, *node.orelse, *node.finalbody):
            found.extend(_walk_imports(handler_node, guarded))
        return found
    if isinstance(node, ast.If) and "version_info" in ast.dump(node.test):
        for if_body_stmt in node.body:
            found.extend(_walk_imports(if_body_stmt, True))
        for else_stmt in node.orelse:
            found.extend(_walk_imports(else_stmt, guarded))
        return found
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return [(node, guarded)]
    for descendant in ast.iter_child_nodes(node):
        found.extend(_walk_imports(descendant, guarded))
    return found


def _unguarded_py311_imports() -> list[str]:
    """`path:line imports NAME` for every 3.11-only import with no fallback."""
    hits: list[str] = []
    for path in sorted(_ROOT.rglob("*.py")):
        rel = path.relative_to(_ROOT)
        if any(part in _SCAN_SKIP for part in rel.parts):
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            continue
        for node, guarded in _walk_imports(tree):
            matched = _imported_names(node) & set(_PY311_ONLY)
            if matched and not guarded:
                name = sorted(matched)[0]
                hits.append(f"{rel}:{node.lineno} imports {name} — {_PY311_ONLY[name]}")
    return hits


def test_the_harness_can_see_the_py311_only_imports_it_anchors_on():
    """A scan that finds nothing agrees with every floor, so prove it is live.

    `ast` is asked for the one file the audit recorded by hand; if this stops
    finding it, the guard below has stopped measuring rather than passed.
    """
    hits = _unguarded_py311_imports()
    assert hits, "no unguarded 3.11-only import found anywhere — is the scan live?"
    assert any("core/venue_evidence.py" in h for h in hits), hits


def test_the_floor_admits_the_imports_the_code_actually_makes():
    """The fix. A floor below what the code imports is a false promise.

    Nothing else in this repository can catch it: pip resolves successfully, the
    install succeeds, and the first import of `core.venue_evidence` or
    `core.ai_contracts` raises ImportError on the advertised interpreter.
    """
    hits = _unguarded_py311_imports()
    required = Version("3.11")
    spec = SpecifierSet(_pyproject_requires())
    if not hits:
        pytest.skip("no unguarded 3.11-only import remains, so no floor is required")
    assert list(spec.filter([Version("3.10")])) == [], (
        f"requires-python is {_pyproject_requires()!r}, which still admits 3.10, "
        f"but the code imports 3.11-only names with no fallback in {len(hits)} place(s):\n  " + "\n  ".join(hits[:6])
    )
    assert required in spec, f"{_pyproject_requires()!r} excludes {required}"
    assert required in SpecifierSet(_setup_py_requires()), (
        f"setup.py still advertises {_setup_py_requires()!r}, and that is the copy pip reads first"
    )


def test_the_readme_badge_advertises_only_supported_pythons():
    """README.md:20 was the third copy of the false floor. A badge is a claim."""
    text = (_ROOT / "README.md").read_text(encoding="utf-8")
    assert "badge/python-" in text, "the README stopped carrying a Python badge"
    payload = re.split(r"-[0-9A-Fa-f]{6}", text.split("badge/python-", 1)[1], maxsplit=1)[0]
    advertised = [Version(v.strip()) for v in unquote(payload).split("|") if v.strip()]
    assert advertised, f"could not read versions from the badge payload {payload!r}"
    spec = SpecifierSet(_pyproject_requires())
    for version in advertised:
        assert version in spec, f"README badge advertises Python {version}, which {_pyproject_requires()} excludes"


def test_the_launchers_do_not_wave_through_a_python_the_code_cannot_run():
    """`start.bat` / `start.ps1` are a control, and they encoded the false floor.

    Both checked for Python 3.10 and said "Python 3.10+ required", then handed
    the interpreter to an application that raises ImportError on 3.10. A
    launcher that admits an interpreter the code cannot import on is the same
    defect as the metadata, one layer out.
    """
    gates = {
        "start.bat": re.search(r"%PY_MINOR%\s+LSS\s+(\d+)", (_ROOT / "start.bat").read_text(encoding="utf-8")),
        "start.ps1": re.search(r"\[int\]\$parts\[1\]\s+-lt\s+(\d+)", (_ROOT / "start.ps1").read_text(encoding="utf-8")),
    }
    for name, match in gates.items():
        assert match, f"{name} no longer gates on the Python minor version — is the launcher still checked?"
        minor = int(match.group(1))
        assert minor >= 11, (
            f"{name} accepts Python 3.{minor}, but this project cannot import on 3.{minor}: "
            "it needs >=3.11 (see the floor test above)"
        )
