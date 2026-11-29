#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Measure what a browser must fetch before the frontend can paint.

Why this exists
---------------
Chunk *count* and *total build size* are the wrong things to watch. What a visitor
pays for is the **eager set**: the entry module plus everything `index.html` names
with `<link rel="modulepreload">`, because the browser requests all of it before it
runs a line of application code. A build can keep every route behind `lazy()` and
still ship the whole superadmin dashboard to someone reading the login page, and the
total-bytes number will not show it — 2026-11-17 measured exactly that, 3,187 kB
raw / 808 kB gzipped eager, with the lazy() boundaries intact and 4.9 MB total.

The cause was `manualChunks` naming a chunk after a route directory: Rolldown puts
shared modules into the chunk that first imports them, so the entry's static import
of one shared symbol made the entire route chunk eager. `scripts/ci/gate_frontend_
initial_payload.py` refuses that shape at the config, and calls here to check the
measured payload whenever a build exists.

Rule 2 applies to the missing-build case: no build is NOT 0 kB, it is unmeasured,
and `--max-kb` then exits 2 rather than passing.

Usage
-----
  python scripts/frontend_initial_payload.py [--dist static] [--json] [--max-kb N]

Exit codes: 0 within budget (or no budget asked), 1 over budget, 2 nothing to measure.
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

#: `rel` values whose presence in index.html means "fetch this before you run".
EAGER_RELS = ("modulepreload", "preload", "stylesheet")

#: Written out rather than assembled from EAGER_RELS, so the pattern is readable in
#: one piece; `test_gate_frontend_initial_payload.py` asserts the two stay in step.
_LINK_HREF = re.compile(r'<link[^>]*rel="(?:modulepreload|preload|stylesheet)"[^>]*href="([^"]+)"')
_SCRIPT_SRC = re.compile(r'<script[^>]*type="module"[^>]*src="([^"]+)"')


@dataclass
class Payload:
    """The eager set of one built frontend."""

    dist: Path
    files: list[str] = field(default_factory=list)
    raw_bytes: int = 0
    gzip_bytes: int = 0
    missing: list[str] = field(default_factory=list)

    @property
    def raw_kb(self) -> int:
        return self.raw_bytes // 1024

    @property
    def gzip_kb(self) -> int:
        return self.gzip_bytes // 1024

    def largest(self) -> tuple[str, int] | None:
        best: tuple[str, int] | None = None
        for f in self.files:
            size = (self.dist / f.lstrip("/")).stat().st_size
            if best is None or size > best[1]:
                best = (f, size)
        return best

    def as_dict(self) -> dict[str, object]:
        top = self.largest()
        return {
            "dist": str(self.dist),
            "files": len(self.files),
            "raw_kb": self.raw_kb,
            "gzip_kb": self.gzip_kb,
            "largest": None if top is None else {"path": top[0], "raw_kb": top[1] // 1024},
            "missing_from_disk": self.missing,
        }


def eager_paths(index_html: Path) -> tuple[list[str], list[str]]:
    """Return (referenced eager paths, referenced-but-absent paths)."""
    text = index_html.read_text(encoding="utf-8")
    refs = [m.group(1) for m in _SCRIPT_SRC.finditer(text)]
    refs += [m.group(1) for m in _LINK_HREF.finditer(text)]
    seen: list[str] = []
    for r in refs:
        if r not in seen:
            seen.append(r)
    present, absent = [], []
    for r in seen:
        (present if (index_html.parent / r.lstrip("/")).is_file() else absent).append(r)
    return present, absent


def measure(dist: Path) -> Payload | None:
    """Measure *dist*; None when there is no built index.html to measure."""
    index_html = dist / "index.html"
    if not index_html.is_file():
        return None
    files, missing = eager_paths(index_html)
    payload = Payload(dist=dist, files=files, missing=missing)
    for f in files:
        path = dist / f.lstrip("/")
        raw = path.read_bytes()
        payload.raw_bytes += len(raw)
        payload.gzip_bytes += len(gzip.compress(raw, 9))
    return payload


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Measure the frontend's eager (pre-paint) payload.")
    ap.add_argument("--dist", default="static", help="built frontend directory (default: static)")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--max-kb", type=int, default=0, help="fail (exit 1) when the eager raw total exceeds this")
    args = ap.parse_args(argv)

    dist = Path(args.dist)
    if not dist.is_absolute():
        dist = REPO_ROOT / dist
    payload = measure(dist)

    if payload is None:
        # Rule 2: an unmeasured value is absent, never zero. A tree with no build
        # cannot be reported as a 0 kB payload, which is what a passing gate would
        # otherwise mean.
        print(f"frontend initial payload: UNMEASURED — no built index.html at {dist}", file=sys.stderr)
        print("build it first: (cd frontend && npm ci && npm run build)", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(payload.as_dict(), indent=2))
    else:
        top = payload.largest()
        print(
            f"frontend initial payload: {payload.files} eager files · "
            f"{payload.raw_kb:,} kB raw · {payload.gzip_kb:,} kB gzipped"
            + (f" · largest {top[0]} ({top[1] // 1024:,} kB)" if top else "")
        )
        for f in payload.files:
            size = (dist / f.lstrip("/")).stat().st_size // 1024
            print(f"  {size:6,} kB  {f}")
        if payload.missing:
            print(f"  referenced but absent: {', '.join(payload.missing)}")

    if args.max_kb and payload.raw_kb > args.max_kb:
        print(
            f"OVER BUDGET: eager payload {payload.raw_kb:,} kB > {args.max_kb:,} kB — "
            "a chunk that every page loads is carrying something only one page needs",
            file=sys.stderr,
        )
        return 1
    if args.max_kb:
        print(f"within the {args.max_kb:,} kB eager budget")
    return 0


if __name__ == "__main__":
    sys.exit(main())
