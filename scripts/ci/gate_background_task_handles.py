#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Gate: an asyncio task that nobody references is a task that may never run.

## The rule

`asyncio.create_task(coro())` / `asyncio.ensure_future(coro())` used as a **statement** —
its return value neither assigned, awaited, returned, nor passed on — is a defect. The
loop keeps only weak references to Tasks, so CPython's own docs require the creator to
"keep a strong reference to the task"; without one the task can be garbage collected
mid-execution, and because nothing ever awaits it, no exception is ever retrieved either.
The scheduled work simply does not happen, quietly.

That is not hypothetical here. 2026-11-17 measured **19 discarded handles in
`api/`, `core/`, `execution/`, `risk/`, `finance/` alone** — among them the write-ahead
journal of an order intent, the coroutine that closes a position on a stop-loss breach,
and the Telegram alert a tripped circuit breaker sends. Repaired with
`core/task_handles.spawn()`, which holds the reference and logs a failure at ERROR;
the repo-wide count went to **0 of 272** scheduling calls.

## Why a gate rather than a review note

`RUF006` ("store a reference to a call result") is exactly this rule, and it is
**explicitly ignored in `ruff.toml`** — so the linter that could have caught every one of
these was configured not to. Re-enabling it repo-wide is a 272-site conversation for
another day; a gate that holds the repaired state at zero costs nothing to keep and
fires on the next one.

## Why the parse is AST and the receiver is checked

Two ways this gate could be made to lie, both avoided deliberately:

* A text scan matches prose and comments — the register's own finding
  `FRONTEND-EAGER-PAYLOAD-INFLATED` records a gate that was fooled by a `/*` inside a
  sentence. So: parse, and only statement positions count.
* `create_task` is not an asyncio monopoly. `ai/jobs/durable.py` calls
  `self._store.create_task(tid, spec)` — a persistence method with this name. Filtering
  on the receiver (`loop`, `asyncio`, `get_running_loop()`) and on a single positional
  argument is what distinguishes the two; without it the gate reports a false defect in
  honest code, which is how gates get disabled.

Exit codes: 0 clean · 1 a discarded handle found (named with file:line) · 2 UNMEASURED
(nothing scanned, or too many files failed to parse) — absence of evidence is reported as
absence of evidence, per rule 2.
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

#: Directories that are not application code and must not fail a build.
EXCLUDED_DIRS = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "node_modules",
        "frontend",
        "static",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "build",
        "dist",
        "htmlcov",
        "coverage",
        "site-packages",
        ".claude",
    }
)

#: A file whose parse fails is not evidence of cleanliness. One or two are tolerated
#: (generated or vendored files); past this share of the tree the scan reports UNMEASURED
#: instead of PASS, because "everything we could read was fine" is not the claim made.
MAX_UNPARSEABLE_RATIO = 0.02

#: Names a `.create_task(...)` call may hang off of and still be an asyncio call.
_LOOP_NAMES = frozenset({"loop", "_loop", "asyncio", "_asyncio", "aio", "event_loop"})

#: Sites reported but not failed over, with the reason. The ledger is empty, and it
#: stays a mechanism rather than a deletion because the honest alternative — no exemption
#: path at all — means the next time a site cannot be fixed on this branch, someone edits
#: the gate's *rule* instead of writing one line here.
#:
#: The one entry this ledger ever held was `notifications/email_triggers.py`, whose send
#: path could not import `core` under `package_register.toml`'s edge list. Owner decision
#: 2026-11-17 (§A27) granted that edge instead of leaving the exemption, and the entry was
#: deleted in the same change — which is what `partition`'s staleness rule is for: had the
#: site been fixed and this line left behind, the gate would have FAILed on "matches
#: nothing".
ALLOWED_DISCARDED: dict[str, str] = {}


def partition(result: Scan) -> tuple[list[str], list[str], list[str]]:
    """Return (blocking, allowed, stale_allowlist) for a scan.

    One implementation on purpose: the gate, its tests and the correction register's
    probe all answer from here, so an exemption can never mean one thing to the CI job
    and another to the document.
    """
    path_of = lambda hit: hit.rsplit(":", 1)[0]  # noqa: E731 - one expression, no reuse
    allowed = [h for h in result.discarded if path_of(h) in ALLOWED_DISCARDED]
    blocking = [h for h in result.discarded if path_of(h) not in ALLOWED_DISCARDED]
    seen = {path_of(h) for h in result.discarded}
    # `not present` is not the same as `no longer defective`: `--root` exists so the gate
    # can run on a fixture or a sparse checkout, and a ledger entry for a file that
    # simply is not in the scanned tree must not fail it. The staleness rule is about a
    # file the scan read and found clean.
    stale = sorted(name for name in set(ALLOWED_DISCARDED) if (result.root / name).is_file())
    stale = [name for name in stale if name not in seen]
    return blocking, allowed, stale


@dataclass
class Scan:
    #: The tree the numbers came from, so the exemption ledger can tell "clean" from
    #: "not present" when `--root` points somewhere partial.
    root: Path = REPO
    files_scanned: int = 0
    files_unparseable: list[str] = field(default_factory=list)
    task_calls: int = 0
    discarded: list[str] = field(default_factory=list)

    @property
    def files_seen(self) -> int:
        return self.files_scanned + len(self.files_unparseable)

    @property
    def no_files(self) -> bool:
        """Nothing matched at all — a moved tree, not a clean one."""
        return self.files_seen == 0

    @property
    def blind(self) -> bool:
        """Too much of the tree could not be parsed for a PASS to mean anything."""
        if not self.files_seen:
            return True
        return len(self.files_unparseable) / self.files_seen > MAX_UNPARSEABLE_RATIO


def _is_asyncio_task_call(node: ast.AST) -> bool:
    """True for `loop.create_task(coro)` / `asyncio.ensure_future(coro)`, false otherwise."""
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
        return False
    if node.func.attr not in {"create_task", "ensure_future"}:
        return False
    # asyncio's two spellings take exactly one positional coroutine. Anything with more
    # arguments is a method of ours that happens to share the name — `self._store
    # .create_task(tid, spec)` in ai/jobs/durable.py is the real example.
    if len(node.args) != 1:
        return False
    if any(k.arg not in {"name", "context"} for k in node.keywords):
        return False
    recv = node.func.value
    if isinstance(recv, ast.Name):
        return recv.id.lower() in _LOOP_NAMES
    if isinstance(recv, ast.Attribute):
        # `self.loop.create_task(...)`, `asyncio.get_event_loop().create_task(...)`.
        # The `get_*_loop` spellings are matched by method name because that is how the
        # one-in-a-thousand site that needed it here was written.
        return recv.attr in {"get_running_loop", "get_event_loop"} or recv.attr.lower() in _LOOP_NAMES
    if isinstance(recv, ast.Call):
        # `asyncio.get_event_loop().create_task(...)` with no attribute in between
        return isinstance(recv.func, ast.Attribute) and recv.func.attr in {"get_running_loop", "get_event_loop"}
    return False


def scan(root: Path) -> Scan:
    """Walk every importable .py file under *root* and report discarded task handles."""
    result = Scan(root=root)
    for path in sorted(root.rglob("*.py")):
        rel = path.relative_to(root)
        if any(part in EXCLUDED_DIRS or (part.startswith(".") and part != ".") for part in rel.parts[:-1]):
            continue
        try:
            source = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            result.files_unparseable.append(str(rel))
            continue
        try:
            tree = ast.parse(source)
        except SyntaxError:
            result.files_unparseable.append(str(rel))
            continue
        result.files_scanned += 1
        for stmt in ast.walk(tree):
            if isinstance(stmt, ast.Call) and _is_asyncio_task_call(stmt):
                result.task_calls += 1
            # A task handle is discarded iff the call *is* the statement (or is merely
            # awaited, which still drops the reference but is a different, rarer shape).
            if isinstance(stmt, ast.Expr):
                value = stmt.value
                if isinstance(value, ast.Await):
                    value = value.value
                if _is_asyncio_task_call(value):
                    result.discarded.append(f"{rel}:{stmt.lineno}")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--root",
        type=Path,
        default=REPO,
        help="tree to scan (default: this repository). Exists so the gate can be run "
        "against a fixture with a discarded handle injected into it — which is how its "
        "ability to fail is demonstrated instead of asserted.",
    )
    parser.add_argument("--json", action="store_true", help="emit the scan as JSON")
    args = parser.parse_args(argv)

    result = scan(Path(args.root))
    blocking, allowed, stale = partition(result)

    verdict, reason = "PASS", "every asyncio task created is referenced"
    if result.no_files:
        verdict, reason = "UNMEASURED", f"no Python files found under {args.root}"
    elif result.blind:
        verdict, reason = (
            "UNMEASURED",
            f"{len(result.files_unparseable)} of {result.files_seen} files failed to parse; "
            "a scan that cannot read the tree is not a clean tree",
        )
    elif stale:
        # An exemption whose defect is gone is a live hole in the check that nobody has
        # to notice, so a fixed site must cost someone five seconds.
        verdict = "FAIL"
        reason = (
            f"{len(stale)} allowlist entr{'y' if len(stale) == 1 else 'ies'} match nothing "
            f"({', '.join(stale)}) — delete them from ALLOWED_DISCARDED"
        )
    elif blocking:
        verdict = "FAIL"
        reason = f"{len(blocking)} discarded task handle(s)"

    if args.json:
        # One document on stdout, verdict included: a second line printed beside the
        # payload made `--json | jq` fail, which is how a machine-readable mode becomes
        # a human-only mode.
        print(
            json.dumps(
                {
                    **asdict(result),
                    # `Scan.root` is a Path and `asdict` copies it verbatim; json
                    # refuses the object outright. A field that is absent is better than
                    # a traceback from the reporting tool.
                    "root": str(result.root),
                    "verdict": verdict,
                    "reason": reason,
                    "blocking": blocking,
                    "allowed": allowed,
                    "stale_allowlist": stale,
                },
                indent=2,
            )
        )
    else:
        print(
            f"[gate-background-task-handles] scanned {result.files_scanned} files · "
            f"{result.task_calls} task-scheduling calls · {len(blocking)} discarded"
            + (f" · {len(allowed)} allowed and reported" if allowed else "")
        )
        if verdict == "FAIL" and blocking:
            for hit in blocking:
                print(
                    f"  ✗ {hit}: an asyncio task created and not stored — schedule it with "
                    "core.task_handles.spawn(), which keeps the reference and logs failures",
                    file=sys.stderr,
                )
        for hit in allowed:
            print(
                f"[gate-background-task-handles] ALLOWED {hit} — {ALLOWED_DISCARDED[hit.rsplit(':', 1)[0]]}"
            )
        if verdict != "PASS":
            print(f"\n[gate-background-task-handles] {verdict} — {reason}", file=sys.stderr)
        else:
            print(f"[gate-background-task-handles] {verdict} — {reason}")

    if verdict == "FAIL":
        return 1
    return 2 if verdict == "UNMEASURED" else 0


if __name__ == "__main__":
    sys.exit(main())
