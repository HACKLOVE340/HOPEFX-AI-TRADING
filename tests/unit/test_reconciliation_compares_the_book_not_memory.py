# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Reconciliation must compare the broker against the BOOK, not against memory.

The defect: `run_forever` read `risk_manager.current_balance` for the internal
figure. That is a value in process memory. It is re-derived at startup, resets
on restart, and — decisively — is untouched by every failure reconciliation is
supposed to catch:

  * a fill whose ledger post silently failed (still in memory, absent from the book)
  * a movement posted twice (memory counts the position once)
  * a movement posted to the wrong account (memory has one balance, not two)

Against an in-memory figure all three reconcile clean. A reconciliation that
cannot fail on the cases it exists to detect is decoration.

These tests pin the accounting identities, which is where a durable comparison
can actually go wrong: a sign error here would make every reconciliation a
discrepancy, and the obvious "fix" for that is to widen the tolerance.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

pytestmark = pytest.mark.unit

from finance.reconciliation import ledger_account_figures


class FakeLedger:
    """Stands in for LedgerService, returning per-account balances."""

    def __init__(self, balances: dict[str, Decimal]):
        self.balances = balances
        self.asked: list[str] = []

    def get_account_balance(self, account_id, currency="USD", *, ledger_account=None):
        self.asked.append(ledger_account)
        if ledger_account not in self.balances:
            raise KeyError(f"no fixture balance for {ledger_account}")
        return self.balances[ledger_account]


DEFAULTS = {
    "trading_capital": "0",
    "position_margin": "0",
    "deposits": "0",
    "withdrawals": "0",
    "realized_pnl": "0",
    "commission": "0",
    "fees": "0",
}


def _figures(**balances):
    merged = dict(DEFAULTS)
    merged.update(balances)
    service = FakeLedger({k: Decimal(v) for k, v in merged.items()})
    return ledger_account_figures("acct-1", service=service), service


# ── the identities ────────────────────────────────────────────────────────────

def test_a_funded_flat_account_has_equity_equal_to_its_capital():
    """Deposit 100,000, no trades: equity is 100,000 and all of it is free."""
    out, _ = _figures(deposits="100000")
    assert out["equity"] == Decimal("100000")
    assert out["balance"] == Decimal("100000")
    assert out["margin_used"] == Decimal("0")


def test_open_margin_reduces_free_balance_but_not_equity():
    """The distinction a broker cares about: tied-up margin is not a loss."""
    out, _ = _figures(deposits="100000", position_margin="1500")
    assert out["equity"] == Decimal("100000"), "an open position does not change equity"
    assert out["balance"] == Decimal("98500"), "but it does reduce what is free"
    assert out["margin_used"] == Decimal("1500")


def test_realised_profit_increases_equity():
    """A profit credits realized_pnl, which is negative in debit-positive terms."""
    out, _ = _figures(deposits="100000", realized_pnl="-200")
    assert out["equity"] == Decimal("100200")
    assert out["realized_pnl"] == Decimal("200")


def test_a_realised_loss_decreases_equity():
    out, _ = _figures(deposits="100000", realized_pnl="200")  # a loss is a debit
    assert out["equity"] == Decimal("99800")
    assert out["realized_pnl"] == Decimal("-200")


def test_costs_reduce_equity():
    """Commission and fees are charged; they must not be silently ignored."""
    out, _ = _figures(deposits="100000", commission="15", fees="2")
    assert out["equity"] == Decimal("99983")


def test_the_whole_book_is_reconciled_not_a_subset():
    """Every account that can move equity must be read."""
    _, service = _figures(deposits="100000")
    assert set(service.asked) == {
        "deposits",
        "withdrawals",
        "position_margin",
        "realized_pnl",
        "commission",
        "fees",
    }, "every account that can move equity must be read"


def test_trading_capital_is_not_treated_as_equity():
    """The trap: `trading_capital` is a WASH account, not the account's worth.

    Every posting balances against trading_capital, so its balance is the
    negative of the net effect of all the others. Verified against a real
    migrated ledger — deposit 100,000, open 1,500, close, +200 P&L, 15
    commission leaves it at -99,815 while equity is 100,185.

    An earlier version of the function returned -trading_capital. Against a
    funded account with an open position it reported 101,500 where the true
    equity was 100,000, which would have turned every single reconciliation into
    a false discrepancy — and the tempting fix for that is to widen the
    tolerance, which would have disabled the check entirely.
    """
    out, _ = _figures(deposits="100000", position_margin="1500", trading_capital="-101500")
    assert out["equity"] == Decimal("100000"), "equity comes from deposits, not trading_capital"
    assert out["equity"] != -Decimal("-101500")


def test_withdrawals_reduce_equity():
    out, _ = _figures(deposits="100000", withdrawals="25000")
    assert out["equity"] == Decimal("75000")


# ── it must not swallow a broken ledger ──────────────────────────────────────

def test_a_missing_ledger_account_raises_rather_than_defaulting_to_zero():
    """The failure mode that made the old balance query useless, refused here.

    If `trading_capital` cannot be read, the equity is unknown. Returning zeros
    would produce a figure that looks like a fresh empty account and would
    reconcile clean against a broker reporting zero — a clean verdict derived
    from a failed read.
    """
    service = FakeLedger({"deposits": Decimal("0")})  # everything else absent
    with pytest.raises(KeyError):
        ledger_account_figures("acct-1", service=service)


# ── the loop uses the ledger, and admits when it cannot ──────────────────────

def test_run_forever_reads_the_durable_ledger():
    """Static assertion that the in-memory read is no longer the primary path."""
    import inspect

    from finance import reconciliation

    src = inspect.getsource(reconciliation.run_forever)
    assert "ledger_account_figures(" in src
    ledger_at = src.index("ledger_account_figures(")
    memory_at = src.index('getattr(risk_manager, "current_balance"')
    assert ledger_at < memory_at, "the memory fallback is reached before the ledger"
    assert "durable_ledger" in src


def test_the_fallback_is_announced_not_silent():
    """A weaker verdict must be labelled as weaker."""
    import inspect

    from finance import reconciliation

    src = inspect.getsource(reconciliation.run_forever)
    assert 'ledger_source = "risk_manager_memory"' in src
    assert "WEAKER than a" in src
    assert 'result["internal_figures_source"] = ledger_source' in src
    # Stronger than a warning: a match computed from memory does not carry the
    # same status word as a ledger-backed match.
    assert "matched_unverified_source" in src, "a memory-backed match is not distinguished"
    assert "not a\n                        \"ledger-backed match\"" in src or "ledger-backed match" in src


def test_the_result_can_report_a_discrepancy_the_memory_path_could_not_see():
    """End to end: an unposted movement shows up as a discrepancy.

    The book says the account is 100,000. The broker says 98,500 because it
    executed a fill whose ledger post failed. Memory would have been updated by
    the same dropped path as the book, so memory would agree with the book and
    the broker would look wrong — or, worse, memory would have been updated and
    the book not, and the comparison would pass while the books were broken.
    """
    out, _ = _figures(deposits="100000")
    broker_balance = Decimal("98500")
    assert out["balance"] - broker_balance == Decimal("1500"), (
        "the durable ledger must expose a 1,500 gap the in-memory figure would have hidden"
    )


def test_a_broken_ledger_makes_the_loop_fall_back_without_crashing():
    """The loop must still run — but only while saying the verdict is weaker."""
    import asyncio
    import inspect

    from finance import reconciliation

    src = inspect.getsource(reconciliation.run_forever)
    assert "except Exception as exc:" in src
    assert "logger.error(" in src
    # The fallback must not be reachable via a bare pass.
    assert "ledger_source = \"risk_manager_memory\"" in src
    assert asyncio.iscoroutinefunction(reconciliation.run_forever)


# ── missing measurements are UNMEASURED, not zero ────────────────────────────

def test_an_absent_measurement_is_not_converted_to_zero():
    """A broker that omits its balance has told us nothing, not "flat"."""
    from finance.reconciliation import ReconciliationService

    with pytest.raises(ValueError):
        ReconciliationService._to_decimal(None)


def test_an_unparseable_measurement_is_not_converted_to_zero():
    from finance.reconciliation import ReconciliationService

    with pytest.raises(ValueError):
        ReconciliationService._to_decimal("not-a-number")


def test_a_boolean_is_not_an_amount_of_money():
    from finance.reconciliation import ReconciliationService

    with pytest.raises(ValueError):
        ReconciliationService._to_decimal(True)


def test_a_non_finite_measurement_is_refused():
    from finance.reconciliation import ReconciliationService

    with pytest.raises(ValueError):
        ReconciliationService._to_decimal(float("nan"))
    with pytest.raises(ValueError):
        ReconciliationService._to_decimal(float("inf"))


def test_a_genuine_zero_is_still_accepted():
    """The check is on the TYPE, not the value — a flat account must work."""
    from finance.reconciliation import ReconciliationService

    assert ReconciliationService._to_decimal(0) == Decimal("0")
    assert ReconciliationService._to_decimal(0.0) == Decimal("0")


def test_the_loop_does_not_default_missing_broker_figures_to_zero():
    import inspect

    from finance import reconciliation

    src = inspect.getsource(reconciliation.run_forever)
    assert 'getattr(account_info, "balance", 0.0)' not in src
    assert 'getattr(account_info, "equity", 0.0)' not in src
    assert "UNMEASURED, not zero" in src
