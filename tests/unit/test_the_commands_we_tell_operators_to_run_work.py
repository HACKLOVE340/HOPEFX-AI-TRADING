# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A command printed for an operator has to be a command that runs.

Eight messages in this repository told an operator how to generate a secret —
the key an installation cannot start without — and handed them a command that
raises `NameError`:

    python -c "import secrets; logger.info(secrets.token_hex(32))"

`logger` is not imported in a bare `python -c` scope, so the one instruction
standing between an operator and a strong key pointed at a traceback. It is the
residue of a bulk rewrite that replaced `print(` with `logger.info(` across the
tree and rewrote the *inside of string literals* too: `auth/jwt.py`, `cli.py`,
`config/settings.py`, `mobile/api.py`, `mobile/api_v2.py` and three call sites
in `security/production_config.py`.

Reading cannot catch this class, because the broken text is a string: it parses,
it lints, and it looks like the surrounding logging. So this test runs the
commands instead — it compiles every `python -c "..."` the shipped code prints
and resolves the names they use. The scope is deliberate and stated rather than
implied: Python files only (`tests/` and `.claude/` excluded), because that is
where the defect lived, and a naive extractor over Markdown cannot tell a
line-wrapped command from a broken one.
"""

from __future__ import annotations

import ast
import functools
import builtins
import re
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]

#: `python3 -c "<code>"` / `python -c "<code>"`, the two forms the tree prints.
#: Both are in scope because the tree uses both, and a checker that only knew
#: the first would have called the other six commands unread.
_PROGRAM = re.compile(r'python3?\s+-c\s+"([^"]*)"')

_ALREADY_IMPORTED = set(dir(builtins)) | {"__name__", "__builtins__"}


@functools.cache
def _shipped_python_files() -> list[Path]:
    sys.path.insert(0, str(REPO))
    from scripts.repo_scan import iter_tracked_files

    files = []
    for path in iter_tracked_files(REPO, "*.py"):
        rel = Path(path).resolve().relative_to(REPO).as_posix() if Path(path).is_absolute() else str(path)
        if rel.startswith(("tests/", ".claude/")):
            continue
        files.append(Path(path))
    return files


@functools.cache
def _commands() -> list[tuple[str, int, str]]:
    """Every `python -c` command the shipped code prints, with its location."""
    out: list[tuple[str, int, str]] = []
    for path in _shipped_python_files():
        try:
            tree = ast.parse(Path(path).read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):  # pragma: no cover - not our subject
            continue
        rel = Path(path).resolve().relative_to(REPO).as_posix() if Path(path).is_absolute() else str(path)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                for match in _PROGRAM.finditer(node.value):
                    out.append((rel, node.lineno, match.group(1)))
    return out


def _unresolved_names(code: str) -> list[str]:
    """Names the command calls that nothing in it defines or imports."""
    tree = ast.parse(code)
    available = set(_ALREADY_IMPORTED)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            available |= {alias.asname or alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            available |= {alias.asname or alias.name for alias in node.names}
        elif isinstance(node, ast.Assign):
            available |= {target.id for target in node.targets if isinstance(target, ast.Name)}
    missing = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            base = node.func.value
            if isinstance(base, ast.Name) and base.id not in available:
                missing.append(base.id)
    return sorted(set(missing))


class TestTheScanItself:
    @pytest.mark.slow  # whole-tree AST scan; ~9 s under coverage
    def test_it_finds_commands_to_check(self) -> None:
        """The positive control.

        Every assertion below passes against a scan that finds nothing, and a
        scan that finds nothing is exactly what a broken extractor looks like.
        """
        commands = _commands()
        assert len(commands) >= 5, f"found only {len(commands)} `python -c` command(s) to check"

    def test_the_extractor_knows_a_broken_command_when_it_sees_one(self) -> None:
        # The control for the checker: feed it the exact defect this file exists
        # for, so a regex that quietly stopped matching is visible.
        assert _unresolved_names("import secrets; logger.info(secrets.token_hex(32))") == ["logger"]


class TestEveryPrintedCommandWorks:
    @pytest.mark.slow  # repo-wide scan, shared with the marked tests above
    def test_each_command_compiles(self) -> None:
        broken = []
        for rel, line, code in _commands():
            try:
                compile(code, f"{rel}:{line}", "exec")
            except SyntaxError as exc:
                broken.append(f"{rel}:{line}: {code!r} -> {exc.msg}")
        assert broken == [], "printed commands that cannot even parse:\n" + "\n".join(broken)

    @pytest.mark.slow  # repo-wide scan, shared with the marked tests above
    def test_each_command_has_the_names_it_calls(self) -> None:
        """A command that parses but raises `NameError` is no better than one that does not."""
        broken = []
        for rel, line, code in _commands():
            missing = _unresolved_names(code)
            if missing:
                broken.append(f"{rel}:{line}: {code!r} calls {', '.join(missing)}, which it never imports")
        assert broken == [], "printed commands that would fail at runtime:\n" + "\n".join(broken)

    @pytest.mark.slow  # repo-wide scan, shared with the marked tests above
    def test_the_secret_generation_advice_prints_rather_than_logs(self) -> None:
        """The eight real cases, named.

        Narrower than the two above on purpose: this is the specific shape that
        was broken — a key-generation command that logs instead of printing — so
        that a regression here is unmistakable rather than one line in a list.
        """
        offenders = [
            f"{rel}:{line}: {code}" for rel, line, code in _commands() if "secrets." in code and "print(" not in code
        ]
        assert offenders == [], offenders


# ── The sibling class: live documentation citing a script that is not there ──
#: `scripts/<name>.py`, the shape docs/ONBOARDING.md used to tell an operator to
#: run for a DB_ENCRYPTION_KEY rotation. The file did not exist, so the
#: documented recovery path failed with `No such file` — and the obvious way to
#: finish the rotation without it silently destroyed every stored TOTP secret.
#: A citation is a promise; this checks the promise has something behind it.
#: The whole path token, not the basename: a citation may be
#: `.claude/skills/ui-ux-pro-max/scripts/search.py`, and checking only
#: `scripts/search.py` reports a file that exists as missing.
_SCRIPT_REF = re.compile(r"((?:[\w.-]+/)*scripts/[A-Za-z0-9_]+\.py)")

#: Where an operator actually reads instructions. Three exclusions, each with a
#: reason rather than a shrug: archives and audit records are history, and they
#: quote broken commands on purpose (this report cites `scripts/foo.py` as an
#: illustration); `.claude/` is agent tooling, and it holds vendored third-party
#: guidance (`anthropic-best-practices.md` cites `scripts/fill_form.py` as a
#: teaching example for a different repository's skill); `docs/superpowers/plans/`
#: are build plans — records of intent whose "(new)" rows name components that
#: were deliberately never built (the multi-symbol plan's VPS-side activation
#: script is refused scope), not commands for an operator today. Flagging those
#: would be noise, and noise is how a real missing script gets ignored.
_EXCLUDED_DOC_PREFIXES = ("docs/archive/", "docs/audit/", ".claude/", "docs/superpowers/plans/")


@functools.cache
def _live_documentation() -> list[str]:
    sys.path.insert(0, str(REPO))
    from scripts.repo_scan import iter_tracked_files

    out = []
    for path in iter_tracked_files(REPO, "*.md"):
        candidate = Path(path)
        rel = candidate.resolve().relative_to(REPO).as_posix() if candidate.is_absolute() else str(path)
        if rel.startswith(_EXCLUDED_DOC_PREFIXES):
            continue
        out.append(rel)
    return out


@functools.cache
def _cited_scripts() -> list[tuple[str, int, str]]:
    """Every `scripts/<name>.py` cited by live docs or printed by shipped code."""
    out: list[tuple[str, int, str]] = []
    for rel in _live_documentation():
        try:
            text = (REPO / rel).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):  # pragma: no cover - not our subject
            continue
        for line_number, line in enumerate(text.split("\n"), 1):
            for match in _SCRIPT_REF.finditer(line):
                # A script inside another repository's URL (a `github.com/...
                # /blob/<ref>/scripts/x.py` source link) is not an instruction
                # for this checkout; the repo's own scripts are what operators run.
                if match.group(1).startswith("github.com/") or "/blob/" in match.group(1):
                    continue
                out.append((rel, line_number, match.group(1)))
    for path in _shipped_python_files():
        try:
            tree = ast.parse(Path(path).read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):  # pragma: no cover
            continue
        rel = Path(path).resolve().relative_to(REPO).as_posix() if Path(path).is_absolute() else str(path)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                # Only strings that hand someone a command. A path in a log
                # message or a provenance comment is not an instruction, and
                # `scripts/xauusd_bot.py` writes to an absolute path from the
                # machine that generated it — a finding, but not this one.
                if not re.search(r"\bpython3?\b", node.value):
                    continue
                for match in _SCRIPT_REF.finditer(node.value):
                    out.append((rel, node.lineno, match.group(1)))
    return out


def _missing_scripts(citations: list[tuple[str, int, str]]) -> list[str]:
    """Citations that resolve to nothing, in the form the reader would type.

    A citation resolves from the repository root (how `docs/ONBOARDING.md` writes
    them) or from the directory of the file citing it (how a skill writes
    `scripts/with_server.py` for a script sitting beside its own `SKILL.md`).
    Either reading is honest; assuming only the first reports real files as
    missing.
    """
    out = []
    for rel, line, cited in citations:
        candidates = [Path(cited)] if cited.startswith("/") else [REPO / cited, (REPO / rel).parent / cited]
        if not any(candidate.exists() for candidate in candidates):
            out.append(f"{rel}:{line}: {cited} does not exist")
    return out


class TestCitedScriptsExist:
    @pytest.mark.slow  # whole-tree docs scan; ~9 s under coverage
    def test_the_scan_finds_citations_to_check(self) -> None:
        """The positive control: a scan that finds nothing looks exactly like success."""
        assert len(_cited_scripts()) >= 5, f"found only {len(_cited_scripts())} script citation(s)"

    def test_the_check_knows_a_missing_script_when_it_sees_one(self) -> None:
        # The control for the checker itself, so a broken existence test cannot pass.
        assert _missing_scripts([("docs/NOWHERE.md", 1, "scripts/definitely_not_here.py")]) == [
            "docs/NOWHERE.md:1: scripts/definitely_not_here.py does not exist"
        ]
        assert _missing_scripts([("docs/ONBOARDING.md", 1, "scripts/rotate_db_encryption_key.py")]) == []
        # A path with directories in front of it is not reduced to a basename.
        assert _missing_scripts([("x.md", 1, ".claude/skills/ui-ux-pro-max/scripts/search.py")]) == []
        # And a citation relative to the citing file resolves beside it, the way
        # a skill cites its own helper script.
        assert _missing_scripts([(".claude/skills/webapp-testing/SKILL.md", 12, "scripts/with_server.py")]) == []

    @pytest.mark.slow  # repo-wide scan, shared with the marked tests above
    def test_every_script_the_documentation_tells_an_operator_to_run_exists(self) -> None:
        assert _missing_scripts(_cited_scripts()) == []
