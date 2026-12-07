"""The ledger's two database guards, proven against a real PostgreSQL server.

Why this file exists separately from `tests/unit/test_schema_guards_and_approval_invariants.py`:
that file proves the constraints are *materialised in the DDL*, which is the strongest claim a
metadata-only test can make. It cannot prove the server refuses a row, and the blueprint is right
that a mock-based test cannot prove a real integration. So this one connects to a server and
inserts.

Where the server comes from, and what happens when there is none, is decided in one place —
`tests/integration/_postgres_server.py` — because that decision tree is the part that can quietly
turn an integration test back into a fake one. This file needs nothing beyond it: a live URL, and
a table built from the production metadata.

Run it:

    python -m pytest tests/integration/test_ledger_guards_on_real_postgres.py -q
    HOPEFX_TEST_PG_URL=postgresql://postgres:postgres@localhost:5432/postgres \\
        python -m pytest tests/integration/test_ledger_guards_on_real_postgres.py -q
"""

from __future__ import annotations


import pytest

from tests.integration._postgres_server import minimal_values, server_url

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def pg_url(tmp_path_factory):
    with server_url(tmp_path_factory) as url:
        yield url


@pytest.fixture(scope="module")
def engine(pg_url):
    """The ledger tables, built from the production metadata, with the row space cleared.

    `create_all` rather than a migration here is a choice, and a limited one: it proves the
    constraints the *models* declare are enforced by the server, which is the claim these tests
    make. Whether the deployed schema matches those models is a different question, owned by
    `tests/integration/test_alembic_*` and the migration-chain step in CI.
    """
    from sqlalchemy import create_engine

    from database.models import Base, LedgerTransaction

    eng = create_engine(pg_url, future=True)
    tables = [LedgerTransaction.__table__, Base.metadata.tables["ledger_entries"]]
    Base.metadata.create_all(eng, tables=tables)
    with eng.begin() as conn:
        conn.execute(LedgerTransaction.__table__.delete())
    return eng


def _row(tag: str, **overrides):
    """A minimal ledger row: required columns from the model, then the fields under test.

    `transaction_id` and `idempotency_key` are per-`tag` because `transaction_id` carries its own
    unique index (`ix_ledger_transactions_transaction_id`) — reusing one across cases made the
    cross-account test fail on the wrong guard the first time this file ran, which is why both
    refusal tests below assert *which* constraint fired.
    """
    from database.models import LedgerTransaction

    # Merged as dicts, not **kwargs: an override for `status` would otherwise arrive twice and
    # raise before any SQL ran, which is a confusing way to fail a test that was about the CHECK.
    base = {"idempotency_key": f"idem-{tag}", "transaction_id": f"txn-{tag}", "status": "posted"}
    base.update(overrides)
    return minimal_values(LedgerTransaction.__table__, **base)


class TestLedgerIdempotencyIsEnforcedByTheDatabase:
    """`finance/ledger.py` says a retried post is safe. Here the server says it too.

    The requirement is the blueprint's line "duplicate requests do not duplicate transactions".
    Before this file the claim was carried by the constraint's presence in `database/models.py`
    and by unit tests that stub the session, which is a reasonable arrangement until a migration
    drops the constraint or `create_all` diverges from the migration — neither of which a stub can
    see.
    """

    def test_a_repeated_idempotency_key_on_the_same_account_is_refused(self, engine) -> None:
        from sqlalchemy.exc import IntegrityError

        from database.models import LedgerTransaction

        with engine.begin() as conn:
            conn.execute(LedgerTransaction.__table__.insert().values(**_row("dup")))
        with pytest.raises(IntegrityError) as excinfo:
            with engine.begin() as conn:
                conn.execute(LedgerTransaction.__table__.insert().values(**_row("dup")))
        cause = str(excinfo.value.__cause__)
        assert "uq_ledger_txn_idempotency" in cause, (
            f"refused, but by something other than the idempotency guard, which means this test "
            f"is not proving what it claims: {cause[:200]}"
        )

    def test_the_same_key_on_a_different_account_is_allowed(self, engine) -> None:
        """The constraint is `(account_id, idempotency_key)`, not the key alone.

        Asserted because over-tightening it to the key alone would be invisible in the test above
        and very visible in production: two customers whose payment provider hands out colliding
        references would start failing to post legitimate transactions.
        """
        from sqlalchemy.exc import IntegrityError

        from database.models import LedgerTransaction

        table = LedgerTransaction.__table__
        # Distinct `tag`s, because `transaction_id` carries its own unique index
        # (`ix_ledger_transactions_transaction_id`) and reusing one tag would make this test fail
        # on the wrong constraint — a real trap, found on the first run of this file, and the
        # reason both refusal tests above and below name the constraint they expect.
        with engine.begin() as conn:
            conn.execute(table.insert().values(**_row("cross-left", account_id="acct-left")))
        try:
            with engine.begin() as conn:
                conn.execute(table.insert().values(**_row("cross-right", account_id="acct-right")))
        except IntegrityError as exc:  # pragma: no cover - the failure path IS the assertion
            pytest.fail(f"the same idempotency key on another account must post: {exc}")


class TestLedgerStatusGuardIsEnforcedByTheDatabase:
    def test_a_status_outside_the_allowed_set_is_refused(self, engine) -> None:
        from sqlalchemy.exc import IntegrityError

        from database.models import LedgerTransaction

        with pytest.raises(IntegrityError) as excinfo:
            with engine.begin() as conn:
                conn.execute(
                    LedgerTransaction.__table__.insert().values(**_row("bogus-status", status="void"))
                )
        cause = str(excinfo.value.__cause__)
        assert "ck_ledger_txn_status" in cause, (
            "refused, but not by the status guard — a length or type error reads the same here "
            f"and would mean the CHECK is not what stopped it: {cause[:200]}"
        )

    def test_the_documented_states_are_all_accepted(self, engine) -> None:
        """`pending`, `posted`, `reversed` — the model lists them; the server agrees.

        Paired with the refusal above so the guard cannot pass by rejecting everything: a check
        that refuses valid states reports the same green as one that refuses invalid ones, unless
        the valid case is also run.
        """
        from database.models import LedgerTransaction

        for index, status in enumerate(("pending", "posted", "reversed")):
            with engine.begin() as conn:
                conn.execute(
                    LedgerTransaction.__table__.insert().values(
                        **_row(f"ok-{index}", status=status, transaction_id=f"txn-ok-{index}")
                    )
                )
