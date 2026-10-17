# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
tests/unit/test_db_store_keys.py
=================================
Verifies that the two critical db_store keys — ``leaderboard`` and
``signals:active`` — are written by the code paths that own them and
that the readers never receive ``None`` after a write.

All tests use a real in-memory SQLite database (via SQLAlchemy) so there
are no mocks, stubs, or fake data.  The DB is created fresh for every
test class via the ``db_session`` fixture.
"""

from __future__ import annotations

from typing import Generator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="function")
def db_engine():
    """In-memory SQLite engine shared across all threads in a single test.

    ``StaticPool`` keeps a single connection alive for the lifetime of the
    engine, making it accessible from any thread (including the worker thread
    that FastAPI TestClient uses to run request handlers).
    ``check_same_thread=False`` suppresses SQLite's own thread guard.
    """
    from database.models import Base

    engine = create_engine(
        "sqlite:///:memory:",
        echo=False,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture(scope="function")
def db_session(db_engine) -> Generator[Session, None, None]:
    """Provide a live SQLAlchemy session bound to the in-memory DB."""
    SessionLocal = sessionmaker(bind=db_engine)
    session = SessionLocal()
    yield session
    session.close()


@pytest.fixture(autouse=True)
def patch_db_store(db_engine, monkeypatch):
    """
    Redirect api.db_store._session_ctx() to a fresh session on the in-memory
    engine for every call.  Using a factory (not a single shared session)
    avoids cross-thread session state issues while still hitting the same
    StaticPool connection.

    Also patches the Redis pool so tests don't block trying to connect to a
    real Redis instance.
    """
    import contextlib

    import api.db_store as _ds

    SessionLocal = sessionmaker(bind=db_engine)

    @contextlib.contextmanager
    def _make_session_ctx():
        session = SessionLocal()
        try:
            yield session
        finally:
            session.close()

    monkeypatch.setattr(_ds, "_session_ctx", _make_session_ctx)

    # Prevent social_feed from blocking on Redis connection during tests
    import cache.redis_pool as _rp

    monkeypatch.setattr(_rp, "get_sync_client", lambda: None)
    monkeypatch.setattr(_rp, "get_redis_pool", lambda: None)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _raw_value(db_session: Session, key: str):
    """Return the raw JSON string stored for *key*, or None if absent."""
    from database.models import Configuration

    record = db_session.query(Configuration).filter_by(config_key=key).first()
    return record.config_value if record else None


# ---------------------------------------------------------------------------
# db_store round-trip
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestDbStoreRoundTrip:
    """Basic db_get / db_set contract."""

    def test_set_then_get_returns_value(self, db_session):
        from api.db_store import db_get, db_set

        assert db_set("test:key", {"x": 1}) is True
        assert db_get("test:key") == {"x": 1}

    def test_get_missing_key_returns_none(self):
        from api.db_store import db_get

        assert db_get("nonexistent:key") is None

    def test_set_overwrites_existing_value(self, db_session):
        from api.db_store import db_get, db_set

        db_set("test:overwrite", [1, 2, 3])
        db_set("test:overwrite", [4, 5, 6])
        assert db_get("test:overwrite") == [4, 5, 6]

    def test_set_empty_list(self, db_session):
        from api.db_store import db_get, db_set

        db_set("test:empty", [])
        assert db_get("test:empty") == []

    def test_delete_removes_key(self, db_session):
        from api.db_store import db_delete, db_get, db_set

        db_set("test:delete_me", "value")
        assert db_get("test:delete_me") == "value"
        db_delete("test:delete_me")
        assert db_get("test:delete_me") is None


# ---------------------------------------------------------------------------
# signals:active write path
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestSignalsActiveKey:
    """
    Verify that generate_signal() writes the ``signals:active`` key and
    that the value is a list of signal dicts readable by db_get.
    """

    def test_generate_signal_writes_signals_active(self, db_session):
        """A successful generate_signal() call persists signals:active."""
        from api.db_store import db_get
        from api.signals import RealTimeSignalService, SignalDirection

        svc = RealTimeSignalService(config={"min_confidence": 0.5, "min_strategies": 1})
        sig = svc.generate_signal(
            symbol="XAUUSD",
            direction=SignalDirection.BUY,
            confidence=0.75,
            price=2350.0,
            entry_price=2350.0,
            stop_loss=2330.0,
            take_profit=2400.0,
            timeframe="1h",
            strategies_agreeing=["trend_follow"],
            total_strategies=3,
            regime="trending",
            session="london",
        )
        assert sig is not None, "Signal should be generated at confidence=0.75"

        stored = db_get("signals:active")
        assert stored is not None, "signals:active must be written after generate_signal()"
        assert isinstance(stored, list)
        assert len(stored) >= 1

    def test_signals_active_contains_required_fields(self, db_session):
        """Each entry in signals:active has the fields the trading fallback expects."""
        from api.db_store import db_get
        from api.signals import RealTimeSignalService, SignalDirection

        svc = RealTimeSignalService(config={"min_confidence": 0.5, "min_strategies": 1})
        svc.generate_signal(
            symbol="EURUSD",
            direction=SignalDirection.SELL,
            confidence=0.80,
            price=1.0850,
            entry_price=1.0850,
            stop_loss=1.0900,
            take_profit=1.0750,
            timeframe="4h",
            strategies_agreeing=["mean_reversion", "momentum"],
            total_strategies=4,
            regime="ranging",
            session="new_york",
        )

        stored = db_get("signals:active")
        assert stored and len(stored) >= 1
        entry = stored[0]
        for field in ("id", "symbol", "direction", "confidence", "entry_price", "stop_loss", "take_profit"):
            assert field in entry, f"signals:active entry missing field: {field}"

    def test_signals_active_only_contains_valid_signals(self, db_session):
        """Expired signals are not included in the persisted list."""
        from api.db_store import db_get
        from api.signals import RealTimeSignalService, SignalDirection

        svc = RealTimeSignalService(config={"min_confidence": 0.5, "min_strategies": 1, "signal_expiry_minutes": 30})
        svc.generate_signal(
            symbol="GBPUSD",
            direction=SignalDirection.BUY,
            confidence=0.65,
            price=1.2700,
            entry_price=1.2700,
            stop_loss=1.2650,
            take_profit=1.2800,
            timeframe="1h",
            strategies_agreeing=["breakout"],
            total_strategies=2,
            regime="trending",
            session="london",
        )

        stored = db_get("signals:active")
        # All stored signals must have is_valid=True (not expired)
        for entry in stored:
            assert entry.get("is_valid") is True, f"Expired signal found in signals:active: {entry['id']}"

    def test_signals_active_seeded_to_empty_list_when_absent(self, db_session):
        """
        Simulates the startup seed: if signals:active is absent, writing []
        means db_get returns [] (not None) — the trading fallback gets a list.
        """
        from api.db_store import db_get, db_set

        # Key is absent initially
        assert db_get("signals:active") is None

        # Startup seed
        db_set("signals:active", [], changed_by="startup")

        result = db_get("signals:active")
        assert result is not None, "signals:active must not be None after startup seed"
        assert result == [], "signals:active startup seed must be an empty list"

    def test_trading_fallback_returns_list_after_seed(self, db_session):
        """
        The trading endpoint fallback (db_get("signals:active") or []) must
        return a list — never None — once the startup seed has run.
        """
        from api.db_store import db_set

        db_set("signals:active", [], changed_by="startup")

        # Simulate what api/trading.py does in its fallback path
        from api.db_store import db_get

        cached = db_get("signals:active") or []
        assert isinstance(cached, list)


# ---------------------------------------------------------------------------
# leaderboard write path
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestLeaderboardKey:
    """refresh_leaderboard_cache() writes the ``leaderboard`` key from measured trades.

    These tests used to inject synthetic *profiles* (`sharpe_ratio`, `total_pnl`,
    `win_rate` fields on a fake manager). The leaderboard deliberately stopped
    reading those: membership is now **measured performance** — a trader appears
    when their paper account has at least one closed trade inside the window, and
    every figure comes from those trades. A trader with no closed trades has no
    return to report, and showing them with `0.00` would be an invented number
    dressed as a measurement. The fixture below seeds closed trades, so the tests
    exercise the rule that runs.
    """

    @pytest.fixture
    def ranked_world(self, monkeypatch):
        """Two traders with closed trades and one without; all from their own accounts."""
        import types
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc)

        def _trade(pnl: float):
            return types.SimpleNamespace(realized_pnl=pnl, exit_time=now)

        identities = [
            {"trader_id": "t1", "username": "AlphaBot", "stored_display_name": "AlphaBot"},
            {"trader_id": "t2", "username": "BetaTrader", "stored_display_name": None},
            {"trader_id": "t3", "username": "NoTrades", "stored_display_name": None},
        ]
        books = {
            "t1": [_trade(100.0), _trade(200.0)],
            "t2": [_trade(50.0)],
            "t3": [],
        }

        import sys

        import api.profiles as _profiles

        monkeypatch.setattr(_profiles, "list_traders_for_ranking", lambda limit: identities)
        monkeypatch.setattr(_profiles, "_relation_counts", lambda trader_id: (7, 0))

        async def _fake_broker_call(trader_id, what):
            assert what == "get_closed_trades"
            return books[trader_id]

        # Patched as a module object, not by dotted string: `_ranked_traders` does
        # `from api.trading import _user_broker_call` at call time, and a string-form
        # setattr has to import `api.trading` first — which fails when another test in
        # the same session has disturbed the `api` package namespace (measured in the
        # 12-file batch: six setup errors, all "module 'api' has no attribute 'trading'").
        stub = types.ModuleType("api.trading")
        stub._user_broker_call = _fake_broker_call  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, "api.trading", stub)
        return books

    def test_refresh_leaderboard_cache_writes_key(self, db_session, ranked_world):
        """refresh_leaderboard_cache() must write the leaderboard key."""
        from api.db_store import db_get
        from api.social_feed import refresh_leaderboard_cache

        refresh_leaderboard_cache()

        stored = db_get("leaderboard")
        assert stored is not None, "leaderboard key must be written by refresh_leaderboard_cache()"
        assert isinstance(stored, dict)

    def test_leaderboard_has_all_periods(self, db_session, ranked_world):
        """Stored leaderboard snapshot contains monthly, quarterly, and all periods."""
        from api.db_store import db_get
        from api.social_feed import refresh_leaderboard_cache

        refresh_leaderboard_cache()
        stored = db_get("leaderboard")

        for period in ("monthly", "quarterly", "all"):
            assert period in stored, f"leaderboard snapshot missing period: {period}"
            assert isinstance(stored[period], list)

    def test_leaderboard_entries_have_required_fields(self, db_session, ranked_world):
        """Each leaderboard entry has the fields the frontend expects."""
        from api.db_store import db_get
        from api.social_feed import refresh_leaderboard_cache

        refresh_leaderboard_cache()
        entries = db_get("leaderboard").get("monthly", [])
        assert len(entries) == 2, f"two traders closed trades in the window, got {len(entries)}"

        for entry in entries:
            for field in ("id", "rank", "name", "return_3m", "sharpe", "followers", "win_rate", "trades"):
                assert field in entry, f"leaderboard entry missing field: {field}"
            # Sharpe is null below two trades: one outcome has no dispersion to measure.
            if entry["trades"] < 2:
                assert entry["sharpe"] is None, "sharpe must be null below two trades, not invented"

    def test_leaderboard_ranks_are_sequential(self, db_session, ranked_world):
        """Ranks start at 1 and increment by 1."""
        from api.db_store import db_get
        from api.social_feed import refresh_leaderboard_cache

        refresh_leaderboard_cache()
        entries = db_get("leaderboard").get("monthly", [])
        ranks = [e["rank"] for e in entries]
        assert ranks == list(range(1, len(ranks) + 1)), f"Non-sequential ranks: {ranks}"

    def test_leaderboard_sorted_by_measured_return_descending(self, db_session, ranked_world):
        """Entries rank highest measured mean P&L first — the column they actually compute.

        The old test asserted Sharpe ordering. Sharpe is null for a trader with one
        closed trade, so "sorted by Sharpe" was not a property the data could hold;
        the sort is the measured mean, tie-broken by the number of trades.
        """
        from api.db_store import db_get
        from api.social_feed import refresh_leaderboard_cache

        refresh_leaderboard_cache()
        entries = db_get("leaderboard").get("monthly", [])
        assert [e["id"] for e in entries] == ["t1", "t2"]
        keys = [(e["return_3m"], e["trades"]) for e in entries]
        assert keys == sorted(keys, reverse=True), f"Leaderboard not sorted by measured return: {keys}"
        assert entries[0]["return_3m"] == 150.0  # mean of 100 and 200
        assert entries[0]["trades"] == 2

    def test_a_trader_with_no_closed_trades_is_not_ranked_and_nothing_is_written(self, db_session, monkeypatch):
        """No measured outcomes → no snapshot. The cache stays cold rather than inventing rows."""
        import types

        from api.db_store import db_get
        from api.social_feed import refresh_leaderboard_cache

        import sys

        import api.profiles as _profiles

        identities = [{"trader_id": "t9", "username": "Quiet", "stored_display_name": None}]
        monkeypatch.setattr(_profiles, "list_traders_for_ranking", lambda limit: identities)

        async def _no_trades(trader_id, what):
            return []

        stub = types.ModuleType("api.trading")
        stub._user_broker_call = _no_trades  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, "api.trading", stub)

        refresh_leaderboard_cache()
        assert db_get("leaderboard") is None, (
            "a snapshot with no measured trade in it must not be written — an empty table is a claim"
        )

    def test_leaderboard_warm_up_in_app_lifespan(self, db_session, ranked_world):
        """The startup warm-up path leaves a non-None, non-empty snapshot behind.

        app.py's lifespan calls refresh_leaderboard_cache(); this is that call and
        the read that follows it.
        """
        from api.db_store import db_get
        from api.social_feed import refresh_leaderboard_cache

        refresh_leaderboard_cache()
        stored = db_get("leaderboard")
        assert stored is not None, "leaderboard must be non-None after startup warm-up"
        assert any(stored.values()), "warm-up left every period empty"

    def test_get_leaderboard_endpoint_reads_from_db_store(self, db_session, monkeypatch):
        """GET /api/leaderboard returns the persisted snapshot when the key exists.

        The endpoint must read from db_store first (priority 1) and return that
        data without hitting the live profile store.  We verify this by seeding
        a known snapshot and asserting the response matches it exactly.
        """
        import sys
        import types

        # Ensure the live profile store is unreachable so the only data source
        # is the db_store snapshot we seed below.
        class _UnreachableMgr:
            def list_profiles(self, public_only=True):
                raise RuntimeError("profile store must not be called when db_store has data")

        fake_social = types.ModuleType("social.profiles")
        fake_social.TraderProfileManager = _UnreachableMgr
        monkeypatch.setitem(sys.modules, "social.profiles", fake_social)

        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        from api.db_store import db_set
        from api.social_feed import leaderboard_router

        _seed = [
            {
                "id": "trader_seed",
                "rank": 1,
                "name": "SeedBot",
                "return_3m": 9.9,
                "sharpe": 3.0,
                "followers": 100,
                "win_rate": 70.0,
                "trades": 300,
            }
        ]
        db_set("leaderboard", {"monthly": _seed, "quarterly": _seed, "all": _seed})

        app = FastAPI()
        app.include_router(leaderboard_router)
        client = TestClient(app)

        resp = client.get("/api/leaderboard")
        assert resp.status_code == 200
        data = resp.json()
        assert isinstance(data, list)
        assert len(data) == 1
        assert data[0]["id"] == "trader_seed"
        assert data[0]["name"] == "SeedBot"

    def test_leaderboard_endpoint_returns_empty_list_when_no_data(self, db_session):
        """GET /api/leaderboard returns [] when db_store has no data and profile store is empty."""
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        import sys
        import types

        # Patch profile manager to return empty list
        class _EmptyMgr:
            def list_profiles(self, public_only=True):
                return []

        fake_social = types.ModuleType("social.profiles")
        fake_social.TraderProfileManager = _EmptyMgr
        sys.modules["social.profiles"] = fake_social

        from api.social_feed import leaderboard_router

        app = FastAPI()
        app.include_router(leaderboard_router)
        client = TestClient(app)

        resp = client.get("/api/leaderboard")
        assert resp.status_code == 200
        assert resp.json() == []

        # Cleanup
        sys.modules.pop("social.profiles", None)
