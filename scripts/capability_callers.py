# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The caller check — Group 3 Chapters 13 and 14.

The capability registry verifies that each row's evidence locator **resolves**.
It has no opinion about whether anything **calls** it. That gap produced a real
defect: `stack.agent_runtime` was marked live while `run_isolated` was imported
by nothing outside its own tests — a dead control inside the work that closed a
row about isolation.

Traceability therefore needs four links, not three:

    requirement -> implementation -> SOMETHING CALLS IT -> test -> the test can fail

This module supplies the third.

## It is a screen, not a proof, and says so

Matching is by symbol name. A capability invoked through an alias, a dynamic
lookup, a registry of handlers or a string in a config file will be missed. The
output is therefore triaged, never trusted as a verdict — a row it flags is a row
to look at, not a row to demote automatically.

## The positive control is mandatory

The first version of this sweep reported **154 dead capabilities** while
examining nothing at all: `rg` was invoked with no path argument from a process
whose stdin was a file at EOF, so ripgrep searched *stdin* rather than walking
the repository, found nothing, and every row looked dead.

It was caught only because a symbol known to be mounted in `App.tsx` came back
with zero references. So this module asserts a **known-good control symbol before
trusting any result**, and refuses to report at all if that assertion fails. A
sweep that cannot find something it knows is there has not measured anything.
"""

from __future__ import annotations

from dataclasses import dataclass

import argparse
import os
import re
import subprocess
from functools import lru_cache
import sys
from pathlib import Path
from collections import Counter
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Final

REPO = Path(__file__).resolve().parent.parent

# `sweep()` imports `ai.hub.capabilities` to read the registry it screens. Run
# the way this module's own docstring tells a contributor to run it — `python
# scripts/capability_callers.py` — `sys.path[0]` is `scripts/`, and that import
# died with ModuleNotFoundError before a single row was screened. The screen
# worked only from inside pytest, which puts the root on the path for it.
#
# Loud rather than silent, so nothing was ever certified on a blind sweep. That
# is the only reason this was an inconvenience instead of the F176 defect: a
# screen that had caught the ImportError and gone on to report zero flagged rows
# would have cleared every capability in the registry.
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

#: A symbol that is certainly called in production. If the sweep cannot find this,
#: the sweep is broken and every other result is meaningless.
CONTROL_SYMBOL: Final = "PresenceAnywhere"
CONTROL_MIN_FILES: Final = 2

_EXCLUDE: Final[tuple[str, ...]] = (
    "--glob",
    "!node_modules",
    "--glob",
    "!.venv",
    "--glob",
    "!__pycache__",
    "--glob",
    "!docs/**",
    # Markdown is documentation, not production: a row named in a plan, a
    # handoff prompt or an audit record is a row somebody WROTE about, not one
    # anything calls. `docs/**` was excluded and the root and `audit/` were
    # not, so `CONTINUATION_HANDOFF_PROMPT.md` counted as a caller of the
    # control symbol.
    "--glob",
    "!*.md",
    # Build output is not source. `static/` holds the bundled SPA and `dist/`
    # the toolchain's copy; a symbol inside a minified bundle is the same
    # symbol the source already declares, counted a second time. Reading them
    # as code (below) is also what made this screen take minutes instead of
    # seconds, because a minified bundle is one very long line.
    "--glob",
    "!static/**",
    "--glob",
    "!**/dist/**",
    "--glob",
    "!**/build/**",
    "--glob",
    "!*.min.js",
    "--glob",
    "!ai/hub/capabilities.py",
    # And this module. Documenting the triage put `DEFAULT_MAX_CONCURRENT`,
    # `GatewayPatcher` and `COLLAPSE_ABOVE` into the docstrings below; the
    # sweep counted itself as a production caller and three rows silently left
    # the flagged list. A checker that reads prose is not reading code — the
    # same trap as `security/code_analyzer.py`'s docstring scan (F255), except
    # here it produced FALSE NEGATIVES, which is the direction that hides a
    # dead control instead of merely wasting an inspection.
    "--glob",
    "!scripts/capability_callers.py",
)
_EXCLUDE_TESTS: Final[tuple[str, ...]] = (
    "--glob",
    "!*test*",
    "--glob",
    "!tests/**",
    "--glob",
    "!**/test/**",
)
#: What counts as a production *caller*: source, and only source.
#:
#: This screen previously searched every file ripgrep could read, so a symbol
#: named in a Markdown document counted as a caller. `docs/**` was excluded
#: early, but `audit-2026-10/**` was not, and the audit documents name the very
#: symbols under review — which is the worst possible corpus for this question.
#: The consequence was measured rather than argued: `perf.bounded_concurrency`
#: reported two production files naming `DEFAULT_MAX_CONCURRENT` when only one
#: does, so the row silently left the flagged list and two tests in
#: `test_capability_screen_triage.py` failed for months of commits — in the
#: pristine worktree as well as this one. A parameter default is not a call, and
#: prose is not a call either; both signals exist so that neither hides a row.
_SOURCE_GLOBS: Final[tuple[str, ...]] = (
    "--glob",
    "*.py",
    "--glob",
    "*.ts",
    "--glob",
    "*.tsx",
    "--glob",
    "*.js",
    "--glob",
    "*.jsx",
    "--glob",
    "*.mjs",
    "--glob",
    "*.cjs",
)


class SweepBroken(RuntimeError):
    """The sweep could not find a symbol known to be present."""


@dataclass
class Row:
    capability: str
    section: str
    symbol: str
    production_files: int
    any_files: int
    module_reached: bool = False
    called_in_own_module: bool = False

    @property
    def uncalled(self) -> bool:
        """No file outside tests names this symbol, other than its own definition.

        The symbol count and nothing else. ``called_in_own_module`` (a same-file
        call, a decorator-dispatched route handler, ...) is recorded beside it as
        a SECOND signal, exactly as ``module_reached`` is, and never folded in.

        97108ffcf folded it in (``... and not self.called_in_own_module``), and the
        screen then flagged nothing at all (measured 2026-11-22), so the promise that the
        screen can still fail stopped being true. That is the shape
        `_module_is_reached` warns against; the two guard tests
        (`test_capability_callers.py`, `test_capability_screen_triage.py`) caught
        it.
        """
        return self.production_files <= 1

    @property
    def priority(self) -> str:
        """Triage order for a flagged row, from the two signals together.

        `unreached` — nothing in production names the symbol AND nothing
        imports the module it lives in. The strongest evidence this screen can
        offer that a capability is not wired up.

        `symbol-only` — the module IS imported in production, but this symbol
        is never named. Often a default argument, a factory, or an import
        chain, and then the row is false. Sometimes the module is imported for
        a different export and this symbol really is unreachable, as with
        `hub/layout.ts` — imported for `readLayout`, while `COLLAPSE_ABOVE`
        sits behind an exported function nobody calls. So it is a lower
        priority to inspect, never a reason to skip inspecting.
        """
        return "symbol-only" if self.module_reached else "unreached"


def _python_names_in_code(text: str, symbol: str) -> bool:
    """Does `symbol` appear in this Python source as a NAME, not as text?

    Tokens, not a regex. `scripts/frontend_reachability.py` holds a table of
    symbol names as *strings* (`("COLLAPSE_ABOVE", "hub/layout.ts")`), and a
    text search counted that table as a production caller — which un-flagged
    the row the table was written about. A checker that reads prose is not
    reading code, and this is the second time that was true here.
    """
    import io
    import tokenize

    try:
        for token in tokenize.generate_tokens(io.StringIO(text).readline):
            if token.type == tokenize.NAME and token.string == symbol:
                return True
    except (tokenize.TokenError, IndentationError, SyntaxError):
        # Unparseable: fall back to the text search rather than silently
        # dropping a file that might really name it.
        return symbol in text
    return False


_JS_COMMENTS = re.compile(r"/\*.*?\*/|(^|[^:])//[^\n]*", re.DOTALL)


def _js_names_in_code(text: str, symbol: str) -> bool:
    """Does `symbol` appear in this TS/TSX source outside its comments?"""
    stripped = _JS_COMMENTS.sub(lambda m: m.group(1) or "", text)
    return re.search(rf"(?<![\w$]){re.escape(symbol)}(?![\w$])", stripped) is not None


@lru_cache(maxsize=8192)
def _names_symbol_in_code(path: str, symbol: str) -> bool:
    """One file's occurrences, read as code rather than as text."""
    return _symbol_use_count_in_file(path, symbol) >= 1


@lru_cache(maxsize=8192)
def _symbol_use_count_in_file(path: str, symbol: str) -> int:
    """How many times `symbol` appears as a code identifier in one file.

    Same token discipline as `_names_symbol_in_code`, but counted rather than
    boolean, so the screen can tell a symbol that is defined-and-called-within-
    its-own-module (two or more NAME tokens / outside-comment matches) from one
    that is defined and never referenced (a single token — the definition). The
    cross-file text search cannot see a same-module call path, because the
    caller and the callee are the same file; counting the tokens in the
    definition file is what makes that path visible.
    """
    file = Path(path)
    try:
        text = file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return 0
    if file.suffix == ".py":
        names = _python_name_tokens(path)
        if names is None:
            # Unparseable: the same text-count fallback as
            # `_count_python_name_occurrences`.
            return text.count(symbol)
        return names[symbol]
    if file.suffix in {".ts", ".tsx", ".js", ".jsx"}:
        return _count_js_name_occurrences(text, symbol)
    return text.count(symbol)


@lru_cache(maxsize=4096)
def _python_name_tokens(path: str) -> Counter[str] | None:
    """Every NAME token in one Python file, counted; ``None`` if it does not tokenize.

    The sweep asks about ~160 symbols, and the same file is a ripgrep hit for
    many of them. Tokenizing the file once per (file, symbol) pair was most of
    the sweep's cost (9,582 tokenizations, ~100 s of a 174 s profiled run on
    2026-12-06), which put the full sweep over pytest's 120 s timeout on hosted
    CI. The count for a symbol is ``Counter[symbol]`` — the same NAME-token
    count `_count_python_name_occurrences` returns, taken from one pass.
    """
    import io
    import tokenize

    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return Counter()
    try:
        return Counter(
            token.string
            for token in tokenize.generate_tokens(io.StringIO(text).readline)
            if token.type == tokenize.NAME
        )
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return None


def _count_python_name_occurrences(text: str, symbol: str) -> int:
    """Count NAME-token occurrences of `symbol` in Python source."""
    import io
    import tokenize

    try:
        return sum(
            1
            for token in tokenize.generate_tokens(io.StringIO(text).readline)
            if token.type == tokenize.NAME and token.string == symbol
        )
    except (tokenize.TokenError, IndentationError, SyntaxError):
        # Unparseable: fall back to the text count rather than silently
        # dropping a file that might really name it.
        return text.count(symbol)


def _count_js_name_occurrences(text: str, symbol: str) -> int:
    """Count outside-comment occurrences of `symbol` in TS/TSX/JS source."""
    stripped = _JS_COMMENTS.sub(lambda m: m.group(1) or "", text)
    return len(re.findall(rf"(?<![\w$]){re.escape(symbol)}(?![\w$])", stripped))


def _files_naming(symbol: str, *, exclude_tests: bool, repo: Path) -> list[str]:
    cmd = ["rg", "-l", "--no-messages", re.escape(symbol), *_SOURCE_GLOBS, *_EXCLUDE]
    if exclude_tests:
        cmd += list(_EXCLUDE_TESTS)
    # An explicit path, and stdin closed. Without BOTH, ripgrep reads stdin and
    # reports nothing — the defect that made the first version of this sweep
    # confidently claim 154 dead capabilities having read no files.
    cmd.append(str(repo))
    out = subprocess.run(cmd, capture_output=True, text=True, stdin=subprocess.DEVNULL, check=False).stdout.strip()
    hits = [line for line in out.split("\n") if line]
    # Then read each hit as code. `rg` is the prefilter, not the verdict: a
    # symbol named in another tool's string table is not a caller.
    return [hit for hit in hits if _names_symbol_in_code(hit, symbol)]


def _module_locator(evidence: str) -> tuple[str, str] | None:
    """Split an evidence locator into (kind, module), or None if it names none.

    Two shapes are used in the registry: a dotted Python module
    (`ai.jobs.runner:DEFAULT_MAX_CONCURRENT`) and a repository path
    (`frontend/src/hub/layout.ts:COLLAPSE_ABOVE`).
    """
    head = evidence.rsplit(":", 1)[0].strip()
    if not head:
        return None
    if "/" in head:
        return ("path", head)
    if "." in head:
        return ("python", head)
    return None


def _import_patterns(kind: str, module: str) -> list[str]:
    """Every way production actually reaches a module, as regexes.

    The third Python form is the one that matters and the one most easily
    forgotten: `from ai.memory import governance` names the package, not the
    module, so a search for `from ai.memory.governance import` misses it
    entirely. That form defeated two hand-written sweeps before it was written
    down here.
    """
    if kind == "python":
        pkg, _, leaf = module.rpartition(".")
        pats = [
            rf"from\s+{re.escape(module)}\s+import",
            rf"import\s+{re.escape(module)}\b",
        ]
        if pkg:
            pats.append(rf"from\s+{re.escape(pkg)}\s+import\s+[^\n]*\b{re.escape(leaf)}\b")
        return pats
    # A TS/TSX import names the module without its extension.
    stem = module.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    return [rf"""from\s+['"][^'"\n]*\b{re.escape(stem)}['"]"""]


def _module_is_reached(evidence: str, *, repo: Path) -> bool:
    """Does any production file import the module this capability lives in?

    A SECOND signal, never a substitute for the symbol count. A module can be
    imported for one export while the capability's own symbol stays
    unreachable, so folding this into `uncalled` would turn a screen into a
    report that cannot fail — the exact shape this repository keeps removing.
    """
    located = _module_locator(evidence)
    if located is None:
        return False
    kind, module = located
    own_file = module.replace(".", "/") + ".py" if kind == "python" else module

    for pattern in _import_patterns(kind, module):
        cmd = ["rg", "-l", "--no-messages", pattern, *_EXCLUDE, *_EXCLUDE_TESTS, str(repo)]
        out = subprocess.run(cmd, capture_output=True, text=True, stdin=subprocess.DEVNULL, check=False).stdout.strip()
        hits = [line for line in out.split("\n") if line and not line.endswith(own_file)]
        if hits:
            return True
    return False


@dataclass(frozen=True)
class Explains:
    """One flagged row that was inspected, with the evidence that says why.

    `proof_file` and `proof_text` are the part that makes this a control rather
    than a comment. The substring has to be in the file *now*; rename the route,
    change the call site, delete the constructor, and the explanation expires and
    `--check` fails. An explanation nobody can falsify is how a screen becomes a
    list of things everyone has agreed not to look at.
    """

    capability: str
    why: str
    proof_file: str
    proof_text: str


#: Flagged rows that were read, and what the reading found. Every one of these is
#: a false positive of symbol matching — the tool looks for a second textual use
#: of the symbol and these all have exactly one by construction (a route handler
#: registered by a decorator, a helper called only from its own module, a class
#: built by a factory, a record constructed inside its own function).
#:
#: Nothing is demoted and nothing is removed from the flagged list. The screen
#: still counts them; this only records that somebody looked and what they saw.
EXPLAINED: tuple[Explains, ...] = (
    Explains(
        capability="vision.no_retention",
        why=(
            "the locator is a route handler: `@router.post('/vision/interpret')` hands it to the "
            "router, which is the caller. The consent check runs before the frame is decoded and "
            "the frame is never written anywhere."
        ),
        proof_file="api/safe_agent_platform.py",
        proof_text='@router.post("/vision/interpret")',
    ),
    Explains(
        capability="vision.pointing",
        why=(
            "the locator is called from `trackFromHands` in the same module, which "
            "`frontend/src/hub/handGestureSource.ts` imports. One textual use, and it is a real one."
        ),
        proof_file="frontend/src/hub/landmarks.ts",
        proof_text="const point = pointingPoint(frame, viewport, mirrored);",
    ),
    Explains(
        capability="arch.discovery_is_not_capability",
        why=(
            "the locator is a class built and served by `describe_app()`, which `ai/agent/loop.py` "
            "imports to give the model the route catalogue."
        ),
        proof_file="ai/agent/loop.py",
        proof_text="from ai.hub.app_surface import describe_app",
    ),
    Explains(
        capability="improve.honest_cycle_report",
        why=(
            "the locator is constructed by `run_cycle()` at five return points; the loop that calls "
            "it is opt-in (`AI_IMPROVE_CYCLE_HOURS`), which is why it reads as dormant rather than "
            "absent — and why the schedule inventory reports it as off."
        ),
        proof_file="ai/improve/cycle.py",
        proof_text="return CycleReport(ran=False, reason=why)",
    ),
)


def explanation_holds(entry: Explains, repo: Path | None = None) -> bool:
    """Whether an explanation's own evidence is still true on this tree."""
    base = repo or REPO
    path = base / entry.proof_file
    if not path.exists():
        return False
    try:
        return entry.proof_text in path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


def unexplained(rows: list[Row], repo: Path | None = None) -> list[Row]:
    """Flagged rows nobody has inspected, plus explained rows whose evidence is stale."""
    known = {entry.capability for entry in EXPLAINED if explanation_holds(entry, repo)}
    return [row for row in rows if row.uncalled and row.capability not in known]


def stale_explanations(repo: Path | None = None) -> list[Explains]:
    """Explanations whose proof is gone. Each one must be re-inspected, not believed."""
    return [entry for entry in EXPLAINED if not explanation_holds(entry, repo)]


def assert_sweep_works(repo: Path | None = None) -> int:
    """Prove the sweep can find something before believing anything it says.

    Returns the control's file count so a caller can log it. Raises `SweepBroken`
    rather than returning a falsy value, because the failure this guards against
    is precisely a result that looks like a clean answer.
    """
    base = repo or REPO
    found = _files_naming(CONTROL_SYMBOL, exclude_tests=True, repo=base)
    if len(found) < CONTROL_MIN_FILES:
        raise SweepBroken(
            f"the control symbol {CONTROL_SYMBOL!r} was found in {len(found)} production files "
            f"(expected at least {CONTROL_MIN_FILES}); the sweep is not reading the repository, "
            "so every other result would be meaningless"
        )
    return len(found)


#: Decorator prefixes that hand a function to a router / ASGI app, which then
#: calls it by the decorated route. A handler wired this way has exactly one
#: NAME-token occurrence — the `def` — because the router invokes it by the
#: path in the decorator, never by the function name. This pattern is the live
#: call path for route handlers and is invisible to a text search.
_ROUTE_DECORATOR = re.compile(r"@\w+(?:\.\w+)*\.(?:get|post|put|patch|delete|head|options|route)\s*\(")


def _is_decorated_route_handler(file: str, symbol: str) -> bool:
    """Is `symbol` defined as a function decorated by a router/app route decorator?

    The router framework calls the handler on a matching request; the call is
    real even though the function name appears only once as a NAME token (the
    `def` line). Scans the lines immediately preceding the definition for a
    `@...router.<method>(...)` / `@...app.<method>(...)` decorator.
    """
    try:
        lines = Path(file).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return False
    for i, line in enumerate(lines):
        # Match the `def`/`async def` line naming the symbol.
        if not re.search(rf"^\s*(?:async\s+)?def\s+{re.escape(symbol)}\b", line):
            continue
        # Walk backward over blank lines and decorator lines.
        j = i - 1
        while j >= 0:
            candidate = lines[j].strip()
            if not candidate:
                j -= 1
                continue
            if candidate.startswith("@"):
                if _ROUTE_DECORATOR.search(candidate):
                    return True
                j -= 1
                continue
            break
        break
    return False


def _symbol_used_in_own_module(evidence: str, symbol: str, *, repo: Path) -> bool:
    """Is `symbol` referenced as code (not just defined) inside its own file?

    The screen counts FILES, so a symbol that is defined and called *within the
    same file* shows `production_files == 1` and is flagged — even though the
    call is real. The patterns the cross-file text search cannot see are exactly
    the live ones this repository relies on:

    * a route handler handed to a router by its `@router.post(...)` decorator,
      which calls the handler by name on a matching request;
    * a helper called from another function in the same module;
    * a class constructed at return points inside the function that defines it,
      or served by a factory in the same module;
    * a class used as a return-type annotation or constructor argument in its
      own module.

    Reading the definition file as code (NAME tokens / outside comments) and
    counting occurrences catches most of these: a definition is one token, and
    any second token is a real reference to the symbol as code. A route handler
    wired by a decorator is the exception — its only NAME token is the `def`,
    because the router invokes it by the decorated path — and that case is
    caught separately by `_is_decorated_route_handler`.
    """
    located = _module_locator(evidence)
    if located is None:
        return False
    kind, module = located
    file = module.replace(".", "/") + ".py" if kind == "python" else module
    if _symbol_use_count_in_file(file, symbol) >= 2:
        return True
    return file.endswith(".py") and _is_decorated_route_handler(file, symbol)


def sweep(repo: Path | None = None, *, ids: Iterable[str] | None = None) -> list[Row]:
    """Every live or staged capability whose evidence names a symbol, with caller counts.

    *ids*, when given, screens only those capability ids. Each row costs several
    ripgrep passes over the whole repository and the registry has ~160 screenable
    rows: the full sweep took 122-174 s on 2026-12-06 before rows were screened
    concurrently and each file tokenized once, and 40-47 s after (cold, this
    sandbox, 3.11 and 3.12). A caller that asks about three rows must still not
    pay for all of them. A row is screened by exactly the same code either way,
    and the control check still runs first.
    """
    base = repo or REPO
    assert_sweep_works(base)

    from ai.hub.capabilities import REGISTRY, ROLLUP_IDS

    wanted = None if ids is None else set(ids)
    screened: list[tuple[Any, str]] = []
    for cap in REGISTRY:
        if wanted is not None and cap.id not in wanted:
            continue
        if cap.state not in {"live", "staged"} or ":" not in (cap.evidence or ""):
            continue
        # A derived roll-up has no caller of its id BY DESIGN — `layer_state()`
        # computes it from the rows beneath. Screening it produced four
        # permanent false positives, and a screen that is always wrong about
        # the same four rows teaches its readers to skim the rest.
        if cap.id in ROLLUP_IDS:
            continue
        symbol = cap.evidence.split(":")[-1]
        if not symbol or not symbol[0].isalpha():
            continue
        screened.append((cap, symbol))

    def _screen(item: tuple[Any, str]) -> Row:
        cap, symbol = item
        return Row(
            capability=cap.id,
            section=cap.section,
            symbol=symbol,
            production_files=len(_files_naming(symbol, exclude_tests=True, repo=base)),
            any_files=len(_files_naming(symbol, exclude_tests=False, repo=base)),
            module_reached=_module_is_reached(cap.evidence, repo=base),
            called_in_own_module=_symbol_used_in_own_module(cap.evidence, symbol, repo=base),
        )

    # Rows are independent and most of each row's time is spent waiting on a
    # ripgrep subprocess, so they are screened concurrently. `map` keeps the
    # registry's order, and an exception in any row is re-raised here.
    with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 1)) as pool:
        return list(pool.map(_screen, screened))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Capability caller screen (Group 3 Ch 13).")
    parser.add_argument(
        "--check",
        action="store_true",
        help=(
            "non-zero when a flagged row has no recorded inspection, or when a recorded one "
            "has gone stale. Reads no verdicts from the screen itself."
        ),
    )
    args = parser.parse_args(argv)

    try:
        control = assert_sweep_works()
    except SweepBroken as exc:
        print(f"SWEEP BROKEN: {exc}")
        return 2

    rows = sweep()
    flagged = [r for r in rows if r.uncalled]
    unreached = [r for r in flagged if r.priority == "unreached"]
    symbol_only = [r for r in flagged if r.priority == "symbol-only"]

    print(f"control: {CONTROL_SYMBOL} found in {control} production files — sweep is reading the repo")
    print(f"screened: {len(rows)} live/staged rows with a symbol locator (derived roll-ups excluded)")
    print(f"flagged:  {len(flagged)} with no production caller beyond their own definition")
    print(f"          {len(unreached)} unreached · {len(symbol_only)} symbol-only\n")

    def _show(title: str, group: list[Row], note: str) -> None:
        if not group:
            return
        print(f"{title}  ({len(group)})")
        print(f"  {note}")
        for r in sorted(group, key=lambda r: (r.production_files, r.section)):
            print(f"  §{r.section:<4} {r.capability:<38} {r.symbol:<28} prod={r.production_files} any={r.any_files}")
        print()

    _show(
        "UNREACHED",
        unreached,
        "nothing names the symbol AND nothing imports its module — inspect these first",
    )
    _show(
        "SYMBOL-ONLY",
        symbol_only,
        "the module IS imported in production; often a default argument, a factory or an "
        "import chain,\n  but sometimes the module is imported for a different export and this "
        "symbol really is dead",
    )

    inspected = [r for r in flagged if r.capability in {e.capability for e in EXPLAINED}]
    if inspected:
        print(f"INSPECTED  ({len(inspected)})  — read above; the screen still counts them")
        for r in sorted(inspected, key=lambda r: r.capability):
            entry = next(e for e in EXPLAINED if e.capability == r.capability)
            print(f"  §{r.section:<4} {r.capability:<38} {entry.why}")
        print()

    stale = stale_explanations()
    for entry in stale:
        print(f"STALE EXPLANATION: {entry.capability} — its proof is gone from {entry.proof_file}; inspect it again")
    if stale:
        print()

    needs_inspection = unexplained(rows)
    if flagged:
        print("This is a SCREEN, not a verdict. Symbol matching misses aliases and dynamic")
        print("lookup, so each row is one to inspect rather than one to demote — including")
        print("the symbol-only ones, which are lower priority and not dismissed.")
        print(
            f"{len(flagged)} flagged · {len(inspected) - len(stale)} inspected · {len(needs_inspection)} needing inspection"
        )

    if args.check and (stale or needs_inspection):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
