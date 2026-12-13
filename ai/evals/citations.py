# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Find where an eval citation's anchor text lives now.

Every eval item cites ``path:line`` plus an anchor string, and the line number
is part of the item's content hash, so a frozen suite cannot follow code that
moves. A dated re-freeze records new line numbers; this module is how those
numbers are found and checked: by the anchor, which must occur exactly once.

``python -m ai.evals.citations`` prints every citation of the active suite
whose anchor is no longer at its cited line, with the line it moved to.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class AnchorNotUnique(LookupError):
    """The anchor occurs zero times, or more than once, in the cited file."""


def locate(path: str, anchor: str, *, root: Path = ROOT) -> int:
    """The 1-based line of the single occurrence of ``anchor`` in ``path``."""
    lines = (root / path).read_text(encoding="utf-8").split("\n")
    hits = [n for n, text in enumerate(lines, start=1) if anchor in text]
    if len(hits) != 1:
        raise AnchorNotUnique(f"{path}: anchor {anchor!r} found on lines {hits}")
    return hits[0]


def drift(items, *, root: Path = ROOT) -> list[tuple[str, str, int, int]]:
    """(id, path, cited line, anchor line) for every item whose anchor is not at its line.

    An anchor still on its cited line is fine even if it also occurs elsewhere;
    one that left its line must be found exactly once, or ``locate`` raises.
    """
    out = []
    cache: dict[str, list[str]] = {}
    for it in items:
        lines = cache.setdefault(it.source.path, (root / it.source.path).read_text(encoding="utf-8").split("\n"))
        if 1 <= it.source.line <= len(lines) and it.source.anchor in lines[it.source.line - 1]:
            continue
        out.append((it.id, it.source.path, it.source.line, locate(it.source.path, it.source.anchor, root=root)))
    return out


def main() -> int:
    from ai.evals.model_eval_set_2026_12_13 import build_v2_suite

    moved = drift(build_v2_suite().items)
    for item_id, path, old, new in moved:
        print(f"{item_id}: {path}:{old} -> {new}")
    print(f"{len(moved)} citation(s) drifted")
    return 1 if moved else 0


if __name__ == "__main__":
    sys.exit(main())
