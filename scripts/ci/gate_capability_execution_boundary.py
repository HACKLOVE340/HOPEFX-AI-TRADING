#!/usr/bin/env python3
"""Fail-closed static boundary for capability adapter execution code.

Capability adapters are structured provider integrations, not a general-purpose
execution environment. This gate blocks primitives that would turn the package
into shell/code execution, Docker control, raw sockets, or host-filesystem I/O.
"""

from __future__ import annotations

import ast
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DEFAULT_ROOT = REPO / "ai" / "capabilities"
FORBIDDEN_IMPORT_ROOTS = frozenset(
    {"subprocess", "docker", "pty", "pexpect", "paramiko", "fabric", "socket"}
)
FORBIDDEN_BUILTINS = frozenset({"eval", "exec", "compile", "open", "__import__"})
FORBIDDEN_OS_CALLS = frozenset(
    {
        "system",
        "popen",
        "spawnl",
        "spawnle",
        "spawnlp",
        "spawnlpe",
        "spawnv",
        "spawnve",
        "spawnvp",
        "spawnvpe",
        "execl",
        "execle",
        "execlp",
        "execlpe",
        "execv",
        "execve",
        "execvp",
        "execvpe",
    }
)
FORBIDDEN_PATH_CALLS = frozenset(
    {"open", "read_text", "write_text", "read_bytes", "write_bytes", "unlink", "rename", "replace"}
)


def _root() -> Path:
    configured = os.getenv("CAPABILITY_BOUNDARY_ROOT", "").strip()
    return Path(configured).resolve() if configured else DEFAULT_ROOT.resolve()


def _dotted(node: ast.AST) -> str:
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def findings(path: Path) -> list[str]:
    try:
        tree = ast.parse(path.read_text(), filename=str(path))
    except (OSError, SyntaxError) as exc:
        return [f"{path}: unreadable Python source ({type(exc).__name__})"]

    problems: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".", 1)[0]
                if root in FORBIDDEN_IMPORT_ROOTS:
                    problems.append(f"{path}:{node.lineno}: forbidden import {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            root = (node.module or "").split(".", 1)[0]
            if root in FORBIDDEN_IMPORT_ROOTS:
                problems.append(f"{path}:{node.lineno}: forbidden import {node.module}")
        elif isinstance(node, ast.Call):
            name = _dotted(node.func)
            if name in FORBIDDEN_BUILTINS:
                problems.append(f"{path}:{node.lineno}: forbidden call {name}")
            elif name.startswith("os.") and name.split(".", 1)[1] in FORBIDDEN_OS_CALLS:
                problems.append(f"{path}:{node.lineno}: forbidden call {name}")
            elif name.endswith(tuple(f".{item}" for item in FORBIDDEN_PATH_CALLS)):
                base = name.rsplit(".", 1)[0]
                if base == "Path" or base.endswith(".Path") or base.lower().endswith("path"):
                    problems.append(f"{path}:{node.lineno}: forbidden host-path call {name}")
    return problems


def main() -> int:
    root = _root()
    if not root.exists() or not root.is_dir():
        print(f"[capability-boundary] BLOCKED: source root is missing: {root}")
        return 1

    files = sorted(root.rglob("*.py"))
    if not files:
        print(f"[capability-boundary] BLOCKED: no Python sources under {root}")
        return 1

    problems: list[str] = []
    for path in files:
        problems.extend(findings(path))

    if problems:
        print("[capability-boundary] BLOCKED")
        for problem in problems:
            print(f"  - {problem}")
        return 1

    print(f"[capability-boundary] PASSED: {len(files)} Python source(s) are declarative-only")
    return 0


if __name__ == "__main__":
    sys.exit(main())
