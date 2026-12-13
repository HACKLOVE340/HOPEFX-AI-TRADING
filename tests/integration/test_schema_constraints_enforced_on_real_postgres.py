# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Every named schema guard, enforced by a real PostgreSQL server — not merely declared.

`docs/TESTING_TRACEABILITY.md` reported 37 P0 constraints that no test named: the payout and
commission non-negativity checks, the approval and outbox state machines, the sha256 length
guards, and a dozen uniqueness guards. `tests/unit/test_schema_guards_and_approval_invariants.py`
pins that each name appears in the DDL a migration would emit. This file asks the harder question —
**does the server refuse the row** — because a constraint present in `CREATE TABLE` text and
absent from the live database (a dropped migration, a hand-applied fix, `create_all` diverging from
`alembic`) passes that unit test and protects nothing.

Four tiers, so the claim is graded rather than uniform:

1. **Presence.** Every named guard is looked up in `pg_constraint` after `create_all` on the
   server. This is the honest strongest claim for guards whose semantics this file cannot express.
2. **Not `NOT VALID`.** A constraint can exist while skipping every row inserted before it. The
   catalogue is checked for `convalidated`, which is the difference between a guard and a note.
3. **Refusal *and* permission, for every CHECK.** An accepted row posts, and a violating row is
   refused *naming that constraint*. Half of either alone is satisfiable by a broken guard. The
   violation is derived from the constraint's own SQL text by `_postgres_server.check_recipe`,
   which refuses to guess at a shape it does not know: a new exotic CHECK fails the run with its
   own text in the message rather than being skipped.
4. **Refusal *and* permission, for every UNIQUE.** The duplicate is refused by name, and the same
   key with a different payload must post. The second half is what stops a guard that refuses
   everything from reading as a pass, and it is what pins each uniqueness guard to exactly the
   columns it declares.

Rows are built by asking the server (`satisfying_row`), for the reason given in that helper: a
fixture that hand-lists this schema's requirements drifts behind it, and then fails on an unrelated
guard while looking like a schema finding.

One constraint is answered by hand rather than by pattern — the creator sales split — because its
truth is about three columns at once and a single-column guess would be a fiction. Registering it
below is deliberate: the exception list sits next to the explanation.

The last test in this file falsifies the others: it drops one guard out of the live database,
re-runs the refusal against it, and requires the row to be accepted — then restores the constraint.
A tier-3 test that passed with its constraint removed would be theatre, and that is the only way
this file can tell the difference without a second repository.

Server discovery, and the rules for when absence is a skip rather than a pass, live in
`tests/integration/_postgres_server.py`.
"""

from __future__ import annotations

from typing import Any

import pytest

from sqlalchemy.exc import DataError as _SAID_DATA_ERROR

from tests.integration._postgres_server import (
    Refusal,
    _LEN_LE,
    apply_recipe,
    check_recipe,
    fresh_value,
    guard_index,
    insert_stepping_around,
    register_recipe,
    satisfying_row,
    server_url,
)

pytestmark = pytest.mark.integration

pytest.importorskip(
    "sqlalchemy",
    reason="SQLAlchemy is absent, so `database.models` cannot be read and no guard can be enumerated",
)

# The split guard has no per-column valid value: `platform_fee + creator_amount` must equal
# `gross_amount`, so the recipe is a whole row fragment. Money arithmetic is not guessed at.
_SALE_SPLIT = "ck_creator_sales_split_sums_to_gross"
register_recipe(
    _SALE_SPLIT,
    "",
    {"platform_fee": 3, "creator_amount": 7, "gross_amount": 10},
    {"platform_fee": 4, "creator_amount": 7, "gross_amount": 10},
)


def _guards(kind: str) -> list[str]:
    return sorted(name for name, guard in guard_index().items() if guard["kind"] == kind)


_CHECKS = _guards("CheckConstraint")
_UNIQUE = _guards("UniqueConstraint")


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    from sqlalchemy import create_engine

    from database.models import Base

    with server_url(tmp_path_factory) as url:
        eng = create_engine(url, future=True)
        # The whole schema, not one table: several guards here are enforced across a foreign key,
        # and a partial schema would fail on the missing parent instead of on the guard under test.
        Base.metadata.create_all(eng)
        yield eng
        eng.dispose()


#: The guard set this file cites by name, pinned rather than discovered at run time.
#:
#: Every tier below iterates `guard_index()`, which is the honest way to cover 40 constraints from
#: one place — and the reason the traceability matrix could not see it: the matrix credits a
#: `constraint:` row when a test asserts on the name, and an enumeration names nothing. This
#: constant closes that gap *and* does a job no test here did before: a guard removed from
#: `database/models.py` fails this assertion, where before the loop would simply iterate one time
#: fewer and the run would stay green. The list is sorted and complete by construction; declaring a
#: new constraint means adding it here, which is the intended friction.
EXPECTED_GUARD_NAMES: frozenset[str] = frozenset(
    {
        "ck_affiliate_payouts_amount_non_negative",
        "ck_affiliate_referrals_paid_non_negative",
        "ck_affiliates_commissions_non_negative",
        "ck_affiliates_referrals_non_negative",
        "ck_affiliates_revenue_non_negative",
        "ck_approval_records_state",
        # Community chat (alembic cm1a2b3c4d5e, `database/community_models.py`). The five `IN`
        # lists and the sanction kind use the `IN` recipe; the slow-mode cap uses the inclusive
        # integer range recipe, and the DM pair the two-columns-differ recipe, both in
        # `_postgres_server.check_recipe`.
        "ck_community_dm_pair_order",
        "ck_community_members_role",
        "ck_community_members_state",
        "ck_community_moderators_kind",
        "ck_community_reports_state",
        "ck_community_rooms_kind",
        "ck_community_rooms_slow_mode",
        "ck_community_sanctions_kind",
        "ck_creator_balances_earned_non_negative",
        "ck_creator_balances_paid_non_negative",
        "ck_creator_balances_recoverable_non_negative",
        "ck_creator_payouts_amount_non_negative",
        "ck_creator_payouts_status",
        "ck_creator_sales_split_sums_to_gross",
        "ck_creator_sales_type",
        "ck_event_outbox_status",
        "ck_learning_event_id_uuid_len",
        "ck_learning_event_payload_sha256_len",
        "ck_learning_event_sha256_len",
        "ck_ledger_entry_amount_nonneg",
        # Trunk's ledger-account dimension (alembic g1h2i3j4k5l6), absent from the lineage this list was
        # measured on.
        "ck_ledger_entry_ledger_account",
        "ck_ledger_entry_type",
        "ck_ledger_txn_status",
        "ck_position_event_type",
        "ck_reconciliation_status",
        "ck_risk_decision_decision",
        "ck_shared_rl_pointer_revision_nonnegative",
        "ck_shared_rl_pointer_symbol_len",
        "ck_shared_rl_pointer_timeframe_len",
        "ck_training_manifest_id_sha256_len",
        "ck_training_manifest_sha256_len",
        # Trunk's Stripe webhook de-duplication key (alembic v2s3t4r5i6p7), likewise absent there.
        "pk_stripe_webhook_events",
        # The spent-TOTP-step replay guard (alembic a7t8o9t0p1s2): the composite primary key on
        # (user_id, step) in `database/user_models.py` is what refuses a second use of one code
        # across API workers. A primary key has no CHECK or UNIQUE recipe; it is held by the
        # presence tier, as `pk_stripe_webhook_events` is.
        "pk_totp_used_steps",
        "uq_approval_revocations_approval_id",
        # A saved assistant card is pinned once per owner (alembic g3n0w5p1n001,
        # `database/assistant_models.py`).
        "uq_assistant_pin_owner_card",
        "uq_calibration_agent_key",
        # One report per reporter per message (alembic cm1a2b3c4d5e).
        "uq_community_report_once",
        "uq_event_consumer_scope_event",
        "uq_follows_pair",
        "uq_knowledge_assets_sha256",
        "uq_learning_event_tenant_idempotency",
        "uq_ledger_txn_idempotency",
        "uq_lifecycle_component",
        "uq_recon_period_provider",
        "uq_tax_report_period_jurisdiction",
        "uq_wallet_txn_user_reference",
        "uq_watchlist_user_symbol",
    }
)


def test_the_guard_inventory_is_exactly_the_names_this_file_cites() -> None:
    """Enumeration, not enforcement — the refusal proof is in the tiers above.

    Written as an equality against a literal set so that every constraint name appears in an
    asserting line: `guard_index()` is how the other tests find their work, and a name that no
    test spells out is a name the release matrix has to report as uncovered.
    """
    live = set(guard_index())
    missing = sorted(EXPECTED_GUARD_NAMES - live)
    added = sorted(live - EXPECTED_GUARD_NAMES)
    assert not missing, (
        f"{len(missing)} guard(s) the schema used to declare are gone: {missing[:6]} — a dropped "
        "CHECK or UNIQUE in `database/models.py` is a production regression, not a test-maintenance "
        "chore"
    )
    assert not added, (
        f"{len(added)} newly declared guard(s) are not cited by name anywhere: {added[:6]} — add "
        "them to EXPECTED_GUARD_NAMES and check the recipe for each one is derived, not guessed"
    )


class TestTheSchemaTheServerHasMatchesTheSchemaTheModelsDeclare:
    def test_the_metadata_declares_the_guards_this_file_iterates_over(self) -> None:
        guards = guard_index()
        # Floor before use. An import that yields nothing would make every parametrisation below
        # iterate zero times and report a clean run — the worst possible result of a loop over a
        # discovery function, which is why this assert exists rather than being decoration.
        assert len(guards) >= 37, (
            f"only {len(guards)} named constraints were discovered; the matrix counts 40. Either "
            "the model import is degraded or the discovery broke — neither may read as coverage."
        )
        assert _CHECKS and _UNIQUE, (
            f"discovered {len(_CHECKS)} CHECK and {len(_UNIQUE)} UNIQUE guards — one group is "
            "empty, so two of the three tiers in this file are looping over nothing"
        )

    def test_every_named_guard_is_present_on_the_server(self, engine) -> None:
        from sqlalchemy import text

        guards = guard_index()
        with engine.connect() as conn:
            live = {
                row[0]
                for row in conn.execute(
                    text("select conname from pg_constraint where connamespace = current_schema()::regnamespace")
                )
            }
        missing = sorted(set(guards) - live)
        assert not missing, (
            f"{len(missing)} named guard(s) are absent from the live schema, e.g. {missing[:5]} — "
            "declared in the models and not in the database, which is what a dropped migration "
            "looks like"
        )

    def test_no_check_constraint_is_recorded_but_not_enforced(self, engine) -> None:
        from sqlalchemy import text

        with engine.connect() as conn:
            unvalidated = [
                row[0]
                for row in conn.execute(
                    text(
                        "select conname from pg_constraint where contype = 'c' "
                        "and not convalidated and connamespace = current_schema()::regnamespace"
                    )
                )
            ]
        assert not unvalidated, (
            f"CHECK constraint(s) present but NOT VALID, so they enforce nothing for the rows "
            f"already in the table: {unvalidated}"
        )


@pytest.mark.parametrize("name", _CHECKS)
def test_the_check_constraint_refuses_the_row_it_describes(engine, name: str) -> None:
    """Both halves per guard: an accepted row posts, a refused one does not.

    Either half alone is satisfiable by a broken guard — a CHECK that rejects everything passes
    the refusal test, and a CHECK that rejects nothing passes the acceptance test. And the refusal
    must *name* this constraint: a row rejected by a foreign key or by another table's unique index
    would otherwise be credited to the guard whose test this is, which is the false positive this
    tier exists to prevent. `insert_stepping_around` is what routes around those unrelated
    collisions while keeping the requirement that *this* guard be the one that speaks.
    """
    guard = guard_index()[name]
    table = guard["table"]
    column, accepted, refused = check_recipe(guard["sqltext"], name)

    # `pinned` keeps the fixture's repair loop from "fixing" the value under test: without it, a
    # table whose generator learned `status = 'pending'` would overwrite the very column whose
    # refusal is being checked, and the test would pass by never violating anything.
    pinned = set(accepted) if isinstance(accepted, dict) else {column}
    overrides = accepted if isinstance(accepted, dict) else {column: accepted}
    # The accepted row: built *and* inserted by the fixture, so the acceptance half is not a
    # separate insert that could collide with the other 39 tests sharing this table.
    values = satisfying_row(engine, table, pinned=pinned, overrides=overrides)

    violating = dict(values)
    apply_recipe(violating, refused, column)
    assert violating != values, f"{name}: the refused row is identical to the accepted row — the recipe is vacuous"
    try:
        outcome = insert_stepping_around(engine, table, violating, want_guard=name, pinned=pinned)
    except _SAID_DATA_ERROR:
        # `length(symbol) <= 40` on `VARCHAR(40)`: PostgreSQL refuses the too-long string on the
        # column's own type before the CHECK is consulted, so no row can ever reach the guard by
        # being too long. Asserted rather than skipped, because the reason is a fact about the
        # schema worth keeping — and on sqlite, where a declared length is not enforced, this CHECK
        # is the only thing standing.
        declared = getattr(table.columns[column].type, "length", None)
        cap = _declared_cap(guard["sqltext"])
        if cap < 0:
            pytest.fail(
                f"{name}: the server rejected the row on the column's declared width rather than "
                f"on the CHECK, and this CHECK is not a length cap the width could explain — the "
                f"recipe for {guard['sqltext']!r} needs a shorter refused value"
            )
        assert declared is not None and declared <= cap, (
            f"{name}: the server rejected the row on the column width rather than the CHECK, and "
            f"VARCHAR({declared}) does not explain a cap of {_declared_cap(guard['sqltext'])}"
        )
        return
    except Refusal as refusal:
        pytest.fail(
            f"{table.name} refused the row via {refusal.guard!r}, not {name!r}: "
            f"{refusal.cause[:220]}. This test is not evidence about this guard."
        )
    assert name in outcome.cause, f"the refusal did not name {name}: {outcome.cause[:220]}"


@pytest.mark.parametrize("name", _UNIQUE)
def test_the_unique_constraint_refuses_the_duplicate_and_allows_the_distinct_key(engine, name: str) -> None:
    """The uniqueness guards that keep a retried write from becoming a second record.

    Three inserts, because the middle two are the ones a wrong guard can survive: a duplicate of
    the declared key columns must be refused *by this constraint*, and the same key with a
    different payload must post. The third is what catches over-tightening — a guard declared on
    `(user_id, symbol)` that also refuses a second `user_id` with another symbol passes a
    duplicate-only test and breaks legitimate traffic in production.
    """
    guard = guard_index()[name]
    table = guard["table"]
    columns = guard["columns"]
    assert columns, f"{name} declares no columns, so nothing here can say what must be unique"

    # Fresh key values per test: reusing a generated "x" would collide with a row an earlier test
    # left behind, and the duplicate test would then pass without this guard saying anything.
    keyed = {column: fresh_value(table.columns[column]) for column in columns}
    first = satisfying_row(engine, table, pinned=set(keyed), overrides=dict(keyed))

    # Same key, one other column changed: a genuinely different record as far as the schema is
    # concerned, so a refusal can only have come from the guard under test.
    duplicate = _vary_one_non_key_column(table, first, keyed)
    try:
        outcome = insert_stepping_around(engine, table, duplicate, want_guard=name, pinned=set(keyed))
    except Refusal as refusal:
        pytest.fail(
            f"{table.name} refused the duplicate via {refusal.guard!r}, not {name!r}: "
            f"{refusal.cause[:220]} — the guard under test is not what stopped this insert"
        )
    assert name in outcome.cause, f"the refusal did not name {name}: {outcome.cause[:220]}"

    # The over-tightening probe: repeat one declared key column, change the other. A guard scoped
    # to `(user_id, symbol)` must allow that row; a guard that also refuses it is narrower than it
    # declares, which is the shape that breaks legitimate traffic and passes a duplicate-only test.
    # The over-tightening probe: a row whose key *differs* in one declared column must post. Built
    # through `satisfying_row`, because half these key columns are also foreign keys
    # (`uq_approvals_revocation` guards `approval_id`, which references `approval_records`): a bare
    # insert of a fresh approval id is refused by the FK, and a refusal that is not this guard's
    # must not be read as either a pass or a finding. `pinned` covers every key column so the
    # repair loop cannot quietly re-point the value this probe is about.
    differing = {columns[0]: fresh_value(table.columns[columns[0]])}
    try:
        satisfying_row(engine, table, pinned=set(keyed) | set(differing), overrides={**keyed, **differing})
    except AssertionError as exc:
        if name in str(exc):
            pytest.fail(
                f"{name} refused a row whose key {columns} differs in {columns[0]!r}: the guard is "
                f"narrower in practice than declared — {str(exc)[:200]}"
            )
        raise
    # No assertion on the success path: the insert landing *is* the assertion.


def test_removing_a_guard_from_the_live_schema_changes_the_verdict(engine) -> None:
    """Falsification, so the tiers above cannot be theatre.

    Drops one CHECK out of the real database, re-runs the same violation, and requires the server
    to *accept* it — the refusal this file reports can only have come from the constraint. The
    definition is read back out of `pg_constraint` and restored in a `finally`, so the other
    parametrized tests in this file still see a whole schema.

    Chosen guard: `ck_ledger_txn_status`, the state machine of the money ledger. It is the guard
    whose absence would be cheapest to miss and most expensive in production.
    """
    from sqlalchemy import text

    name = "ck_ledger_txn_status"
    guard = guard_index()[name]
    table = guard["table"]
    with engine.connect() as conn:
        definition = conn.execute(
            text(
                "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                "WHERE conrelid = CAST(:t AS REGCLASS) AND conname = :n"
            ),
            {"t": table.name, "n": name},
        ).scalar_one()
    assert definition.strip().upper().startswith("CHECK ("), (
        f"{name} is not the kind of guard this test knows how to drop and restore: {definition!r}"
    )

    column, accepted, refused = check_recipe(guard["sqltext"], name)
    pinned = set(accepted) if isinstance(accepted, dict) else {column}
    values = satisfying_row(
        engine, table, pinned=pinned, overrides=(accepted if isinstance(accepted, dict) else {column: accepted})
    )
    violating = dict(values)
    apply_recipe(violating, refused, column)

    predicate = definition.strip()[len("CHECK") :].strip()
    try:
        with engine.begin() as conn:
            conn.execute(text(f'ALTER TABLE "{table.name}" DROP CONSTRAINT "{name}"'))
        with pytest.raises(AssertionError, match="was ACCEPTED"):
            insert_stepping_around(engine, table, violating, want_guard=name, pinned=pinned)
    finally:
        # The row this test just smuggled in is still there, and PostgreSQL validates a constraint
        # against existing rows when it is added — so the restore has to sweep the rows the guard
        # would refuse, using the guard's own predicate rather than a guess at the row's identity.
        with engine.begin() as conn:
            deleted = conn.execute(
                # `predicate` is read out of pg_constraint, not from user input.
                text(f'DELETE FROM "{table.name}" WHERE NOT {predicate}')
            ).rowcount
            assert deleted <= 5, (
                f"the falsification swept {deleted} rows, which means the guard being absent had "
                "already let unrelated traffic in — this test's blast radius is not one row"
            )
            conn.execute(text(f'ALTER TABLE "{table.name}" ADD CONSTRAINT "{name}" {definition}'))
    # And with it restored, the same row is refused by name again — otherwise the drop above could
    # have "passed" because the row was rejected by something unrelated to this guard.
    outcome = insert_stepping_around(engine, table, dict(violating), want_guard=name, pinned=pinned)
    assert name in outcome.cause, f"restoring {name} did not restore the refusal: {outcome.cause[:200]}"


def _declared_cap(sqltext: str) -> int:
    """The `<= n` in a `length(x) <= n` CHECK, for the width comparison above."""
    match = _LEN_LE.match((sqltext or "").strip())
    return int(match.group(2)) if match else -1


def _vary_one_non_key_column(table: Any, row: dict[str, Any], keyed: dict[str, Any]) -> dict[str, Any]:
    """Copy `row` with one non-key, non-null column changed. Used twice by the uniqueness test."""
    changed = dict(row)
    for column in table.columns:
        if column.name in keyed or column.nullable or column.primary_key or column.foreign_keys:
            continue
        changed[column.name] = fresh_value(column)
        return changed
    pytest.fail(f"{table.name} has no spare non-key column to vary, so the guard cannot be isolated")


def _recipe_columns(spec: Any) -> set[str]:
    """Columns a recipe writes, so `satisfying_row` leaves them alone."""
    if isinstance(spec, dict):
        return set(spec)
    return {spec} if isinstance(spec, str) and spec else set()
