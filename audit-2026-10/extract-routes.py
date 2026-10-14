#!/usr/bin/env python3
"""Re-derive the audited route denominator from source at 801245b.

Output: audit-2026-10/routes.tsv  (path, gated_key, element, src_line)

Why: the 2026-10-12 audit measured 98 routes; the artifact holding that list was
lost with the sandbox reset. This regenerates it from the router source so the
denominator is reproducible and reviewable.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
APP_TSX = REPO / "frontend" / "src" / "App.tsx"
OUT = REPO / "audit-2026-10" / "routes.tsv"

ROUTE_RE = re.compile(r"<Route\b(?P<body>.*?)/>", re.S)
PATH_RE = re.compile(r"""path=\{?["'](?P<p>[^"']+)["']\}?""")
GATED_RE = re.compile(r"""gated\(['"](?P<k>[^'"]+)['"]""")
COMPONENT_RE = re.compile(r"<(?P<c>[A-Z][A-Za-z0-9_]*)\s*/?>")
NAVIGATE_RE = re.compile(r"<Navigate\s+to=\{?[\"'](?P<to>[^\"']+)[\"']")


def main() -> int:
    if not APP_TSX.exists():
        print(f"missing {APP_TSX}", file=sys.stderr)
        return 2
    text = APP_TSX.read_text(encoding="utf-8")
    lines = text.splitlines()
    rows: list[tuple[str, str, str, int]] = []

    for m in ROUTE_RE.finditer(text):
        body = m.group("body")
        line_no = text[: m.start()].count("\n") + 1
        pm = PATH_RE.search(body)
        if not pm:
            continue
        path = pm.group("p")
        gm = GATED_RE.search(body)
        gated = gm.group("k") if gm else ""
        nav = NAVIGATE_RE.search(body)
        if nav:
            element = f"Navigate->{nav.group('to')}"
        else:
            cm = COMPONENT_RE.search(body)
            element = cm.group("c") if cm else ""
        rows.append((path, gated, element, line_no))

    # sanity: keep the file's own ordering (which mirrors the router tree)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8") as fh:
        fh.write("path\tgated_key\telement\tsrc_line\n")
        for path, gated, element, line_no in rows:
            fh.write(f"{path}\t{gated}\t{element}\t{line_no}\n")

    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True, check=False
    ).stdout.strip()

    dynamic = [r[0] for r in rows if ":" in r[0]]
    navigate = [r for r in rows if r[2].startswith("Navigate->")]
    print(f"route elements parsed : {len(rows)}")
    print(f"  dynamic (:param)    : {len(dynamic)} {dynamic}")
    print(f"  pure redirects      : {len(navigate)}")
    print(f"  gated by feature key: {sum(1 for r in rows if r[1])}")
    print(f"raw '<Route' lines    : {sum(1 for ln in lines if '<Route ' in ln)}")
    print(f"wrote {OUT.relative_to(REPO)}   (HEAD {commit[:7]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
