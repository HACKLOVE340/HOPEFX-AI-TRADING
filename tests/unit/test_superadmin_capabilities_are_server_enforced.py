# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
Every superadmin capability is gated server-side, and stays that way.

`docs/audit/AI_CORE_SPEC_INTAKE.md` §4 adopts this as an acceptance criterion
for both the AI Core page and hive chat:

> Every superadmin-only capability is enforced **server-side**, and there is a
> test that a `trader`-role token receives 403 from each such endpoint.

with the precedent for why it cannot be assumed: **F198** — route-level
assumptions failing in practice — and **F209**, two pages sharing a feature gate
while serving very different surfaces for two years.

The good news, verified here rather than asserted: all 220 endpoints under
`api/superadmin/` already carry a role dependency. This test exists so the
221st cannot be added without one. Role gating that lives only in the SPA is
not gating, and a single endpoint added in a hurry is all it takes.

Scanned with `ast`, not a regex: the dependency appears in a default argument
value, which a line-oriented pattern reads inconsistently, and the nuclear
controls reach it through a *wrapper* dependency rather than naming the base
one — a narrower check reported those seven as unguarded when they are in fact
the most strictly guarded endpoints in the package.
"""

from __future__ import annotations

import ast
import functools
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

SUPERADMIN_DIR = Path(__file__).resolve().parents[2] / "api" / "superadmin"

# Dependencies that establish superadmin identity, directly or by wrapping it.
# `require_superadmin_2fa` depends on `_require_superadmin` and additionally
# demands a TOTP-verified token — it is stricter, not looser.
GUARD_NAMES = (
    "_require_superadmin",
    "require_superadmin_2fa",
    "require_role",
    # trading_interventions.py's composed seam: every route depends on this
    # wrapper, which itself depends on require_superadmin_2fa — the session
    # level of the check lives in one place (see that module's docstring).
    "_require_intervention_authority",
)


def _is_route(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """Whether the function is a `@router.<method>` handler rather than a helper."""
    return any(
        isinstance(d, ast.Call)
        and isinstance(d.func, ast.Attribute)
        and isinstance(d.func.value, ast.Name)
        and d.func.value.id == "router"
        for d in node.decorator_list
    )


def _depends_on(node: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    """The names this signature installs through `Depends(...)`.

    The dependency is in a default value, so it is read from the AST rather than the source text; and it
    has to be `Depends(name)` specifically — a bare type annotation is not a guard.
    """
    installed: set[str] = set()
    for sub in ast.walk(node.args):
        if (
            isinstance(sub, ast.Call)
            and isinstance(sub.func, ast.Name)
            and sub.func.id == "Depends"
            and sub.args
            and isinstance(sub.args[0], ast.Name)
        ):
            installed.add(sub.args[0].id)
    return installed


@functools.cache
def _guards_in(filename: str) -> frozenset[str]:
    """The guard names that are real **in this file**, wrappers resolved transitively.

    A route that depends on a module-local wrapper is guarded exactly as strongly as the wrapper is, and
    the wrapper's own signature says so — but only the wrapper's *name* appears on the route. Matching
    names against a fixed list therefore reported `trading_interventions.py`'s five routes as unguarded
    when each one carries `_require_intervention_authority`, which depends on `require_superadmin_2fa`
    (a TOTP-verified token) and refuses self-approval besides. A security gate that cries wolf is worse
    than no gate: the next reader learns to skip the failure.

    Resolved, never assumed, and only through the seam a guard is actually installed on: a name joins the
    set when it *is* one of `GUARD_NAMES`, or when it is a non-route function that installs one of those
    names with `Depends`. Route handlers are excluded on purpose — a handler is not a guard, and letting
    handlers into the set would make the map say "guarded" about anything that depended on one.

    ``test_no_endpoint_is_itself_a_guard`` pins that exclusion, and
    ``test_the_wrapper_dependency_is_resolved_not_assumed`` pins the indirection.
    """
    tree = ast.parse((SUPERADMIN_DIR / filename).read_text(encoding="utf-8"))
    guards = set(GUARD_NAMES)
    grew = True
    while grew:
        grew = False
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if node.name in guards or _is_route(node):
                continue
            if _depends_on(node) & guards:
                guards.add(node.name)
                grew = True
    return frozenset(guards)


def _route_functions():
    """Yield (file, function node) for every @router.<method> handler."""
    for path in sorted(SUPERADMIN_DIR.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            decorated = any(
                isinstance(d, ast.Call)
                and isinstance(d.func, ast.Attribute)
                and isinstance(d.func.value, ast.Name)
                and d.func.value.id == "router"
                for d in node.decorator_list
            )
            if decorated:
                yield path.name, node


def test_the_scan_actually_finds_the_endpoints():
    """A scanner that matches nothing agrees with every assertion below. Assert
    the harness is live before asserting what it found."""
    found = list(_route_functions())
    assert len(found) > 150, f"the endpoint scan found only {len(found)} handlers — the pattern is wrong"


def test_every_superadmin_endpoint_requires_a_role():
    unguarded = []
    for filename, node in _route_functions():
        signature = ast.unparse(node.args)
        if not any(guard in signature for guard in _guards_in(filename)):
            unguarded.append(f"{filename}::{node.name}")

    assert not unguarded, (
        "superadmin endpoints with no server-side role dependency — a trader-role token reaches them:\n  "
        + "\n  ".join(unguarded)
    )


def test_the_wrapper_dependency_is_resolved_not_assumed():
    """Pin the indirection the map above exists for, in both directions.

    `trading_interventions.py`'s five routes name a wrapper, so the scan has to see the wrapper AND the
    guard underneath it. If the wrapper is ever rewritten to stop depending on the guard, the resolution
    must stop counting it — the set is derived from signatures, and this asserts that it is.
    """
    guards = _guards_in("trading_interventions.py")

    assert "_require_intervention_authority" in guards
    assert "require_superadmin_2fa" in guards, "the wrapper's own guard is no longer in the file"

    module = ast.parse((SUPERADMIN_DIR / "trading_interventions.py").read_text(encoding="utf-8"))
    wrapper = next(
        node
        for node in ast.walk(module)
        if isinstance(node, ast.FunctionDef) and node.name == "_require_intervention_authority"
    )
    assert "require_superadmin_2fa" in _depends_on(wrapper), "the wrapper installs no guard of its own"


def test_no_endpoint_is_itself_a_guard():
    """The closure must not inflate: a route handler is never a role guard.

    The first draft resolved wrappers with `any(guard in ast.unparse(node.args))`, which also matched the
    *handler* carrying `Depends(_require_intervention_authority)` — so every guarded endpoint joined the
    set. A later endpoint depending on one of those names would then have been reported guarded by a
    handler that only ever runs inside its own request.
    """
    inflated = [
        f"{filename}::{node.name}" for filename, node in _route_functions() if node.name in _guards_in(filename)
    ]

    assert not inflated, f"route handlers counted as guards: {inflated}"


def test_the_nuclear_controls_additionally_require_2fa():
    """Halt, resume, hedge and risk-override move money or stop the platform.
    A stolen access token without a TOTP-verified claim must not reach them."""
    nuclear = [node for filename, node in _route_functions() if filename == "nuclear_controls.py"]
    assert nuclear, "nuclear_controls.py exposes no endpoints — has it moved?"

    for node in nuclear:
        signature = ast.unparse(node.args)
        assert "require_superadmin_2fa" in signature, (
            f"nuclear_controls::{node.name} does not require a 2FA-verified superadmin token"
        )


def test_model_mutating_ml_endpoints_additionally_require_2fa():
    """rollback_model bypasses quality gates and deploy_model force-promotes a
    version into live trading — both mutate the model actually deciding
    trades. A stolen access token without a TOTP-verified claim must not
    reach them, the same as nuclear_controls."""
    targets = {"rollback_model", "deploy_model"}
    found = {
        node.name: node for filename, node in _route_functions() if filename == "ml_ai.py" and node.name in targets
    }
    assert found.keys() == targets, (
        f"expected to find {targets}, found {sorted(found)} — have they moved or been renamed?"
    )

    for name, node in found.items():
        signature = ast.unparse(node.args)
        assert "require_superadmin_2fa" in signature, f"ml_ai::{name} does not require a 2FA-verified superadmin token"


def test_the_guard_rejects_a_token_without_two_factor():
    """The dependency itself, not just its presence in a signature."""
    from fastapi import HTTPException

    from api.superadmin._shared import require_superadmin_2fa

    class _User:
        two_factor_verified = False
        sub = "root"
        role = "superadmin"

    with pytest.raises(HTTPException) as excinfo:
        require_superadmin_2fa(user=_User())
    assert excinfo.value.status_code == 403


def test_the_guard_accepts_a_two_factor_verified_superadmin():
    """A gate that refuses everything is indistinguishable from a working one
    until somebody tries to use it."""
    from api.superadmin._shared import require_superadmin_2fa

    class _User:
        two_factor_verified = True
        sub = "root"
        role = "superadmin"

    assert require_superadmin_2fa(user=_User()) is not None
