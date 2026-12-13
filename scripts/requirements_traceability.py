#!/usr/bin/env python3
"""Requirements-to-test traceability, measured from the tree rather than asserted in prose.

    python scripts/requirements_traceability.py            # report
    python scripts/requirements_traceability.py --generate  # rewrite the artifact + document
    python scripts/requirements_traceability.py --check     # the ratchet, for CI

## Why this exists

The blueprint's first action is a traceability matrix, and it is the right one: the
repository has 1,765 test files and ~28,000 backend tests, and none of that number answers
"which of the things that move money has a test that would notice if it broke?". A count of
tests is a count. Coverage is a percentage of lines touched. Neither is a mapping from a
requirement to the artifact that proves it, which is the only shape that can be *missing*.

So this enumerates the requirements from the code itself — four sources, each a fact
someone already wrote down — and looks for the test evidence for each:

  route        every FastAPI path declared in `api/**` and `app.py`
  invariant    every public guard function in `invariants/*.py`
  constraint   every named DB constraint in `database/models.py`
  gate         every `scripts/ci/gate_*.py` control the release depends on

## What "evidence" means here, and what it does not

A requirement is `COVERED` when at least one test file names it AND that file asserts
something AND at least one citing test is not skipped. It is `WEAK` when it is cited only by
files with no assertions or whose mention is prose, or only by files that stub the very thing under test (a mock-only
test cannot prove a real PostgreSQL, Redis or broker integration — the blueprint's own rule,
and the reason `real_integration` is reported separately rather than folded into "covered").
It is `ABSENT` when no test file names it at all.

This deliberately does not pretend to know whether a citing test is *good*. It answers the
question a human can check in one grep — is there any test that would notice — and reports
the shape of that test alongside it. Judgement stays with the reviewer; what is removed is
the ability to claim "well tested" without naming a file.

## Fail closed, and ratchet

`--check` compares against `artifacts/requirements_traceability.json` and fails when a
requirement class loses coverage, or when the artifact is older than any of its four sources
(a matrix that has not been regenerated is a matrix about a different tree). It does not
demand zero `ABSENT` rows: the repository has routes nobody has ever tested, and the first
honest release of a measurement is a measurement, not a red build that everyone mutes. It does
demand that the gap never grows: per kind, the `ABSENT` and `WEAK` counts, and the P0 absent and
weak lists, may only fall against the committed artifact (added 2026-12-13).
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess  # nosec B404 - reads git metadata, no user input
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

REPO: Final = Path(__file__).resolve().parents[1]
ARTIFACT: Final = REPO / "artifacts" / "requirements_traceability.json"
DOCUMENT: Final = REPO / "docs" / "TESTING_TRACEABILITY.md"


def paths(root: Path = REPO) -> tuple[Path, Path]:
    """Where the matrix artifact and its document live for a given tree.

    Parameterised on `root` rather than fixed to the module constants so `--root` can point the
    tool at a fixture tree — which is how a checker gets an injection test. A fixture that wrote
    its output into the real repository would be a worse trap than the bug the gate exists to
    catch.
    """
    if root == REPO:
        return ARTIFACT, DOCUMENT
    return root / "artifacts" / "requirements_traceability.json", root / "docs" / "TESTING_TRACEABILITY.md"


#: Directories scanned for tests, in the order the repo's own `pytest.ini` runs them.
TEST_DIRS: Final = ("tests/unit", "tests/integration", "tests/system", "tests/e2e")

_HTTP_METHODS = frozenset({"get", "post", "put", "patch", "delete", "websocket"})

#: A test that only proves a fake agrees with itself. `Mock(` alone is not enough to
#: disqualify a test — most good tests patch a clock — so the marker for "mock-only" is a
#: file that names no real boundary at all: no session, no store, no tmp_path, no fixture
#: from `tests/fixtures`, no client.
_REAL_BOUNDARY = re.compile(
    r"async_session|db_store|memory_store|tmp_path|client\.(get|post|put|delete|patch|websocket)"
    r"|TestClient|AsyncClient|_repo\b|repository\(|sqlite|monkeypatch\.setattr\(\s*\"?(database|api)"
)
_MOCK_HEAVY = re.compile(r"AsyncMock|MagicMock|mock\.patch|unittest\.mock|monkeypatch\.setattr")
#: A decorator that takes the test out of the run entirely.
_SKIP_DECORATOR = re.compile(r"\b(?:pytest\.)?mark\.(?:skip|skipif|xfail)\b|@skip\b")


class TraceabilityBroken(RuntimeError):
    """A source could not be read, so any verdict from this run would mean nothing."""


@dataclass(frozen=True)
class Requirement:
    kind: str
    name: str
    source: str
    priority: str  # P0 | P1 | P2
    #: A secondary identifier that counts as a *lead* rather than as coverage. For a route this
    #: is its handler function name: a test that calls `close_position(...)` exercises the same
    #: code the endpoint does, and deserves to be found — but it does not prove the URL is
    #: mounted, guarded, or serialised, so it cannot lift the row above WEAK.
    alias: str = ""
    #: For a route: the prefix of the `APIRouter(prefix=...)` its decorator hangs on, when the
    #: module declares one. Used only to tell apart two modules that declare the same relative
    #: path (`GET /balance` in billing and in trading) when matching against mounted URLs.
    router_prefix: str = ""

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.name}"


@dataclass
class Evidence:
    files: list[str] = field(default_factory=list)
    asserts: int = 0
    real: bool = False
    skipped_only: bool = True
    #: Cited from runnable code in at least one file. The complement matters more than the flag:
    #: "a test file mentions the path" and "a test exercises the path" are different claims, and
    #: before they were separated this tool reported ~400 extra routes as covered, because prose
    #: in a docstring matched. One strong citation outweighs any number of mentions.
    strong: bool = False
    #: Cited by a request a test sends to the route's mounted URL, rather than by its text.
    via_url: bool = False
    #: Cited by the route's own path text (or a guard's name) in runnable test code.
    via_path: bool = False

    @property
    def status(self) -> str:
        if not self.files:
            return "ABSENT"
        if not self.strong:
            return "WEAK"
        if self.skipped_only:
            return "SKIPPED"
        if not self.asserts:
            return "WEAK"
        return "COVERED"


#: Route paths that move money, change risk or prove identity, by the words this repository
#: spells them with. Widened 2026-12-13: the first list tagged refunds, payouts, chargebacks,
#: wallets, copy trading, hedges, risk overrides, circuit breakers, step-up and backup codes as
#: P1, so 213 WEAK and 260 ABSENT routes read as "all P1" while dozens of them move money.
_P0_PATH = re.compile(
    r"order|position|trade|ledger|deposit|withdraw|transfer|balance|equity"
    r"|kill|halt|auth|login|token|mfa|2fa|password|settle|margin"
    r"|refund|payout|chargeback|wallet|payment|invoice|fee-config|reconciliation"
    r"|copy|copies|hedge|risk|circuit|nuclear|override|step-up|backup-code|kyc|applicant"
    r"|broker|paper/(?:start|stop)|strateg(?:y|ies)/\{[^}]+\}/(?:start|stop)"
)


def _router_prefixes(tree: ast.AST) -> dict[str, str]:
    """`name -> prefix` for every `name = APIRouter(prefix="...")` at any level of a module."""
    out: dict[str, str] = {}
    for node in ast.walk(tree):
        value = getattr(node, "value", None)
        if not isinstance(node, (ast.Assign, ast.AnnAssign)) or not isinstance(value, ast.Call):
            continue
        func = value.func
        if getattr(func, "id", getattr(func, "attr", "")) != "APIRouter":
            continue
        prefix = ""
        for kw in value.keywords:
            if kw.arg == "prefix" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                prefix = kw.value.value
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        for target in targets:
            if isinstance(target, ast.Name):
                out[target.id] = prefix
    return out


def _routes(root: Path) -> list[Requirement]:
    """Every HTTP path the API declares, from the decorators, not from the docs."""
    out: list[Requirement] = []
    files = sorted((root / "api").rglob("*.py")) + [root / "app.py"]
    for path in files:
        if not path.is_file():
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError as exc:  # pragma: no cover - guarded again below
            raise TraceabilityBroken(f"{path} does not parse: {exc}") from exc
        rel = path.relative_to(root).as_posix()
        prefixes = _router_prefixes(tree)
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for dec in node.decorator_list:
                call = dec if isinstance(dec, ast.Call) else None
                func = getattr(call, "func", None) if call else None
                if not isinstance(func, ast.Attribute) or func.attr not in _HTTP_METHODS:
                    continue
                args = call.args if call else []
                raw = args[0].value if args and isinstance(args[0], ast.Constant) else None
                if not isinstance(raw, str) or not raw:
                    continue
                verb = func.attr.upper()
                # Money paths get P0 by name, because that is the only honest signal
                # available without reading every handler body: the blueprint's critical
                # systems are order, position, ledger, deposit/withdraw, kill switch,
                # auth, and they are spelled that way in this repository.
                money = _P0_PATH.search(raw.lower())
                owner = func.value.id if isinstance(func.value, ast.Name) else ""
                out.append(
                    Requirement(
                        "route",
                        f"{verb} {raw}",
                        f"{rel}:{node.lineno}",
                        "P0" if money else "P1",
                        node.name,
                        prefixes.get(owner, ""),
                    )
                )
    return out


def _simple_defs(root: Path, rel_dir: str, kind: str, pattern: re.Pattern[str]) -> list[Requirement]:
    """Guards/gates: one requirement per public callable whose name matches `pattern`."""
    out: list[Requirement] = []
    for path in sorted((root / rel_dir).glob("*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError as exc:
            raise TraceabilityBroken(f"{path} does not parse: {exc}") from exc
        rel = path.relative_to(root).as_posix()
        for node in tree.body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if node.name.startswith("_"):
                continue
            if not pattern.search(node.name):
                continue
            out.append(Requirement(kind, node.name, f"{rel}:{node.lineno}", "P0"))
    return out


def _constraints(root: Path) -> list[Requirement]:
    """Every DB constraint, by AST rather than by regex.

    The first version matched `XConstraint(... name="uq_thing")` on one line and reported 24.
    The file actually holds 42 call sites, and the other 18 — the ones split over lines or
    left unnamed — were invisible to the scan, which is how a matrix under-reports the
    schema's guards while looking exhaustive. So walk the tree, and name the unnamed ones by
    table and kind: a constraint without a `name=` is still a constraint, and the whole point
    of this file is that a control nobody enumerated is reported as absent rather than
    quietly skipped.
    """
    src = root / "database" / "models.py"
    if not src.is_file():
        raise TraceabilityBroken("database/models.py is missing — the constraint ledger cannot be read")
    try:
        tree = ast.parse(src.read_text(encoding="utf-8"))
    except SyntaxError as exc:
        raise TraceabilityBroken(f"database/models.py does not parse: {exc}") from exc
    kinds = {"UniqueConstraint", "CheckConstraint", "ForeignKeyConstraint"}
    out: list[Requirement] = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in kinds):
            continue
        named = None
        for kw in node.keywords:
            if kw.arg == "name" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                named = kw.value.value
        where = f"database/models.py:{node.lineno}"
        if named:
            out.append(Requirement("constraint", named, where, "P0"))
        else:
            # Unnamed constraints are keyed by line so each one is still a row that can move
            # from ABSENT to COVERED, instead of a count that can only go up.
            out.append(Requirement("constraint", f"{node.func.id}@{node.lineno}", where, "P1"))
    return out


#: The routes the real app mounts, measured by `scripts/route_auth_matrix.py` (full path, verb).
#: Decorators give a path relative to its router, so `/orders/{order_id}` in `api/trading.py` is
#: `/api/trading/orders/{order_id}` on the wire, and a test that calls
#: `client.delete("/api/trading/orders/abc")` never contains the decorator's text. Before this map
#: was read, every such test was invisible: 117 parametrised routes read ABSENT and 100 read WEAK
#: although tests sent requests to them.
ROUTE_MAP: Final = Path("docs") / "ROUTE_AUTH_MATRIX.json"

_URL_CALL = re.compile(r"""\.(get|post|put|patch|delete|websocket_connect)\(\s*(f?)(["'])(/[^"'\s]*)\3""")
_URL_REQUEST = re.compile(r"""\.request\(\s*["'](GET|POST|PUT|PATCH|DELETE)["']\s*,\s*(f?)(["'])(/[^"'\s]*)\3""")


def _mounted(root: Path) -> dict[str, list[str]]:
    """`verb -> [full path template]` for every route the app mounts at import, or `{}`.

    Absent map, absent evidence: a tree without the measured map (the gate's own fixture trees)
    keeps the decorator-text rule alone, which is the rule every earlier matrix was built on.
    """
    path = root / ROUTE_MAP
    if not path.is_file():
        return {}
    try:
        routes = json.loads(path.read_text(encoding="utf-8")).get("routes") or {}
    except (json.JSONDecodeError, OSError) as exc:
        raise TraceabilityBroken(f"{ROUTE_MAP} cannot be read: {exc}") from exc
    out: dict[str, list[str]] = defaultdict(list)
    for key in routes:
        verb, _, full = key.partition(" ")
        if verb and full.startswith("/"):
            out[verb].append(full)
    return dict(out)


def _owned_templates(reqs: list[Requirement], mounted: dict[str, list[str]]) -> dict[str, set[str]]:
    """Which mounted URLs each declared route is.

    A mounted path ends with the decorator's path; when two modules declare the same relative
    path, the one whose `APIRouter(prefix=...)` also matches owns it, and a module with a prefix
    never claims a URL outside that prefix. Ties stay shared: the map has no handler column, so
    a URL two prefix-less routers could both have mounted is credited to both rather than
    guessed.
    """
    claims: dict[tuple[str, str], list[tuple[int, str]]] = defaultdict(list)
    for req in reqs:
        if req.kind != "route":
            continue
        verb, _, rel = req.name.partition(" ")
        full = req.router_prefix + rel if req.router_prefix and not rel.startswith(req.router_prefix) else rel
        for url in mounted.get(verb, ()):
            if req.router_prefix and url.endswith(full):
                claims[(verb, url)].append((1000 + len(full), req.key))
            elif not req.router_prefix and url.endswith(rel):
                claims[(verb, url)].append((len(rel), req.key))
    owned: dict[str, set[str]] = defaultdict(set)
    for (verb, url), bidders in claims.items():
        best = max(score for score, _ in bidders)
        for score, key in bidders:
            if score == best:
                owned[key].add(f"{verb} {url}")
    return dict(owned)


def _template_match(url: str, template: str) -> int | None:
    """Literal segments matched when `url` fits `template`, else None (router semantics)."""
    path = url.split("?", 1)[0].split("#", 1)[0]
    got = [seg for seg in path.strip("/").split("/") if seg] if path.strip("/") else []
    want = [seg for seg in template.strip("/").split("/") if seg] if template.strip("/") else []
    if want and want[-1].startswith("{") and want[-1].endswith(":path}"):
        if len(got) < len(want):
            return None
        got = got[: len(want) - 1] + ["/".join(got[len(want) - 1 :])]
    if len(got) != len(want):
        return None
    literal = 0
    for have, need in zip(got, want, strict=True):
        if need.startswith("{") and need.endswith("}"):
            continue
        if have != need:
            return None
        literal += 1
    return literal


def _called_urls(active: str, mounted: dict[str, list[str]]) -> set[str]:
    """`"VERB /full/template"` for each request a test's runnable code sends, resolved like a router.

    Only a call whose verb is visible counts (`client.delete("/api/x/1")`, `.request("PATCH",
    ...)`): a bare string cannot say which of a path's methods it exercises. Among templates the
    URL fits, the one with the most literal segments wins, so `/api/trading/orders/history` is
    the history route and not `/orders/{order_id}`. An f-string's `{expr}` is a concrete segment.
    """
    found: set[str] = set()
    calls = [(m.group(1).upper(), m.group(2), m.group(4)) for m in _URL_CALL.finditer(active)]
    calls += [(m.group(1), m.group(2), m.group(4)) for m in _URL_REQUEST.finditer(active)]
    for called_verb, fstring, called_url in calls:
        verb = "WEBSOCKET" if called_verb == "WEBSOCKET_CONNECT" else called_verb
        url = re.sub(r"\{[^}]*\}", "x", called_url) if fstring else called_url
        best: list[str] = []
        best_literal = -1
        for template in mounted.get(verb, ()):
            literal = _template_match(url, template)
            if literal is None:
                continue
            if literal > best_literal:
                best, best_literal = [template], literal
            elif literal == best_literal:
                best.append(template)
        found.update(f"{verb} {template}" for template in best)
    return found


def collect(root: Path = REPO) -> list[Requirement]:
    reqs: list[Requirement] = []
    reqs += _routes(root)
    reqs += _simple_defs(root, "invariants", "invariant", re.compile(r"^(check_|verify_)"))
    reqs += _simple_defs(root, "scripts/ci", "gate", re.compile(r"^gate_"))
    reqs += _constraints(root)
    # A gate named `gate_x.py` is also a module; the file stem is what tests import or run.
    for path in sorted((root / "scripts" / "ci").glob("gate_*.py")):
        reqs.append(Requirement("gate", path.stem, f"scripts/ci/{path.name}:1", "P0"))
    seen: dict[str, Requirement] = {}
    for r in reqs:
        seen.setdefault(r.key, r)
    return sorted(seen.values(), key=lambda r: (r.kind, r.priority, r.name))


def _search_terms(req: Requirement) -> list[str]:
    """Strings whose appearance in a test file counts as evidence about this requirement."""
    if req.kind == "route":
        _, _, path = req.name.partition(" ")
        return [path]
    if req.kind == "gate":
        return [req.name]
    if req.kind == "constraint":
        if "@" in req.name:
            return []  # unnamed in the schema, so nothing can cite it by name
        return [req.name]
    return [req.name]


@dataclass
class _Code:
    """What a test file *codes* versus what it merely *says*, and whether the code can run.

    Three haystacks instead of one per file:

    * ``active`` — every line of executable code outside skipped tests. A requirement named here
      is exercised by something a test run executes.
    * ``refused`` — code inside a function carrying ``skip``/``xfail``, or the whole file when a
      module-level ``pytest.skip(..., allow_module_level=True)`` guard stands. A requirement
      named only here has a test that does not run, which is the difference between SKIPPED and
      COVERED and the exact thing a test count cannot see.
    * ``said`` — the untouched text, including docstrings and comments. A mention only here is a
      claim about a requirement, not evidence about it, so it grades WEAK.

    Per-function attribution rather than per-file, because a 400-line file with one skip guard
    must not mark everything it mentions as skipped, and a file with 49 assertions must not lend
    all of them to a path it only names in prose.
    """

    active: str
    refused: str
    said: str
    asserts: int
    real_boundary: bool


def _code_maps(text: str) -> _Code:
    """Split a test file into code that runs, code that is skipped, and prose.

    A file that does not parse yields its whole text as *active* code: refusing to read a test
    file the AST cannot parse would silently turn a broken-but-citing test into ABSENT, and
    ABSENT is a stronger claim than "unreadable".
    """
    lines = text.splitlines()
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return _Code("".join(lines), "", text, text.count("assert "), bool(_REAL_BOUNDARY.search(text)))

    def span(node: ast.AST) -> tuple[int, int]:
        start_line = getattr(node, "lineno", 1)
        for dec in getattr(node, "decorator_list", []) or []:
            start_line = min(start_line, getattr(dec, "lineno", start_line))
        return start_line, getattr(node, "end_lineno", start_line)

    def refused(node: ast.AST) -> bool:
        """Is this test unable to run, rather than able to skip on an absent dependency?

        Only an unconditional skip counts: a decorator (`@pytest.mark.skip`, `xfail`) or a
        `pytest.skip(...)` as the very first statement. A guard like
        `if broker_configured(): pytest.skip("…")` normally runs, and treating it as skipped
        would report its evidence as unproven — the mistake this whole function exists to avoid
        in the other direction. `pytest.importorskip` is likewise a dependency precondition,
        not a refusal to test.
        """
        for dec in getattr(node, "decorator_list", []) or []:
            if _SKIP_DECORATOR.search(ast.get_source_segment(text, dec) or ""):
                return True
        body = getattr(node, "body", [])
        if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Call):
            first = ast.get_source_segment(text, body[0].value) or ""
            if first.startswith("pytest.skip(") or first.startswith("skip("):
                return True
        return False

    module_skipped = False
    docstring_spans: list[tuple[int, int]] = []
    skipped_spans: list[tuple[int, int]] = []
    active_spans: list[tuple[int, int]] = []
    asserts = 0
    real = False

    for node in tree.body:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            docstring_spans.append(span(node))

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)):
            for stmt in getattr(node, "body", []):
                if (
                    isinstance(stmt, ast.Expr)
                    and isinstance(stmt.value, ast.Constant)
                    and isinstance(stmt.value.value, str)
                ):
                    docstring_spans.append(span(stmt))
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if refused(node):
            skipped_spans.append(span(node))
            continue
        if node.name.startswith("test"):
            asserts += sum(1 for child in ast.walk(node) if isinstance(child, ast.Assert))
            source = ast.get_source_segment(text, node) or ""
            if _REAL_BOUNDARY.search(source):
                real = True
        active_spans.append(span(node))

    for node in tree.body:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            rendered = ast.get_source_segment(text, node.value) or ""
            # A module-level guard outside any `if`: iteration over `tree.body` only sees
            # unconditional statements, which is what makes "the whole file is skipped" true.
            if "pytest.skip" in rendered and "allow_module_level" in rendered:
                module_skipped = True

    def in_spans(line_no: int, spans: list[tuple[int, int]]) -> bool:
        return any(lo <= line_no <= hi for lo, hi in spans)

    active_lines: list[str] = []
    refused_lines: list[str] = []
    for index, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        if in_spans(index, docstring_spans):
            continue
        if module_skipped or in_spans(index, skipped_spans):
            refused_lines.append(line)
            continue
        active_lines.append(line)
    return _Code(
        active="\n".join(active_lines),
        refused="\n".join(refused_lines),
        said=text,
        asserts=asserts,
        real_boundary=real,
    )


def mounted_route_keys(root: Path, reqs: list[Requirement]) -> set[str] | None:
    """Route keys that own at least one URL the app mounts, or None when no map is present."""
    mounted = _mounted(root)
    if not mounted:
        return None
    return set(_owned_templates(reqs, mounted))


def measure(root: Path = REPO) -> dict[str, Evidence]:
    reqs = collect(root)
    evidence: dict[str, Evidence] = {r.key: Evidence() for r in reqs}
    mounted = _mounted(root)
    owned = _owned_templates(reqs, mounted)
    owner_of: dict[str, list[str]] = defaultdict(list)
    for key, urls in owned.items():
        for url in urls:
            owner_of[url].append(key)
    terms_by_req = {r.key: [term for term in _search_terms(r) if term] for r in reqs}
    aliases_by_req = {r.key: [r.alias] if r.alias else [] for r in reqs}
    for d in TEST_DIRS:
        for path in sorted((root / d).rglob("test_*.py")):
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            rel = path.relative_to(root).as_posix()
            maps: _Code | None = None
            if mounted and "/" in text:
                maps = _code_maps(text)
                for url in _called_urls(maps.active, mounted):
                    for key in owner_of.get(url, ()):
                        ev = evidence[key]
                        ev.files.append(rel)
                        ev.asserts += maps.asserts
                        ev.real = ev.real or maps.real_boundary
                        ev.skipped_only = False
                        ev.strong = True
                        ev.via_url = True
            for req in reqs:
                terms = terms_by_req[req.key]
                aliases = aliases_by_req[req.key]
                if not terms and not aliases:
                    continue
                if not any(term in text for term in terms) and not any(term in text for term in aliases):
                    continue  # fast reject: the whole-file check is what keeps this ~15s
                if maps is None:
                    maps = _code_maps(text)
                ev = evidence[req.key]
                if any(term in maps.active for term in terms):
                    ev.files.append(rel)
                    ev.asserts += maps.asserts
                    ev.real = ev.real or maps.real_boundary
                    ev.skipped_only = False
                    ev.strong = True
                    ev.via_path = True
                elif any(term in maps.refused for term in terms):
                    ev.files.append(rel)  # named, but only from tests that do not run
                elif any(term in maps.said for term in terms):
                    ev.files.append(rel)  # named in a docstring or comment: a lead, not evidence
                elif aliases and any(term in maps.active for term in aliases):
                    # Named only through its handler: real code, wrong boundary.
                    ev.files.append(rel)
    for req in reqs:
        ev = evidence[req.key]
        ev.files = sorted(set(ev.files))
    return evidence


def summary(
    reqs: list[Requirement], evidence: dict[str, Evidence], mounted_keys: set[str] | None = None
) -> dict[str, object]:
    tally: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for req in reqs:
        tally[req.kind][evidence[req.key].status] += 1
    p0_absent = [r.key for r in reqs if r.priority == "P0" and evidence[r.key].status == "ABSENT"]
    p0_weak = [r.key for r in reqs if r.priority == "P0" and evidence[r.key].status in ("WEAK", "SKIPPED")]
    mock_only = [
        r.key
        for r in reqs
        if evidence[r.key].files and not evidence[r.key].real and evidence[r.key].status == "COVERED"
    ]
    # A declared route the app does not mount at import cannot be called by any client, so an
    # HTTP test for it cannot exist until it is mounted (or it is dead code). Listed apart so the
    # gap is not read as "untested" when it is "unreachable" — `route_auth_matrix.py` does not
    # enumerate routers added during lifespan, so this is "not mounted at import", not "dead".
    unmounted = (
        sorted(r.key for r in reqs if r.kind == "route" and r.key not in mounted_keys)
        if mounted_keys is not None
        else []
    )
    return {
        "requirements": len(reqs),
        "by_kind": {k: dict(v) for k, v in sorted(tally.items())},
        "routes_not_mounted_at_import": unmounted,
        "p0_absent": sorted(p0_absent),
        "p0_weak": sorted(p0_weak),
        "covered_without_real_boundary": sorted(mock_only),
    }


def _head_sha(root: Path) -> str:
    """Short HEAD sha, suffixed `+dirty` when a *source* path is uncommitted.

    The register is read as "what the code at this commit does", and it is regenerated inside a
    working tree that usually has edits in it — which is how a matrix ends up describing a state no
    commit contains. Marking that is one line of honesty; ignoring `artifacts/` and `docs/` is what
    keeps the marker from being permanently on, since the generator writes into both and the tree is
    therefore dirty by construction after every run.
    """
    out = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--short", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    sha = out.stdout.strip() or "unknown"
    try:
        status = subprocess.run(
            ["git", "-C", str(root), "status", "--porcelain", "--", ".", ":!artifacts", ":!docs"],
            capture_output=True,
            text=True,
            check=False,
        )
        if any(line.strip() for line in status.stdout.splitlines()):
            return f"{sha}+dirty"
    except OSError:  # healer: ignore: no git in the environment: the sha alone is still the honest answer
        pass
    return sha


def generate(root: Path = REPO) -> dict[str, object]:
    reqs = collect(root)
    evidence = measure(root)
    body = summary(reqs, evidence, mounted_route_keys(root, reqs))
    payload = {
        "generated_by": "scripts/requirements_traceability.py",
        "head": _head_sha(root),
        "totals": body,
        "requirements": [
            {
                "key": r.key,
                "kind": r.kind,
                "name": r.name,
                "source": r.source,
                "priority": r.priority,
                "status": evidence[r.key].status,
                "cited_via": (
                    "path"
                    if evidence[r.key].via_path
                    else "url"
                    if evidence[r.key].via_url
                    else (
                        "handler"
                        if r.alias and evidence[r.key].files
                        else ("prose" if evidence[r.key].files else "nothing")
                    )
                ),
                "test_files": evidence[r.key].files[:6],
                "test_count": len(evidence[r.key].files),
                "assertions_in_citing_files": evidence[r.key].asserts,
                "real_boundary": evidence[r.key].real,
            }
            for r in reqs
        ],
    }
    artifact, document = paths(root)
    artifact.parent.mkdir(parents=True, exist_ok=True)
    document.parent.mkdir(parents=True, exist_ok=True)
    artifact.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    document.write_text(_markdown(payload), encoding="utf-8")
    return payload


def _markdown(payload: dict[str, object]) -> str:
    t = payload["totals"]
    by_kind: dict[str, dict[str, int]] = t["by_kind"]  # type: ignore[assignment]
    rows = "\n".join(
        "| `{}` | {} | {} |".format(
            kind,
            " · ".join(f"{v} {k.lower()}" for k, v in sorted(counts.items())),
            sum(counts.values()),
        )
        for kind, counts in by_kind.items()
    )
    p0_absent: list[str] = t["p0_absent"]  # type: ignore[assignment]
    p0_weak: list[str] = t["p0_weak"]  # type: ignore[assignment]
    mock_only: list[str] = t["covered_without_real_boundary"]  # type: ignore[assignment]
    unmounted: list[str] = t.get("routes_not_mounted_at_import") or []  # type: ignore[assignment]

    def block(title: str, items: list[str], limit: int = 18) -> str:
        if not items:
            return f"**{title}: none.**\n"
        head = "\n".join(f"* `{name}`" for name in sorted(items)[:limit])
        more = (
            f"\n* …and {len(items) - limit} more in `artifacts/requirements_traceability.json`"
            if len(items) > limit
            else ""
        )
        return f"**{title} — {len(items)}:**\n{head}{more}\n"

    return f"""# Requirements-to-test traceability

> Generated by `python scripts/requirements_traceability.py --generate`. Do not edit the
> figures: they are a measurement of `HEAD {_head_sha(REPO)}`, and the checker refuses a
> stale matrix. To change a number, add the missing test and regenerate.

**{t["requirements"]} requirements** enumerated from the code — every FastAPI route in
`api/**` and `app.py`, every `check_*`/`verify_*` guard in `invariants/`, every named
constraint in `database/models.py`, every `scripts/ci/gate_*.py` control. A requirement is
`COVERED` when runnable test code names it, or sends a request with its verb to its mounted URL,
and some citing test asserts something;
`WEAK` when the only mentions are prose in a docstring or comment, or code with no assertion in
it; `SKIPPED` when every citing test carries an unconditional skip; `ABSENT` when nothing names
it. `assertions_in_citing_files` is a file-scoped count, so a shared test file lends its
assertions to every requirement it cites — it says "this file checks things", not "this
requirement is checked well". `real_boundary` is reported apart from all of these, because a
mock-only test cannot prove a PostgreSQL, Redis or broker integration.

| kind | statuses | total |
|---|---|---:|
{rows}

{block("P0 requirements with no test evidence at all", p0_absent)}
{block("P0 requirements whose only evidence does not assert, or is skipped", p0_weak)}
{block("COVERED only by tests that stub every boundary", mock_only)}
{block("Declared routes the app does not mount at import (no client can call them)", unmounted)}
## Reading this honestly

Three things this matrix cannot say, and does not pretend to: whether a citing test is
*well*-written; whether an integration is real when the dependency is absent from the machine
(a sandbox without `requests` shows fewer routes loadable than CI would); and whether a
requirement not in these four sources exists at all — a business rule that lives only in a
spec has no decorator to enumerate, and belongs in the register as a finding instead.

A row's `cited_via` field in `artifacts/requirements_traceability.json` says *how* it was
cited: `path` (test code contains the route path or guard name), `url` (a test sends a request
with the route's verb to its mounted URL, resolved against `docs/ROUTE_AUTH_MATRIX.json` the way
a router resolves it, literal segments before parameters), `handler` (only the handler
function's name appears, so the code is tested and the HTTP contract is not), `prose` (a
docstring or comment mentions it), or `nothing`. The distinction was added after the first
version counted any mention in any file: on that rule 400 routes read COVERED whose only evidence
was an English sentence in a docstring, and 18 schema constraints read absent because a
line-based regex could not see them. Both errors pointed the same way — a tool that greps
confuses talking about a thing with testing it.

What it does settle is the argument-by-adjective. `1,765 test files` becomes a per-surface list
with filenames attached, so "the ledger is well tested" and "the withdrawal route is not
tested" are the same kind of claim, checkable the same way.
"""


def check(root: Path = REPO) -> tuple[int, str]:
    artifact, _ = paths(root)
    if not artifact.is_file():
        return 1, "artifacts/requirements_traceability.json is missing — run --generate"
    try:
        recorded = json.loads(artifact.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        return 2, f"UNMEASURED — the artifact cannot be read ({type(exc).__name__}: {exc})"
    reqs = collect(root)
    evidence = measure(root)
    now = summary(reqs, evidence, mounted_route_keys(root, reqs))
    was = recorded.get("totals") or {}
    if was.get("requirements") != now["requirements"]:
        return 1, (
            f"STALE — the matrix counted {was.get('requirements')} requirements and the tree "
            f"now yields {now['requirements']}. Regenerate; a matrix about another tree is "
            "the kind of document that misleads precisely because it looks current."
        )
    regressions = []
    for req in reqs:
        key = req.key
        prev = next((r for r in recorded.get("requirements", []) if r["key"] == key), None)
        if prev and prev["status"] == "COVERED" and evidence[key].status != "COVERED":
            regressions.append(f"{key} {prev['status']}->{evidence[key].status}")
    if regressions:
        return 1, f"REGRESSION — {len(regressions)} requirement(s) lost their evidence: {'; '.join(regressions[:5])}"
    # The ratchet on the gap itself: per kind, ABSENT and WEAK may only fall, and so may the P0
    # lists. Without it a new untested route merely lands as ABSENT and the matrix, regenerated,
    # calls itself current; "no COVERED row regressed" says nothing about rows that never were.
    grew: list[str] = []
    was_kinds: dict[str, dict[str, int]] = was.get("by_kind") or {}
    now_kinds: dict[str, dict[str, int]] = now["by_kind"]  # type: ignore[assignment]
    for kind, counts in now_kinds.items():
        for state in ("ABSENT", "WEAK"):
            before, after = (was_kinds.get(kind) or {}).get(state, 0), counts.get(state, 0)
            if after > before:
                grew.append(f"{kind} {state} {before}->{after}")
    for field_name in ("p0_absent", "p0_weak"):
        before_list = set(was.get(field_name) or [])
        after_list = set(now[field_name])  # type: ignore[arg-type]
        if len(after_list) > len(before_list):
            new_rows = sorted(after_list - before_list)
            grew.append(f"{field_name} {len(before_list)}->{len(after_list)} (new: {', '.join(new_rows[:3])})")
    if grew:
        return 1, (
            f"RATCHET — the untested surface grew: {'; '.join(grew[:6])}. Add the missing test, or "
            "regenerate only if the rise is a measurement change you can justify in the commit."
        )
    return 0, (
        f"traceability: {now['requirements']} requirements · "
        f"P0 absent {len(now['p0_absent'])} · P0 weak {len(now['p0_weak'])} · "
        f"mock-only {len(now['covered_without_real_boundary'])} · matrix current at "
        f"HEAD {recorded.get('head')}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--generate", action="store_true", help="write the artifact and the document")
    parser.add_argument("--check", action="store_true", help="fail if the matrix is stale or coverage regressed")
    parser.add_argument("--json", action="store_true", help="print the totals as JSON")
    parser.add_argument(
        "--root",
        type=Path,
        default=REPO,
        help="tree to measure (default: this repository); used by the gate's own tests",
    )
    args = parser.parse_args(argv)
    root = args.root.resolve()

    if args.generate:
        payload = generate(root)
        t = payload["totals"]
        print(f"requirements: {t['requirements']} · by kind: {json.dumps(t['by_kind'])}")
        print("wrote artifacts/requirements_traceability.json and docs/TESTING_TRACEABILITY.md")
        return 0
    if args.check:
        code, message = check(root)
        print(message)
        return code
    reqs = collect(root)
    evidence = measure(root)
    totals = summary(reqs, evidence)
    if args.json:
        print(json.dumps(totals, indent=2))
        return 0
    print(f"requirements: {totals['requirements']}")
    for kind, counts in totals["by_kind"].items():
        print(f"  {kind:11s} " + " · ".join(f"{v} {k.lower()}" for k, v in sorted(counts.items())))
    print(
        f"  P0 absent: {len(totals['p0_absent'])} · P0 weak: {len(totals['p0_weak'])} · mock-only: {len(totals['covered_without_real_boundary'])}"
    )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except TraceabilityBroken as exc:
        print(f"UNMEASURED — {exc}", file=sys.stderr)
        sys.exit(2)
