"""Exercise startup handoffs, including refusal and retry behavior."""

from __future__ import annotations

import asyncio
import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock

import pytest

from core import startup_helpers as helpers


@pytest.mark.unit
def test_state_push_delivers_to_available_modules_and_continues_after_failure(monkeypatch, caplog):
    state = object()
    delivered = []

    def importer(name):
        if name == "api.trading":
            return SimpleNamespace(set_state=lambda value: delivered.append(value))
        if name == "api.admin":
            raise ImportError("optional module unavailable")
        if name == "api.watchlist":
            return SimpleNamespace(set_state=lambda _: 1 / 0)
        return SimpleNamespace(set_state=lambda value: delivered.append(value))

    monkeypatch.setattr(helpers._il, "import_module", importer)
    helpers.push_state_to_api_modules(state)
    assert delivered == [state, state]
    assert "api.watchlist" in caplog.text


@pytest.mark.unit
@pytest.mark.asyncio
async def test_orchestrator_retries_then_attaches_preexisting_gatekeeper(monkeypatch):
    attempts = []

    async def start():
        attempts.append(1)
        if len(attempts) == 1:
            raise ConnectionError("temporary feed failure")

    orchestrator = SimpleNamespace(start=start)
    monkeypatch.setitem(sys.modules, "data_layer.orchestrator", SimpleNamespace(orchestrator=orchestrator))
    monkeypatch.setenv("ORCHESTRATOR_STARTUP_ATTEMPTS", "2")
    monkeypatch.setenv("ORCHESTRATOR_RETRY_BASE_S", "0")
    gate = SimpleNamespace(_orch=None)
    nested = SimpleNamespace(_gate=SimpleNamespace(_orch=None))
    state = SimpleNamespace(gatekeeper=gate, decision_engine=nested)
    await helpers.start_data_layer_orchestrator(state)
    assert len(attempts) == 2
    assert state.data_layer_orchestrator is orchestrator
    assert gate._orch is orchestrator
    assert nested._gate._orch is orchestrator


@pytest.mark.unit
@pytest.mark.asyncio
async def test_orchestrator_exhaustion_keeps_gate_without_source(monkeypatch, caplog):
    async def start():
        raise ConnectionError("feed offline")

    monkeypatch.setitem(
        sys.modules, "data_layer.orchestrator", SimpleNamespace(orchestrator=SimpleNamespace(start=start))
    )
    monkeypatch.setenv("ORCHESTRATOR_STARTUP_ATTEMPTS", "2")
    monkeypatch.setenv("ORCHESTRATOR_RETRY_BASE_S", "0")
    gate = SimpleNamespace(_orch=None)
    state = SimpleNamespace(gatekeeper=gate)
    await helpers.start_data_layer_orchestrator(state)
    assert gate._orch is None
    assert not hasattr(state, "data_layer_orchestrator")
    assert "Trading is BLOCKED" in caplog.text


@pytest.mark.unit
@pytest.mark.asyncio
async def test_prewarm_retains_existing_predictor_when_loading_fails(monkeypatch, tmp_path, caplog):
    module = ModuleType("enhanced_ml_predictor")

    class Predictor:
        def load(self, _):
            raise ValueError("invalid model")

    module.EnhancedMLPredictor = Predictor
    monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setenv("ML_MODEL_PATH", str(tmp_path))
    existing = object()
    state = SimpleNamespace(ml_predictor=existing)
    await helpers.prewarm_ml_predictor(state)
    assert state.ml_predictor is existing
    assert "pre-warm failed" in caplog.text


@pytest.mark.unit
@pytest.mark.asyncio
async def test_prewarm_loads_existing_model_before_assigning_predictor(monkeypatch, tmp_path):
    module = ModuleType("enhanced_ml_predictor")
    loaded = []

    class Predictor:
        def load(self, path):
            loaded.append(path)

    module.EnhancedMLPredictor = Predictor
    monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setenv("ML_MODEL_PATH", str(tmp_path))
    state = SimpleNamespace(ml_predictor=None)
    await helpers.prewarm_ml_predictor(state)
    assert loaded == [str(tmp_path)]
    assert isinstance(state.ml_predictor, Predictor)


@pytest.mark.unit
def test_kyc_without_compliance_uses_no_db_fallback(monkeypatch):
    module = ModuleType("compliance.kyc_provider")
    fallback = MagicMock()
    initialized = MagicMock()
    module.get_kyc_gateway = fallback
    module.init_kyc_gateway = initialized
    monkeypatch.setitem(sys.modules, module.__name__, module)
    helpers.init_kyc_gateway(SimpleNamespace(compliance_manager=None))
    fallback.assert_called_once_with()
    initialized.assert_not_called()
    cm = object()
    helpers.init_kyc_gateway(SimpleNamespace(compliance_manager=cm))
    initialized.assert_called_once_with(cm)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_l2_bridge_injects_present_snapshots(monkeypatch):
    seen = []
    feed = SimpleNamespace(
        get_snapshot=lambda sym: SimpleNamespace(bid_depth=2, ask_depth=3) if sym == "XAU_USD" else None
    )
    module = ModuleType("data_layer.orchestrator")
    module.orchestrator = SimpleNamespace(_micro=SimpleNamespace(inject_l2_depth=lambda **data: seen.append(data)))
    monkeypatch.setitem(sys.modules, module.__name__, module)

    async def one_iteration(_):
        raise asyncio.CancelledError()

    monkeypatch.setattr(helpers.asyncio, "sleep", one_iteration)
    with pytest.raises(asyncio.CancelledError):
        await helpers.run_l2_depth_bridge(feed, [" XAU_USD ", "EUR_USD"])
    assert seen == [{"symbol": "XAU_USD", "bid_depth": 2, "ask_depth": 3}]


@pytest.mark.unit
@pytest.mark.asyncio
async def test_l2_feed_starts_and_tracks_both_background_tasks(monkeypatch):
    module = ModuleType("market_data.order_book")

    async def start(symbols):
        return symbols

    module.get_order_book_feed = lambda: SimpleNamespace(start=start)
    monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setenv("L2_SYMBOLS", " XAU_USD , EUR_USD ")
    tasks = []

    def task_factory(coro, *, name):
        coro.close()
        task = SimpleNamespace(name=name)
        tasks.append(task)
        return task

    monkeypatch.setattr(helpers.asyncio, "create_task", task_factory)
    state = SimpleNamespace(background_tasks=[])
    await helpers.start_l2_feed(state)
    assert state.background_tasks == tasks
    assert [task.name for task in tasks] == ["l2_order_book_feed", "l2_depth_bridge"]


@pytest.mark.unit
def test_nuclear_bridge_records_started_task(monkeypatch):
    async def bridge(_):
        return None

    def task_factory(coro, *, name):
        coro.close()
        return SimpleNamespace(name=name)

    monkeypatch.setattr(helpers.asyncio, "create_task", task_factory)
    state = SimpleNamespace(background_tasks=[])
    helpers.start_nuclear_price_bridge(state, bridge)
    assert [task.name for task in state.background_tasks] == ["nuclear_price_bridge"]


@pytest.mark.unit
def test_gateway_opt_in_mounts_only_when_app_exists(monkeypatch):
    app = SimpleNamespace(mount=MagicMock())
    module = ModuleType("api.gateway")
    module.build_gateway_app = lambda: None
    monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.delenv("ENABLE_GATEWAY", raising=False)
    helpers.mount_gateway(app)
    app.mount.assert_not_called()
    monkeypatch.setenv("ENABLE_GATEWAY", "true")
    helpers.mount_gateway(app)
    app.mount.assert_not_called()
    gateway = object()
    module.build_gateway_app = lambda: gateway
    helpers.mount_gateway(app)
    app.mount.assert_called_once_with("/gateway", gateway)
