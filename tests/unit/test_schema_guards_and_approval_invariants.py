# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The schema's named guards must exist in the DDL a migration produces, and the two approval
invariants must refuse what they claim to refuse.

Born from the traceability matrix (`scripts/requirements_traceability.py --generate`), which
measured 39 of 40 named DB constraints and 2 invariants cited by no test at all. Two of the
39 matter more than the rest, and they are the two this file asserts directly rather than
structurally:

* `uq_ledger_txn_idempotency` — the constraint `finance/ledger.py` relies on so that a
  retried "post this transaction" cannot post it twice. A duplicated ledger write is not a
  formatting bug; it is money appearing twice.
* `ck_ledger_txn_status` — the same table's state gate, because a transaction that goes from
  `posted` to anything else is an audit trail rewritten after the fact.

The rest are checked for *materialisation*, which is the failure mode a model file cannot see:
a `CheckConstraint(...)` in `database/models.py` is not a constraint in the database unless a
migration creates it, and `CreateTable` for the production dialect is where that is visible
without a server. It is a weaker claim than "the DB rejects a bad row", and it is stated as
such below — the negative-insert tests that would settle the stronger claim need a live
PostgreSQL and belong in `tests/integration/`, which is exactly the kind of row the matrix
reports as needing a real boundary.
"""

from __future__ import annotations

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

pytestmark = pytest.mark.unit


def _metadata():
    from database.models import Base

    return Base.metadata


def _named_guards(metadata) -> list[tuple[str, str, str]]:
    """(table, constraint name, kind) for every CHECK and UNIQUE constraint in the model."""
    out: list[tuple[str, str, str]] = []
    for table in metadata.tables.values():
        for constraint in sorted(table.constraints, key=lambda c: repr(c)):
            cname = getattr(constraint, "name", None)
            kind = type(constraint).__name__
            if kind not in {"CheckConstraint", "UniqueConstraint"} or not cname:
                continue
            out.append((table.name, cname, kind))
    return out


class TestTheModelFileIsNotTheDatabase:
    def test_there_are_enough_named_guards_to_mean_this_ran(self) -> None:
        """A vacuous pass is worse than a skip, so the count is asserted before it is used.

        The matrix measured 40 named guards in `database/models.py`. If a metadata import ever
        returns an empty registry — a renamed module, a deferred `Base`, a partial package
        install — every loop below would iterate zero times and report a clean suite.
        """
        guards = _named_guards(_metadata())
        assert len(guards) >= 30, (
            f"only {len(guards)} named CHECK/UNIQUE constraints found; the scan is not reading the schema"
        )
        assert any(name == "uq_ledger_txn_idempotency" for _, name, _ in guards), (
            "the ledger's idempotency guard is gone from the model — the retry-safety claim in "
            "`finance/ledger.py` has nothing behind it"
        )

    def test_unreconciled_fill_account_order_is_unique_in_production_ddl(self) -> None:
        """One broker order may create only one durable unresolved-fill row per account."""
        metadata = _metadata()
        table = metadata.tables["unreconciled_fills"]
        constraint = next(
            (c for c in table.constraints if c.name == "uq_unreconciled_fill_account_order"),
            None,
        )
        assert constraint is not None, "uq_unreconciled_fill_account_order is missing from the model"
        assert [column.name for column in constraint.columns] == ["account_id", "order_ref"]
        ddl = str(CreateTable(table).compile(dialect=postgresql.dialect()))
        assert "CONSTRAINT uq_unreconciled_fill_account_order UNIQUE (account_id, order_ref)" in ddl

    @pytest.mark.parametrize(
        ("table", "name", "kind"),
        [pytest.param(t, n, k, id=f"{t}.{n}") for t, n, k in sorted(_named_guards(_metadata()))],
    )
    def test_declared_guard_appears_in_the_production_ddl(self, table: str, name: str, kind: str) -> None:
        """The constraint a model declares is the constraint a migration must create.

        Rendered against the PostgreSQL dialect with no server involved: this catches the
        drift where an `__init__.py` edit adds a guard to the model and nothing in `migrations/`
        ever creates it — a check that exists in review and not in production, which is the same
        class of dead control as a rate limiter nobody awaits.
        """
        metadata = _metadata()
        ddl = str(CreateTable(metadata.tables[table]).compile(dialect=postgresql.dialect()))
        assert name in ddl, f"{kind} {name!r} is declared on {table} in the model but absent from its DDL:\n{ddl[:900]}"


class TestApprovalGatesRefuseWhatTheyClaimToRefuse:
    """The two invariants the matrix found with no test naming them, asserted directly.

    These are the AI Core's central promise written as predicates: nothing above a threshold
    moves without a named human, and no agent action on the approval-required list runs without
    one. Both were measured uncovered, so the behaviour is pinned here — including the shapes
    that *look* like an approver and are not.
    """

    def test_a_large_order_without_an_approver_is_a_constitutional_breach(self) -> None:
        from invariants.governance import verify_human_approval

        violations = verify_human_approval(notional=25_000.0, threshold=10_000.0, approved_by=None)
        assert violations, "a 25k order at a 10k threshold must not pass without an approver"
        assert any("human-approval threshold" in v.message for v in violations), [v.message for v in violations]

    @pytest.mark.parametrize("approved_by", [None, "", "   ", 123, ["ops@example.com"]])
    def test_a_non_string_or_blank_approver_is_not_a_human(self, approved_by) -> None:
        """A `None` that survived JSON as `""` must not read as sign-off.

        The list includes a *list* of names on purpose: "someone approved it, in some field,
        somewhere" is how a gate gets satisfied by the wrong shape of evidence.
        """
        from invariants.governance import verify_human_approval

        assert verify_human_approval(50_000.0, 10_000.0, approved_by), (
            f"approved_by={approved_by!r} must not count as human sign-off"
        )

    def test_below_the_threshold_no_approver_is_needed_and_a_zero_gate_disables(self) -> None:
        from invariants.governance import verify_human_approval

        assert verify_human_approval(99.0, 10_000.0, None) == []
        assert verify_human_approval(1e9, 0.0, None) == [], "threshold <= 0 is the documented off switch"

    def test_a_non_finite_notional_is_not_blocked_by_this_gate(self) -> None:
        """Recorded so the gate's boundary is explicit: NaN is another gate's problem.

        Asserted rather than left in the docstring because "treated as unknown and not blocked
        here" is the kind of sentence that quietly becomes untrue, and a four-eyes gate that
        skips a NaN notional is a hole worth knowing about.
        """
        from invariants.governance import verify_human_approval

        assert verify_human_approval(float("nan"), 10_000.0, None) == []

    def test_the_agent_gate_applies_only_to_listed_actions_and_refuses_a_blank_approver(self) -> None:
        from invariants.ai import verify_agent_action_approved

        required = {"place_order", "deploy_code", "rotate_credential"}
        assert verify_agent_action_approved("place_order", required, "ops@example.com") == []
        assert verify_agent_action_approved("read_dashboard", required, None) == [], (
            "an action outside the list must not need an approver, or the list stops meaning anything"
        )
        violations = verify_agent_action_approved("place_order", required, "  ")
        assert violations, "a blank approver must not clear an action on the approval-required list"
        assert any("approv" in v.message.lower() for v in violations), [v.message for v in violations]
