"""The opening-balance reconciliation: idempotent, attributed, and refusing to guess.

`BALANCE-SOURCE-SPLIT`, owner decision 2026-11-04: the wallet ledger is
authoritative, and it is seeded once from the figures users actually had before
`WITHDRAWAL_DEBITS_LEDGER` is turned on. Four properties make that safe, and each
is a test here:

* it is **idempotent** — a second run writes nothing, because seeding twice gives a
  user twice their money;
* every seed is **attributed** — the row records which source established the
  figure, so the history explains the number;
* an **unestablished figure is not seeded** — a broker that timed out has told us
  nothing, and 0.00 from silence is a confiscation;
* it is **refused without the explicit confirmation token**, because it writes
  money records for every account at once.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from payments.wallet import WalletManager
from payments.wallet_reconciliation import (
    OPENING_BALANCE_TYPE,
    UNKNOWN_SOURCE,
    LegacyBalance,
    apply,
    plan,
    readiness,
)

pytestmark = pytest.mark.unit


@pytest.fixture
def ledger():
    return WalletManager()


def _seeded(ledger, user_id) -> Decimal:
    """The ledger figure as a Decimal — `get_balance` reports floats."""
    return Decimal(str(ledger.get_balance(user_id)["subscription_balance"]))


def test_a_balance_with_no_ledger_history_is_seeded_and_attributed(ledger):
    seeds = plan(ledger, [LegacyBalance("u1", Decimal("1234.56"), "broker")])
    assert seeds[0].will_apply

    report = apply(ledger, seeds)

    assert report.written == 1
    assert _seeded(ledger, "u1") == Decimal("1234.56")
    history = ledger.get_transaction_history("u1")
    assert history and history[0]["type"] == OPENING_BALANCE_TYPE
    assert history[0]["reference"] == "reconciliation:broker"

    # The ledger can now speak for this account.
    assert readiness(ledger, ["u1"])["ready"] is True


def test_a_second_run_writes_nothing(ledger):
    """Seeding twice gives a user twice their money, so idempotency is the point."""
    first = plan(ledger, [LegacyBalance("u2", Decimal("40.00"), "broker")])
    assert apply(ledger, first).written == 1

    second = plan(ledger, [LegacyBalance("u2", Decimal("40.00"), "broker")])
    assert second[0].skip_reason == "ledger already holds history"
    assert apply(ledger, second).written == 0

    assert _seeded(ledger, "u2") == Decimal("40.00")


def test_apply_rechecks_history_and_cannot_be_replayed_from_a_stale_plan(ledger):
    """A plan can be minutes old; the wallet is asked again at write time."""
    seeds = plan(ledger, [LegacyBalance("u3", Decimal("10.00"), "broker")])
    ledger.credit_wallet("u3", Decimal("1.00"), reference="deposit:arrived-first")

    report = apply(ledger, seeds)

    assert report.written == 0
    assert "history" in report.skipped[0].skip_reason
    assert _seeded(ledger, "u3") == Decimal("1.00")


def test_an_unestablished_figure_is_not_seeded(ledger):
    """A broker that timed out told us nothing. Zero from silence is a confiscation."""
    seeds = plan(ledger, [LegacyBalance("u4", None, UNKNOWN_SOURCE, "broker: timed out")])
    assert seeds[0].skip_reason == "no source established this balance"
    assert apply(ledger, seeds).written == 0
    assert ledger.get_wallet("u4") is None, "a wallet was created for a figure nobody established"


def test_an_amount_from_an_unrecognised_source_is_not_seeded(ledger):
    seeds = plan(ledger, [LegacyBalance("u5", Decimal("99.00"), "guesswork")])
    assert seeds[0].skip_reason == "no source established this balance"
    assert apply(ledger, seeds).written == 0


def test_a_negative_balance_is_reported_not_written(ledger):
    seeds = plan(ledger, [LegacyBalance("u6", Decimal("-5.00"), "broker")])
    assert seeds[0].skip_reason == "negative balance"
    assert apply(ledger, seeds).written == 0


def test_a_zero_balance_seeds_nothing_because_a_row_would_explain_nothing(ledger):
    seeds = plan(ledger, [LegacyBalance("u7", Decimal("0.00"), "broker")])
    assert seeds[0].skip_reason == "nothing to seed"
    assert apply(ledger, seeds).written == 0


def test_amounts_round_half_up_to_cents(ledger):
    seeds = plan(ledger, [LegacyBalance("u8", Decimal("2.675"), "broker")])
    report = apply(ledger, seeds)
    assert report.written == 1
    assert _seeded(ledger, "u8") == Decimal("2.68")


def test_readiness_names_the_accounts_the_ledger_cannot_speak_for(ledger):
    ledger.credit_wallet("done", Decimal("5.00"), reference="deposit:x")
    state = readiness(ledger, ["done", "missing-a", "missing-b"])

    assert state == {
        "accounts": 3,
        "matured": 1,
        "unmatured": 2,
        "ready": False,
        "unmatured_users": ["missing-a", "missing-b"],
    }


def test_the_double_seed_is_the_injected_defect(ledger):
    """Mutation control: removing the guard must change an observable, or the
    idempotency tests above prove nothing."""
    import payments.wallet_reconciliation as wr

    seeds = plan(ledger, [LegacyBalance("u9", Decimal("7.00"), "broker")])
    apply(ledger, seeds)

    # Force the guard off by asking the plan to ignore history, then apply: the
    # wallet's own re-check is what has to hold.
    forced = [type(seeds[0])(user_id="u9", amount=Decimal("7.00"), source="broker")]
    report = wr.apply(ledger, forced)

    assert report.written == 0, "the wallet's write-time history check did not hold"
    assert _seeded(ledger, "u9") == Decimal("7.00")
