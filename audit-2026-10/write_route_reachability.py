#!/usr/bin/env python3
"""
Write-route reachability: which mutating routes can a screen reach?

Why this exists. The audit keeps asserting "N write routes have no front-end
reference" while nothing in the tree measures it. A count that no measurement
produces is not a finding, it is a rumour — and the audit has already been bitten
once by exactly that (F-77's index row said "26 controls" while its own file said
29). This tool is the measurement, so every number quoted from it can be re-run.

What it does.

1. Enumerates the routes of the **assembled** application (`from app import app`),
   because that is what serves requests. A route that exists in a router module
   but is shadowed, unmounted, or absent from the app is not reachable and should
   not be counted as a screen's missed opportunity.
2. Keeps the mutating methods — POST, PUT, PATCH, DELETE. Reads are not this
   question: a write is what changes state, and the operator question is whether a
   person can perform it from the platform.
3. Looks for each route in the front-end sources, matching the path the way a
   caller writes it: template literals with `${…}` interpolation, plain strings,
   and the path with or without its `/api` (and `/api/v1`) prefix.
4. Classifies rather than silently excluding. A route with no front-end reference
   is either **headless by rule** — matched against an explicit, named list of
   server-to-server surfaces with the reason stated — or **unreferenced**, which
   is the finding. The distinction is the whole point: a Stripe webhook has no
   screen and never will, and calling that a defect would bury the ones that are.

Outputs (committed, so the reading can be checked without re-running anything):

* `audit-2026-10/source/write-route-reachability.json` — every write route,
  its handler location, its class, and the file:line of the reference when one
  was found.
* stdout — the counts, with the denominators, and the unreferenced list.

`--self-test` proves the matcher can fail: a route the front end definitely calls
must be found, a fabricated path must resolve to nothing, and the scanner must
have actually read the front-end tree.
"""

# ruff: noqa: PLR2004 — dated audit artefact, kept byte-faithful to what ran:
# PLR2004 are measurement thresholds and scratch paths recorded as-is,
# not patterns to copy; structural findings are fixed in place.
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
FRONTEND_SRC = REPO / "frontend" / "src"
OUT = HERE / "source" / "write-route-reachability.json"

WRITE_METHODS = ("POST", "PUT", "PATCH", "DELETE")

#: How few front-end files would mean the scan is not reading the tree.
MINIMUM_FRONTEND_SOURCES = 100

#: How few referenced routes would mean the matcher is broken rather than the app.
MINIMUM_CALLED_ROUTES = 40
FRONTEND_SUFFIXES = (".ts", ".tsx", ".js", ".jsx", ".mjs")

#: Routes with no screen, by rule, with the reason. Each entry is
#: (regex on the route path, reason). Order matters only for reporting.
HEADLESS_BY_RULE: list[tuple[str, str]] = [
    (r"^/api/(v\d+/)?webhooks?/", "inbound provider webhook — the caller is Stripe/broker, not a person"),
    (r"^/api/(v\d+/)?billing/webhook", "inbound provider webhook — the caller is the payment provider"),
    (
        r"^/api/(v\d+/)?auth/(login|logout|register|refresh|password|verify|token)",
        "credential entry point — called by the client's auth layer, not a screen action",
    ),
    # Note the deliberate *absence* of `2fa/` above: `/auth/2fa/setup`, `/2fa/confirm` and
    # `/2fa/disable` had no call site in the front end when this tool first ran, and a rule
    # that named them "the client's auth layer" would have hidden a real gap — the platform
    # offers TOTP enrolment routes and no screen enrols anyone. They are reported as
    # unreferenced until a screen calls them.
    (r"^/api/(v\d+/)?email/webhook", "inbound provider webhook — the caller is the mail provider"),
    (r"^/api/(v\d+/)?health", "liveness probe — the caller is the orchestrator"),
    (r"^/api/(v\d+/)?metrics", "scrape endpoint — the caller is Prometheus"),
    (r"^/api/(v\d+/)?docs", "API documentation mount"),
    (r"^/api/(v\d+/)?openapi", "schema mount"),
    (r"^/(metrics|health|ready|live|startupz)", "infrastructure mount"),
    (r"^/api/(v\d+/)?internal/", "internal surface — named as internal, called by the platform's own jobs"),
    (r"^/api/(v\d+/)?cron/", "scheduled job entry — the caller is the scheduler"),
    (r"^/api/(v\d+/)?admin/jobs/", "job runner control — reached by the job runner's own dispatcher"),
    (r"^/api/(v\d+/)?ws", "websocket handshake"),
]


def route_suffix(path: str) -> str:
    """The path as a front-end caller writes it: without the API prefix."""
    suffix = path
    for prefix in ("/api/v1", "/api/v2", "/api"):
        if suffix.startswith(prefix):
            suffix = suffix[len(prefix) :]
            break
    return suffix or "/"


#: What may not follow a match: another path segment (`/orders` must not match
#: inside `/orders/123/risk-decision`), a word character, or a hyphen (`/orders`
#: must not match inside `/orders-archive`). Everything else may — a query string,
#: a closing quote, a comma, a template's closing backtick or the end of the file.
#:
#: This boundary is the correction of a measured defect in this instrument: without
#: it, the page that calls `/superadmin/trading/interventions/{id}/execute` was
#: counted as calling `/superadmin/trading/interventions` as well, so one call site
#: was credited to two routes and "called from the front end" read higher than the
#: evidence supported. An instrument whose error direction is to *overstate*
#: coverage is the one an audit can least afford to trust.
_PATH_BOUNDARY = r"(?![\w/\-])"


def path_pattern(path: str) -> re.Pattern[str]:
    """A pattern matching the path as written in source, interpolations and all.

    `/orders/{order_id}/risk-decision` must match ``/orders/${id}/risk-decision``,
    ``/orders/o-8843/risk-decision`` and ``"/orders/" + id + "/risk-decision"``.
    A path parameter therefore matches an interpolation, a bare identifier, or a
    plain segment; separators are matched literally, and the whole match must end
    at a path boundary (see `_PATH_BOUNDARY`).
    """
    suffix = route_suffix(path)
    parts: list[str] = []
    for segment in re.split(r"(\{[^}]*\})", suffix):
        if not segment:
            continue
        if segment.startswith("{") and segment.endswith("}"):
            parts.append(r"(?:\$\{[^}]+\}|[A-Za-z_][\w.]*|\+[^+\n]*\+|[^/\"'`\s]{1,64})")
        else:
            parts.append(re.escape(segment))
    return re.compile("".join(parts) + _PATH_BOUNDARY)


def frontend_sources() -> list[Path]:
    return [
        path
        for path in sorted(FRONTEND_SRC.rglob("*"))
        if path.is_file() and path.suffix in FRONTEND_SUFFIXES and "node_modules" not in path.parts
    ]


#: What makes an occurrence a *call* rather than a mention. A comment that names
#: a route (`OrderEntryForm.tsx` documents `POST /api/trading/orders`) proves
#: somebody knew the route; it does not prove anything calls it.
#: Where a call *starts*. The generic argument list is deliberately not consumed
#: here: `api.post<{ plan: Record<string, unknown>; message: string }>(` has a `>`
#: inside it, so a `<[^>]*>` pattern either stops early or fails to match at all —
#: and a scan that cannot see the token reads a real call site as a mention.
CALL_TOKENS = re.compile(
    r"""\.(?:post|put|patch|delete)\s*[<(]|"""
    r"""\bfetch\s*\(|"""
    r"""\bmethod\s*:\s*[`'"](?:POST|PUT|PATCH|DELETE)[`'"]""",
    re.IGNORECASE,
)
#: How far back a call token may sit from the path it calls. Source formatting puts
#: them far apart: a method whose argument type is annotated
#: (`validateProposal: (body: { proposal_id: string; environment: 'sandbox' |
#: 'paper' | 'canary' }) => api.post<{ ... }>(` then a newline, then the path) puts
#: ninety characters of TypeScript between the two, and a 300-character window
#: read those call sites as *mentions*. Twelve routes the AI Operations page calls
#: were reported as "mentioned but never called" — an instrument whose error
#: direction is to *understate* coverage is the second-worst kind. What separates a
#: call from a mention is not distance but structure, and structure is what
#: `is_call_site` reads.
CALL_LOOKBEHIND = 4000


def is_call_site(text: str, path_start: int) -> bool:
    """Is the path at `path_start` an argument of a call, or only a string?

    The token alone is not enough. `api.get('/health'); const label = '/orders'`
    has `.get(` within a few characters of `/orders` and calls nothing. So the last
    call token before the path must still be *open* at the path: the parentheses it
    opened must not have closed in between.

    A `method: 'POST'` token has no parenthesis of its own, so it is bounded by
    distance instead — it is read inside a fetch options object, a few lines at
    most from the URL it belongs to.
    """
    window_start = max(0, path_start - CALL_LOOKBEHIND)
    window = text[window_start:path_start]
    hits = list(CALL_TOKENS.finditer(window))
    if not hits:
        return False
    last = hits[-1]
    tail = window[last.start() :]
    if last.group(0).lstrip().lower().startswith("method"):
        return len(tail) <= 300
    # Step over the generic argument list when the token ended with `<`, then from
    # the call's own `(` to the path: still inside the call argument list means the
    # depth never returns to zero.
    start = tail.find("(")
    generic = tail.find("<")
    if generic != -1 and (start == -1 or generic < start):
        depth_angle = 0
        for position, char in enumerate(tail[generic:], start=generic):
            if char == "<":
                depth_angle += 1
            elif char == ">":
                depth_angle -= 1
                if depth_angle == 0:
                    start = tail.find("(", position)
                    break
    if start == -1:
        return False
    depth = 0
    for char in tail[start:]:
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth <= 0:
                return False
    return depth >= 1


def display(path: Path) -> str:
    """A source's location for a report: repo-relative when it is in the tree.

    Not every source a caller hands this function lives under the repository root —
    a control built from synthetic files does not, and neither would another
    checkout. Assuming it does made the function raise instead of reporting, which
    the first version of that control caught.
    """
    try:
        return str(path.relative_to(REPO))
    except ValueError:
        return str(path)


def find_reference(pattern: re.Pattern[str], sources: list[tuple[Path, str]]) -> tuple[str, str] | None:
    """Where the path appears, and whether it appears as a call or only a mention.

    Returns ``(location, "call" | "mention")``, or ``None`` when the path does not
    appear at all. A mention is its own bucket rather than folded into
    "referenced": the question is what a screen can reach, and a comment naming a
    route (`OrderEntryForm.tsx` documents `POST /api/trading/orders`) is not
    evidence that anything calls it. A real call site anywhere beats a mention
    earlier in the scan order.
    """
    first_mention: tuple[str, str] | None = None
    for path, text in sources:
        for match in pattern.finditer(text):
            line = text[: match.start()].count("\n") + 1
            location = f"{display(path)}:{line}"
            if is_call_site(text, match.start()):
                return location, "call"
            if first_mention is None:
                first_mention = (location, "mention")
    return first_mention


def assembled_routes() -> list[tuple[str, str, str]]:
    """(method, path, handler location) for every mutating route the app serves."""
    import os

    os.environ.setdefault("STARTUP_GATE", "false")  # assembling is the point; serving is not
    sys.path.insert(0, str(REPO))
    from app import app

    found: list[tuple[str, str, str]] = []
    seen: set[tuple[str, str]] = set()
    for route in app.routes:
        path = getattr(route, "path", None)
        if not path:
            continue
        for method in sorted(getattr(route, "methods", set()) or ()):
            if method not in WRITE_METHODS:
                continue
            key = (method, path)
            if key in seen:
                continue
            seen.add(key)
            endpoint = getattr(route, "endpoint", None)
            where = ""
            if endpoint is not None:
                module = getattr(endpoint, "__module__", "") or ""
                name = getattr(endpoint, "__name__", "") or ""
                try:
                    import inspect

                    source_file = inspect.getsourcefile(endpoint) or ""
                    line = inspect.getsourcelines(endpoint)[1]
                    where = f"{Path(source_file).relative_to(REPO)}:{line}" if source_file else f"{module}.{name}"
                except (OSError, TypeError, ValueError):
                    where = f"{module}.{name}"
            found.append((method, path, where))
    return sorted(found)


def classify(routes, sources) -> dict:
    called, mentioned, headless, unreferenced = [], [], [], []
    for method, path, where in routes:
        rule = next((reason for pattern, reason in HEADLESS_BY_RULE if re.match(pattern, path)), None)
        found = find_reference(path_pattern(path), sources)
        if found is not None and found[1] == "call":
            called.append({"method": method, "path": path, "handler": where, "call_site": found[0]})
            continue
        row = {
            "method": method,
            "path": path,
            "handler": where,
            "mention": found[0] if found is not None else None,
        }
        if rule is not None:
            headless.append({**row, "rule": rule})
        elif found is not None:
            mentioned.append(row)
        else:
            unreferenced.append(row)
    return {
        "tool": "audit-2026-10/write_route_reachability.py",
        "frontend_files_scanned": len(sources),
        "write_routes_total": len(routes),
        "called_from_the_frontend": len(called),
        "mentioned_but_never_called": len(mentioned),
        "headless_by_rule": len(headless),
        "unreferenced_anywhere": len(unreferenced),
        "no_call_site": len(mentioned) + len(unreferenced),
        "denominator": (
            "write routes of the assembled app (POST/PUT/PATCH/DELETE, deduplicated by method+path). "
            "'called' means the path appears in front-end source with a call token (`.post(`/`.put(`/`.patch(`/"
            "`.delete(`/`fetch(`/`method: 'POST'`) that is still open at the path, or a `method: 'POST'` token "
            "within 300 characters; 'mentioned' means the path "
            "appears only as text (a comment or doc string), which is not evidence that a screen reaches it; "
            "'headless_by_rule' means the route matched the named HEADLESS_BY_RULE list and is listed with its "
            "reason; the remainder is 'unreferenced_anywhere'. A call site is *not* proof the screen renders or "
            "the operator can use it — it is proof something in the front end calls it."
        ),
        "called": called,
        "mentioned_but_never_called_detail": mentioned,
        "headless_by_rule_detail": headless,
        "unreferenced_detail": unreferenced,
    }


def self_test(routes, sources) -> int:
    """The matcher must be able to answer no, and must be reading real sources."""
    failures: list[str] = []
    if not sources:
        failures.append("no front-end sources were read — the scan would report every route as unreferenced")
    if len(sources) < MINIMUM_FRONTEND_SOURCES:
        failures.append(f"only {len(sources)} front-end sources read; expected the whole tree")

    by_path = {path: (method, where) for method, path, where in routes}
    # A route the front end is known to call: order entry posts to it from three
    # places (`OrderEntryForm.tsx` documents it, `chart-api.ts` and `useApi.ts`
    # both call it). The app serves it under `/api/v1`; the client writes the
    # suffix, which is exactly the translation this tool exists to make.
    known = "/api/v1/trading/orders"
    if known not in by_path:
        failures.append(f"{known} is not among the assembled write routes — the app changed; pick a new control")
    else:
        found = find_reference(path_pattern(known), sources)
        if found is None or found[1] != "call":
            failures.append(
                f"{known} ({by_path[known][0]} {by_path[known][1]}) has no front-end call site "
                f"(found: {found}) — but `useApi.ts` posts to it"
            )
    # A floor on the called count: a matcher that finds nothing would report every
    # route as unreferenced, which is the wrong answer, not a finding.
    called = sum(
        1
        for _method, path, _where in routes
        if (found := find_reference(path_pattern(path), sources)) is not None and found[1] == "call"
    )
    if called < MINIMUM_CALLED_ROUTES:
        failures.append(
            f"only {called} write routes have a front-end call site (floor {MINIMUM_CALLED_ROUTES}) — the "
            "matcher is probably not matching the paths it is given"
        )
    print(f"self-test: {called} of {len(routes)} write routes have a front-end call site")
    # A closed call is not a call site for a later path, however close it is. This
    # is the correction of the window: without the depth rule, widening the window
    # to 4000 characters would have credited `/orders` to the `.get(` that had
    # already been closed two statements earlier.
    synthetic = [
        (
            Path("/synthetic/closed-call.ts"),
            "api.get('/health');\nconst label = '/orders';\n",
        )
    ]
    if (found := find_reference(path_pattern("/api/v1/trading/orders"), synthetic)) is not None and found[1] == "call":
        failures.append("a path after a *closed* call was read as a call site — the depth rule is not applied")

    # A path written after a real, still-open call *is* a call site, annotations and
    # all — the shape that made twelve live call sites read as mentions.
    synthetic_open = [
        (
            Path("/synthetic/open-call.ts"),
            "const r = api.post<{ ok: boolean }>(\n  '/trading/orders', body,\n);\n",
        )
    ]
    if (found := find_reference(path_pattern("/api/v1/trading/orders"), synthetic_open)) is None or found[1] != "call":
        failures.append("a call site across a newline and a generic annotation was read as a mention")

    # A path nobody calls must resolve to nothing, or the matcher matches everything.
    if find_reference(re.compile(r"/this/path/is/not/anywhere/[0-9a-f]{8}/submit"), sources) is not None:
        failures.append("a fabricated path was 'found' — the matcher matches more than the paths it is given")

    for failure in failures:
        print(f"SELF-TEST FAIL: {failure}")
    if failures:
        return 1
    print(
        f"self-test: {len(sources)} front-end sources read; a known-referenced route resolves and a fabricated path does not"
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true", help="prove the matcher can answer no")
    parser.add_argument("--write", action="store_true", help="update the committed JSON artifact")
    parser.add_argument("--top", type=int, default=40, help="how many unreferenced routes to print")
    args = parser.parse_args()

    routes = assembled_routes()
    sources = [(path, path.read_text(encoding="utf-8", errors="replace")) for path in frontend_sources()]
    report = classify(routes, sources)

    if args.self_test:
        return self_test(routes, sources)

    if args.write:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(
        f"write routes: {report['write_routes_total']}  ·  "
        f"called from the front end: {report['called_from_the_frontend']}  ·  "
        f"mentioned only: {report['mentioned_but_never_called']}  ·  "
        f"headless by rule: {report['headless_by_rule']}  ·  "
        f"unreferenced anywhere: {report['unreferenced_anywhere']}  "
        f"(front-end files scanned: {report['frontend_files_scanned']})"
    )
    if args.write:
        print(f"artifact: {OUT.relative_to(REPO)}")
    print(f"\nmentioned only (first {args.top}):")
    for row in report["mentioned_but_never_called_detail"][: args.top]:
        print(f"  {row['method']:6} {row['path']:66} {row['mention']}")
    print(f"\nunreferenced anywhere (first {args.top} of {report['unreferenced_anywhere']}):")
    for row in report["unreferenced_detail"][: args.top]:
        print(f"  {row['method']:6} {row['path']:66} {row['handler']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
