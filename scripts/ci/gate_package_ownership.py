#!/usr/bin/env python3
"""Check registered package ownership and cross-package import boundaries.

Only top-level Python packages (directories with ``__init__.py``) are in scope.
The register records today's edges, so adding a new edge or package requires a
reviewed architectural decision rather than silently expanding dependencies.
"""

from __future__ import annotations

import ast
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _imports(source: str) -> set[str]:
    tree = ast.parse(source)
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".", 1)[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".", 1)[0])
    return names


def check_repository(root: Path = ROOT) -> list[str]:
    """Return actionable deviations from the reviewed register."""
    register = root / "package_register.toml"
    if not register.is_file():
        return ["missing package_register.toml"]
    packages = tomllib.loads(register.read_text(encoding="utf-8")).get("package", {})
    if not isinstance(packages, dict):
        return ["package_register.toml: [package] must be a table"]
    existing = {p.name: p for p in root.iterdir() if p.is_dir() and (p / "__init__.py").is_file()}
    errors: list[str] = []
    for name in sorted(existing.keys() - packages.keys()):
        errors.append(f"unregistered package {name}")
    for name in sorted(packages.keys() - existing.keys()):
        errors.append(f"register references missing package {name}")
    for name, metadata in sorted(packages.items()):
        if not isinstance(metadata, dict):
            errors.append(f"package {name}: expected a table")
            continue
        for field in ("domain", "status", "tier", "imports", "forbidden_importers"):
            if field not in metadata:
                errors.append(f"package {name}: missing {field}")
        if name not in existing:
            continue
        allowed = metadata.get("imports", [])
        if not isinstance(allowed, list) or not all(isinstance(n, str) for n in allowed):
            errors.append(f"package {name}: imports must be a list of packages")
            continue
        for target in sorted(set(allowed) - existing.keys()):
            errors.append(f"package {name}: unknown import target {target}")
        forbidden = metadata.get("forbidden_importers", [])
        if not isinstance(forbidden, list) or not all(isinstance(n, str) for n in forbidden):
            errors.append(f"package {name}: forbidden_importers must be a list of packages")
        else:
            for importer in sorted(set(forbidden) - existing.keys()):
                errors.append(f"package {name}: unknown forbidden importer {importer}")
        for path in sorted(existing[name].rglob("*.py")):
            if any(part in {"__pycache__", ".venv"} for part in path.parts):
                continue
            try:
                found = _imports(path.read_text(encoding="utf-8"))
            except (SyntaxError, UnicodeError) as exc:
                errors.append(f"{path.relative_to(root)}: cannot inspect imports: {exc}")
                continue
            for target in sorted((found & existing.keys()) - {name}):
                target_meta = packages.get(target, {})
                forbidden = target_meta.get("forbidden_importers", []) if isinstance(target_meta, dict) else []
                if target in allowed and name not in forbidden:
                    continue
                for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                    if isinstance(node, ast.Import):
                        referenced = {alias.name.split(".", 1)[0] for alias in node.names}
                    elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                        referenced = {node.module.split(".", 1)[0]}
                    else:
                        continue
                    if target in referenced:
                        errors.append(f"{path.relative_to(root)}:{node.lineno}: {name} -> {target} is not allowed")
    return errors


if __name__ == "__main__":
    problems = check_repository()
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        raise SystemExit(1)
    print("Package register and import edges match the repository")
