"""Find a real production consumer for each live capability, by static import.

A consumer is a non-test source file outside the capability's own module that
imports it. It is STATIC evidence that something in production references the
implementation. It is not runtime proof, and the readiness panel keeps the
runtime proof class empty on purpose.

Output: JSON {capability_id: consumer_path}, and a list of capabilities that
have no consumer (they stay unknown, and the panel says so).
"""

from __future__ import annotations

import ast
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(sys.argv[1])
sys.path.insert(0, str(ROOT))

from ai.hub import capabilities as caps

PROD_DIRS = [
    "ai",
    "api",
    "core",
    "brain",
    "security",
    "risk",
    "execution",
    "brokers",
    "data_layer",
    "persistence",
    "monitoring",
    "scripts",
    "app.py",
    "run.py",
    "main.py",
]
SKIP_PARTS = {"tests", "test", ".venv", "node_modules", "__pycache__", "migrations"}


def module_name(path: pathlib.Path) -> str:
    rel = path.relative_to(ROOT).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def py_files():
    for entry in PROD_DIRS:
        base = ROOT / entry
        if base.is_file():
            yield base
        elif base.is_dir():
            for p in base.rglob("*.py"):
                if not (set(p.relative_to(ROOT).parts) & SKIP_PARTS):
                    yield p


# importer index: imported module name -> set of importing repo-relative paths
index: dict[str, set[str]] = {}
# (module, attribute) imported by a file, for locators that name an attribute.
attr_index: dict[tuple[str, str], set[str]] = {}
for path in py_files():
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    except (SyntaxError, ValueError):
        continue
    rel = str(path.relative_to(ROOT))
    for node in ast.walk(tree):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names = [node.module] + [f"{node.module}.{a.name}" for a in node.names]
        for name in names:
            index.setdefault(name, set()).add(rel)
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            for alias in node.names:
                attr_index.setdefault((node.module, alias.name), set()).add(rel)


def target_module(evidence: str) -> tuple[str, str]:
    """Return (module, own_relative_path) for an evidence locator."""
    head = evidence.split(":", 1)[0]
    if head.endswith(".py"):
        return module_name(ROOT / head), head
    return head, str((ROOT / (head.replace(".", "/") + ".py")).relative_to(ROOT))


# Frontend consumers: a non-test TS/TSX file under frontend/src that imports the
# locator's module and, when named, the attribute.
FRONTEND_FILES: list[tuple[str, str]] = []
for path in sorted((ROOT / "frontend" / "src").rglob("*.ts*")):
    rel_parts = path.relative_to(ROOT / "frontend" / "src").parts
    if ".test." in path.name or "test" in rel_parts:
        continue
    FRONTEND_FILES.append((str(path.relative_to(ROOT)), path.read_text(encoding="utf-8", errors="replace")))


def frontend_consumers(evidence: str) -> list[str]:
    head, _, attr = evidence.partition(":")
    base = pathlib.PurePosixPath(head).with_suffix("").name
    import_re = re.compile(r"""from\s+['"][^'"]*/""" + re.escape(base) + r"""['"]""")
    hits = []
    for rel, text in FRONTEND_FILES:
        if rel == head or not import_re.search(text):
            continue
        if attr and not re.search(r"\b" + re.escape(attr) + r"\b", text):
            continue
        hits.append(rel)
    return sorted(hits)


# Computed from the full registry every run, so the output is the complete mapping.
found: dict[str, str] = {}
missing: list[str] = []
for cap in caps.REGISTRY:
    if not cap.evidence:
        continue
    module, own = target_module(cap.evidence)
    attr = cap.evidence.split(":", 1)[1] if ":" in cap.evidence and not cap.evidence.endswith(".py") else ""
    pool = attr_index.get((module, attr), set()) if attr else index.get(module, set())
    # A package __init__ re-export is not use. Only a file that imports the thing counts.
    consumers = sorted(
        p for p in pool if p != own and not p.endswith("__init__.py") and not p.startswith("ai/hub/capabilities")
    )
    if not consumers and cap.evidence.startswith("frontend/"):
        consumers = frontend_consumers(cap.evidence)
    if consumers:
        found[cap.id] = consumers[0]
    else:
        missing.append(cap.id)

json.dump({"found": found, "missing": missing}, sys.stdout, indent=1)
