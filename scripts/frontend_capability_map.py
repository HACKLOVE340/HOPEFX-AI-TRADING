"""Every backend capability, and the page that owns it, measured from the code.

The owner's central complaint about the frontend (2026-12-07) is that it shows
too little of what the backend can do. This script turns that into a list:
every HTTP route, websocket channel and GraphQL operation the application
mounts, against the routed pages whose code calls it. A capability no page
calls is ``UNOWNED`` and is a visible gap.

Sources, each a measurement rather than a hand list:

* **Backend routes** — ``docs/ROUTE_AUTH_MATRIX.json``. It is written by
  ``scripts/route_auth_matrix.py`` by walking the routes the real ``app.py``
  mounts, and ``--check`` there fails on a route that is missing, so it is
  complete for HTTP and websocket routes without this script importing the app.
  The ``/api/v1/*`` copy of each ``/api/*`` route (an alias the registry
  mounts, 1,325 of them on 2026-12-07) is the same capability and is counted
  once, under its unversioned path.
* **GraphQL operations** — the ``@strawberry.field`` / ``mutation`` /
  ``subscription`` resolvers in ``api/graphql_schema.py``.
* **Frontend calls** — for every routed page in ``frontend/src/App.tsx``, the
  files its import graph reaches. A call counts when a reached file either
  names a path literal itself (``api.get('/x')``, ``fetch('/api/x')``,
  ``openAuthenticatedWebSocket('/ws/x')``), or uses a member of an API object
  defined in ``hooks/useApi.ts`` (``tradingApi.positions(``), whose path is
  read from that object's definition.

Status of each capability:

* ``OWNED`` — one routed page owns it: it is the only caller, or the only
  caller that makes the call from its OWN file rather than through a child.
* ``SHARED`` — several pages call it and none is the single owner. The
  standard's per-page table must name the owner; until it does, this is a
  finding, not an answer.
* ``SHELL`` — only the app shell calls it (sidebar, header, widgets mounted in
  ``App.tsx`` outside any route, or the global store).
* ``UNOWNED`` — nothing in the frontend calls it.

What this does NOT prove: that the call runs, succeeds, or is rendered. It is
static. ``PAGE_TRUTH_TABLE`` measurement in a browser is the runtime half.
Paths built entirely at runtime (a variable holding the whole path) are not
seen; the report counts the call sites it could not resolve so that limit is
visible rather than silent.

Usage::

    python scripts/frontend_capability_map.py            # summary
    python scripts/frontend_capability_map.py --json     # full map
    python scripts/frontend_capability_map.py --markdown # appendix for the standard
    python scripts/frontend_capability_map.py --write    # regenerate docs/frontend/CAPABILITY_MAP.md
    python scripts/frontend_capability_map.py --check    # exit 1 if that file is stale
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from scripts import frontend_data_reachability as _reach

SRC = REPO / "frontend" / "src"
APP = SRC / "App.tsx"
MATRIX = REPO / "docs" / "ROUTE_AUTH_MATRIX.json"
GRAPHQL = REPO / "api" / "graphql_schema.py"
OUT = REPO / "docs" / "frontend" / "CAPABILITY_MAP.md"
DEFINITIONS = REPO / "frontend" / "src" / "hooks" / "useApi.ts"
STORE = REPO / "frontend" / "src" / "store" / "index.ts"

_METHODS = ("get", "post", "put", "patch", "delete")

# `api.get('/x')`, `api.post<T>(`/x/${id}`)`, `axios.get('/api/x')`
_CALL = re.compile(
    r"\b(?:api|axios|client|http)\s*\.\s*(get|post|put|patch|delete)\s*"
    r"(?:<[^()\n]*?>\s*)?"  # a generic, which may hold `;` and nested `<>`
    r"\(\s*(['\"`])((?:(?!\2).)*)\2",
    re.S,
)
# `fetch('/api/x')`, `fetch(`/api/x/${id}`, { method: 'POST' })`
_FETCH = re.compile(r"\bfetch\s*\(\s*(?:\w+\s*\+\s*)?(['\"`])((?:(?!\1).)*)\1(.{0,160})", re.S)
_FETCH_METHOD = re.compile(r"method\s*:\s*['\"](GET|POST|PUT|PATCH|DELETE)['\"]", re.I)
# any websocket path literal: '/ws/live', `/ws/chat/${id}`, '/api/stream/x/ws'
_WS = re.compile(r"(/(?:api/)?(?:ws/[\w\-/]*(?:\$\{[^}]*\}[\w\-/]*)*|stream/[^'\"`\s?/]*/ws))(?=['\"`?])")
_OBJ_START = re.compile(r"^export const (\w+)\s*(?::[^=]+)?=\s*\{", re.M)
_KEY = re.compile(r"^\s{2}(\w+)\s*[:(]", re.M)


# ── backend ────────────────────────────────────────────────────────────────
def backend_capabilities() -> list[dict[str, str]]:
    routes = json.loads(MATRIX.read_text(encoding="utf-8"))["routes"]
    spa = set(re.findall(r'<Route\s+path="([^"]+)"', APP.read_text(encoding="utf-8")))
    caps: list[dict[str, str]] = []
    for key, meta in sorted(routes.items()):
        method, path = key.split(" ", 1)
        if method == "MOUNT":
            continue  # static-file mounts, not capabilities
        if path.startswith("/api/v1/") and f"{method} /api/{path[8:]}" in routes:
            continue  # the /api/v1/* alias of a route already counted (core/router_registry.py)
        if method == "GET" and path in spa:
            continue  # the server handing a browser the app shell for a page route
        kind = "ws" if method == "WS" else "http"
        caps.append({"kind": kind, "method": method, "path": path, "min_role": meta.get("min_role", "")})
    text = GRAPHQL.read_text(encoding="utf-8")
    for m in re.finditer(
        r"@strawberry\.(field|mutation|subscription)[^\n]*\n(?:\s*@[^\n]*\n)*\s*(?:async\s+)?def\s+(\w+)", text
    ):
        caps.append({"kind": "graphql", "method": m.group(1).upper(), "path": m.group(2), "min_role": ""})
    return caps


# ── frontend ───────────────────────────────────────────────────────────────
def _norm_client(raw: str) -> str | None:
    """A client path literal as a pattern comparable with a backend path."""
    path = raw.split("?", 1)[0].strip()
    path = re.sub(r"\$\{[^}]*\}", "{}", path)
    if path.startswith(("http://", "https://")) or not path.startswith("/"):
        if path.startswith("{}/"):  # `${BASE}/trading/x`
            path = path[2:]
        else:
            return None
    if path.startswith("/api/") or path.startswith(("/ws/", "/graphql", "/health")):
        return path.rstrip("/") or "/"
    return ("/api" + path).rstrip("/")


def _seg_score(client: str, server: str) -> int:
    """How well a client path matches a server route; -1 when it does not.

    A literal segment equal to a literal scores 2; a runtime segment (`{}`)
    against a path parameter scores 1; a runtime segment against a LITERAL
    scores 0. So `/orders/${id}` binds to `/orders/{order_id}` rather than to
    `/orders/export` — counting both made a call look like it owned a route it
    never calls, which hides the gap this map exists to show.
    """
    c = [x for x in client.split("/") if x != ""]
    s = [x for x in server.split("/") if x != ""]
    if len(c) != len(s):
        return -1
    score = 0
    for a, b in zip(c, s, strict=True):
        param = b.startswith("{") and b.endswith("}")
        if a == b:
            score += 2
        elif "{}" in a:
            score += 1 if param else 0
        elif param:
            score += 1
        else:
            return -1
    return score


def best_matches(method: str, client: str, caps: list[dict[str, str]]) -> list[int]:
    """Indexes of the capabilities a call binds to: the best-scoring ones only."""
    scored = [(i, _seg_score(client, c["path"])) for i, c in enumerate(caps) if c["method"] == method]
    top = max((sc for _, sc in scored), default=-1)
    return [i for i, sc in scored if sc == top and sc >= 0]


def _calls_in(code: str) -> list[tuple[str, str]]:
    """(METHOD, normalised path) for every literal call site in `code`."""
    out: list[tuple[str, str]] = []
    for m in _CALL.finditer(code):
        p = _norm_client(m.group(3))
        if p:
            out.append((m.group(1).upper(), p))
    for m in _FETCH.finditer(code):
        p = _norm_client(m.group(2))
        if p and p.startswith(("/api/", "/graphql", "/health", "/ws/")):
            mm = _FETCH_METHOD.search(m.group(3))
            out.append(((mm.group(1).upper() if mm else "GET"), p))
    for m in _WS.finditer(code):
        p = _norm_client(m.group(1))
        if p:
            out.append(("WS", p))
    return out


def api_objects() -> dict[str, dict[str, list[tuple[str, str]]]]:
    """`{objectName: {member: [(METHOD, path), ...]}}` from hooks/useApi.ts."""
    text = _reach._no_comments(DEFINITIONS.read_text(encoding="utf-8"))
    objs: dict[str, dict[str, list[tuple[str, str]]]] = {}
    # module-level helpers (`async function _streamChatRequest(...)`) that
    # object members call: their paths belong to the member that calls them.
    helpers: dict[str, list[tuple[str, str]]] = {}
    for h in re.finditer(r"^(?:export\s+)?(?:async\s+)?function\s+(\w+)", text, re.M):
        close = re.search(r"^\}", text[h.end() :], re.M)
        helpers[h.group(1)] = _calls_in(text[h.end() : h.end() + (close.start() if close else 0)])
    starts = list(_OBJ_START.finditer(text))
    for i, m in enumerate(starts):
        end_match = re.search(r"^\};", text[m.end() :], re.M)
        body = text[m.end() : m.end() + (end_match.start() if end_match else 0)]
        members: dict[str, list[tuple[str, str]]] = {}
        keys = list(_KEY.finditer(body))
        for j, k in enumerate(keys):
            chunk = body[k.start() : keys[j + 1].start() if j + 1 < len(keys) else len(body)]
            calls = _calls_in(chunk)
            for name, hcalls in helpers.items():
                if hcalls and re.search(rf"\b{name}\s*\(", chunk):
                    calls.extend(hcalls)
            if calls:
                members.setdefault(k.group(1), []).extend(calls)
        if members:
            objs[m.group(1)] = members
        del i
    return objs


def _route_roles() -> dict[str, str]:
    """Route path -> who App.tsx lets in, read from the element's guard."""
    app = APP.read_text(encoding="utf-8")
    out: dict[str, str] = {}
    for m in re.finditer(r'<Route\s+path="([^"]+)"\s+element=\{([^\n]*)', app):
        el = m.group(2)
        if "superAdminOnly(" in el or "SuperAdminGuard" in el:
            out[m.group(1)] = "superadmin"
        elif "adminOnly(" in el or "AdminGuard" in el:
            out[m.group(1)] = "admin"
        elif "AuthGuard" in el or "gated(" in el:
            out[m.group(1)] = "signed-in"
        else:
            out[m.group(1)] = "public"
    return out


def _descriptions() -> dict[str, str]:
    text = (SRC / "components" / "sidebar" / "navDescriptions.ts").read_text(encoding="utf-8")
    return {m.group(1): m.group(2) for m in re.finditer(r"'(/[^']*)':\s*'((?:[^'\\]|\\.)*)'", text)}


def _routed_pages() -> list[tuple[str, Path]]:
    """(route path, page entry file) for every non-redirect route in App.tsx."""
    app = APP.read_text(encoding="utf-8")
    lazy = {
        m.group(1): m.group(2)
        for m in re.finditer(r"const (\w+)\s*=\s*(?:React\.)?lazy\(\s*\(\)\s*=>\s*import\(['\"]([^'\"]+)['\"]\)", app)
    }
    static = {
        m.group(1): m.group(2) for m in re.finditer(r"^import (\w+) from ['\"](\./pages/[^'\"]+)['\"]", app, re.M)
    }
    lazy.update(static)
    out: list[tuple[str, Path]] = []
    # Route elements may span lines (e.g. AIWorkspace's tab configuration).
    # Capture through the next sibling route rather than truncating at newline.
    route_pattern = re.compile(
        r'<Route\s+path="([^"]+)"\s+element=\{(.*?)(?=\n\s*<Route\b|\n\s*</Routes>)',
        re.S,
    )

    def target_for(comp: str, seen: set[str] | None = None) -> Path | None:
        if comp in lazy:
            return _reach._resolve(lazy[comp], APP, SRC)
        seen = seen or set()
        if comp in seen:
            return None
        seen.add(comp)
        # Resolve local leaf wrappers such as AssistantForRole, which render a
        # routed page selected by role. Follow only a component named directly
        # in the wrapper's JSX; do not count guard/layout components as pages.
        local = re.search(
            rf"const\s+{re.escape(comp)}\s*=\s*\(\)\s*=>\s*\{{(.*?)\n\}};",
            app,
            re.S,
        )
        if local:
            for child in re.findall(r"<([A-Z]\w*)", local.group(1)):
                resolved = target_for(child, seen)
                if resolved is not None:
                    return resolved
        return None

    for m in route_pattern.finditer(app):
        path, element = m.group(1), m.group(2)
        if re.match(r"\s*<(Navigate|CanonicalRedirect|LegacyTab|AssistantRedirect)\b", element):
            continue
        for comp in re.findall(r"<([A-Z]\w*)", element):
            target = target_for(comp)
            if target is not None:
                out.append((path, target))
                break
    return out


_NAMED_IMPORT = re.compile(r"import\s+(?:type\s+)?(?:(\w+)\s*,?\s*)?(?:\{([^}]*)\})?\s*from\s*['\"]([^'\"]+)['\"]")
_REEXPORT = re.compile(r"export\s+(?:type\s+)?(\*|\{([^}]*)\})\s*from\s*['\"]([^'\"]+)['\"]")
_barrels: dict[Path, list[tuple[set[str] | None, Path]] | None] = {}


def _names(group: str | None) -> set[str]:
    out = set()
    for raw in (group or "").split(","):
        part = raw.strip().removeprefix("type ").strip()
        if part:
            out.add(part.split(" as ")[-1].strip())
    return out


def _barrel(path: Path) -> list[tuple[set[str] | None, Path]] | None:
    """A file made only of `export ... from` lines: [(names or None for *, source)]."""
    if path not in _barrels:
        code = _reach._no_comments(path.read_text(encoding="utf-8"))
        body = [ln for ln in code.splitlines() if ln.strip()]
        if body and all(ln.lstrip().startswith("export") and " from " in ln for ln in body):
            entries = []
            for m in _REEXPORT.finditer(code):
                t = _reach._resolve(m.group(3), path, SRC)
                if t is not None:
                    entries.append((None if m.group(1) == "*" else _names(m.group(2)), t))
            _barrels[path] = entries
        else:
            _barrels[path] = None
    return _barrels[path]


def _edges(mod: Path, code: str) -> list[Path]:
    """Files `mod` imports. Through a barrel, only the files for the names used.

    `import { EmptyState } from '../components'` reaches EmptyState, not the
    72 other components the barrel re-exports — counting those made two dozen
    pages "call" the order endpoint through OrderEntryForm.
    """
    out: list[Path] = []
    named: dict[str, set[str]] = {}
    for m in _NAMED_IMPORT.finditer(code):
        named.setdefault(m.group(3), set()).update(_names(m.group(2)) | ({m.group(1)} if m.group(1) else set()))
    for spec in _reach._imports(code):
        t = _reach._resolve(spec, mod, SRC)
        if t is None:
            continue
        entries = _barrel(t) if t.suffix in _reach._EXTS else None
        if entries is None or spec not in named:
            out.append(t)
            continue
        wanted = named[spec]
        for names, src in entries:
            if names is None or names & wanted:
                out.append(src)
    return out


def _reachable(entry: Path, stop: set[Path] | None = None) -> set[Path]:
    seen: set[Path] = set()
    queue = [entry]
    while queue:
        mod = queue.pop()
        if mod in seen or not mod.is_file() or mod.suffix not in _reach._EXTS:
            continue
        if stop and mod in stop and mod != entry:
            continue
        seen.add(mod)
        try:
            code = _reach._no_comments(mod.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue
        for t in _edges(mod, code):
            if t not in seen:
                queue.append(t)
    return seen


def _file_calls(path: Path, objs: dict[str, dict[str, list[tuple[str, str]]]]) -> tuple[list[tuple[str, str]], int]:
    """(calls, unresolved call sites) made by one non-definition file."""
    code = _reach._no_comments(path.read_text(encoding="utf-8"))
    calls = _calls_in(code)
    for name, members in objs.items():
        for m in re.finditer(rf"\b{name}\s*\.\s*(\w+)", code):
            calls.extend(members.get(m.group(1), []))
    unresolved = len(
        re.findall(r"\b(?:api|axios)\s*\.\s*(?:get|post|put|patch|delete)\s*(?:<[^>]*>)?\(\s*[a-zA-Z_]", code)
    )
    unresolved += len(re.findall(r"\bfetch\s*\(\s*[a-zA-Z_]", code))
    return calls, unresolved


def measure() -> dict[str, object]:
    objs = api_objects()
    defs = {
        DEFINITIONS.resolve(),
        STORE.resolve(),
        (SRC / "lib" / "api.ts").resolve(),
        (SRC / "lib" / "ws.ts").resolve(),
    }
    pages = _routed_pages()
    page_files = {p.resolve() for _, p in pages}

    cache: dict[Path, tuple[list[tuple[str, str]], int]] = {}

    def calls_of(f: Path) -> tuple[list[tuple[str, str]], int]:
        if f not in cache:
            cache[f] = ([], 0) if f.resolve() in defs else _file_calls(f, objs)
        return cache[f]

    # who calls what: (METHOD, client path) -> {route: own-file?}
    by_page: dict[str, dict[tuple[str, str], bool]] = {}
    counted: set[Path] = set()
    unresolved = 0
    for route, entry in pages:
        found: dict[tuple[str, str], bool] = {}
        for f in _reachable(entry, stop=page_files):
            cs, u = calls_of(f)
            if f not in counted:
                counted.add(f)
                unresolved += u
            for c in cs:
                found[c] = found.get(c, False) or f == entry
        by_page[route] = found

    shell_calls: set[tuple[str, str]] = set()
    for f in _reachable(APP, stop=page_files):
        shell_calls.update(calls_of(f)[0])
    store_text = _reach._no_comments(STORE.read_text(encoding="utf-8"))
    shell_calls.update(_calls_in(store_text))
    for name, members in objs.items():
        for m in re.finditer(rf"\b{name}\s*\.\s*(\w+)", store_text):
            shell_calls.update(members.get(m.group(1), []))

    caps = backend_capabilities()
    bind_cache: dict[tuple[str, str], list[int]] = {}

    def bind(call: tuple[str, str]) -> list[int]:
        if call not in bind_cache:
            bind_cache[call] = best_matches(call[0], call[1], caps)
        return bind_cache[call]

    callers_of: dict[int, dict[str, bool]] = defaultdict(dict)
    for route, found in by_page.items():
        for call, is_own in found.items():
            for i in bind(call):
                callers_of[i][route] = callers_of[i].get(route, False) or is_own
    shell_caps = {i for call in shell_calls for i in bind(call)}

    rows = []
    for i, cap in enumerate(caps):
        callers = callers_of.get(i, {})
        own_file = sorted(r for r, o in callers.items() if o)
        if len(callers) == 1:
            owner, status = next(iter(callers)), "OWNED"
        elif len(own_file) == 1:
            owner, status = own_file[0], "OWNED"
        elif callers:
            owner, status = "", "SHARED"
        elif i in shell_caps:
            owner, status = "(shell)", "SHELL"
        else:
            owner, status = "", "UNOWNED"
        rows.append({**cap, "status": status, "owner": owner, "callers": sorted(callers)})

    def area(path: str) -> str:
        parts = [p for p in path.split("/") if p]
        if not parts:
            return "/"
        if parts[0] == "api" and len(parts) > 1:
            return "/api/" + parts[1]
        return "/" + parts[0]

    areas: dict[str, dict[str, int]] = defaultdict(lambda: {"OWNED": 0, "SHARED": 0, "SHELL": 0, "UNOWNED": 0})
    for r in rows:
        key = "graphql" if r["kind"] == "graphql" else area(r["path"])
        areas[key][r["status"]] += 1
    totals = {s: sum(1 for r in rows if r["status"] == s) for s in ("OWNED", "SHARED", "SHELL", "UNOWNED")}
    return {
        "capabilities": len(rows),
        "totals": totals,
        "pages": len(pages),
        "page_routes": sorted({r for r, _ in pages}),
        "unresolved_call_sites": unresolved,
        "areas": dict(sorted(areas.items())),
        "rows": rows,
    }


def markdown(result: dict[str, object]) -> str:
    rows = result["rows"]
    totals = result["totals"]
    areas = result["areas"]
    assert isinstance(rows, list) and isinstance(totals, dict) and isinstance(areas, dict)
    lines = [
        "# Backend capability map",
        "",
        "<!-- GENERATED by scripts/frontend_capability_map.py --write. Do not edit by hand. -->",
        "",
        "Every HTTP route and websocket channel the application mounts "
        "(`docs/ROUTE_AUTH_MATRIX.json`) and every GraphQL resolver "
        "(`api/graphql_schema.py`), against the routed page whose code calls it. "
        "Static: a call that exists is not proof that it runs or renders. "
        "Standard: `docs/frontend/INSTITUTIONAL_PAGE_STANDARD.md`, Appendix A.",
        "",
        f"**{result['capabilities']} capabilities: {totals['OWNED']} owned by one page, "
        f"{totals['SHARED']} called by several pages with no single owner, "
        f"{totals['SHELL']} reached only by the app shell, {totals['UNOWNED']} UNOWNED.** "
        f"{result['pages']} routed pages scanned; "
        f"{result['unresolved_call_sites']} call sites in files the pages reach build their whole path at "
        "runtime and could not be resolved.",
        "",
        "## By area",
        "",
        "| Area | Owned | Shared | Shell | UNOWNED |",
        "|---|---:|---:|---:|---:|",
    ]
    for name, c in areas.items():
        lines.append(f"| `{name}` | {c['OWNED']} | {c['SHARED']} | {c['SHELL']} | {c['UNOWNED']} |")
    roles = _route_roles()
    jobs = _descriptions()
    per_page: dict[str, dict[str, int]] = defaultdict(lambda: {"owned": 0, "shared": 0})
    for r in rows:
        if r["status"] == "OWNED":
            per_page[r["owner"]]["owned"] += 1
        elif r["status"] == "SHARED":
            for c in r["callers"]:
                per_page[c]["shared"] += 1
    lines += [
        "",
        "## Per routed page",
        "",
        "Job sentence from `navDescriptions.ts` (blank = the page has no job sentence, a standard "
        "violation). Roles from the route's guard in `App.tsx`. Owned = capabilities this page alone "
        "calls; shared = capabilities it calls that other pages call too.",
        "",
        "| Route | Roles | Job | Owned | Shared |",
        "|---|---|---|---:|---:|",
    ]
    for route in sorted(result["page_routes"]):  # type: ignore[union-attr]
        c = per_page.get(route, {"owned": 0, "shared": 0})
        lines.append(f"| `{route}` | {roles.get(route, '')} | {jobs.get(route, '')} | {c['owned']} | {c['shared']} |")
    lines += [
        "",
        "## Every capability",
        "",
        "| Status | Method | Path | Min role | Owner page | Other callers |",
        "|---|---|---|---|---|---|",
    ]
    for r in sorted(
        rows, key=lambda r: ({"UNOWNED": 0, "SHELL": 1, "SHARED": 2, "OWNED": 3}[r["status"]], r["path"], r["method"])
    ):
        others = ", ".join(f"`{c}`" for c in r["callers"] if c != r["owner"])
        owner = f"`{r['owner']}`" if r["owner"] and r["owner"] != "(shell)" else r["owner"]
        lines.append(f"| {r['status']} | {r['method']} | `{r['path']}` | {r['min_role']} | {owner} | {others} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--json", action="store_true")
    g.add_argument("--markdown", action="store_true")
    g.add_argument("--write", action="store_true")
    g.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    result = measure()
    if args.json:
        print(json.dumps(result, indent=1))
        return 0
    md = markdown(result)
    if args.markdown:
        print(md, end="")
        return 0
    if args.write:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(md, encoding="utf-8")
        print(f"wrote {OUT.relative_to(REPO)}")
        return 0
    if args.check:
        current = OUT.read_text(encoding="utf-8") if OUT.is_file() else ""
        if current != md:
            print(f"{OUT.relative_to(REPO)} is stale: run python scripts/frontend_capability_map.py --write")
            return 1
        print(f"{OUT.relative_to(REPO)} is current")
        return 0
    t = result["totals"]
    assert isinstance(t, dict)
    print(
        f"frontend_capability_map: {result['capabilities']} capabilities — "
        f"{t['OWNED']} owned by one page, {t['SHARED']} shared, {t['SHELL']} shell only, {t['UNOWNED']} UNOWNED "
        f"({result['pages']} routed pages; {result['unresolved_call_sites']} unresolved call sites)"
    )
    areas = result["areas"]
    assert isinstance(areas, dict)
    worst = sorted(areas.items(), key=lambda kv: -kv[1]["UNOWNED"])[:15]
    print("\nAreas with the most UNOWNED capabilities:")
    for name, c in worst:
        print(f"  {name:40s} {c['UNOWNED']:4d} unowned / {sum(c.values()):4d}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
