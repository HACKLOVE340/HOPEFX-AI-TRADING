# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
core/app_state.py
=================
Application state container.

Extracted from app.py to keep the application entry point under 300 lines.
Import the singleton via:

    from core.app_state import app_state
"""

from __future__ import annotations

import asyncio
from typing import Any, Callable


class AppState:
    """Shared application state — populated during startup by ComponentRegistry."""

    def __init__(self) -> None:
        self.config: Any | None = None
        self.db_engine: Any | None = None
        self.db_session_factory: Callable[..., Any] | None = None
        self.cache = None
        self.initialized = False
        # Core trading components
        self.auth_service = None
        self.broker = None
        self.risk_manager = None
        self.compliance_manager = None
        self.strategy_brain = None
        self.ws_manager = None
        self.alert_engine = None
        self.wallet_manager = None
        # Social
        self.copy_trading_engine = None
        self.marketplace = None
        self.leaderboard_manager = None
        # Experimental modules (populated at startup when feature flags are on)
        self.research_engine = None
        self.explainer = None
        self.transparency_engine = None
        self.teams_manager = None
        self.nocode_builder = None
        self.replay_engine = None
        self.ml_feature_engineer = None
        # Price engine — used by /api/trading/ohlcv and /prices
        self.price_engine = None
        # ML inference engine — full pipeline (MacroStore + MTF + 200 features)
        self.inference_engine = None
        # MacroStore — daily macro series (DXY, VIX, yields, etc.)
        self.macro_store = None
        # Core trading components
        self.event_store = None
        self.brain = None
        self.position_tracker = None
        self.trade_executor = None
        self.order_book = None
        # Regime-aware strategy router
        self.regime_router = None
        # Central decision engine — five-phase tick-to-order pipeline
        # Populated by init_decision_engine() in startup_factories.py
        self.decision_engine = None
        # Feature engineer — sklearn-compatible OHLCV feature pipeline
        # Populated by init_feature_engineer() in startup_factories.py
        self.feature_engineer = None
        # Signal engine — asyncio task handle returned by init_signal_engine()
        self.signal_engine = None
        # Shared PPO remains opt-in. The registry key is (tenant_id, symbol);
        # provider and sink are account-scoped and must never use the global
        # signal broadcast for tenant-specific state or recommendations.
        self.shared_rl_serving_adapters: dict[tuple[str, str], Any] = {}
        self.shared_rl_context_provider: Callable[..., Any] | None = None
        self.shared_rl_advisory_sink: Callable[..., Any] | None = None
        # Master Control Centre — strategy orchestration and lifecycle management
        self.mcc = None
        # HopeFXEngine — main trading engine (populated by init_trading_engine)
        self.engine = None
        # Multi-source tick feed — yFinance → Alpha Vantage → Twelve Data fallback chain
        # Populated by init_multi_source_feed() in startup_factories.py
        self.multi_source_feed = None
        # Background asyncio tasks — populated at startup, cancelled at shutdown
        self.background_tasks: list[asyncio.Task[Any]] = []


# Module-level singleton — imported by app.py and all API modules
app_state = AppState()


def get_app_state() -> AppState:
    """Return the module-level AppState singleton.

    Provides a callable accessor so callers can do:
        from core.app_state import get_app_state
        state = get_app_state()

    This is equivalent to importing app_state directly but is preferred in
    lazy-import contexts (e.g. inside functions) because it avoids holding a
    stale reference if the singleton is ever replaced in tests.
    """
    return app_state


def data_quality_engine() -> Any:
    """The data-quality engine this process validates ticks with.

    Two places can hold it, and the order matters. `app_state.data_quality_engine`
    is the injected instance a deployment can set; nothing in this repository
    sets it, which is why reading it alone reported "no data quality engine is
    constructed in this process" on a platform whose feeds were validating every
    tick into `data_layer.quality.engine.dqe`. So the singleton is the fallback.

    The fallback lives in `core`, not in the department that needs it, because
    `ai -> data_layer` is a forbidden edge in `package_register.toml` while
    `core -> data_layer` is a declared one. Resolving it where ownership permits
    keeps the dependency stated rather than hidden inside a function-local import
    that the gate cannot see — the gate reads function-local imports too, which
    is how this was caught.
    """
    engine = getattr(app_state, "data_quality_engine", None)
    if engine is not None:
        return engine

    from data_layer.orchestrator import get_data_quality_engine

    return get_data_quality_engine()
