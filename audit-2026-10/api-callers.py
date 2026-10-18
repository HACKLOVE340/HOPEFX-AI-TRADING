#!/usr/bin/env python3
"""Which API routes has the front end ever asked for?

The audit's "43 % of the API has no caller" (F-36) and "177 write routes have
no call site anywhere in the front end" (F-79) are claims about a *join*: the
routes the backend registers, against the routes the shipped client names. The
join is mechanical and re-runnable, so it is done here instead of being argued
in prose.

Two readings are printed separately, and the difference matters:

* **called** — a route string appears as the argument of a request call
  (`api.get/post/put/patch/delete`, `fetch`, `exchangeFetch`). That is a call
  site; a person can reach the route through the product;
* **mentioned** — an explicit ``/api/…`` string appears anywhere in the client
  source, e.g. in a constants table that is then passed as a variable. That is
  weaker: the route is known to the client, but this pass cannot prove the call
  happens. A bare ``/orders`` is deliberately *not* a mention — it is also a
  frontend route, and accepting it would let a page URL hide an endpoint.

A route that is neither is the finding: **no call site and no mention**. A route
that is mentioned but never called is reported on its own, because the honest
claim there is "the client knows this path and this pass cannot see it called".

Usage::

    python audit-2026-10/api-callers.py [--openapi URL-or-path] [--src frontend/src]
                                        [--json out.json] [--top 40]

The OpenAPI document may be a file or a live URL (the dev server serves
``/openapi.json``). Exit code is 0: this is a reading, not a gate.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

HTTP_METHODS = ("get", "post", "put", "patch", "delete")

# api.get<Payload>('/api/x') — the generic argument may contain commas, so it is
# matched without assuming one token, but bounded so it cannot run away.
CALL = re.compile(
    r"\.(get|post|put|patch|delete)\s*(?:<[^()]{0,240}>)?\s*\(\s*(['\"`])(/[^'\"`]*)",
)
FETCH = re.compile(r"\b(?:fetch|exchangeFetch)\s*\(\s*(['\"`])(/[^'\"`]*)")
METHOD_NEARBY = re.compile(r"""method\s*:\s*['\"](get|post|put|patch|delete)['\"]""", re.IGNORECASE)
MENTION = re.compile(r"""['\"`](/api/[^'\"`]*)['\"`]""")
TEMPLATE = re.compile(r"\$\{[^}]*\}|\{[A-Za-z_][A-Za-z0-9_]*\}")

SOURCE_SUFFIXES = (".ts", ".tsx", ".js", ".jsx")


def normalise(path: str) -> str:
    """A path with its query, fragment, parameter names and ``/api`` prefix removed.

    The shipped client calls ``api.get('/trading/account')`` with the prefix in
    the axios base URL, while OpenAPI spells the same route
    ``/api/trading/account``. Comparing without the prefix is what makes the two
    sides comparable at all; keeping it made 1 019 routes look unreachable.
    """
    path = path.split("?")[0].split("#")[0]
    path = TEMPLATE.sub("{}", path)
    path = path.rstrip("/") or "/"
    if path.startswith("/api/"):
        path = path[4:]
    elif path == "/api":
        path = "/"
    return path


def route_pattern(route: str) -> re.Pattern[str]:
    """An OpenAPI path as a regex; every parameter matches one path segment."""
    text = normalise(route)
    parts = [re.escape(piece) for piece in text.split("{}")]
    return re.compile("^" + "[^/]+".join(parts) + "$")


def matches(route: str, call: str) -> bool:
    """Does a client call reach this route?

    Both sides may carry parameters: ``/api/alerts/{alert_id}`` matches a literal
    ``/api/alerts/ALERT-1`` and a template ``/api/alerts/{}``. A *literal* client
    path never matches a parameterised route with fewer segments, and a template
    client path is only accepted when the route has a parameter where the
    template has one — that keeps ``/api/alerts/{}`` from claiming every
    ``/api/alerts/<something>`` route and overstating coverage.
    """
    route_re = route_pattern(route)
    literal = normalise(call)
    return bool(route_re.match(literal.replace("{}", "x")))


def scan_source(root: Path) -> tuple[dict[tuple[str, str], list[str]], set[str]]:
    """Every (method, path) the client names, and every path it merely mentions."""
    calls: dict[tuple[str, str], list[str]] = defaultdict(list)
    mentions: set[str] = set()
    for path in sorted(root.rglob("*")):
        if path.suffix not in SOURCE_SUFFIXES or "node_modules" in path.parts:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        rel = str(path.relative_to(root))
        for match in CALL.finditer(text):
            calls[(match.group(1).lower(), normalise(match.group(3)))].append(rel)
        for match in FETCH.finditer(text):
            window = text[match.end(): match.end() + 300]
            verb = METHOD_NEARBY.search(window)
            calls[((verb.group(1).lower() if verb else "get"), normalise(match.group(2)))].append(rel)
        for match in MENTION.finditer(text):
            mentions.add(normalise(match.group(1)))
    return calls, mentions


def load_openapi(source: str) -> dict:
    if source.startswith(("http://", "https://")):
        # The default is the local dev server; a remote URL is the caller's choice.
        with urllib.request.urlopen(source, timeout=60) as response:
            return json.load(response)
    return json.loads(Path(source).read_text(encoding="utf-8"))


def census(document: dict, calls, mentions) -> dict:
    rows = []
    for route, operations in sorted(document.get("paths", {}).items()):
        normal = normalise(route)
        for method in operations:
            verb = method.lower()
            if verb not in HTTP_METHODS:
                continue
            callers = sorted({
                file for (called_verb, called_path), files in calls.items()
                if called_verb == verb and matches(normal, called_path) for file in files
            })
            mentioned = any(matches(normal, m) for m in mentions)
            rows.append({
                "method": verb.upper(),
                "route": normal,
                "callers": callers,
                "mentioned": mentioned,
            })
    return {"rows": rows}


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--openapi", default="http://127.0.0.1:8000/openapi.json")
    parser.add_argument("--src", default="frontend/src")
    parser.add_argument("--json", default="")
    parser.add_argument("--top", type=int, default=30)
    args = parser.parse_args(argv[1:])

    document = load_openapi(args.openapi)
    calls, mentions = scan_source(Path(args.src))
    result = census(document, calls, mentions)
    rows = result["rows"]

    called = [r for r in rows if r["callers"]]
    mentioned_only = [r for r in rows if not r["callers"] and r["mentioned"]]
    silent = [r for r in rows if not r["callers"] and not r["mentioned"]]
    writes = [r for r in rows if r["method"] != "GET"]
    silent_writes = [r for r in silent if r["method"] != "GET"]

    print(f"\n{args.openapi} × {args.src}")
    print(f"  routes {len(rows)} · called {len(called)} ({len(called) / len(rows) * 100:.1f} %)"
          f" · mentioned-only {len(mentioned_only)} · silent {len(silent)}")
    print(f"  write routes {len(writes)} · called {len(writes) - len([r for r in writes if not r['callers']])}"
          f" · silent {len(silent_writes)}")
    print("\n  by first segment (silent routes):")
    groups = Counter(r["route"].lstrip("/").split("/")[0] or "(root)" for r in silent)
    for name, count in groups.most_common(args.top):
        print(f"    /{name:<28} {count:4d} silent")
    print("\n  silent write routes (no call site, no mention):")
    for row in silent_writes[: args.top]:
        print(f"    {row['method']:6s} {row['route']}")
    if len(silent_writes) > args.top:
        print(f"    … {len(silent_writes) - args.top} more")

    if args.json:
        Path(args.json).write_text(json.dumps({
            "openapi": args.openapi,
            "source": args.src,
            "totals": {
                "routes": len(rows),
                "called": len(called),
                "mentioned_only": len(mentioned_only),
                "silent": len(silent),
                "write_routes": len(writes),
                "silent_write_routes": len(silent_writes),
            },
            "silent": silent,
        }, indent=1) + "\n", encoding="utf-8")
        print(f"\nwrote {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
