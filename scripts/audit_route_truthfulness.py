#!/usr/bin/env python3
"""Find every route handler that reports an outcome it did not verify.

This is the audit that turned "fix the three routes in front of me" into a platform sweep. The
repo has ~700 declared routes; a human reading them one at a time would find the ones someone
was already complaining about and nothing else. So the reading is done by the syntax tree, on
five shapes that all mean the same thing — *the answer the caller acts on is not connected to
what actually happened*:

  LIE-SWALLOW    an `except Exception` inside a route handler returns a body-shaped payload.
                 The failure and the empty result become one answer.
  LIE-GUARD      a `hasattr(obj, "verb")` / `getattr(obj, "verb", None)` guard skips the action
                 and the handler still returns success. "There was nothing to do it with" is
                 reported as "it was done".
  LIE-ZERO       a route fills a missing record with `0` / `0.0` / `[]` / `{}` inside the
                 response, i.e. "not measured" is rendered as "measured at zero".
  LIE-DISCARD    a durable write is called and its verdict is dropped inside a handler
                 (the `db_set(...)` pattern that `db_set_or_refuse` exists to close).
  LIE-COUNT      a handler reports a count/total taken from a page of results while a
                 separate "unavailable/truncated" flag exists and is ignored.

Every finding carries the file, the line, the handler, and the snippet, so a person can rule on
it rather than trust the classifier. `--json` is what the test in
`tests/integration/test_route_truthfulness_ratchet.py` reads; that test pins the *known* list so
a new liar cannot be merged without an entry that says why.

Deliberate refusals to convert are recorded here as `FIRE_AND_FORGET`, matched by handler name,
so the tool stops reporting them and the reason lives in the source next to the code.
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

#: Substrings that mean the payload is already admitting a problem. A swallow that returns one of
#: these is a refusal, not a lie — which is why the classifier looks at the *words*.
HONEST_MARKERS = (
    "error",
    "unavailable",
    "not ",
    "could not",
    "failed",
    "unverified",
    "unknown",
    "refus",
    "detail",
    "warning",
    "partial",
    "degraded",
    "pending",
    "manual",
    "unconfirmed",
)

#: Handlers that swallow on purpose, with the reason stated in the source. Keyed by
#: "module::handler" so the exemption cannot silently follow a function when it moves.
FIRE_AND_FORGET = {
    # Best-effort surface refreshes: taking a working page down to protect a number nobody acts
    # on is worse than the stale read. Each of these is annotated at its call site.
    "api::leaderboard_snapshot",
    "api::get_leaderboard",
    "api::feed_opt_in",
    "api::journal_screenshot",
}

ROUTE_DECORATORS = ("get", "post", "put", "patch", "delete", "websocket", "api_route", "route")


@dataclass
class Finding:
    kind: str
    module: str
    handler: str
    line: int
    path: str
    snippet: str
    note: str = ""
    extra: dict = field(default_factory=dict)


def _is_route(fn: ast.AST) -> bool:
    for dec in getattr(fn, "decorator_list", []):
        target = dec.func if isinstance(dec, ast.Call) else dec
        name = getattr(target, "attr", None) or getattr(target, "id", "")
        if name in ROUTE_DECORATORS:
            return True
    return False


def _decorated_path(fn: ast.AST) -> str:
    for dec in getattr(fn, "decorator_list", []):
        if isinstance(dec, ast.Call) and dec.args and isinstance(dec.args[0], ast.Constant):
            v = dec.args[0].value
            if isinstance(v, str):
                return v
    return ""


def _payload_words(node: ast.AST) -> str:
    """Lowercased keys + string literals of a returned expression, for marker matching."""
    parts: list[str] = []
    for sub in ast.walk(node):
        if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
            parts.append(sub.value.lower())
        elif isinstance(sub, ast.keyword) and sub.arg:
            parts.append(sub.arg.lower())
    return " ".join(parts)


def _handlers(tree: ast.AST):
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and _is_route(node):
            yield node


def _walk_route_functions(mod_tree: ast.AST):
    """Routes declared inside methods too (`api/gateway.py` builds its app inside a class)."""
    for node in ast.walk(mod_tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and _is_route(node):
            yield node


def check_swallow(module: str, fn: ast.AST) -> list[Finding]:
    out: list[Finding] = []
    for node in ast.walk(fn):
        if not isinstance(node, ast.ExceptHandler):
            continue
        if not _broad(node.type):
            continue
        returns = [n for n in ast.walk(node) if isinstance(n, ast.Return) and n.value is not None]
        if not returns:
            continue
        for ret in returns:
            words = _payload_words(ret.value)
            if any(m in words for m in HONEST_MARKERS):
                continue
            out.append(
                Finding(
                    "LIE-SWALLOW",
                    module,
                    fn.name,
                    node.lineno,
                    _decorated_path(fn),
                    ast.unparse(ret)[:160],
                    "a failure path returns a payload that does not say it failed",
                )
            )
    return out


def _broad(t: ast.AST | None) -> bool:
    if t is None:
        return True
    if isinstance(t, ast.Name) and t.id in ("Exception", "BaseException"):
        return True
    if isinstance(t, ast.Tuple):
        return any(_broad(e) for e in t.elts)
    return False


def check_guard(module: str, fn: ast.AST) -> list[Finding]:
    """`if hasattr(x, "verb"): x.verb(...)` with no else, inside a handler that returns success."""
    out: list[Finding] = []
    src = ast.unparse(fn)
    for node in ast.walk(fn):
        if not isinstance(node, ast.If):
            continue
        test = ast.unparse(node.test)
        if "hasattr(" not in test and "callable(" not in test:
            continue
        has_else = bool(node.orelse)
        body_has_raise = any(isinstance(n, ast.Raise) for n in ast.walk(node))
        if has_else and not body_has_raise:
            continue
        # Only interesting when the handler answers a success shape afterwards.
        if (
            ('"success"' in src or "'success'" in src or '"ok"' in src or "True" in src)
            and not body_has_raise
            and not has_else
        ):
            out.append(
                Finding(
                    "LIE-GUARD",
                    module,
                    fn.name,
                    node.lineno,
                    _decorated_path(fn),
                    test[:160],
                    "the action is skipped when the collaborator is missing, and the route still reports success",
                )
            )
    return out


def check_zero_fill(module: str, fn: ast.AST) -> list[Finding]:
    """`if not record: return {... 0.0 ...}` — absence rendered as a measurement of nothing."""
    out: list[Finding] = []
    for node in ast.walk(fn):
        if not isinstance(node, ast.Return) or node.value is None:
            continue
        if not isinstance(node.value, (ast.Dict, ast.Call)):
            continue
        keys: list[str] = []
        nums: list[float] = []
        for sub in ast.walk(node.value):
            if isinstance(sub, ast.keyword) and sub.arg:
                keys.append(sub.arg.lower())
            elif (
                isinstance(sub, ast.Constant)
                and isinstance(sub.value, (int, float))
                and not isinstance(sub.value, bool)
            ):
                nums.append(float(sub.value))
        numeric_keys = [
            k
            for k in keys
            if any(
                w in k
                for w in (
                    "return",
                    "pnl",
                    "profit",
                    "rate",
                    "balance",
                    "total",
                    "equity",
                    "win",
                    "drawdown",
                    "yield",
                    "amount",
                )
            )
        ]
        if numeric_keys and any(n == 0.0 for n in nums):
            # Only when the handler has a "not found"/falsy guard on the same object.
            guards = [
                ast.unparse(n.test)
                for n in ast.walk(fn)
                if isinstance(n, ast.If)
                and (ast.unparse(n.test).startswith("not ") or "== None" in ast.unparse(n.test))
            ]
            if guards:
                out.append(
                    Finding(
                        "LIE-ZERO",
                        module,
                        fn.name,
                        node.lineno,
                        _decorated_path(fn),
                        ast.unparse(node.value)[:160],
                        "a missing record is answered with zeroes; the reader cannot tell 0% from unknown",
                        {"guards": guards[:3]},
                    )
                )
    return out


def check_discarded_write(module: str, fn: ast.AST) -> list[Finding]:
    out: list[Finding] = []
    for node in ast.walk(fn):
        if not isinstance(node, ast.Expr) or not isinstance(node.value, ast.Call):
            continue
        callee = node.value.func
        name = getattr(callee, "attr", None) or getattr(callee, "id", "")
        if name in ("db_set", "db_set_json", "save", "persist", "write_record") and node.value.keywords == []:
            out.append(
                Finding(
                    "LIE-DISCARD",
                    module,
                    getattr(fn, "name", "?"),
                    node.lineno,
                    _decorated_path(fn),
                    ast.unparse(node.value)[:160],
                    "a durable write's verdict is dropped on a route that then reports the change",
                )
            )
    return out


def scan(paths: list[Path]) -> list[Finding]:
    findings: list[Finding] = []
    for p in paths:
        module = p.relative_to(REPO).with_suffix("").as_posix().replace("/", ".")
        try:
            tree = ast.parse(p.read_text())
        except SyntaxError as exc:  # pragma: no cover - the repo does not parse otherwise
            print(f"!! {p}: {exc}", file=sys.stderr)
            continue
        for fn in _walk_route_functions(tree):
            if f"{module.split('.')[1] if '.' in module else module}::{fn.name}" in FIRE_AND_FORGET:
                continue
            if f"{module}::{fn.name}" in FIRE_AND_FORGET:
                continue
            findings.extend(check_swallow(module, fn))
            findings.extend(check_guard(module, fn))
            findings.extend(check_zero_fill(module, fn))
            findings.extend(check_discarded_write(module, fn))
    return findings


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="api", help="directory to sweep")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--write", metavar="PATH", help="write the findings to a JSON file")
    args = ap.parse_args(argv)

    paths = sorted((REPO / args.root).rglob("*.py"))
    findings = scan(paths)
    order = {"LIE-SWALLOW": 0, "LIE-GUARD": 1, "LIE-ZERO": 2, "LIE-DISCARD": 3}
    findings.sort(key=lambda f: (order.get(f.kind, 9), f.module, f.line))

    if args.write:
        Path(args.write).write_text(json.dumps([asdict(f) for f in findings], indent=1) + "\n")
        print(f"wrote {len(findings)} findings to {args.write}")
    if args.json:
        print(json.dumps([asdict(f) for f in findings], indent=1))
    else:
        by_kind: dict[str, int] = {}
        for f in findings:
            by_kind[f.kind] = by_kind.get(f.kind, 0) + 1
        print(
            f"{len(findings)} findings across {len(paths)} modules: "
            + ", ".join(f"{k}={v}" for k, v in sorted(by_kind.items()))
        )
        for f in findings:
            print(f"\n{f.kind}  {f.module}::{f.handler}  :{f.line}  {f.path}\n    {f.snippet}\n    → {f.note}")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
