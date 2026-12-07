# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
Every caller of the superadmin store helpers handles the reason it returns (F-50, phase 3).

`api/superadmin/_store.py` answers with the reading **and** the reason:

    read_json_list(key, what=...)  -> (entries, unavailable_reason)
    read_text_value(key, what=...) -> (value, unavailable_reason)
    write_json_list(key, items, ...) -> unavailable_reason

Six loaders and five savers in this package used to acquire the store themselves, so
`audit-2026-10/probe_redis_substitute_readers.py` counted them as call sites and judged each one. They now
go through this module — and that is exactly how a census goes blind where it just acted: the probe counts
acquisitions of the client (`get_sync_redis`, `get_sync_redis_client`, `sync_store`), the loaders no
longer make one, and the probe's own docstring records the same failure mode from the writer half ("the
first run after the writer repairs reported 89 call sites instead of 109"). The decision point is visible
to the census; a *caller that drops the reason* is not.

So it is checked here, from the syntax tree: every call of a reader or writer — directly, or through a
module-local `_load_*`/`_save_*` wrapper — must either pass the reason straight on (a wrapper) or use it
(a guard that refuses, or one of the merge/refusal helpers). Anything else is a site that will answer as
if the store had been read, which is the defect F-50 is about.

`test_the_scan_is_live_before_it_asserts_anything` keeps this from agreeing with a scan that found
nothing, and `test_every_wrapper_hands_the_reason_on` keeps the wrapper allowance from covering a loader
that quietly drops it.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

SUPERADMIN_DIR = Path(__file__).resolve().parents[2] / "api" / "superadmin"

#: Calls that answer with a reason the caller has to carry.
READERS = ("read_json_list", "read_text_value")

#: Calls that answer with a reason (`None` when the write landed) the caller has to turn into a refusal.
WRITERS = ("write_json_list",)

#: Helpers that consume a reason: the merge fields, the body refusal and the HTTP refusal.
REASON_CONSUMERS = ("availability_fields", "store_read_note", "store_unavailable", "store_unreadable")


def _target(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"))


def _files() -> list[Path]:
    return [p for p in sorted(SUPERADMIN_DIR.glob("*.py")) if p.name != "_store.py"]


def _call_name(node: ast.Call) -> str | None:
    """The plain name being called, unwrapping `await`."""
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    return None


def _unwrap(node: ast.AST) -> ast.AST:
    while isinstance(node, ast.Await):
        node = node.value
    return node


def _wrapper_calls(tree: ast.Module) -> list[tuple[ast.FunctionDef | ast.AsyncFunctionDef, ast.Call, str]]:
    """Every module-local pass-through wrapper: `(function, the call it returns, kind)`.

    A wrapper is a function whose whole body is `return <helper>(...)` (docstring aside) — which is
    `_load_reports()` and its siblings, exactly as written. Deliberately narrow: a function that does
    anything else with the tuple has to handle the reason like any other caller, so loosening a wrapper
    into logic cannot smuggle the reason past this check.
    """
    found: list[tuple[ast.FunctionDef | ast.AsyncFunctionDef, ast.Call, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        body = [s for s in node.body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
        if len(body) != 1 or not isinstance(body[0], ast.Return) or body[0].value is None:
            continue
        value = _unwrap(body[0].value)
        if not isinstance(value, ast.Call):
            continue
        name = _call_name(value)
        if name in READERS:
            found.append((node, value, "reader"))
        elif name in WRITERS:
            found.append((node, value, "writer"))
    return found


def _names_in(node: ast.AST | None) -> set[str]:
    if node is None:
        return set()
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}


def _argument_names(node: ast.Call) -> set[str]:
    names: set[str] = set()
    for arg in list(node.args) + [kw.value for kw in node.keywords]:
        names |= _names_in(arg)
    return names


def _reason_is_handled(func: ast.FunctionDef | ast.AsyncFunctionDef, reason: str) -> bool:
    """Whether `reason` decides something inside `func`.

    Three shapes, all of them in use and all of them visible to a reader: a guard (`if reason: refuse`), a
    return that carries it (the merge fields `**store_read_note(reason)`), or a helper call that consumes
    it (`store_unavailable(..., detail=reason)`, `availability_fields(reason, ...)`).
    """
    for node in ast.walk(func):
        if isinstance(node, (ast.If, ast.While, ast.IfExp)) and reason in _names_in(node.test):
            return True
        if isinstance(node, ast.Return) and reason in _names_in(node.value):
            return True
        if isinstance(node, ast.Raise) and reason in _names_in(node.exc):
            return True
        if isinstance(node, ast.Call) and _call_name(node) in REASON_CONSUMERS and reason in _argument_names(node):
            return True
    return False


def _reason_name(statement: ast.stmt | None, call: ast.Call, kind: str) -> str | None:
    """The name that holds the **reason**, for the call bound by `statement`.

    Which name that is, is the contract, not a guess: a reader answers `(value, reason)`, so the reason is
    the *second* element of the unpack and the first is the reading; a writer answers the reason alone.
    Taking "any name this call was bound to" would accept a route that keeps returning `reports` — the
    reading — and call it handling, which is the defect written down as if it were the repair.
    """
    if not isinstance(statement, (ast.Assign, ast.AnnAssign)):
        return None
    if _unwrap(statement.value) is not call:
        return None
    target = statement.targets[0] if isinstance(statement, ast.Assign) else statement.target
    if kind == "writer":
        return target.id if isinstance(target, ast.Name) else None
    if isinstance(target, ast.Tuple) and len(target.elts) >= 2 and isinstance(target.elts[1], ast.Name):
        return target.elts[1].id
    return None


def _find_enclosing(tree: ast.Module) -> dict[int, ast.FunctionDef | ast.AsyncFunctionDef]:
    """Map every node id to the innermost function that contains it."""
    enclosing: dict[int, ast.FunctionDef | ast.AsyncFunctionDef] = {}

    def walk(node: ast.AST, current: ast.FunctionDef | ast.AsyncFunctionDef | None) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                walk(child, child)
            else:
                if current is not None:
                    enclosing[id(child)] = current
                walk(child, current)

    walk(tree, None)
    return enclosing


def _statement_of(tree: ast.Module) -> dict[int, ast.stmt]:
    """Map every node id to the statement that contains it (the nearest ancestor statement)."""
    holders: dict[int, ast.stmt] = {}

    def walk(node: ast.AST, holder: ast.stmt | None) -> None:
        for child in ast.iter_child_nodes(node):
            new_holder = child if isinstance(child, ast.stmt) else holder
            holders[id(child)] = new_holder if new_holder is not None else child
            walk(child, new_holder)

    walk(tree, None)
    return holders


def _audit() -> tuple[list[str], list[str], int, set[str], set[str]]:
    """(readers that dropped the reason, writers that did, calls seen, reader wrappers, writer wrappers).

    The two lists are separate because the *kind* of the site decides which rule applies, and the kind is
    a property of the helper being called — not of its name: `_load_reports()` is a reader, and a check
    that filtered the sites by looking for `read_json_list` in the function name would have quietly
    skipped every call that went through a wrapper. That is exactly what the first draft of this file did,
    and the mutation test is what caught it.
    """
    dropped_readers: list[str] = []
    dropped_writers: list[str] = []
    seen = 0
    reader_wrappers: set[str] = set()
    writer_wrappers: set[str] = set()

    for path in _files():
        tree = _target(path)
        wrappers = _wrapper_calls(tree)
        wrapped_call_ids = {id(call) for _func, call, _kind in wrappers}
        reader_wrappers |= {func.name for func, _call, kind in wrappers if kind == "reader"}
        writer_wrappers |= {func.name for func, _call, kind in wrappers if kind == "writer"}
        writer_wrapper_names = {func.name for func, _call, kind in wrappers if kind == "writer"}
        helpers = set(READERS) | set(WRITERS) | {func.name for func, _call, _kind in wrappers}
        enclosing = _find_enclosing(tree)
        holders = _statement_of(tree)

        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            called = _call_name(node)
            if called not in helpers:
                continue
            seen += 1
            if id(node) in wrapped_call_ids:
                # The wrapper's own line: it hands the answer on, and its callers are audited as callers.
                continue
            func = enclosing.get(id(node))
            if func is None:
                continue

            statement = holders.get(id(node))
            kind = "writer" if called in WRITERS or called in writer_wrapper_names else "reader"
            reason = _reason_name(statement if isinstance(statement, ast.stmt) else None, node, kind)
            if reason is not None and _reason_is_handled(func, reason):
                continue
            site = f"{path.name}::{func.name}::{called}"
            (dropped_writers if kind == "writer" else dropped_readers).append(site)

    return dropped_readers, dropped_writers, seen, reader_wrappers, writer_wrappers


def test_the_scan_is_live_before_it_asserts_anything():
    """A scan that finds nothing agrees with every assertion in this file."""
    _dropped_readers, _dropped_writers, seen, reader_wrappers, writer_wrappers = _audit()

    assert seen >= 20, f"the scan found only {seen} store-helper calls — the pattern is wrong"
    assert len(reader_wrappers) >= 5, f"reader wrappers found: {sorted(reader_wrappers)}"
    assert len(writer_wrappers) >= 4, f"writer wrappers found: {sorted(writer_wrappers)}"


def test_every_caller_of_a_reader_handles_the_reason():
    dropped_readers, _dropped_writers, _seen, _rw, _ww = _audit()

    assert not dropped_readers, (
        "these call the store reader and then answer as if the store had been read — the reading and the "
        "reason have to travel together:\n  " + "\n  ".join(dropped_readers)
    )


def test_every_caller_of_a_writer_turns_a_reason_into_a_refusal():
    _dropped_readers, dropped_writers, _seen, _rw, _ww = _audit()

    assert not dropped_writers, (
        "these ignore the reason a store write returned, so a write that did not land is reported as one "
        "that did:\n  " + "\n  ".join(dropped_writers)
    )


#: The pass-through wrappers this file exists for, named explicitly.
#:
#: A scan that goes quiet because the thing it watched was renamed agrees with every assertion above, so
#: the eleven sites are pinned by name: losing one shows up here as a missing name rather than as a
#: smaller scan.
EXPECTED_WRAPPERS = frozenset(
    {
        ("compliance.py", "_load_aml_alerts"),
        ("compliance.py", "_save_aml_alerts"),
        ("compliance.py", "_load_sanctions"),
        ("compliance.py", "_save_sanctions"),
        ("gdpr.py", "_load_gdpr_requests"),
        ("gdpr.py", "_save_gdpr_requests"),
        ("reporting.py", "_load_reports"),
        ("reporting.py", "_save_reports"),
        ("whitelabel.py", "_load_tenants"),
        ("whitelabel.py", "_save_tenants"),
    }
)

#: `diagnostics.py::_load_remediation_log_from_redis` is the eleventh reader and deliberately NOT in the
#: set above: it unpacks the pair and re-returns it (`entries, reason = read_json_list(...)` then
#: `return entries, reason`) rather than handing the call straight on, so it is audited as an ordinary
#: caller — and it passes for the right reason, because its `return` carries the reason.


def test_every_wrapper_hands_the_reason_on():
    """The wrapper allowance is narrow, and it is pinned by name.

    A wrapper counts only as `return <helper>(...)`: anything else is audited as an ordinary caller, so a
    wrapper that grew logic cannot keep the allowance. This asserts which wrappers exist, so the checks
    above cannot go quiet by losing one.
    """
    found: set[tuple[str, str]] = set()
    for path in _files():
        for func, _call, _kind in _wrapper_calls(_target(path)):
            found.add((path.name, func.name))

    assert found >= EXPECTED_WRAPPERS, (
        "these store wrappers are no longer pass-through `return <helper>(...)` functions, so this file no "
        "longer accounts for their reason handling:\n  "
        + "\n  ".join(f"{name}" for name in sorted(EXPECTED_WRAPPERS - found))
    )


def test_the_census_is_wired_into_the_commit_path():
    """The F-50 census is a hook, not a script someone remembers to run."""
    import yaml

    repo = Path(__file__).resolve().parents[2]
    config = yaml.safe_load((repo / ".pre-commit-config.yaml").read_text(encoding="utf-8"))
    hooks = [hook for entry in config["repos"] for hook in entry.get("hooks", [])]
    wired = [hook for hook in hooks if "probe_redis_substitute_readers.py" in str(hook.get("entry", ""))]

    assert wired, "the F-50 reader census is wired into no pre-commit hook"
    hook = wired[0]
    assert "--check" in hook["entry"], hook["entry"]
    assert hook.get("pass_filenames") is False, "the census reads the whole tree, not the staged subset"
    assert "pre-commit" in (hook.get("stages") or []), hook.get("stages")
    files = hook.get("files", "")
    # The three things that can change an absent-store answer: a caller, the store factory, and the
    # census itself.
    for scope in ("api/", "cache/redis_client", "probe_redis_substitute_readers"):
        assert scope in files, f"a change under {scope} must run the census: {files}"


def test_the_census_refuses_a_fabricated_reading_and_passes_an_honest_one(tmp_path):
    """The refusal itself, driven — on a throwaway tree, so the repository is not the subject.

    A gate that has never been seen to refuse is a claim, and this one is the hook that a commit to
    `api/` runs. The probe is copied into the temporary tree, which is what it scans (`ROOT` is its own
    parent's parent), so the two sources below are the whole world it is asked about.
    """
    import shutil
    import subprocess
    import sys

    repo = Path(__file__).resolve().parents[2]
    probe = repo / "audit-2026-10" / "probe_redis_substitute_readers.py"
    census_dir = tmp_path / "audit-2026-10"
    census_dir.mkdir(parents=True)
    shutil.copyfile(probe, census_dir / probe.name)
    (tmp_path / "api").mkdir()

    def scan(source: str) -> subprocess.CompletedProcess:
        (tmp_path / "api" / "reader.py").write_text(source, encoding="utf-8")
        return subprocess.run(
            [sys.executable, str(census_dir / probe.name), "--check"],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )

    # The shape the six loaders had: an empty list out of a store that never answered.
    fabricated = scan(
        "from cache.redis_client import get_sync_redis_client\n"
        "\n"
        "\n"
        "def list_things() -> list:\n"
        "    rc = get_sync_redis_client()\n"
        "    if rc is None:\n"
        "        return []\n"
        "    return []\n"
    )
    assert fabricated.returncode == 1, fabricated.stdout
    assert "fabricates" in fabricated.stdout, fabricated.stdout

    honest = scan(
        "from cache.redis_client import get_sync_redis_client\n"
        "\n"
        "\n"
        "def list_things() -> dict:\n"
        "    rc = get_sync_redis_client()\n"
        "    if rc is None:\n"
        '        return {"things": [], "availability": "unavailable", "reason": "redis_unreachable"}\n'
        '    return {"things": [], "availability": "measured"}\n'
    )
    assert honest.returncode == 0, honest.stdout
