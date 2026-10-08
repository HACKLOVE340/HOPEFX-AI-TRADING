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
    def test_each_command_compiles(self) -> None:
        broken = []
        for rel, line, code in _commands():
            try:
                compile(code, f"{rel}:{line}", "exec")
            except SyntaxError as exc:
                broken.append(f"{rel}:{line}: {code!r} -> {exc.msg}")
        assert broken == [], "printed commands that cannot even parse:\n" + "\n".join(broken)

    def test_each_command_has_the_names_it_calls(self) -> None:
        """A command that parses but raises `NameError` is no better than one that does not."""
        broken = []
        for rel, line, code in _commands():
            missing = _unresolved_names(code)
            if missing:
                broken.append(f"{rel}:{line}: {code!r} calls {', '.join(missing)}, which it never imports")
        assert broken == [], "printed commands that would fail at runtime:\n" + "\n".join(broken)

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
