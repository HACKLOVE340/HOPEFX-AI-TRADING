# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The route-truthfulness sweep, kept closed.

`scripts/audit_route_truthfulness.py` reads every route handler under `api/` and looks for five
shapes in which the answer a caller acts on is not connected to what happened:

    LIE-SWALLOW   an `except Exception` that returns a payload that does not say it failed
    LIE-GUARD     a `hasattr`/`callable` guard that skips the action, then reports success anyway
    LIE-ZERO      a missing record answered with `0` / `0.0` — "not measured" rendered as "measured
                  at nothing"
    LIE-DISCARD   a durable write whose verdict is dropped on a route that then reports the change
    (and the fire-and-forget allowlist, for writes deliberately not waited on)

It found 61 sites on 2026-11-19. Every one is now either repaired or listed in `ALREADY_HONEST`
with the reason it is not a defect — and this test is what keeps the number at zero.

Two directions are asserted, which is the part that makes an allowlist worth having:

* a finding not covered by an exemption fails the run, so a new lying route cannot be merged;
* an exemption whose handler no longer trips the classifier **also fails**, so the list cannot
  accumulate stale excuses for code that has since moved on. An allowlist that never shrinks is a
  lint suppression with a paragraph attached.

The sweep runs in-process over the syntax tree. It is not a subprocess: `--write` exists for a
human report, and a test that shelled out would silently pass if the script's CLI changed.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

REPO = Path(__file__).resolve().parents[2]


def _load_audit():
    spec = importlib.util.spec_from_file_location("_route_audit", REPO / "scripts" / "audit_route_truthfulness.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    # Registered before exec, because the audit module declares a `@dataclass` and
    # `dataclasses._is_type` resolves the class's `__module__` through `sys.modules` — unregistered,
    # that is an `AttributeError: 'NoneType' object has no attribute '__dict__'` from inside the
    # standard library, with nothing pointing at the reason.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def audit():
    return _load_audit()


@pytest.fixture(scope="module")
def sweep(audit):
    paths = sorted((REPO / "api").rglob("*.py"))
    findings, exempt = audit.scan(paths)
    return findings, exempt, paths


def test_no_route_under_api_reports_an_outcome_it_did_not_verify(sweep):
    """The ratchet: zero unexplained findings across every module in `api/`.

    The failure message names file, line, handler and the snippet, because a finding a developer
    cannot locate is a finding they will exempt instead of fix — which is how these lists grow.
    """
    findings, _exempt, paths = sweep
    if findings:
        detail = "\n".join(
            f"  {f.kind}  {f.module}::{f.handler}:{f.line}  {f.path}\n      {f.snippet}\n      → {f.note}"
            for f in findings
        )
        pytest.fail(
            f"{len(findings)} route handlers report an outcome they did not verify, across "
            f"{len(paths)} modules.\n\n{detail}\n\n"
            "Either refuse in the handler (see `api/error_details.py::unavailable_read` for reads and "
            "`api/db_store.py::db_set_or_refuse` for writes), or add the handler to ALREADY_HONEST in "
            "scripts/audit_route_truthfulness.py with the reason it is not a defect."
        )


def test_every_exemption_still_describes_a_handler_that_exists(audit, sweep):
    """A named exemption with no matching handler is a lie about the sweep.

    Checked against the module and function names rather than against the classifier output, so
    renaming a route away cannot leave its excuse behind as a permanent fixture of the list.
    """
    known: dict[str, set[str]] = {}
    for path in sorted((REPO / "api").rglob("*.py")):
        module = path.relative_to(REPO).with_suffix("").as_posix().replace("/", ".")
        try:
            tree = ast.parse(path.read_text())
        except SyntaxError:  # pragma: no cover - the repository would not import otherwise
            continue
        names = {
            n.name
            for n in ast.walk(tree)
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        known[module] = names

    for key in audit.ALREADY_HONEST:
        module, _, handler = key.partition("::")
        assert module in known, f"{key}: {module} is not a module under api/ any more — delete the exemption"
        assert handler in known[module], (
            f"{key}: {module} has no handler named {handler!r}; the exemption is describing code "
            "that no longer exists. Delete it rather than leaving the sweep claiming to have read it."
        )


def test_exemptions_are_only_granted_where_the_classifier_actually_fires(audit, sweep):
    """The other half of the ratchet: an exemption that is no longer needed must be removed.

    Measured by re-running the checks with the exemption map emptied — a cheap in-process replay
    rather than a second scan of the tree, and the only way to know whether a listed handler is
    excusing a real finding or a finding that nobody produces any more.
    """
    original = dict(audit.ALREADY_HONEST)
    try:
        audit.ALREADY_HONEST.clear()
        paths = sorted((REPO / "api").rglob("*.py"))
        findings, _ = audit.scan(paths)
        tripped = {f"{f.module}::{f.handler}" for f in findings}
    finally:
        audit.ALREADY_HONEST.update(original)

    stale = sorted(set(original) - tripped)
    assert not stale, (
        f"{len(stale)} exemption(s) no longer describe a finding the sweep produces: {stale}. "
        "The handler was repaired or the classifier moved; delete the entry so the list keeps "
        "counting real exceptions rather than history."
    )


def test_the_sweep_is_runnable_as_a_gate_and_reports_its_own_reach(audit, sweep):
    """The tool must say how much it looked at, or "0 findings" is not evidence.

    A sweep that silently matched no files would return the same zero as a clean platform, which
    is the failure mode this repository keeps hitting: a check that passes because it never ran.
    """
    findings, exempt, paths = sweep
    assert len(paths) > 100, f"the sweep only saw {len(paths)} modules — the root is wrong"
    assert len(exempt) <= len(paths), "more exemptions than files is not a sweep, it is an excuse"
    assert not findings
    # The five classes have to be real checks, not decorative strings: each is exercised below on a
    # snippet that must be caught, so a classifier that silently stopped matching shows up here.
    caught = 0
    for snippet, kind in _SEEDS:
        tree = ast.parse(snippet)
        fn = next(n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)))
        checker = {
            "LIE-SWALLOW": audit.check_swallow,
            "LIE-GUARD": audit.check_guard,
            "LIE-ZERO": audit.check_zero_fill,
            "LIE-DISCARD": audit.check_discarded_write,
        }[kind]
        if checker("seed", fn):
            caught += 1
    assert caught == len(_SEEDS), f"the sweep only caught {caught}/{len(_SEEDS)} of its own seeds"


#: One snippet per class, each a minimal version of a real finding from the 2026-11-19 sweep. They
#: are `@router`-decorated because the classifier starts from a route decorator — a seed without one
#: would test the checker's walk, not its judgement about routes.
_SEEDS: list[tuple[str, str]] = [
    (
        '''
@router.get("/x")
async def h(user=Depends(get_current_user)):
    try:
        return await store.read()
    except Exception:
        return {"items": [], "total": 0}
''',
        "LIE-SWALLOW",
    ),
    (
        '''
@router.post("/y")
async def h(body, user=Depends(get_admin)):
    if hasattr(engine, "apply"):
        engine.apply(body)
    return {"ok": True}
''',
        "LIE-GUARD",
    ),
    (
        '''
@router.get("/z")
async def h(trader_id, user=Depends(get_current_user)):
    profile = lookup(trader_id)
    if not profile:
        return {"trader_id": trader_id, "total_return_pct": 0.0, "win_rate": 0.0}
    return {"trader_id": trader_id, "total_return_pct": profile.ret}
''',
        "LIE-ZERO",
    ),
    (
        '''
@router.delete("/w")
async def h(item_id, user=Depends(get_current_user)):
    db_set(key, updated)
    return {"cancelled": True}
''',
        "LIE-DISCARD",
    ),
]


def test_the_committed_artifact_is_the_sweep_that_just_ran(sweep):
    """`docs/assurance/ROUTE_TRUTHFULNESS.md` and the correction register read the artifact, not the
    code — so a stale one has to fail here, where the sweep is running anyway and costs nothing.

    The weak-test register got the same rule after its artifact was caught describing 27 exemptions
    while the code held 32. That is the general shape of the bug: the document stays plausible, the
    generator is not re-run, and the disagreement is only discovered by somebody who already knows
    the answer. Checking in both directions matters — an artifact with *more* findings than the tree
    is as wrong as one with fewer, because the first is how a fixed defect keeps being reported.
    """
    rel = REPO / "artifacts" / "route_truthfulness_sweep.json"
    if not rel.exists():
        pytest.skip("the artifact is written by --write, and a fresh clone legitimately has none")
    recorded = json.loads(rel.read_text(encoding="utf-8"))
    findings, exempt, _paths = sweep
    live_findings = {(f.kind, f.module, f.handler, f.line) for f in findings}
    stored_findings = {(f.get("kind"), f.get("module"), f.get("handler"), f.get("line")) for f in recorded.get("findings", [])}
    assert stored_findings == live_findings, (
        f"the artifact reports {len(stored_findings)} finding(s), the tree yields {len(live_findings)} — "
        "regenerate with `scripts/audit_route_truthfulness.py --write artifacts/route_truthfulness_sweep.json`"
    )
    assert sorted(recorded.get("exempt", [])) == sorted(exempt), (
        f"the artifact exempts {len(recorded.get('exempt', []))} handler(s), the code exempts {len(exempt)} — "
        "ALREADY_HONEST moved and the register did not"
    )


def test_the_refusals_have_one_vocabulary():
    """`unavailable_read` is the whole platform's answer for "I could not look".

    Pinned at the helper rather than at each route because the finding is the *shape*: a caller must
    be able to tell an unmeasured read from an empty one from any endpoint in the repo, and that
    only holds if every refusal carries the same three keys the alert and whitelabel readers use.
    """
    from api.error_details import unavailable_read

    exc = unavailable_read("the audit log", RuntimeError("db down"), control="get_audit_log")
    assert getattr(exc, "status_code", None) == 503, "a read whose source did not answer is unavailable, not an error"
    detail = exc.detail
    assert detail["availability"] == "unavailable"
    assert detail["measurement_status"] == "unmeasured"
    assert "audit_log" in detail["error"]
    assert detail["control"] == "get_audit_log"
    assert "not a claim that it is empty" in detail["note"]
    assert "RuntimeError" in detail["unavailable_reason"], "the class name is what a frontend branches on"
    assert "db down" not in str(detail), "the exception's message must not reach the wire (see safe_error)"
