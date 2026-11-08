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

PATH_RE = re.compile(r"""path=\{?["'](?P<p>[^"']+)["']\}?""")
GATED_RE = re.compile(r"""gated\(['"](?P<k>[^'"]+)['"]""")
COMPONENT_RE = re.compile(r"<(?P<c>[A-Z][A-Za-z0-9_]*)\s*/?>")
NAVIGATE_RE = re.compile(r"<Navigate\s+to=\{?[\"'](?P<to>[^\"']+)[\"']")


def iter_route_bodies(text: str):
    """Yield (body, offset) for every self-closing `<Route ... />` element.

    The body must end at the first `/>` that is *not* inside a JSX expression
    container. A route's element is usually a wrapper call holding a component —
    `element={wrap(adminOnly(<AIOperations />))}` — so a naive `<Route(.*?)/>`
    stops at that inner `/>` and truncates the body before the component name.
    That is why `element` was blank for 80 of the 105 rows of the 2026-10-12
    inventory (`<AdminPanel ` has no `>` left to match), while the bare
    `wrap(<AuthGuard>…)` rows happened to survive.

    Route elements cannot nest inside one another, so brace depth alone is
    sufficient. Anything the scanner cannot read fails loudly in `main`.
    """
    for m in re.finditer(r"<Route\b", text):
        depth, i, n = 0, m.end(), len(text)
        while i < n:
            ch = text[i]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth = max(0, depth - 1)
            elif ch == "/" and depth == 0 and text[i + 1 : i + 2] == ">":
                yield text[m.end() : i], m.start()
                break
            i += 1


def main() -> int:
    if not APP_TSX.exists():
        print(f"missing {APP_TSX}", file=sys.stderr)
        return 2
    text = APP_TSX.read_text(encoding="utf-8")
    lines = text.splitlines()
    rows: list[tuple[str, str, str, int]] = []

    # The scanner only understands self-closing routes. If a route ever gains
    # children, its body would swallow the next route's `/>` and quietly produce
    # a wrong element — so refuse to write the inventory instead.
    if "</Route>" in text:
        print("App.tsx has a <Route> with children; extractor only reads self-closing routes", file=sys.stderr)
        return 3

    for body, start in iter_route_bodies(text):
        line_no = text[:start].count("\n") + 1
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
    parsed, expected = len(rows), len(re.findall(r"<Route\b", text))
    if parsed != expected:
        print(f"parsed {parsed} routes but App.tsx holds {expected} '<Route' — refusing to write", file=sys.stderr)
        return 4
    if any(not r[0] for r in rows):
        print("a route body had no path= attribute — refusing to write", file=sys.stderr)
        return 4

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
    blank = [r[0] for r in rows if not r[2]]
    print(f"route elements parsed : {len(rows)}")
    print(f"  dynamic (:param)    : {len(dynamic)} {dynamic}")
    print(f"  pure redirects      : {len(navigate)}")
    print(f"  gated by feature key: {sum(1 for r in rows if r[1])}")
    print(f"  element resolved    : {len(rows) - len(blank)} of {len(rows)}")
    if blank:
        print(f"  element still blank : {blank}")
    print(f"raw '<Route' lines    : {sum(1 for ln in lines if '<Route ' in ln)}")
    print(f"wrote {OUT.relative_to(REPO)}   (HEAD {commit[:7]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
