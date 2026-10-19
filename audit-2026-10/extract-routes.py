#!/usr/bin/env python3
"""Generate the current route inventory from the React Router source.

Output: audit-2026-10/routes.tsv
(path, gated_key, element, route_kind, src_line)

The app contains both self-closing routes and a nested intelligence route tree.
This scanner reads Route opening tags without trying to parse JSX expressions, so
nested pages are included in the denominator instead of being silently omitted.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
APP_TSX = REPO / "frontend" / "src" / "App.tsx"
OUT = REPO / "audit-2026-10" / "routes.tsv"

PATH_RE = re.compile(r"path=\{?[\"'](?P<p>[^\"']+)[\"']\}?")
GATED_RE = re.compile(r"gated\(\s*['\"](?P<k>[^'\"]+)")
# Components may carry JSX props, e.g. `<IntelligenceWorkspace workspace="Ask AI" />`.
COMPONENT_RE = re.compile(r"<(?P<c>[A-Z][A-Za-z0-9_]*)\b[^>]*?/?>")
REDIRECT_RE = re.compile(r"<(?:Navigate|CanonicalRedirect)\s+to=\{?[\"'](?P<to>[^\"']+)[\"']")


def iter_route_tags(text: str):
    """Yield (opening-tag-body, source-offset, self-closing) for Route tags."""
    for match in re.finditer(r"<Route\b", text):
        depth = 0
        quote: str | None = None
        i = match.end()
        while i < len(text):
            ch = text[i]
            if quote:
                if ch == quote and text[i - 1] != "\\":
                    quote = None
            elif ch in "'\"":
                quote = ch
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth = max(0, depth - 1)
            elif ch == ">" and depth == 0:
                body = text[match.end() : i]
                yield body, match.start(), body.rstrip().endswith("/")
                break
            i += 1


def main() -> int:
    if not APP_TSX.exists():
        print(f"missing {APP_TSX}", file=sys.stderr)
        return 2

    text = APP_TSX.read_text(encoding="utf-8")
    rows: list[tuple[str, str, str, str, int]] = []
    raw_route_count = len(re.findall(r"<Route\b", text))

    for body, start, _self_closing in iter_route_tags(text):
        path_match = PATH_RE.search(body)
        # <Route index ...> renders the parent route's canonical page and is not
        # a second URL, so it is represented by the parent row only.
        if not path_match:
            continue
        path = path_match.group("p")
        gate = GATED_RE.search(body)
        gated = gate.group("k") if gate else ""
        redirect = REDIRECT_RE.search(body)
        if redirect:
            element = f"CanonicalRedirect->{redirect.group('to')}"
            kind = "redirect"
        else:
            component = COMPONENT_RE.search(body)
            element = component.group("c") if component else ""
            kind = "page"
        line_no = text[:start].count("\n") + 1
        rows.append((path, gated, element, kind, line_no))

    if len(rows) == 0 or len(rows) > raw_route_count:
        print(f"parsed {len(rows)} route paths from {raw_route_count} Route tags; refusing to write", file=sys.stderr)
        return 3
    if any(not row[0] for row in rows):
        print("a route row has no path; refusing to write", file=sys.stderr)
        return 4

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8") as fh:
        fh.write("path\tgated_key\telement\troute_kind\tsrc_line\n")
        for row in rows:
            fh.write("\t".join(row[:4]) + f"\t{row[4]}\n")

    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True, check=False
    ).stdout.strip()
    dynamic = [row[0] for row in rows if ":" in row[0]]
    redirects = [row for row in rows if row[3] == "redirect"]
    blanks = [row[0] for row in rows if not row[2]]
    print(f"Route tags discovered    : {raw_route_count}")
    print(f"Route paths inventoried  : {len(rows)}")
    print(f"Dynamic (:param) paths   : {len(dynamic)}")
    print(f"Compatibility redirects  : {len(redirects)}")
    print(f"Feature-gated paths      : {sum(1 for row in rows if row[1])}")
    print(f"Elements resolved        : {len(rows) - len(blanks)} of {len(rows)}")
    if blanks:
        print(f"Elements still blank     : {blanks}")
    print(f"wrote {OUT.relative_to(REPO)} (HEAD {commit[:7]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
