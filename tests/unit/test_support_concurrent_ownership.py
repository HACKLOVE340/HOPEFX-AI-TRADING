# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Database races and holder-only writes, using real independent sessions."""

from __future__ import annotations

import os
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from database.models import SupportMessage, SupportTicket
from support.tickets import Actor, TicketStore


@pytest.fixture(params=["sqlite", "postgresql"])
def desk(tmp_path, request):
    admin = None
    schema = "support_test_" + uuid.uuid4().hex
    if request.param == "postgresql":
        url = os.getenv("HOPEFX_TEST_POSTGRES_URL")
        if not url:
            pytest.skip("an isolated PostgreSQL test service is not configured")
        admin = sa.create_engine(url)
        with admin.begin() as connection:
            connection.execute(sa.schema.CreateSchema(schema))
        engine = sa.create_engine(url, connect_args={"options": f"-csearch_path={schema}"})
    else:
        engine = sa.create_engine(f"sqlite:///{tmp_path / 'support.db'}", connect_args={"timeout": 10})
    SupportTicket.__table__.create(engine)
    SupportMessage.__table__.create(engine)
    factory = sessionmaker(bind=engine)
    yield TicketStore(factory), factory
    engine.dispose()
    if admin is not None:
        with admin.begin() as connection:
            connection.execute(sa.schema.DropSchema(schema, cascade=True))
        admin.dispose()


def test_concurrent_claims_have_exactly_one_winner(desk):
    """Break caught: read/check/update lets both operators report success."""
    store, factory = desk
    ticket = store.open_ticket(user_id="customer", subject="help", body="I want a refund")
    rendezvous = threading.Barrier(2)

    class ClaimSession(Session):
        pass

    @sa.event.listens_for(ClaimSession, "do_orm_execute")
    def synchronize_first_statement(execution):
        # Before either contender's FIRST statement: the old SELECT path and
        # a repaired conditional UPDATE both enter under the same contention.
        if not execution.session.info.get("entered"):
            execution.session.info["entered"] = True
            rendezvous.wait(timeout=5)

    contender = TicketStore(sessionmaker(bind=factory.kw["bind"], class_=ClaimSession))
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda who: contender.claim(ticket.id, operator_id=who), ["A", "B"]))
    assert sum(result.allowed for result in results) == 1
    winner = "A" if results[0].allowed else "B"
    assert store.get(ticket.id).assigned_operator_id == winner
    assert winner in next(result.reason for result in results if not result.allowed)


@pytest.mark.parametrize("action", ["reply", "resolve", "release"])
def test_a_different_operator_cannot_mutate_the_holders_ticket(desk, action):
    """Break caught: a second operator can reply or resolve without owning it."""
    store, _ = desk
    ticket = store.open_ticket(user_id="customer", subject="help", body="I want a refund")
    assert store.claim(ticket.id, operator_id="holder").allowed
    before = store.get(ticket.id)
    if action == "reply":
        outcome = store.add_message(ticket.id, author_kind="operator", author_id="intruder", body="wrong reply")
    elif action == "resolve":
        outcome = store.resolve(ticket.id, actor=Actor.OPERATOR, actor_id="intruder")
    else:
        outcome = store.release(ticket.id, operator_id="intruder")
    assert not outcome.allowed
    assert store.get(ticket.id) == before
    assert [message.body for message in store.messages(ticket.id)] == ["I want a refund"]


def test_holder_reply_resolve_and_release_do_not_reopen_a_resolved_ticket(desk):
    store, _ = desk
    ticket = store.open_ticket(user_id="customer", subject="help", body="I want a refund")
    assert store.claim(ticket.id, operator_id="holder").allowed
    assert store.add_message(ticket.id, author_kind="operator", author_id="holder", body="helped").allowed
    assert store.resolve(ticket.id, actor=Actor.OPERATOR, actor_id="holder").allowed
    assert not store.release(ticket.id, operator_id="holder").allowed
    assert not store.add_message(ticket.id, author_kind="operator", author_id="holder", body="late").allowed
    assert store.get(ticket.id).status == "resolved"


@pytest.mark.parametrize("operator", [None, "", "  "])
def test_operator_writes_without_identity_are_refused(desk, operator):
    store, _ = desk
    ticket = store.open_ticket(user_id="customer", subject="help", body="I want a refund")
    assert not store.add_message(ticket.id, author_kind="operator", author_id=operator, body="reply").allowed
    assert not store.resolve(ticket.id, actor=Actor.OPERATOR, actor_id=operator).allowed
