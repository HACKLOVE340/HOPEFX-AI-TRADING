"""Exercise startup handoffs whose safety depends on state and callbacks."""

from decimal import Decimal
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_mcc_receives_live_prices_and_existing_risk_kill_switch(monkeypatch):
    from core import startup_factories as sf
    from core.mcc import master_control

    instances = []

    class MCC:
        def __init__(self, config):
            self.config = config
            self.current_prices = {}
            instances.append(self)

        def initialize(self, **kwargs):
            self.initialized_with = kwargs

        def on_price_update(self, **kwargs):
            self.price_update = kwargs

        def trigger_kill_switch(self, reason):
            self.kill_reason = reason

    monkeypatch.setattr(master_control, "MasterControlCore", MCC)
    callbacks = []
    engine = SimpleNamespace(register_price_callback=callbacks.append)
    state = SimpleNamespace(
        config=object(),
        cache=None,
        db_session_factory=None,
        broker=SimpleNamespace(market_prices={"XAUUSD": 1975.5, "EMPTY": 0}),
        price_engine=engine,
        risk_manager=SimpleNamespace(kill_switch_active=True),
    )
    mcc = await sf.init_mcc(state)
    assert mcc is instances[0] is state.mcc
    assert mcc.current_prices == {"XAUUSD": Decimal("1975.5")}
    assert mcc.initialized_with["config_manager"] is state.config
    assert "risk_manager kill switch active" in mcc.kill_reason
    callbacks[0](SimpleNamespace(symbol="XAUUSD", mid=1980, bid=1979, ask=1981))
    assert mcc.price_update["price"] == Decimal("1980")


@pytest.mark.asyncio
async def test_rollback_readiness_degradation_is_registered(monkeypatch):
    from api import health
    from core import startup_factories as sf
    from resilience import auto_rollback

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setattr(health, "_check_ready_sync", lambda: False)
    registered = []

    class Manager:
        _triggers = registered

        def register_trigger(self, trigger):
            registered.append(trigger)

        async def start(self):
            self.started = True

    manager = Manager()
    monkeypatch.setattr(auto_rollback, "rollback_manager", manager)
    state = SimpleNamespace()
    assert await sf.init_auto_rollback(state) is manager
    assert state.auto_rollback is manager and manager.started
    assert registered[-1].name == "health_ready_degraded"
    assert registered[-1].condition() is True
    monkeypatch.setattr(health, "_check_ready_sync", lambda: True)
    assert registered[-1].condition() is False


@pytest.mark.asyncio
async def test_hot_standby_refuses_absent_redis_client(monkeypatch):
    from cache import redis_client
    from core import startup_factories as sf

    async def unavailable():
        return None

    monkeypatch.setattr(redis_client, "get_redis", unavailable)
    state = SimpleNamespace()
    assert await sf.init_hot_standby(state) is None
    assert not hasattr(state, "hot_standby")


@pytest.mark.asyncio
async def test_hot_standby_promotion_restores_engine_state(monkeypatch):
    from cache import redis_client
    from core import startup_factories as sf
    from resilience import hot_standby

    redis = object()

    async def connected():
        return redis

    monkeypatch.setattr(redis_client, "get_redis", connected)
    restored = []
    monkeypatch.setattr(
        sf, "restore_engine_state_after_promotion", lambda engine, snapshot: restored.append((engine, snapshot))
    )

    class Replicator:
        def __init__(self, *, redis_client, on_promote_callback, on_demote_callback):
            assert redis_client is redis
            self.promote = on_promote_callback
            self.demote = on_demote_callback
            self._role = SimpleNamespace(value="standby")
            self._pod_id = "paper"

        async def start(self):
            self.started = True

    monkeypatch.setattr(hot_standby, "HotStandbyReplicator", Replicator)
    engine = object()
    state = SimpleNamespace(hopefx_engine=engine)
    standby = await sf.init_hot_standby(state)
    assert standby is state.hot_standby and standby.started
    snapshot = SimpleNamespace(positions={"XAUUSD": 1}, equity=1200.0)
    await standby.promote(snapshot)
    assert restored == [(engine, snapshot)]
    await standby.demote()


@pytest.mark.asyncio
async def test_security_monitor_requires_explicit_opt_in_outside_production(monkeypatch):
    from core import startup_factories as sf
    from security import global_fortress

    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.delenv("SECURITY_BRAIN_ENABLED", raising=False)
    started = []

    async def start(app):
        started.append(app)
        return object()

    monkeypatch.setattr(global_fortress, "start_brain", start)
    state, app = SimpleNamespace(), object()
    assert await sf.init_security_brain(state, app) is None
    assert started == []
    monkeypatch.setenv("SECURITY_BRAIN_ENABLED", "true")
    assert await sf.init_security_brain(state, app) is state.security_brain
    assert started == [app]


@pytest.mark.asyncio
async def test_ai_budget_store_absence_does_not_claim_shared_ceiling(monkeypatch):
    from ai.gateway import budget_store
    from core import startup_factories as sf

    monkeypatch.setattr(budget_store, "build_from_env", lambda: None)
    assert await sf.init_ai_budget_store(SimpleNamespace()) is None


@pytest.mark.asyncio
async def test_audit_sink_requires_a_writer_and_binds_it(monkeypatch):
    from ai.gateway import audit
    from core import startup_factories as sf

    assert await sf.init_ai_audit_sink(SimpleNamespace(compliance_manager=None)) is None
    bound = []
    monkeypatch.setattr(audit, "set_durable_sink", bound.append)
    manager = SimpleNamespace(log_ai_call=lambda record: record)
    assert await sf.init_ai_audit_sink(SimpleNamespace(compliance_manager=manager)) is manager
    assert bound == [manager.log_ai_call]


@pytest.mark.asyncio
async def test_ai_memory_binds_a_durable_backend(monkeypatch):
    from ai.memory import sql_backend, store
    from core import startup_factories as sf

    from ai.assistant import transcripts

    factory = object()
    bound = []
    monkeypatch.setattr(store, "set_backend", bound.append)
    # init_ai_memory also binds the chat transcript store; restore it after
    # this test so a fake factory does not leak into later chat tests.
    monkeypatch.setattr(transcripts, "_STORE", transcripts._STORE)
    state = SimpleNamespace(session_factory=factory, db_session_factory=None)
    assert await sf.init_ai_memory(state) is factory
    assert len(bound) == 1
    assert isinstance(bound[0], sql_backend.SqlMemoryBackend)
