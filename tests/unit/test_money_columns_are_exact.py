"""TODO item 4 — money columns on the paying path must be exact, not `Float`.

`Float` is IEEE-754 binary: it cannot represent 0.07, or 0.10, or any tenth.
A balance that is written, read and re-summed drifts, and a drift in a balance
column is money. The schema had 61 money-ish `Float` columns against 8
`Numeric` — the 8 being the creator-ledger tables, the only exact ones.

This converts the columns on the path that **pays or holds user money**, and
asserts the property rather than the type: a repeated-addition case that `Float`
fails and `Numeric` passes, driven through the real ORM.

**Not converted here, with the reason for each** (asserted below so the list
cannot quietly shrink): the trading-side tables. `trades`, `orders`,
`positions`, `accounts`, `account_snapshots`, `signals`, `ai_signals`,
`predictions`, `tick_data` and `order_book_snapshots` carry prices and P&L that
`execution/position_tracker.py` holds as `float` across 35 importers. Converting
the columns without the runtime is how you get `Decimal` in the schema and
`float` arithmetic above it -- the boundary bug the money-precision skill is
about. They are a separate change, and they need the runtime moved first.

`trade_journal` joins that group, and was in neither list until it did: its
`entry_price`, `exit_price` and `pnl` are `Float`, written by a route whose
Pydantic models are `float | None` and whose SQL is a raw `INSERT`/`SELECT`
(`api/journal.py`). It records a snapshot of a trade held elsewhere -- it does
not hold or pay a balance -- so the column cannot become exact before that
route stops binding floats.
"""

from __future__ import annotations

import warnings
from decimal import Decimal
from typing import cast

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from database import models as m

#: The columns this change makes exact: everything that pays or holds user money.
EXACT_COLUMNS: dict[str, tuple[str, ...]] = {
    "wallet_transactions": ("amount", "balance_after"),
    "crypto_payments": ("amount_usd", "amount_crypto", "rate_usd"),
    "chargebacks": ("amount",),
    "billing_history": ("amount",),
    "reconciliation_records": ("expected_amount", "actual_amount"),
    "tax_reports": ("total_revenue", "taxable_amount"),
    "aml_alerts": ("amount",),
    "whitelabel_tenants": ("revenue_usd",),
    "sub_accounts": ("initial_balance", "current_balance", "daily_loss_limit"),
}

#: Still `Float`, deliberately -- and why, so the decision is on the record.
#:
#: A bare set records that a table was considered; the reason records what would
#: have to be true to convert it. `test_every_still_float_table_carries_its_reason`
#: fails on an empty or placeholder reason, so an entry cannot be added as a
#: shrug, and `test_still_float_names_exist_in_this_build` fails on a name that
#: no longer maps -- a list that silently outlives its tables protects nothing.
STILL_FLOAT_TABLES: dict[str, str] = {
    "trades": "recorded by the float execution runtime; entry/exit price and realized P&L are float in execution/position_tracker.py",
    "orders": "price, stop_price and average_fill_price are bound by the same float execution runtime",
    "positions": "execution/position_tracker.py holds entry_price, current_price and both P&L fields as float (dataclass fields 30-33)",
    "accounts": "balance, equity and both margin fields are computed beside position P&L, which is float",
    "account_snapshots": "a copy of accounts; it converts in the same change, never before it",
    "signals": "entry_price is emitted by the float strategy runtime",
    "ai_signals": "entry_price is the signal runtime's float, copied here; it converts with signals",
    "predictions": "predicted_price and actual_price are float model output, not settled ledger values",
    "tick_data": "last_price is a market quote, float by construction; exactness buys nothing on a price that settles no balance",
    "order_book_snapshots": "mid_price is a snapshot of quote-shaped levels, float by the same reasoning as tick_data",
    "performance_metrics": "an aggregate computed in float over the tables above; it converts last",
    "performance_metric_samples": "the per-sample rows behind performance_metrics; it converts with it",
    "trade_journal": "a snapshot of a trade recorded elsewhere -- api/journal.py binds float end to end (float | None models, raw INSERT/SELECT), so that route moves first",
}

#: Names only -- the coverage check below is about which tables are decided.
STILL_FLOAT = frozenset(STILL_FLOAT_TABLES)


def _table(name: str):
    for mapper in m.Base.registry.mappers:
        table = mapper.local_table
        if table is not None and cast(sa.Table, table).name == name:
            return cast(sa.Table, table)
    pytest.skip(f"{name} is not mapped in this build")
    return None


@pytest.mark.parametrize(("table_name", "columns"), sorted(EXACT_COLUMNS.items()))
def test_the_paying_path_is_numeric(table_name: str, columns: tuple[str, ...]) -> None:
    """The type, asserted per column so a revert is visible."""
    table = _table(table_name)
    for column in columns:
        assert column in table.c, f"{table_name}.{column} is missing"
        kind = table.c[column].type
        assert isinstance(kind, sa.Numeric) and not isinstance(kind, sa.Float), (
            f"{table_name}.{column} is {kind!r}; money that is paid or held must be Numeric"
        )
        assert kind.scale and kind.scale >= 2, f"{table_name}.{column} has scale {kind.scale}"


def test_crypto_amounts_keep_eight_decimals() -> None:
    """A satoshi is 1e-8. Two decimal places would round it away entirely."""
    table = _table("crypto_payments")
    assert table.c["amount_crypto"].type.scale >= 8
    assert table.c["rate_usd"].type.scale >= 8


def test_repeated_addition_is_exact_where_float_drifts() -> None:
    """The property, not the type. This is the case `Float` fails.

    Ten increments of 0.07 sum to 0.7000000000000002 in binary floating point.
    A balance column that does this is losing money in the last bits on every
    read-modify-write cycle.
    """
    engine = sa.create_engine("sqlite://")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        m.Base.metadata.create_all(engine, tables=[_table("wallet_transactions")])

        with Session(engine) as session:
            running = Decimal("0")
            for index in range(10):
                running += Decimal("0.07")
                session.add(
                    m.WalletTransaction(
                        transaction_id=f"txn-{index}",
                        user_id="u-1",
                        transaction_type="credit",
                        amount=Decimal("0.07"),
                        balance_after=running,
                        currency="USD",
                    )
                )
            session.commit()

            rows = session.query(m.WalletTransaction).order_by(m.WalletTransaction.id).all()
            total = sum((row.amount for row in rows), Decimal("0"))

            assert total == Decimal("0.70"), f"ten credits of 0.07 summed to {total}"
            assert rows[-1].balance_after == Decimal("0.70")
            # The same arithmetic in binary floating point, for contrast.
            assert sum(0.07 for _ in range(10)) != 0.70


def test_a_value_survives_the_round_trip_unchanged() -> None:
    """Written, read back, identical — including a tenth, which `Float` cannot hold."""
    engine = sa.create_engine("sqlite://")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        m.Base.metadata.create_all(engine, tables=[_table("wallet_transactions")])

        with Session(engine) as session:
            for index, value in enumerate(("0.10", "0.07", "1234567.89", "0.01")):
                session.add(
                    m.WalletTransaction(
                        transaction_id=f"txn-rt-{index}",
                        user_id="u-2",
                        transaction_type="credit",
                        amount=Decimal(value),
                        balance_after=Decimal(value),
                        currency="USD",
                    )
                )
            session.commit()

            stored = [row.amount for row in session.query(m.WalletTransaction).order_by(m.WalletTransaction.id)]
            assert stored == [Decimal("0.10"), Decimal("0.07"), Decimal("1234567.89"), Decimal("0.01")]


def test_the_unconverted_tables_are_listed_rather_than_forgotten() -> None:
    """The remainder is a decision on the record, not an oversight.

    If a table here becomes Numeric, delete its row from STILL_FLOAT_TABLES in
    the same commit. If a NEW money table appears as Float, it belongs in one of
    the two lists with a reason — not in neither.
    """
    money = ("balance", "amount", "equity", "pnl", "price", "revenue", "margin", "payout", "fee", "commission")
    unlisted: list[str] = []
    for mapper in m.Base.registry.mappers:
        table = mapper.local_table
        if table is None:
            continue
        mapped_table = cast(sa.Table, table)
        if mapped_table.name in STILL_FLOAT_TABLES or mapped_table.name in EXACT_COLUMNS:
            continue
        for column in mapped_table.c:
            if isinstance(column.type, sa.Float) and any(token in column.name.lower() for token in money):
                unlisted.append(f"{mapped_table.name}.{column.name}")
    assert not unlisted, (
        "these money columns are Float and appear in neither list. Convert them, "
        f"or add the table to STILL_FLOAT_TABLES with a reason: {sorted(set(unlisted))}"
    )


def test_every_still_float_table_carries_its_reason() -> None:
    """A deliberate float is a decision, and a decision names its condition.

    Removing a reason -- or replacing one with "TODO" -- must fail here rather
    than leave a table that is float because nobody wrote it down.
    """
    thin = {table: reason for table, reason in STILL_FLOAT_TABLES.items() if len(reason.strip()) < 40}
    assert not thin, f"these tables are listed without a real reason: {sorted(thin)}"
    placeholders = ("todo", "fixme", "xxx", "later", "n/a", "tbd")
    lazy = {
        table: reason
        for table, reason in STILL_FLOAT_TABLES.items()
        if any(word in reason.lower() for word in placeholders)
    }
    assert not lazy, f"these reasons are placeholders, not decisions: {sorted(lazy)}"


def test_the_two_lists_do_not_overlap() -> None:
    """A table cannot be both converted and undecided.

    If one appears in both, the exactness assertions are describing a table the
    coverage check has already excused -- the lists would be answering the same
    question two ways.
    """
    overlap = sorted(set(EXACT_COLUMNS) & set(STILL_FLOAT_TABLES))
    assert not overlap, f"{overlap} is in EXACT_COLUMNS and STILL_FLOAT_TABLES at once"


def test_still_float_names_exist_in_this_build() -> None:
    """The list must not outlive its tables, or it excuses a name forever.

    A renamed or dropped table left here would pass the coverage check silently,
    because the check skips whatever the list names.
    """
    mapped = {mapper.local_table.name for mapper in m.Base.registry.mappers if mapper.local_table is not None}
    missing = sorted(set(STILL_FLOAT_TABLES) - mapped)
    assert not missing, f"these listed tables are not mapped in this build: {missing}"


def test_the_undecided_list_still_carries_float_money() -> None:
    """An entry whose columns are all exact is a stale excuse; keep the migration honest.

    `performance_metric_samples` is the deliberate exception: it is listed as the
    companion of `performance_metrics` and carries no money-named column, so it
    is exempt by name rather than by a weaker assertion.
    """
    exempt = {"performance_metric_samples"}
    money = ("balance", "amount", "equity", "pnl", "price", "revenue", "margin", "payout", "fee", "commission")
    stale: list[str] = []
    for table_name in sorted(set(STILL_FLOAT_TABLES) - exempt):
        table = _table(table_name)
        flagged = [
            column.name
            for column in table.c
            if isinstance(column.type, sa.Float) and any(token in column.name.lower() for token in money)
        ]
        if not flagged:
            stale.append(table_name)
    assert not stale, (
        "these tables are listed as still-float but carry no Float money column any more; "
        f"move them to EXACT_COLUMNS or drop them: {sorted(stale)}"
    )
