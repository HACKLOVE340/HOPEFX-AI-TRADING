# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
tests/unit/test_generated_strategy_must_pass_a_dry_run.py
==========================================================
§A24, decided 2026-10-02: model-written strategy code must pass a dry run
before it can go live — whatever ``LLM_CODE_EXECUTION_ENABLED`` says.

Before this change ``POST /api/brain/deploy-strategy`` handed code to
``strategies/dynamic_registry.py``, which ``exec()``s it in the trading process
after an AST screen and nothing else. With ``LLM_CODE_EXECUTION_ENABLED=false``
(the default) the generator never runs the code either, so code that had never
executed once could be activated on an admin's say-so.

Two defects were found while proving this and are pinned here too:

* the registry's restricted builtins had no ``__build_class__``, so NO
  ``class`` statement could compile — every deploy, every no-code template and
  every ``/api/dynamic-strategies/register`` failed with
  ``NameError: __build_class__ not found``. No test had ever compiled a class
  through the real registry; they all faked it.
* that defect was the only thing standing between those routes and in-process
  execution. Repairing it alone would have opened all three with no dry run.
  So the dry run sits INSIDE ``register_strategy``, before the in-process
  compile — the one choke point every route goes through.

The dry run (``backtesting/strategy_dry_run.py``) compiles the code in the
shared sandbox (``ai/sandbox``: separate process, scrubbed environment, no
network, rlimits, wall-clock kill) through the registry's OWN compile path, so
it exercises exactly what deployment would run, and drives it through the
canonical ``BacktestStrategyAdapter`` + ``backtesting.engine_config``
``BacktestEngine`` over held-out bars.

Most tests inject synthetic bars so the market is known; one runs on the
committed XAUUSD history the deploy route actually uses.
"""

from __future__ import annotations

import asyncio
import time

import numpy as np
import pandas as pd
import pytest

pytestmark = pytest.mark.unit

# ── Strategies, written the only way the registry can compile them: no imports;
#    BaseStrategy, StrategyConfig, Signal, SignalType and np are injected. ──────

_HEADER = '''
class GeneratedStrategy(BaseStrategy):
    """{doc}"""

    def __init__(self, config=None):
        super().__init__(config or StrategyConfig(name="Gen", symbol="XAU_USD", timeframe="D1"))
'''

SANE = (
    _HEADER.format(doc="10/30 moving-average trend follower.")
    + """
    def analyze(self, data):
        candles = data.get("candles", [])
        closes = [float(c["close"]) for c in candles]
        if len(closes) < 30:
            return {"ready": False}
        return {
            "ready": True,
            "fast": sum(closes[-10:]) / 10.0,
            "slow": sum(closes[-30:]) / 30.0,
            "price": closes[-1],
            "ts": candles[-1]["timestamp"],
        }

    def generate_signal(self, analysis):
        if not analysis.get("ready"):
            return None
        side = SignalType.BUY if analysis["fast"] > analysis["slow"] else SignalType.SELL
        return Signal(signal_type=side, symbol=self.symbol, price=analysis["price"],
                      timestamp=analysis["ts"], confidence=0.7)
"""
)

#: Crashes on every bar. Before the dry run the canonical backtester's own
#: `_run_backtest` in brain/llm_agent.py swallowed exactly this into "0 trades".
BROKEN = (
    _HEADER.format(doc="Divides by an empty window on every bar.")
    + """
    def analyze(self, data):
        closes = []
        return {"mean": sum(closes) / len(closes)}

    def generate_signal(self, analysis):
        return None
"""
)

#: Compiles and runs, never trades.
INERT = (
    _HEADER.format(doc="Never signals.")
    + """
    def analyze(self, data):
        return {}

    def generate_signal(self, analysis):
        return None
"""
)

#: Spins forever on the first bar.
RUNAWAY = (
    _HEADER.format(doc="Never returns.")
    + """
    def analyze(self, data):
        n = 0
        while True:
            n += 1

    def generate_signal(self, analysis):
        return None
"""
)

#: Imports — which the registry's namespace cannot load (no __import__).
IMPORTS = "import math\n" + SANE


def _bars(trend: float, n: int = 400, seed: int = 7) -> pd.DataFrame:
    """Daily bars with a drift and a slow cycle, so an MA cross trades several times."""
    rng = np.random.default_rng(seed)
    t = np.arange(n)
    close = 2000.0 * np.exp(trend * t) * (1 + 0.04 * np.sin(t / 9.0)) * (1 + rng.normal(0, 0.002, n))
    open_ = np.r_[close[0], close[:-1]]
    high = np.maximum(open_, close) * 1.002
    low = np.minimum(open_, close) * 0.998
    ts = pd.date_range("2024-01-01", periods=n, freq="D", tz="UTC")
    return pd.DataFrame({"timestamp": ts, "open": open_, "high": high, "low": low, "close": close, "volume": 1000.0})


UP = _bars(+0.002)
DOWN = _bars(-0.003)


def _dry(source: str, bars=UP, **kw):
    from core.strategy_dry_run import dry_run_strategy

    return dry_run_strategy(source, name="Gen", symbol="XAUUSD", timeframe="D1", bars=bars, **kw)


# ── The dry run itself ─────────────────────────────────────────────────────────


def test_a_sane_strategy_passes_on_a_market_it_can_trade():
    report = _dry(SANE)
    assert report.passed, report.reason
    assert report.reason_code == "PASSED"
    assert report.metrics["orders"] >= 1
    assert report.metrics["error_bars"] == 0
    assert report.metrics["total_return_pct"] > 0


def test_a_strategy_that_raises_is_refused_not_reported_as_flat():
    report = _dry(BROKEN)
    assert not report.passed
    assert report.reason_code == "RAISED", report.reason
    assert report.metrics["error_bars"] > 0
    assert "ZeroDivisionError" in report.reason


def test_a_losing_strategy_is_refused():
    report = _dry(SANE, bars=DOWN)
    assert not report.passed
    assert report.reason_code in {"LOSING", "DRAWDOWN"}, report.reason
    assert report.metrics["total_return_pct"] < 0


def test_a_strategy_that_never_trades_proves_nothing_and_is_refused():
    report = _dry(INERT)
    assert not report.passed
    assert report.reason_code == "NO_TRADES"


def test_a_runaway_strategy_is_killed_and_refused():
    from backtesting.strategy_dry_run import DryRunPolicy

    started = time.monotonic()
    # A short budget is enough: the runaway never finishes on its own, so the kill
    # path is exercised at any budget. A small one keeps the suite inside the gate.
    report = _dry(RUNAWAY, policy=DryRunPolicy.from_env().with_timeout(2.0))
    assert time.monotonic() - started < 30
    assert not report.passed
    assert report.reason_code == "TIMEOUT", report.reason


def test_code_the_registry_cannot_load_fails_the_dry_run():
    """The dry run compiles through the registry's own namespace — no __import__."""
    report = _dry(IMPORTS)
    assert not report.passed
    assert report.reason_code == "COMPILE_FAILED", report.reason


def test_unsafe_code_never_reaches_a_process():
    report = _dry("import os\n" + SANE)
    assert not report.passed
    assert report.reason_code == "UNSAFE"


def test_no_held_out_history_means_not_run_and_refused():
    # NZDUSD: no daily OHLC on disk (close-only series only). EURUSD gained real
    # history on 2026-11-29 (multi-symbol loader), so it is no longer a "no data" case.
    from core.strategy_dry_run import dry_run_strategy

    report = dry_run_strategy(SANE, name="Gen", symbol="NZDUSD", timeframe="D1")
    assert not report.passed
    assert report.reason_code == "NO_DATA"


def test_without_a_sandbox_the_dry_run_refuses_and_never_runs_in_process():
    """`backtesting` may not import `ai`; the sandbox is passed in. None is a refusal."""
    from backtesting.strategy_dry_run import run_dry_run

    report = run_dry_run(SANE, name="Gen", symbol="XAUUSD", timeframe="D1", sandbox_run=None, bars=UP)
    assert not report.passed
    assert report.reason_code == "NOT_RUN"


def test_the_policy_cannot_be_configured_away(monkeypatch):
    from backtesting.strategy_dry_run import DryRunPolicy

    monkeypatch.setenv("STRATEGY_DRY_RUN_MIN_TRADES", "0")
    monkeypatch.setenv("STRATEGY_DRY_RUN_MIN_RETURN_PCT", "-99")
    monkeypatch.setenv("STRATEGY_DRY_RUN_MAX_DRAWDOWN_PCT", "100")
    policy = DryRunPolicy.from_env()
    assert policy.min_orders >= 1
    assert policy.min_return_pct >= -10.0
    assert policy.max_drawdown_pct <= 50.0


def test_the_held_out_window_is_committed_history_the_generator_never_sees():
    from backtesting.strategy_dry_run import held_out_bars

    frame, provenance = held_out_bars("XAU_USD")
    assert len(frame) >= 120
    assert provenance["source"].endswith(".csv")
    assert provenance["first_bar"] >= "2020-01-01", "pre-2020 bars carry known malformed prints"
    assert {"timestamp", "open", "high", "low", "close"} <= set(frame.columns)


def test_a_sane_strategy_passes_on_the_real_held_out_history():
    """The same data the deploy route uses — committed XAUUSD, clean window."""
    from core.strategy_dry_run import dry_run_strategy

    report = dry_run_strategy(SANE, name="Gen", symbol="XAU_USD", timeframe="D1")
    assert report.data["source"].endswith(".csv")
    assert report.passed, report.reason


# ── The registry: the choke point ──────────────────────────────────────────────


def test_the_registry_can_compile_a_class_at_all():
    """Model-authored Python cannot compile in the trading process."""
    from strategies.dynamic_registry import DynamicStrategyRegistry

    with pytest.raises(RuntimeError, match="DYNAMIC_STRATEGY_EXECUTION_DISABLED"):
        DynamicStrategyRegistry()._compile_strategy("Gen", SANE)


def test_register_refuses_before_any_in_process_execution(monkeypatch):
    from strategies.dynamic_registry import DryRunRefused, DynamicStrategyRegistry, StrategyState

    registry = DynamicStrategyRegistry()
    executed: list[str] = []
    monkeypatch.setattr(registry, "_compile_strategy", lambda name, src: executed.append(name))
    monkeypatch.setattr(registry, "_dry_run_bars", lambda symbol: (UP, {"source": "synthetic"}))

    with pytest.raises(DryRunRefused) as excinfo:
        asyncio.run(
            registry.register_strategy(
                name="Broken", source_code=BROKEN, symbol="XAU_USD", timeframe="D1", author_id="t"
            )
        )
    assert excinfo.value.report.reason_code == "RAISED"
    assert executed == [], "model code reached the trading process although its dry run failed"
    [version] = registry.get_all_versions("Broken")
    assert version.state is StrategyState.FAILED
    assert version.dry_run and version.dry_run["reason_code"] == "RAISED"


def test_register_records_the_passing_dry_run_on_the_version(monkeypatch):
    from strategies.dynamic_registry import DynamicStrategyRegistry, StrategyState

    registry = DynamicStrategyRegistry()
    monkeypatch.setattr(registry, "_dry_run_bars", lambda symbol: (UP, {"source": "synthetic"}))
    version_id = asyncio.run(
        registry.register_strategy(name="Sane", source_code=SANE, symbol="XAU_USD", timeframe="D1", author_id="t")
    )
    version = registry._versions[version_id]
    assert version.state is StrategyState.DRAFT
    assert version.dry_run and version.dry_run["passed"] is True
    assert "DYNAMIC_STRATEGY_EXECUTION_DISABLED" in version.validation_errors[0]


# ── The route ──────────────────────────────────────────────────────────────────

_SECRET = "test-only-jwt-secret-key-minimum-32-chars!!"  # pragma: allowlist secret


@pytest.fixture
def deploy(monkeypatch):
    import jwt
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    import strategies.dynamic_registry as dr
    from api.brain import router

    monkeypatch.setenv("SECURITY_JWT_SECRET", _SECRET)
    monkeypatch.setattr(dr, "_registry", None)  # a fresh singleton per test
    market = {"bars": UP}
    monkeypatch.setattr(
        dr.DynamicStrategyRegistry, "_dry_run_bars", lambda self, symbol: (market["bars"], {"source": "synthetic"})
    )

    app = FastAPI()
    app.include_router(router)
    now = int(time.time())
    token = jwt.encode(
        {"sub": "admin-1", "role": "admin", "exp": now + 3600, "iat": now, "type": "access"}, _SECRET, algorithm="HS256"
    )
    client = TestClient(app, raise_server_exceptions=False)

    def _post(code: str, bars=UP):
        market["bars"] = bars
        return client.post(
            "/api/brain/deploy-strategy",
            json={"strategy_name": "Gen", "strategy_code": code, "symbol": "XAU_USD", "timeframe": "D1"},
            headers={"Authorization": f"Bearer {token}"},
        )

    return _post


@pytest.mark.parametrize("flag", ["false", "true"])
def test_deploy_refuses_a_broken_strategy_whatever_the_execution_flag(deploy, monkeypatch, flag):
    monkeypatch.setenv("LLM_CODE_EXECUTION_ENABLED", flag)
    from strategies.dynamic_registry import get_dynamic_registry

    body = deploy(BROKEN).json()
    assert body["success"] is False
    assert body["status"] == "dry_run_failed"
    assert body["dry_run"]["reason_code"] == "RAISED"
    assert get_dynamic_registry().get_active_strategies() == {}


def test_deploy_refuses_a_losing_strategy(deploy):
    from strategies.dynamic_registry import get_dynamic_registry

    body = deploy(SANE, bars=DOWN).json()
    assert body["success"] is False and body["status"] == "dry_run_failed"
    assert body["dry_run"]["reason_code"] in {"LOSING", "DRAWDOWN"}
    assert get_dynamic_registry().get_active_strategies() == {}


def test_deploy_allows_a_sane_strategy_after_its_dry_run_passes(deploy):
    from strategies.dynamic_registry import get_dynamic_registry

    body = deploy(SANE).json()
    assert body["success"] is False, body
    assert body["status"] == "validated_not_activated"
    assert body.get("dry_run") is None
    assert list(get_dynamic_registry().get_active_strategies()) == []
