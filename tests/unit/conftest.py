# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Unit test fixtures shared across tests/unit/."""

import os
import sys
import types
import uuid
from pathlib import Path
from dataclasses import dataclass

import numpy as np
import pandas as pd
import pytest


@pytest.fixture(autouse=True)
def _isolate_durable_unreconciled_fill_store(monkeypatch):
    """Point the durable unreconciled-fill store at a private, empty database.

    The guard itself stays real: every unit test that places an order runs the
    actual ``ensure_symbol_unblocked`` against this store, so a guard that
    stopped reading persisted fills, or stopped failing closed when the store
    cannot be read, is caught (PR #442 review). The store starts empty, so the
    barrier is clear unless a test records a fill. Only the read seam -- the
    session factory -- is replaced, and the in-memory database is created on
    first use. A test that needs another state records fills here, or replaces
    ``ensure_symbol_unblocked`` explicitly.
    """
    import finance.unreconciled_fills as store

    state: dict = {}

    def factory():
        if "factory" not in state:
            from sqlalchemy import create_engine
            from sqlalchemy.orm import sessionmaker
            from sqlalchemy.pool import StaticPool

            from database.models import UnreconciledFill

            engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
            UnreconciledFill.__table__.create(engine)
            state["engine"] = engine
            state["factory"] = sessionmaker(bind=engine)
        return state["factory"]

    monkeypatch.setattr(store, "_session_factory", factory)
    yield
    engine = state.get("engine")
    if engine is not None:
        engine.dispose()


@pytest.fixture(autouse=True)
def _restore_feature_env_vars():
    """
    Snapshot all FEATURE_* env vars before each test and restore them after.

    Prevents test-ordering pollution: a test that sets FEATURE_X=false without
    using monkeypatch would otherwise corrupt subsequent tests that rely on the
    default value of that flag.
    """
    snapshot = {k: v for k, v in os.environ.items() if k.startswith("FEATURE_")}
    yield
    # Remove any FEATURE_* vars added during the test
    for key in list(os.environ.keys()):
        if key.startswith("FEATURE_") and key not in snapshot:
            del os.environ[key]
    # Restore original values (including deletions)
    for key, value in snapshot.items():
        os.environ[key] = value


@pytest.fixture
def test_config():
    """Minimal strategy config dict."""
    from strategies.base import StrategyConfig

    return StrategyConfig(name="TestStrategy", symbol="EUR_USD", timeframe="1H")


@pytest.fixture
def mock_strategy():
    """Factory that creates a mock BaseStrategy instance."""

    def _factory(name: str = "MockStrategy", symbol: str = "EUR_USD"):
        from strategies.base import BaseStrategy, StrategyConfig

        cfg = StrategyConfig(name=name, symbol=symbol, timeframe="1H")

        class _MockStrategy(BaseStrategy):
            def analyze(self, data):
                return {}

            def generate_signal(self, analysis):
                return None

        return _MockStrategy(cfg)

    return _factory


@pytest.fixture
def sample_market_data():
    """50-bar OHLCV DataFrame for strategy tests."""
    np.random.seed(42)
    n = 50
    close = 1.0850 + np.cumsum(np.random.randn(n) * 0.001)
    df = pd.DataFrame(
        {
            "open": close - np.abs(np.random.randn(n) * 0.0005),
            "high": close + np.abs(np.random.randn(n) * 0.001),
            "low": close - np.abs(np.random.randn(n) * 0.001),
            "close": close,
            "volume": np.random.randint(1000, 10000, n).astype(float),
        },
        index=pd.date_range("2024-01-01", periods=n, freq="1h"),
    )
    return df


@pytest.fixture
def clean_strategy_manager():
    """StrategyManager with no pre-registered strategies."""
    from strategies.manager import StrategyManager

    mgr = StrategyManager()
    mgr.strategies.clear()
    return mgr


# ---------------------------------------------------------------------------
# CME/FIX stub fixture
# ---------------------------------------------------------------------------


def _build_fix_adapter_stub() -> types.ModuleType:
    """Return a minimal execution.fix_adapter stub for CME connector tests."""
    mod = types.ModuleType("execution.fix_adapter")

    class FIXSide:
        BUY = "BUY"
        SELL = "SELL"

    class FIXOrdType:
        MARKET = "MARKET"
        LIMIT = "LIMIT"
        STOP = "STOP"

    @dataclass
    class FIXOrder:
        symbol: str
        side: str
        quantity: float
        ord_type: str
        price: float | None = None
        stop_price: float | None = None
        account: str = ""

    @dataclass
    class FIXReport:
        order_id: str
        cl_ord_id: str
        cum_qty: float
        avg_px: float
        latency_ms: float = 1.0

    class FIXAdapter:
        def __init__(self, **kwargs):
            pass

        def start(self):
            pass

        async def send_order(self, order):
            return FIXReport(
                order_id=str(uuid.uuid4()),
                cl_ord_id=str(uuid.uuid4()),
                cum_qty=order.quantity,
                avg_px=2350.0,
                latency_ms=1.5,
            )

    mod.FIXSide = FIXSide
    mod.FIXOrdType = FIXOrdType
    mod.FIXOrder = FIXOrder
    mod.FIXReport = FIXReport
    mod.FIXAdapter = FIXAdapter
    return mod


@pytest.fixture(autouse=False, scope="module")
def _cme_fix_adapter_stub():
    """
    Module-scoped fixture that injects a minimal execution.fix_adapter stub
    for the duration of the requesting test module, then restores the original.

    Used by test_cme_comex_connector.py via pytestmark. Scoped to module so
    the stub is active only while that module's tests run and is removed before
    any other module (e.g. test_connector_hub.py) that needs the real adapter.
    """
    import execution  # ensure the real package is loaded first  # noqa: F401  # pylint: disable=unused-import

    stub = _build_fix_adapter_stub()
    original = sys.modules.get("execution.fix_adapter")
    sys.modules["execution.fix_adapter"] = stub
    yield stub
    if original is None:
        sys.modules.pop("execution.fix_adapter", None)
    else:
        sys.modules["execution.fix_adapter"] = original


@pytest.fixture(autouse=True)
def _restore_position_manager_store():
    """Put back the process-wide position manager's Redis store after each test.

    Several tests assign ``position_manager._redis_store`` and did not restore
    it. A later trade-executor test then resolved that leaked store, tried a
    Redis socket that was never there, and refused its trade. Each test now
    starts from whatever the singleton held before it, so no test sees another
    test's store.
    """
    try:
        from execution import position_manager as pm_module
    except Exception:  # pragma: no cover - import failure is reported by the test itself
        yield
        return
    manager = pm_module.position_manager
    had_store = "_redis_store" in vars(manager)
    saved = vars(manager).get("_redis_store")
    yield
    if had_store:
        vars(manager)["_redis_store"] = saved
    else:
        vars(manager).pop("_redis_store", None)


_PRODUCTION_MODEL_FILES = ("ml/saved_models/registry.json", "ml/saved_models/current.pkl")


@pytest.fixture(autouse=True)
def _pause_store_answers(monkeypatch, request):
    """Give the trading-pause gate a readable store, unless a test says otherwise.

    `_check_trading_paused` now fails closed when the shared store cannot be
    read (503), because `ConfigStore.get()` used to swallow the outage and
    return its default. A unit-test process has neither a database session
    factory nor a Redis, so every order path would refuse — correctly, and for
    a reason none of those tests are about.

    This stands in for the store, it does not disable the gate: the value is
    still read, and answering "paused" still blocks. The gate's own tests
    (`tests/unit/test_pause_gate_is_fail_closed.py`) remove this stub and drive
    the real method, including the unreadable case.
    """
    from core.config_store import config_store

    state: dict[str, object] = {}

    def _read(key: str) -> tuple[object | None, bool]:
        return state.get(key), True

    monkeypatch.setattr(config_store, "get_with_status", _read)
    request.node._pause_state = state  # type: ignore[attr-defined]
    return state


@pytest.fixture
def safe_platform_store(monkeypatch):
    """An in-memory stand-in for the safe-platform persisted state.

    `api.state_store.SafePlatformState` was migrated from module-level lists in
    `api.safe_agent_platform` (`_PROPOSALS`, `_TASKS`, ...) to a transactional
    store backed by `core.config_store`, so those lists no longer exist and any
    test that pokes them fails at fixture setup before it asserts anything.

    This fixture provides the missing seam in the shape the production code
    actually uses: one dict keyed by the store's own `KEY_*` constants, with
    the write path returning True so `_persist_all` commits instead of raising
    its 503. The staging key is accepted and ignored, matching production, where
    staging is cleaned up on success.

    It replaces the store, it does not bypass a gate: reads and writes still go
    through `SafePlatformState`'s own revision check, transactional commit and
    rollback. The failure paths are exercised by
    `test_safe_platform_evidence_and_persistence.py`, which overrides this.

    Yields the dict so a test can seed or inspect state directly.
    """
    from core.config_store import config_store

    state: dict = {}

    def _get(key, default=None):
        return state.get(key, default)

    def _set(key, value, changed_by="system"):
        state[key] = value
        return True

    def _delete(key):
        state.pop(key, None)
        return True

    monkeypatch.setattr(config_store, "get", _get)
    monkeypatch.setattr(config_store, "set", _set)
    monkeypatch.setattr(config_store, "delete", _delete)
    monkeypatch.setattr(config_store, "get_with_status", lambda key: (_get(key), True))
    return state


@pytest.fixture(autouse=True)
def _production_model_registry_is_untouched(request):
    """Fail the test that rewrites the committed model registry, and restore it.

    The registry at ``ml/saved_models`` is a committed production artefact.
    In one run a test promoted and rolled back models on the real files
    (``registry.json`` and ``current.pkl`` changed in git). Tests must patch
    ``get_registry``; if one does not, this guard names the test, restores the
    committed bytes, and fails it, so the damage cannot reach the checkout
    unnoticed.
    """
    root = Path(__file__).resolve().parents[2]
    paths = [root / rel for rel in _PRODUCTION_MODEL_FILES]
    before = {p: p.read_bytes() if p.exists() else None for p in paths}
    yield
    changed = []
    for p in paths:
        now = p.read_bytes() if p.exists() else None
        if now != before[p]:
            changed.append(p.name)
            if before[p] is None:
                p.unlink(missing_ok=True)
            else:
                p.write_bytes(before[p])
    if changed:
        pytest.fail(
            f"{request.node.nodeid} rewrote production model files {changed}; "
            "they were restored. Patch ml.model_registry.get_registry in this test.",
            pytrace=False,
        )


@pytest.fixture
def plan_of_record(monkeypatch):
    """Seed ``User.plan`` for the plan gate (owner decision A25.1, 2026-10-24).

    ``require_plan`` reads the plan of record through
    ``monetization.subscription._plan_of_record``. This fixture replaces that
    lookup with a dict so tests can state a user's plan directly. Users not in
    the dict are ``free``. Tests that need the real database read must not use
    this fixture.
    """
    from monetization import subscription

    table: dict[str, str] = {}
    monkeypatch.setattr(
        subscription,
        "_plan_of_record",
        lambda user_id: (table.get(user_id) or "free") if user_id else "free",
    )
    return table
