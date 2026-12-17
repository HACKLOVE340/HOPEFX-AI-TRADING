"""Durable records used by option C's unreconciled-fill barrier."""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def fill_store(monkeypatch):
    import finance.unreconciled_fills as store
    from database.models import Base

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(store, "_session_factory", lambda: factory)
    yield store
    engine.dispose()


def test_fill_record_survives_new_session_and_canonical_symbol_spelling(fill_store):
    fill_store.record_unreconciled_fill(
        account_id="account-1",
        order_ref="ord-unknown",
        symbol="XAU_USD",
        side="buy",
        quantity="0.25",
    )

    assert fill_store.unreconciled_fill_ids("XAUUSD") == ["ord-unknown"]
    assert fill_store.unreconciled_fill_ids("xau/usd") == ["ord-unknown"]
    assert fill_store.unreconciled_fills()[0]["quantity"] == "0.25"


def test_record_replay_is_idempotent(fill_store):
    record = dict(account_id="account-1", order_ref="ord-unknown", symbol="XAU_USD", side="buy", quantity="0.25")
    fill_store.record_unreconciled_fill(**record)
    fill_store.record_unreconciled_fill(**record)
    assert fill_store.unreconciled_fill_ids("XAU_USD") == ["ord-unknown"]
    assert len(fill_store.unreconciled_fills()) == 1


def test_resolution_is_audited_and_only_releases_after_valid_data(fill_store):
    fill_store.record_unreconciled_fill(
        account_id="account-1",
        order_ref="ord-unknown",
        symbol="XAU_USD",
        side="buy",
        quantity="0.25",
    )
    with pytest.raises(ValueError):
        fill_store.resolve_unreconciled_fill(
            account_id="account-1",
            order_ref="ord-unknown",
            actor="",
            source="statement",
            confirmed_price=2350,
        )
    assert fill_store.unreconciled_fill_ids("XAU_USD") == ["ord-unknown"]
    fill_store.resolve_unreconciled_fill(
        account_id="account-1",
        order_ref="ord-unknown",
        actor="operator",
        source="broker statement 42",
        confirmed_price="2351.20",
    )
    assert fill_store.unreconciled_fill_ids("XAU_USD") == []
    historical = fill_store.unreconciled_fills(include_resolved=True)[0]
    assert historical["resolved_by"] == "operator"
    assert historical["resolution_source"] == "broker statement 42"
