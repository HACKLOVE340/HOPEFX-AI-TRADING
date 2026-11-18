# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The production routes, not just the helpers they call.

An external review found the previous pass had built a correct atomic helper that
no production path used — and that the project register reported it FIXED anyway,
because the probe checked the helper's internals and never asked whether anything
called it.

These tests are written against that failure mode. They assert CALL SITES and
RESPONSE FIELDS on the real route functions, because "the capability exists" and
"the capability protects an order" are different claims and only the second one
matters.
"""

from __future__ import annotations

import inspect

import pytest

pytestmark = pytest.mark.unit


# ── every order path uses the atomic writer ───────────────────────────────────

def test_the_rest_order_route_uses_the_atomic_writer():
    from api import trading

    src = inspect.getsource(trading._record_fill)
    assert "record_fill_in_one_transaction(" in src, (
        "the REST fill path still uses the separate posting sequence"
    )
    assert "from finance.fill_posting import" in src


def test_the_executor_uses_the_atomic_writer():
    from execution.trade_executor import TradeExecutor

    src = inspect.getsource(TradeExecutor._post_trade_to_ledger)
    assert "record_fill_in_one_transaction(" in src, (
        "the executor still posts without writing a local fill record"
    )


def test_neither_path_falls_back_to_the_bare_posting_spec():
    """`post_fill` writes the ledger only — no local record."""
    from api import trading
    from execution.trade_executor import TradeExecutor

    rest = inspect.getsource(trading._record_fill)
    executor = inspect.getsource(TradeExecutor._post_trade_to_ledger)
    assert "accounting_state, accounting_error = post_fill(" not in rest
    assert "state, error = post_fill(" not in executor


# ── every close route posts ──────────────────────────────────────────────────

@pytest.mark.parametrize(
    "route",
    ["close_position", "close_all_positions", "partial_close_position"],
)
def test_every_rest_close_route_records_accounting(route):
    """A position closed though REST must release its margin, as the executor does.

    Before this, the REST close routes called the broker and returned success
    while the ledger kept the margin reserved for ever, so the same trade closed
    two different ways produced two different books.
    """
    from api import trading

    fn = getattr(trading, route)
    src = inspect.getsource(fn)
    assert "_post_rest_close_to_ledger(" in src, f"{route} records no accounting"
    assert "accounting_state" in src, f"{route} does not report the accounting outcome"


def test_the_rest_close_helper_refuses_to_guess_missing_figures():
    """A close posted at a guessed exit price looks settled, so nobody looks again."""
    from api import trading

    src = inspect.getsource(trading._post_rest_close_to_ledger)
    assert "measured quantity/exit price is missing" in src
    assert "realized P&L was not reported" in src
    assert "entry price is unavailable" in src


def test_close_all_snapshots_positions_before_closing():
    """Afterwards the broker no longer holds them and the entry price is gone."""
    from api import trading

    src = inspect.getsource(trading.close_all_positions)
    snapshot = src.index("_pre_positions = await _call_on(resolution.broker, \"get_positions\")")
    close = src.index('"close_all_positions"')
    assert snapshot < close, "positions are read after they have been closed"


# ── the response never implies the books are settled when they are not ───────

def test_a_failed_position_record_is_reported_not_swallowed():
    """The broker filled; the platform did not record the position.

    Silently continuing leaves a live position with no stop armed, no exposure
    count and no dashboard row — invisible until the venue does something.
    """
    from api import trading

    src = inspect.getsource(trading._record_fill)
    assert "position_recorded = False" in src
    assert '"position_state"' in src
    assert "position NOT recorded" in src, "the failure is not announced"


def test_position_and_accounting_state_are_separate_fields():
    """Two independent failures; collapsing them hides one behind the other."""
    from api import trading

    src = inspect.getsource(trading._record_fill)
    assert '"accounting_state"' in src
    assert '"position_state"' in src


# ── the ledger read exposes the account dimension ───────────────────────────

def test_the_transaction_read_returns_the_ledger_account():
    """Otherwise an auditor sees that 1,500 moved but not that it was capital->margin."""
    from finance.ledger import LedgerService

    src = inspect.getsource(LedgerService.get_transaction)
    assert '"ledger_account": e.ledger_account' in src


# ── the frontend surfaces it ────────────────────────────────────────────────

def test_the_frontend_reads_the_accounting_state():
    from pathlib import Path

    repo = Path(__file__).resolve().parents[2]
    src = (repo / "frontend" / "src" / "lib" / "utils.ts").read_text(encoding="utf-8")
    assert "accountingState" in src
    assert "accounting_state" in src, "the frontend never reads the field the API returns"
    assert "NOT been confirmed in the ledger" in src
    assert "positionState" in src, "an unresolved position is not surfaced"


def test_the_frontend_does_not_upgrade_an_unknown_state_to_success():
    from pathlib import Path

    repo = Path(__file__).resolve().parents[2]
    src = (repo / "frontend" / "src" / "lib" / "utils.ts").read_text(encoding="utf-8")
    # An absent accounting_state must not be treated as posted.
    assert "accountingState === 'unconfirmed' || accountingState === 'unknown'" in src
    assert "bookNotWritten" in src


# ── the trade record lifecycle ──────────────────────────────────────────────

def test_a_close_updates_the_position_instead_of_inserting_a_second_row():
    """`client_order_id` is UNIQUE, so an insert collided with its own open."""
    from finance import fill_posting

    src = inspect.getsource(fill_posting.record_fill_in_one_transaction)
    assert "session.query(Trade)" in src, "a close does not look for the position it closes"
    assert "no open trade record for" in src


def test_a_close_records_the_exit_figures():
    from finance import fill_posting

    src = inspect.getsource(fill_posting.record_fill_in_one_transaction)
    for field in ("fill.exit_price", "fill.exit_time", "fill.exit_quantity", "fill.realized_pnl"):
        assert field in src, f"a closed trade does not record {field}"


def test_a_partial_close_preserves_the_remainder():
    from finance import fill_posting

    src = inspect.getsource(fill_posting.record_fill_in_one_transaction)
    assert "remaining" in src
    assert "TradeStatus.OPEN" in src, "a partial close ends the position instead of leaving it open"
    # Staged, then applied: see test_a_full_close_ends_the_position.
    assert "staged_is_open = True" in src or "fill.is_open = True" in src
    assert "fill.is_open = staged_is_open" in src


def test_a_full_close_ends_the_position():
    from finance import fill_posting

    src = inspect.getsource(fill_posting.record_fill_in_one_transaction)
    # The row change is now STAGED and applied only after a confirmed new post,
    # so the literal assignment lives next to the staged values rather than
    # inline. What must hold is that a full close ends the position: the staged
    # state for a zero remainder is CLOSED and not-open, and it is applied.
    assert "staged_is_open = False" in src or "fill.is_open = False" in src
    assert "TradeStatus.CLOSED" in src
    assert "fill.is_open = staged_is_open" in src, (
        "the staged close state is never applied to the row"
    )


def test_the_two_different_account_id_vocabularies_are_resolved_not_passed_through():
    """The ledger keys a string; trades.account_id is an integer FK."""
    from finance import fill_posting

    assert hasattr(fill_posting, "resolve_trade_account_pk")
    src = inspect.getsource(fill_posting.resolve_trade_account_pk)
    # The rules now live in ONE place — finance/account_identity.py — and this
    # function delegates. Asserting the delegation rather than the old inline
    # `Account.id` lookup is the point: what has to hold is that a single
    # resolution serves both vocabularies, not that it is spelled out here.
    assert "resolve_account_identity" in src, (
        "the FK mapping must go through the canonical resolver, or a second copy of the "
        "rules can drift from the one the writers use"
    )
    assert "return None" in src, "an unresolved mapping must not invent an account row"

    identity_src = inspect.getsource(
        __import__("finance.account_identity", fromlist=["resolve_account_identity"]).resolve_account_identity
    )
    assert "Account.id" in identity_src
    assert "Account.account_id" in identity_src


# ── the routes are actually mounted ──────────────────────────────────────────
#
# A close handler that calls the atomic writer correctly is still worthless if it
# is not on the router: the decorator belongs to whatever function lexically
# follows it, so inserting a helper between a route decorator and its endpoint
# silently unregisters the endpoint. Gate A notices (it sees a mutating decorator
# on a function with no auth) but nothing in the accounting suite did — the close
# tests all passed against a route that no request could reach.
#
# These assert MOUNTING, which is the property the accounting tests assumed.

_TRADER_ROUTES = {
    ("DELETE", "/api/trading/positions/{position_id}"): "close_position",
    ("DELETE", "/api/trading/positions"): "close_all_positions",
    ("POST", "/api/trading/positions/{position_id}/partial-close"): "partial_close_position",
    ("POST", "/api/trading/positions/{position_id}/hedge"): "hedge_position",
}


def _mounted() -> dict[tuple[str, str], str]:
    from api import trading

    out = {}
    for route in trading.router.routes:
        path = getattr(route, "path", None)
        if not path:
            continue
        for method in getattr(route, "methods", ()) or ():
            out[(method, path)] = getattr(route, "name", "")
    return out


@pytest.mark.parametrize(("endpoint", "handler"), sorted(_TRADER_ROUTES.items()))
def test_the_close_handlers_are_actually_registered(endpoint, handler):
    mounted = _mounted()
    assert endpoint in mounted, (
        f"{handler} is not mounted at {endpoint[0]} {endpoint[1]} — the route "
        f"decorator does not sit directly above it"
    )
    assert mounted[endpoint] == handler


def test_no_route_decorator_sits_above_a_private_helper():
    """A decorator above a `_name` function means the route lost its endpoint.

    This is the exact shape of the defect: `@router.delete(...)` followed by
    `async def _find_open_position`. Detected statically so it fails even if the
    orphaned endpoint is unreachable from a test client.
    """
    from api import trading

    import ast
    import inspect

    tree = ast.parse(inspect.getsource(trading))
    orphans = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if not node.decorator_list:
            continue
        if not node.name.startswith("_"):
            continue
        for dec in node.decorator_list:
            target = dec.func if isinstance(dec, ast.Call) else dec
            if isinstance(target, ast.Attribute) and target.attr.lower() in {
                "get", "post", "put", "patch", "delete",
            }:
                orphans.append(f"line {node.lineno}: {node.name}()")
    assert not orphans, (
        "a private helper carries a route decorator, so the endpoint it belongs "
        f"to is not mounted: {orphans}"
    )
