#!/usr/bin/env python3
"""F-50's unfinished half: what does every reader say when the store is not there?

`cache/redis_client.py::get_sync_redis()` returns one of three things:

  * a **real** client,
  * the **in-process substitute** (`fakeredis`) when a development environment has
    no server — ``is_redis_substitute()`` says which,
  * **None** everywhere else, since the F-50 root remedy: outside `development` /
    `dev` / `test` the substitute is refused and the refusal is logged CRITICAL.

The root remedy is what makes this sweep necessary rather than optional. Thirty-odd
modules used to receive a working, empty, process-local store and could not tell it
from a server; now, outside development, the same modules receive `None` and answer
whatever their absent-store branch says. F-50's row states the gap exactly:
"Fixed in the alerting reader only (WP-12); the rest is **unmeasured**, not clean."

So this measures it, per CALL SITE, from the syntax tree rather than by regex:

  * **refuses** — the path taken when the client is absent names the absence
    (`unavailable`, `unmeasured`, `503`, a reason code) or returns `None`/`False`
    as a documented "no answer". A caller reading that cannot mistake it for a
    measurement.
  * **fabricates** — that path returns a VALUE a caller reads as a measurement:
    a zero, an empty collection, or a verdict word like "none"/"clean"/"healthy".
    In development that is the substitute doing its job; outside it, it is a claim
    about the system that nothing measured. These are the sites to fix. The match is
    on the whole returned expression, so a zero *nested* in a payload
    (``{"total": 0, ...}``) is not caught here — measured, not assumed: a throwaway
    tree with exactly that return is classified `delegates`. That is why the sites in
    this package are read by a person as well, and why the routes have behavioural
    tests over them (`tests/unit/test_a_superadmin_store_read_that_failed_is_not_an_empty_answer.py`).
  * **writes-only** — the function only writes (set/delete/publish). An absent
    store means the write did not happen; a `False` return is the documented
    answer and there is nothing to fabricate.
  * **delegates** — the path returns from another function; the verdict belongs to
    that function, and the row is listed for review rather than judged here.
  * **unresolved** — the guard exists but the absent-store path could not be
    resolved from the syntax tree. Listed, never silently counted as clean, until
    a person reads it — and `REVIEWED_HONEST` is where that reading is recorded,
    so it clears a site whatever class the screener gave it rather than only the
    three that would fail `--check`. `unresolved` is therefore a queue with a
    length, not a permanent resting place: it stood at four on 2026-10-16 and the
    four were read (see the notes in the table) and cleared.

A screener is not proof: this is a reading of the code, and the sites it flags still
have to be read by a person. It prints what it read, with line numbers, and exits
non-zero on `--check` when a site fabricates — so the next one is caught at the
commit that writes it instead of three audits later.

What this census cannot see, stated because the gap is one repair wide
---------------------------------------------------------------------

It counts *acquisitions of the client*. The reader half of F-50 moved six loaders and
five savers behind `api/superadmin/_store.py::read_json_list` / `write_json_list`, so
those eleven sites no longer acquire anything and no longer appear here as call sites:
the decision is visible (`_store.py`'s three helpers are counted, and judged), and a
caller that drops the reason it was handed is not. That is the same failure mode the
writer repair produced one pass earlier — "89 call sites instead of 109 and zero
`claims-success`" — and it is covered where the syntax rules can see it:
`tests/unit/test_every_reader_of_the_superadmin_store_handles_the_reason.py` audits
every call of those helpers (directly and through the `_load_*`/`_save_*` wrappers) and
fails when a caller keeps the reading without the reason. Both checks are wired:
`--check` here, and that file in the test job.

Usage:
    python audit-2026-10/probe_redis_substitute_readers.py
    python audit-2026-10/probe_redis_substitute_readers.py --json /tmp/f50.json
    python audit-2026-10/probe_redis_substitute_readers.py --check   # non-zero on fabrication
"""

from __future__ import annotations

import argparse
import ast
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

#: Every way a module acquires the synchronous store.
#:
#: `sync_store` is `api/superadmin/_store.py`, the accessor the repaired sites now use — and it has to be
#: in this set, or repairing a site would remove it from the census and the gate would be blind exactly
#: where it had just acted. That is not a hypothetical: the first run after the writer repairs reported
#: 89 call sites instead of 109 and zero `claims-success`, because twenty acquisitions had been rewritten
#: into `sync_store()` calls the census did not look for. `get_redis_client` is the ASYNC factory
#: (`get_redis`), whose absent answer is already `None` and is audited elsewhere.
FACTORY = frozenset({"get_sync_redis", "get_sync_redis_client", "sync_store"})

SKIP_PARTS = frozenset(
    {
        ".git",
        ".venv",
        "node_modules",
        "frontend",
        "__pycache__",
        "build",
        "dist",
        "audit-2026-10",
        "scripts",
        "tests",
    }
)

#: An absent-store answer that names the absence, so no caller can read it as data.
REFUSAL = re.compile(
    r"unavailable|unmeasured|not available|not_configured|unconfigured|degraded|"
    r"no_store|no_store_configured|redis_substitute|unreachable|store_absent|"
    r"503|service_unavailable|not_connected",
    re.I,
)

#: A value a caller reads as a measurement: a zero, an empty collection. `None`
#: and `False` are NOT here — those are the documented "no answer".
FABRICATION = re.compile(r"^(\[\s*\]|\{\s*\}|0|0\.0|\"0\"|'0')$")

#: Sites a person has read and cleared. A screener's classification is a reading of
#: the syntax tree; where the reading and the code disagree, the code wins and the
#: disagreement is recorded here rather than argued with in the chatter.
REVIEWED_HONEST: dict[tuple[str, str], str] = {
    ("api/superadmin/reliability.py", "_probe_websocket_server"): (
        "the subject of this probe is the WebSocket server, not the store; Redis only carries "
        "the client count, and the fallback already says 'WebSocket server running (no client "
        "count available)'. Reviewed 2026-10-16 — no repair needed."
    ),
    ("api/superadmin/nuclear_controls.py", "nuclear_halt"): (
        "an emergency halt must not refuse because the store is down — that is the one control "
        "whose whole purpose is to act when things are broken. The `rc is None` branch names the "
        "absence in the answer (`legs['propagation'] = 'no_client'`, a warning saying the halt did "
        "NOT propagate, an error log) and the returned `ok` is `local_halted and propagated`, so "
        "it is False rather than a claim. The local leg still halts. Read 2026-10-16: honest, and "
        "wrapping it in a refusal would make the halt unreachable when Redis is gone."
    ),
    ("api/superadmin/nuclear_controls.py", "nuclear_resume"): (
        "the same shape as nuclear_halt, and the same reasoning: `legs['propagation'] = 'no_client'`, "
        "a warning that other pods remain halted, and `ok` is False because `propagated` is False. "
        "Read 2026-10-16."
    ),
    ("api/superadmin/security_infra.py", "trigger_antivirus_scan"): (
        "the scan is the measurement and it ran; the store only holds its status. The `rc is None` "
        "branch records `store_error`/`store_detail` INSIDE the returned result, so the caller is "
        "told the scan status was not recorded. `ok: True` is about the scan, not about the store. "
        "Hand-repaired in the F-50 writer pass and read again 2026-10-16."
    ),
    ("api/superadmin/system_health.py", "get_dependency_graph"): (
        "the node reports `status: 'unknown'` with the reason in `detail` when the key could not be "
        "read — the store-answered-without-the-key case is what reports 'degraded'. 'unknown' is the "
        "truthful status for an unread key and the graph still answers for every other node. Read "
        "2026-10-16."
    ),
}


#: A positive verdict returned on the path where the store is absent: the work
#: was skipped and the caller is told it succeeded. Narrow on purpose — a
#: `'status': 'ok' if ready else 'warning'` is a probe reporting a different
#: subsystem's state, not a claim about the store.
SUCCESS_CLAIM = re.compile(
    r"\{\s*'(ok|success|cleared|reset)'\s*:\s*True"
    r"|\{\s*\"(ok|success|cleared|reset)\"\s*:\s*True"
    r"|'(status|state)'\s*:\s*'ok'\s*[,}]"
    r"|\"(status|state)\"\s*:\s*\"ok\"\s*[,}]"
    r"|'(available)'\s*:\s*True"
)

#: A path whose whole purpose is to perform the side effect; an absent store means
#: the effect did not happen and the return value is not a reading of anything.
WRITE_METHODS = (
    ".set(",
    ".setex(",
    ".delete(",
    ".sadd(",
    ".srem(",
    ".incr(",
    ".expire(",
    ".publish(",
    ".lpush(",
    ".rpush(",
    ".hset(",
    ".zadd(",
    ".rpush(",
    ".ltrim(",
)


def _iter_modules() -> list[tuple[pathlib.Path, str]]:
    out: list[tuple[pathlib.Path, str]] = []
    for path in sorted(ROOT.rglob("*.py")):
        rel = path.relative_to(ROOT)
        parts = set(rel.parts)
        if parts & SKIP_PARTS:
            continue
        if rel.name.startswith("test_") or rel.name == "conftest.py":
            continue
        out.append((path, str(rel)))
    return out


def _line_numbers(nodes: list[ast.AST]) -> list[int] | None:
    """Line numbers of the returns/raises inside `orelse`, if it has any.

    `orelse` is a single expression on an `IfExp`, so it cannot be iterated.
    """
    if not nodes:
        return None
    flat = nodes if isinstance(nodes, list) else [nodes]
    out = [child.lineno for node in flat for child in ast.walk(node) if isinstance(child, (ast.Return, ast.Raise))]
    return out or None


def _returns(nodes: list[ast.AST]) -> list[dict]:
    out = []
    for node in nodes:
        for child in ast.walk(node):
            if isinstance(child, ast.Return):
                out.append(
                    {
                        "line": child.lineno,
                        "expr": ast.unparse(child.value) if child.value is not None else "None",
                    }
                )
            elif isinstance(child, ast.Raise):
                out.append(
                    {
                        "line": child.lineno,
                        "expr": "raise " + (ast.unparse(child.exc) if child.exc else ""),
                    }
                )
    return sorted(out, key=lambda r: r["line"])


def _matches_absent(test: ast.AST, var: str) -> bool:
    """Whether `test` is a test OF `var` for absence/truthiness."""
    names = {n.id for n in ast.walk(test) if isinstance(n, ast.Name)}
    if var not in names:
        return False
    src = ast.unparse(test)
    return bool(re.search(r"is None|is not None|not\s|==\s*None|!=\s*None", src)) or src.strip() == var


def _absent_path_is_the_body(test: ast.AST) -> bool:
    """Which way round the guard is written.

    ``if rc is None:`` / ``if not rc:`` put the ABSENT-store answer in the body.
    ``if rc:`` / ``if rc is not None:`` put it in the fall-through — and reading
    the body as the absent path there is how a screener reports `{'status': 'ok'}`
    as a fabricated reading when it is the success branch. Both polarities are
    common here, so the census has to know which one it is looking at.
    """
    src = ast.unparse(test)
    if re.search(r"is\s+not\s+None|!=\s*None", src):
        return False
    if re.search(r"is\s+None|==\s*None", src):
        return True
    return bool(re.search(r"(?:^|\()\s*not\s+\w", src))


def _absent_path_returns(site: dict, func_returns: list[dict], guard_returns: list[dict]) -> list[dict]:
    """The returns a caller actually receives when the store is absent.

    `if rc is None:` puts them in the guard body. `if rc:` puts them in the
    fall-through — its `else`, or the function's trailing returns. Reading the
    body in that second case is how a screener reports a success branch as a
    fabricated reading.
    """
    if site["absent_in_body"]:
        return guard_returns
    guard_lines = {r["line"] for r in guard_returns}
    if site.get("else_lines"):
        wanted = set(site["else_lines"])
        return [r for r in func_returns if r["line"] in wanted]
    return [r for r in func_returns if r["line"] not in guard_lines]


def _classify(site: dict, func_returns: list[dict], guard_returns: list[dict]) -> str:
    guard_returns = _absent_path_returns(site, func_returns, guard_returns)
    guard_exprs = [r["expr"] for r in guard_returns]

    if any(REFUSAL.search(e) for e in guard_exprs):
        return "refuses"
    if any(FABRICATION.match(e.strip()) for e in guard_exprs):
        return "fabricates"
    if any(SUCCESS_CLAIM.search(e) for e in guard_exprs):
        return "claims-success"
    if any(e.strip() in {"None", "False"} or e.startswith("raise") for e in guard_exprs):
        return "refuses"

    # The write-only shape: the guarded block performs the effect and the function
    # returns a boolean success that the caller already treats as "not done".
    if site["guard_test"] and not guard_returns:
        body = " ".join(site["guard_body"])
        if any(method in body for method in WRITE_METHODS):
            return "writes-only"

    # Only the absent-store path decides the verdict. Falling back to the success
    # path's returns is how a screener reports `{'available': True}` as a
    # fabrication on an endpoint whose `rc is None` branch already says
    # `{'available': False, 'mode': 'none'}`: honest, and wrongly flagged.
    if not guard_returns:
        return "unresolved"
    if not guard_exprs:
        return "unresolved"
    return "delegates"


def census() -> dict:
    sites: list[dict] = []
    for path, rel in _iter_modules():
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"))
        except SyntaxError:
            continue
        for func in ast.walk(tree):
            if not isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for node in ast.walk(func):
                if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Call):
                    continue
                call = node.value
                name = call.func.id if isinstance(call.func, ast.Name) else getattr(call.func, "attr", "")
                if name not in FACTORY:
                    continue
                names = [t.id for t in node.targets if isinstance(t, ast.Name)]
                if not names:
                    continue
                var = names[0]

                uses = [
                    n.lineno
                    for n in ast.walk(func)
                    if isinstance(n, ast.Attribute)
                    and isinstance(n.value, ast.Name)
                    and n.value.id == var
                    and n.lineno > node.lineno
                ]
                first_use = min(uses) if uses else None

                guard: ast.AST | None = None
                for later in ast.walk(func):
                    if not isinstance(later, (ast.If, ast.While, ast.IfExp)):
                        continue
                    if later.lineno <= node.lineno or not _matches_absent(later.test, var):
                        continue
                    if first_use is not None and later.lineno > first_use:
                        continue
                    if guard is None or later.lineno < guard.lineno:
                        guard = later

                func_returns = _returns(list(func.body))
                guard_returns = _returns(list(ast.walk(guard))) if guard is not None else []
                site = {
                    "file": rel,
                    "line": node.lineno,
                    "function": func.name,
                    "var": var,
                    "guard_line": guard.lineno if guard is not None else None,
                    "guard_test": ast.unparse(guard.test) if guard is not None else None,
                    "guard_body": [
                        ast.unparse(s) for s in (guard.body if isinstance(guard.body, list) else [guard.body])
                    ]
                    if guard is not None
                    else [],
                    "absent_in_body": _absent_path_is_the_body(guard.test) if guard is not None else None,
                    "else_lines": _line_numbers(getattr(guard, "orelse", None) or []),
                    "guard_returns": guard_returns,
                    "all_returns": func_returns,
                    "used_before_guard": bool(first_use is not None and guard is not None and first_use < guard.lineno),
                }
                site["class"] = "unguarded" if guard is None else _classify(site, func_returns, guard_returns)
                # Store what the verdict was read from, not just the verdict: an
                # artefact whose detail column shows a different path than the
                # one that decided the row is evidence that misleads.
                site["absent_path_returns"] = (
                    [] if guard is None else _absent_path_returns(site, func_returns, guard_returns)
                )
                sites.append(site)

    for site in sites:
        reviewed = REVIEWED_HONEST.get((site["file"], site["function"]))
        if reviewed is not None and site["class"] in {
            "claims-success",
            "fabricates",
            "unguarded",
            "unresolved",
        }:
            site["class"] = "reviewed-honest"
            site["reviewed"] = reviewed

    tally: dict[str, int] = {}
    for site in sites:
        tally[site["class"]] = tally.get(site["class"], 0) + 1
    return {
        "call_sites": len(sites),
        "modules": sorted({s["file"] for s in sites}),
        "tally": dict(sorted(tally.items())),
        "sites": sites,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--json", type=pathlib.Path, help="write the full census here")
    ap.add_argument("--check", action="store_true", help="non-zero when a site fabricates a reading")
    args = ap.parse_args()

    result = census()
    print(f"F-50 reader census: {result['call_sites']} call sites across {len(result['modules'])} modules")
    for cls, count in result["tally"].items():
        print(f"  {cls:12} {count}")

    interesting = ("fabricates", "claims-success", "unguarded", "unresolved", "reviewed-honest")
    for cls in interesting:
        rows = [s for s in result["sites"] if s["class"] == cls]
        if not rows:
            continue
        print(f"\n=== {cls}")
        for s in rows:
            path = s["file"] + ":" + str(s["line"])
            print(f"  {path:52} {s['function']:32} guard={s['guard_test']!r}")
            for r in s["absent_path_returns"] or s["guard_returns"]:
                print(f"      guard -> {r['expr'][:110]}")
            for r in s["all_returns"]:
                if r not in s["guard_returns"]:
                    print(f"      other -> {r['expr'][:110]}")
            if s["used_before_guard"]:
                print("      USED BEFORE GUARD")

    if args.json:
        args.json.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
        print(f"\nwrote {args.json}")

    if args.check and any(s["class"] in {"fabricates", "claims-success", "unguarded"} for s in result["sites"]):
        print("\nF-50: a reader answers with a value on the path where the store is absent.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
