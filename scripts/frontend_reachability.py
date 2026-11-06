#!/usr/bin/env python3
"""Measure which frontend modules the production app can reach (backlog section 2).

Stdlib only. It builds the import graph of ``frontend/src`` (tests excluded),
walks it from the app entry ``main.tsx``, and classifies each named symbol:

* ``unreached-module``  the defining file is not reachable from the entry.
* ``dead-symbol``       the file is reachable, but the symbol is referenced nowhere
                        except its own definition.
* ``used-in-module``    the file is reachable and the symbol is referenced inside
                        it. Whether that use is itself reached is NOT traced here.
* ``imported-by-name``  a reachable file imports the symbol by name.

Usage:
    python scripts/frontend_reachability.py --symbol NAME=path/relative/to/src ...
    python scripts/frontend_reachability.py --from-capabilities   # the 17 section-2 rows
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend" / "src"
ENTRY = SRC / "main.tsx"

_IMPORT = re.compile(
    r"""(?:import\s+(?:type\s+)?[^'";]*?from\s*|export\s+[^'";]*?from\s*|import\s*\(\s*|import\s+)['"]([^'"]+)['"]""",
    re.S,
)
_NAMED = re.compile(r"""import\s+(?:type\s+)?\{([^}]*)\}\s*from\s*['"]([^'"]+)['"]""", re.S)
_EXTS = (".ts", ".tsx", "/index.ts", "/index.tsx")


_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.S)
_LINE_COMMENT = re.compile(r"(?<![:\\])//[^\n]*")


def code_only(text: str) -> str:
    """Remove comments so a mention in prose is not counted as a use.

    A ``//`` preceded by ``:`` is kept, so URLs inside strings survive. This is a
    line-based approximation, not a parser; it can miss a use that follows a
    ``//`` inside a string literal on the same line.
    """
    return _LINE_COMMENT.sub("", _BLOCK_COMMENT.sub("", text))


def _is_test(path: Path) -> bool:
    rel = path.relative_to(SRC).as_posix()
    return rel.startswith("test/") or "/__tests__/" in f"/{rel}" or ".test." in path.name or ".spec." in path.name


def _sources() -> dict[Path, str]:
    out: dict[Path, str] = {}
    for path in SRC.rglob("*"):
        if path.suffix in (".ts", ".tsx") and not _is_test(path):
            out[path.resolve()] = path.read_text(encoding="utf-8", errors="replace")
    return out


def _resolve(spec: str, here: Path, files: dict[Path, str]) -> Path | None:
    if not spec.startswith("."):
        return None  # bare package or alias; not a source file of this repository
    base = (here.parent / spec).resolve()
    candidates = [base] + [Path(str(base) + ext) for ext in _EXTS]
    for c in candidates:
        if c in files:
            return c
    return None


def build_graph(files: dict[Path, str]) -> dict[Path, set[Path]]:
    graph: dict[Path, set[Path]] = {p: set() for p in files}
    for path, text in files.items():
        for spec in _IMPORT.findall(text):
            target = _resolve(spec, path, files)
            if target is not None:
                graph[path].add(target)
    return graph


def reachable_from(entry: Path, graph: dict[Path, set[Path]]) -> set[Path]:
    seen = {entry}
    stack = [entry]
    while stack:
        for nxt in graph.get(stack.pop(), ()):
            if nxt not in seen:
                seen.add(nxt)
                stack.append(nxt)
    return seen


def named_importers(symbol: str, files: dict[Path, str], definer: Path) -> list[Path]:
    hits = []
    for path, text in files.items():
        if path == definer:
            continue
        for names, spec in _NAMED.findall(text):
            if re.search(rf"\b{re.escape(symbol)}\b", names) and _resolve(spec, path, files) == definer:
                hits.append(path)
                break
    return hits


def classify(symbol: str, rel_file: str, files: dict[Path, str], reached: set[Path]) -> tuple[str, str]:
    definer = (SRC / rel_file).resolve()
    if definer not in files:
        return "missing-file", f"{rel_file} does not exist"
    if definer not in reached:
        return "unreached-module", f"{rel_file} is not reachable from main.tsx"
    importers = [p.relative_to(SRC).as_posix() for p in named_importers(symbol, files, definer)]
    if importers:
        return "imported-by-name", "imported by " + ", ".join(sorted(importers))
    code = code_only(files[definer])
    occurrences = len(re.findall(rf"\b{re.escape(symbol)}\b", code))
    if occurrences <= 1:
        return "dead-symbol", f"{symbol} appears only at its definition in {rel_file}"
    live = live_declarations(definer, files, reached)
    if live is None:
        return "used-in-module", f"referenced inside {rel_file}; importers unknown (namespace or default import)"
    uses = [
        name for name, body in declarations(code) if name != symbol and re.search(rf"\b{re.escape(symbol)}\b", body)
    ]
    if any(u in live for u in uses):
        return (
            "used-in-reached-code",
            f"referenced from {', '.join(sorted(u for u in uses if u in live))} in {rel_file}",
        )
    if uses:
        return (
            "used-in-unreached-code",
            f"referenced only from {', '.join(sorted(uses))} in {rel_file}, which no reachable file uses",
        )
    return "dead-symbol", f"{symbol} referenced only outside any declaration in {rel_file}"


_DECL = re.compile(r"^(?:export\s+)?(?:const|let|var|function|class|type|interface|enum)\s+([A-Za-z_$][\w$]*)", re.M)


def declarations(text: str) -> list[tuple[str, str]]:
    """Split a module into (name, body) for each top-level declaration."""
    starts = [(m.start(), m.group(1)) for m in _DECL.finditer(text)]
    out = []
    for i, (pos, name) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else len(text)
        out.append((name, text[pos:end]))
    return out


def live_declarations(definer: Path, files: dict[Path, str], reached: set[Path]) -> set[str] | None:
    """Declarations of ``definer`` that a reachable file uses, closed over in-file references.

    Returns None when a reachable file imports the module as a namespace or default
    import, because then every export is in use and the question is not answerable here.
    """
    names: set[str] = set()
    for path, text in files.items():
        if path == definer or path not in reached:
            continue
        for spec_match in re.finditer(r"""import\s+(?:type\s+)?([^'";{]*?)\s*from\s*['"]([^'"]+)['"]""", text):
            if _resolve(spec_match.group(2), path, files) == definer and spec_match.group(1).strip():
                return None  # default import
        for spec_match in re.finditer(r"""import\s*\*\s*as\s+\w+\s*from\s*['"]([^'"]+)['"]""", text):
            if _resolve(spec_match.group(1), path, files) == definer:
                return None  # namespace import
        for names_text, spec in _NAMED.findall(text):
            if _resolve(spec, path, files) == definer:
                names.update(n.strip().split(" as ")[0].strip() for n in names_text.split(",") if n.strip())
    decls = dict(declarations(code_only(files[definer])))
    live = {n for n in names if n in decls}
    frontier = list(live)
    while frontier:
        current = frontier.pop()
        for other in decls:
            if other not in live and re.search(rf"\b{re.escape(other)}\b", decls[current]):
                live.add(other)
                frontier.append(other)
    return live


# The 17 section-2 rows of docs/ai/CAPABILITY_CALLER_INSPECTION.md that are frontend.
SECTION2_FRONTEND = [
    ("COLLAPSE_ABOVE", "hub/layout.ts"),
    ("PRONUNCIATIONS", "hub/pronunciation.ts"),
    ("clampPreferences", "hub/voicePrefs.ts"),
    ("PanelA11y", "hub/panelSchema.ts"),
    ("LiveRegionRegistry", "hub/a11yLiveRegion.ts"),
    ("breakpointFor", "hub/a11yBreakpoints.ts"),
    ("contrastRatio", "hub/a11yContrast.ts"),
    ("market_analyst", "hub/modes.ts"),
    ("research_scientist", "hub/modes.ts"),
    ("executive_briefing", "hub/modes.ts"),
    ("mission_control", "hub/modes.ts"),
    ("minimal_focus", "hub/modes.ts"),
    ("child_simple", "hub/modes.ts"),
    ("selectRenderer", "hub/projection.ts"),
    ("RENDERED_KINDS", "hub/SurfaceView.tsx"),
    ("SPAN_BY_PRIORITY", "hub/layout.ts"),
    ("LAYOUTS", "hub/layout.ts"),
]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--symbol", action="append", default=[], help="NAME=relative/path.ts")
    parser.add_argument("--from-capabilities", action="store_true")
    args = parser.parse_args(argv)

    files = _sources()
    if ENTRY.resolve() not in files:
        print("entry frontend/src/main.tsx not found", file=sys.stderr)
        return 2
    graph = build_graph(files)
    reached = reachable_from(ENTRY.resolve(), graph)
    print(f"sources={len(files)} reachable-from-main={len(reached)} unreachable={len(files) - len(reached)}")

    pairs = list(SECTION2_FRONTEND) if args.from_capabilities else []
    for item in args.symbol:
        name, _, rel = item.partition("=")
        pairs.append((name, rel))
    for symbol, rel in pairs:
        verdict, why = classify(symbol, rel, files, reached)
        print(f"{verdict:<18} {symbol:<22} {rel:<24} {why}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
