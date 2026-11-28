"""The trading route surface must have ONE guard implementation, not two.

This file used to be named for parity — it drove `api/server.py`'s compatibility registrars
(`_register_account_routes`, `_register_order_routes`) and checked that the legacy `/api/v1/*`
order routes observed the same kill switch, role guard, risk halt and live-mode gate as the
canonical `/api/trading/*` router. Six of those tests are gone with the code they tested: on
owner decision 2026-11-18 the registrars were deleted, because `create_api_app` has no caller
outside `api/server.py`, production mounts routers through `core/router_registry.py`, and a second
implementation of an order-mutating path is where a bypass appears later. Their signatures were
already decorative — `allowed_symbols` and `max_qty` were accepted and never read, since the bodies
forwarded to `Depends(trading.place_order)`, which enforces both.

What remains is the guard against the mistake recurring, plus the one contract in this file that was
never about the deleted surface.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

SERVER = Path(__file__).resolve().parents[2] / "api" / "server.py"


def _decorated_paths(source: str) -> list[tuple[str, str]]:
    """Every `(method, path)` registered by an `@app.<verb>(...)` decorator in `source`.

    Parsed, not grepped. A substring search finds the paths quoted in the comment that explains
    their deletion and reports the defect as present — which is the exact false positive this
    repository has now been bitten by twice, so the AST is the only honest reader here.
    """
    out: list[tuple[str, str]] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorator in node.decorator_list:
            if not (isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Attribute)):
                continue
            verb = decorator.func.attr
            if verb not in {"get", "post", "put", "patch", "delete"}:
                continue
            if decorator.args and isinstance(decorator.args[0], ast.Constant):
                out.append((verb.upper(), str(decorator.args[0].value)))
    return out


def test_api_server_declares_no_api_v1_order_or_position_routes() -> None:
    """The deleted compatibility surface must not come back.

    A specific assertion, not a count: the paths named here are the ones that duplicated the
    canonical router. `create_api_app` may still register health, brain and system routes — those
    never had a second implementation to disagree with.
    """
    assert SERVER.is_file(), "api/server.py is gone; this test needs re-reading, not deleting"
    decorated = _decorated_paths(SERVER.read_text(encoding="utf-8"))
    duplicated = {
        "/api/v1/orders",
        "/api/v1/positions/{position_id}",
        "/api/v1/positions",
        "/api/v1/account",
    }
    found = sorted({path for _method, path in decorated if path in duplicated})
    assert not found, (
        f"api/server.py re-registers {found} — a second order/position route beside "
        "`api/trading.py`'s canonical router means two guard implementations, which is the shape "
        "owner decision 2026-11-18 removed. Register the behaviour on `api/trading.py` instead."
    )


def test_api_server_declares_no_status_route_that_api_status_already_owns() -> None:
    """`/api/v1/status` is served by `api.status`, mounted by the registry.

    Split from the test above because the failure is different: this one is not a safety bypass, it
    is a shadowed read route. Two handlers for one path, only one of which production mounts, is how
    a deployment ends up answering a health probe from the copy nobody tests.
    """
    decorated = _decorated_paths(SERVER.read_text(encoding="utf-8"))
    shadowed = sorted({path for _method, path in decorated if path == "/api/v1/status"})
    assert not shadowed, (
        f"api/server.py declares {shadowed} while `api.status` serves it in the live app — the "
        "compat copy has to go or be tested, and a duplicate nobody mounts is neither"
    )


def test_the_canonical_trading_router_is_the_only_mounted_order_path() -> None:
    """Positive control for the two assertions above.

    Without it, a parser that matched nothing would pass both — the same emptiness-as-cleanliness
    mistake this file exists to prevent. So the same parser, run against the module that *does* own
    these routes, must find them.
    """
    root = SERVER.parent
    source = (root / "trading.py").read_text(encoding="utf-8")
    decorated = _decorated_paths(source)
    assert decorated, "the parser found no routes on api/trading.py, so it cannot be trusted here"
    paths = {path for _method, path in decorated}
    assert "/orders" in paths or any(p.endswith("/orders") for p in paths), (
        f"`api/trading.py` no longer owns an order route; the router's prefix is applied at mount "
        f"time, so re-read how the paths are assembled before believing this file — {sorted(paths)[:6]}"
    )


def test_live_gate_observes_in_memory_singleton_without_disk_state(monkeypatch):
    import kill_switch as switches
    from core.live_trading_gate import LiveTradingGate

    # A memory-only halt is valid even when its disk/Redis propagation failed.
    # Kept in this file by choice: it is the one test here that was never about the deleted
    # compatibility surface, and it belongs with the route-safety contracts rather than being
    # orphaned into a file about execution.
    monkeypatch.setattr(switches.kill_switch, "_active", True)
    monkeypatch.setattr(switches.kill_switch, "_reason", "memory-only emergency stop")
    passed, reason = LiveTradingGate()._check_kill_switch()
    assert not passed
    assert "memory-only emergency stop" in reason


@pytest.mark.parametrize("verb", ["post", "delete", "put", "patch"])
def test_the_mutation_verbs_are_checked_for(verb: str) -> None:
    """The parser must cover every verb that could mutate an order or position.

    A guard that only looks at `@app.post` would miss a re-added `@app.delete` close route — the
    exact route that was deleted. This asserts the checker's own reach, on a synthetic source, so
    the first two tests cannot go blind silently.
    """
    source = f"""
app = None


@app.{verb}("/api/v1/orders")
async def handler():
    return None
"""
    assert _decorated_paths(source) == [(verb.upper(), "/api/v1/orders")]


def test_a_commented_out_route_does_not_count_as_a_defect() -> None:
    """The other half of the same reach check: comments are not code.

    This file's own docstring quotes the deleted paths. If the parser saw prose, the first test
    would fail on the tree that fixes the problem, and the fix would be to delete the comment —
    which is how a guard ends up silenced by its own false positive.
    """
    source = '''
# /api/v1/orders was removed here (see the decision note)


def comment_only():
    """@app.post("/api/v1/orders") is not a registration."""
    return None
'''
    assert _decorated_paths(source) == []
