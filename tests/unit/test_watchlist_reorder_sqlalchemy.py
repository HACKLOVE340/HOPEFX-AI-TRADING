"""The watchlist reorder path must persist on the supported SQLAlchemy API."""

from typing import cast

import pytest
from sqlalchemy import Table, create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api import watchlist
from api.auth import TokenPayload
from database.models import WatchlistEntry


@pytest.mark.asyncio
async def test_reorder_persists_symbols_and_order_in_sqlite(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    cast(Table, WatchlistEntry.__table__).create(engine, checkfirst=True)
    session_factory = sessionmaker(bind=engine)
    monkeypatch.setattr(watchlist, "_get_session", session_factory)
    user = TokenPayload(sub="watchlist-user")

    result = await watchlist.reorder_watchlist(
        {"symbols": ["EURUSD", "XAUUSD"]},
        user=user,
    )

    assert result == {"symbols": ["EURUSD", "XAUUSD"], "reordered": True}
    with session_factory() as session:
        rows = (
            session.query(WatchlistEntry)
            .filter(WatchlistEntry.user_id == user.sub)
            .order_by(WatchlistEntry.sort_order)
            .all()
        )
    assert [(row.symbol, row.sort_order) for row in rows] == [("EURUSD", 0), ("XAUUSD", 1)]
    engine.dispose()
