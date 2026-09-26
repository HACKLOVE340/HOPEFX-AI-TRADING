# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
One rule for how much a prediction component may influence a decision:
its measured out-of-sample skill over the base rate, zero until it passes
``ml.oos_skill.skill_over_base_rate_check`` — never a constant.

Before this (docs/audit/2026-09-25-prediction-component-audit.md), every
aggregation point weighted by fiat:

* ``StrategyBrain`` started every strategy at win_rate 0.5 and equal weight;
* ``HOPEFXBrain`` (the paper engine's brain) acted on an ML-only or
  strategy-only view at 0.8 / 0.7 of its confidence, and blended the hybrid
  ensemble at ``HYBRID_SIGNAL_WEIGHT`` = 0.20;
* ``InferenceEngine`` blended the online learner at a fixed 30%;
* the signal engine blended the LSTM at ``LSTM_SIGNAL_WEIGHT`` and served the
  hybrid ensemble first whenever it loaded;
* ``HopeFXEngine`` executed every ``NuclearStrategyAgent`` signal its own
  30-tick shadow backtest approved;
* ``HybridEnsemblePredictor`` turned three FAILED components (each returning
  0.5) into a constant 0.5532 through its Ridge meta-blender, and served that
  as a probability.

Each test below was red on the pre-fix tree.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]


def _passing_metrics(auc_low: float = 0.56) -> dict:
    return {"oos_accuracy": 0.60, "oos_majority_baseline_accuracy": 0.55, "oos_auc_ci_low": auc_low}


def _failing_metrics() -> dict:
    return {"oos_accuracy": 0.55, "oos_majority_baseline_accuracy": 0.58, "oos_auc_ci_low": 0.47}


# ── the rule ──────────────────────────────────────────────────────────────────


def test_weight_is_zero_until_the_promotion_rule_passes():
    from ml.component_skill import skill_weight

    assert skill_weight(None)[0] == 0.0
    assert skill_weight(_failing_metrics())[0] == 0.0
    assert skill_weight({"oos_accuracy": 0.9})[0] == 0.0  # missing keys: fail closed
    w, passed, _ = skill_weight(_passing_metrics(0.56))
    assert passed and w == pytest.approx(0.06)


def test_a_changed_component_loses_its_weight_until_remeasured():
    from ml.component_skill import SkillLedger

    ledger = SkillLedger({"X": {"identity": "aaa", "metrics": _passing_metrics()}})
    assert ledger.weight("X", identity="aaa").weight > 0
    changed = ledger.weight("X", identity="bbb")
    assert changed.weight == 0.0 and "identity changed" in changed.reason
    assert ledger.weight("unknown").weight == 0.0


def test_an_unreadable_ledger_is_all_zero_not_an_error(tmp_path):
    from ml.component_skill import SkillLedger

    bad = tmp_path / "ledger.json"
    bad.write_text("{not json")
    ledger = SkillLedger.load(bad)
    assert ledger.load_error
    assert ledger.weight("RSIStrategy").weight == 0.0


def test_aggregate_abstains_with_no_skilled_component():
    from ml.component_skill import SkillLedger, aggregate

    ledger = SkillLedger({"A": {"metrics": _failing_metrics()}})
    out = aggregate({"A": 0.9, "B": 0.1}, {"A": ledger.weight("A"), "B": ledger.weight("B")})
    assert out["probability"] is None and out["abstain"] is True
    assert {r["component"] for r in out["components"]} == {"A", "B"}
    assert all(not r["counted"] for r in out["components"])


def test_a_barely_skilled_component_barely_moves_the_aggregate():
    """Normalising weights alone would pass its vote through unshrunk."""
    from ml.component_skill import SkillLedger, aggregate

    ledger = SkillLedger({"A": {"metrics": _passing_metrics(0.5025)}})
    out = aggregate({"A": 1.0}, {"A": ledger.weight("A")})
    assert out["abstain"] is False
    assert out["probability"] == pytest.approx(0.5 + 0.005 * 0.5)


# ── the committed ledger is what the rule says ────────────────────────────────


def test_the_committed_ledger_agrees_with_the_rule_and_the_code():
    import scripts.measure_component_skill as msk

    assert msk.check(ROOT / "ml" / "component_skill_ledger.json") == 0


def test_every_live_strategy_and_model_component_is_in_the_ledger():
    raw = json.loads((ROOT / "ml" / "component_skill_ledger.json").read_text())
    names = set(raw["components"])
    for required in (
        "MovingAverageCrossover",
        "RSIStrategy",
        "MACDStrategy",
        "BollingerBandsStrategy",
        "SMCICTStrategy",
        "NuclearStrategyAgent",
        "HybridEnsemblePredictor",
        "LSTMSignalLayer",
        "SklearnOnlineLearner",
        "AdvancedPredictor",
    ):
        assert required in names, required


# ── StrategyBrain: skill weights, not a 50% win-rate prior ────────────────────


def _running(strategy):
    from strategies.base import StrategyStatus

    strategy.status = StrategyStatus.RUNNING
    return strategy


class _Always:
    """A strategy that always votes the same way."""

    def __init__(self, name, kind="BUY", conf=0.9):
        from strategies.base import StrategyConfig, StrategyStatus

        self.config = StrategyConfig(name=name, symbol="XAUUSD", timeframe="1h")
        self.status = StrategyStatus.RUNNING
        self._kind = kind
        self._conf = conf

    def on_bar(self, data):
        from datetime import UTC, datetime

        from strategies.base import Signal, SignalType

        return Signal(
            signal_type=SignalType[self._kind],
            symbol="XAUUSD",
            price=2000.0,
            timestamp=datetime.now(UTC),
            confidence=self._conf,
        )


def test_strategy_brain_gives_unskilled_strategies_no_vote():
    from ml.component_skill import SkillLedger
    from strategies.strategy_brain import StrategyBrain

    ledger = SkillLedger({"_Always": {"metrics": _failing_metrics()}})
    brain = StrategyBrain(skill_ledger=ledger)
    brain.register_strategy(_Always("A"))
    brain.register_strategy(_Always("B"))

    out = brain.analyze_joint({"close": 2000.0, "prices": [2000.0]})

    assert out["consensus_reached"] is False, out
    assert "skill" in out["reason"].lower(), out
    assert out["skill"]["abstain"] is True
    assert brain.strategy_weights == {"A": 0.0, "B": 0.0}


def test_strategy_brain_weights_a_skilled_strategy_by_its_measured_skill():
    from ml.component_skill import SkillLedger
    from strategies.strategy_brain import StrategyBrain

    ledger = SkillLedger({"_Always": {"metrics": _passing_metrics(0.6)}})
    brain = StrategyBrain(skill_ledger=ledger)
    brain.register_strategy(_Always("A"))
    brain.register_strategy(_Always("B"))

    out = brain.analyze_joint({"close": 2000.0, "prices": [2000.0]})

    assert out["consensus_reached"] is True, out
    assert out["skill"]["probability"] > 0.5
    stats = brain.get_statistics()
    assert {r["component"] for r in stats["skill_weights"]} == {"A", "B"}


def test_the_production_brain_is_skill_weighted():
    from core.startup_factories import init_strategy_brain

    brain = asyncio.run(init_strategy_brain(None))
    assert brain.skill_ledger is not None
    # Measured: none of the four production strategies beats the base rate.
    assert set(brain.strategy_weights.values()) == {0.0}, brain.strategy_weights
    reasons = {r["component"]: r["reason"] for r in brain.get_statistics()["skill_weights"]}
    assert set(reasons) == {"MA_Crossover", "RSI", "MACD", "BB"}


# ── HOPEFXBrain (the paper engine): no fiat ML-only / strategy-only trades ────


class _LongPredictor:
    def predict(self, ohlcv, macro_df=None, symbol="XAUUSD"):
        return {"probability": 0.9, "confidence": 0.8, "abstain": False, "direction": "long"}


def _ohlcv(n=120):
    rng = np.random.default_rng(0)
    close = 2000 + np.cumsum(rng.normal(0, 3, n))
    return pd.DataFrame({"open": close, "high": close + 2, "low": close - 2, "close": close, "volume": 1000.0})


def test_hopefx_brain_does_not_trade_an_unskilled_model():
    import brain.hopefx_brain as hb
    from ml.component_skill import ComponentWeight

    b = hb.HOPEFXBrain()
    b.inject(ml_predictor=_LongPredictor())
    b._ml_skill = lambda: ComponentWeight("model", 0.0, False, "no skill")  # type: ignore[method-assign]
    d = b.process_bar(_ohlcv(), symbol="XAUUSD")
    assert d.action == "hold", d.to_dict()
    assert "no_skill" in d.reason, d.reason


def test_hopefx_brain_acts_on_a_skilled_model():
    import brain.hopefx_brain as hb
    from ml.component_skill import ComponentWeight

    b = hb.HOPEFXBrain()
    b.inject(ml_predictor=_LongPredictor())
    b._ml_skill = lambda: ComponentWeight("model", 0.1, True, "skilled")  # type: ignore[method-assign]
    d = b.process_bar(_ohlcv(), symbol="XAUUSD")
    assert d.action == "long", d.to_dict()


# ── HybridEnsemblePredictor: failed components are not a prediction ───────────


def test_hybrid_does_not_turn_three_failed_components_into_a_probability():
    from ml.advanced_predictor import HybridEnsemblePredictor

    h = HybridEnsemblePredictor()
    h._xgb_predict = lambda X: None  # type: ignore[method-assign]
    h._lstm_predict = lambda X: None  # type: ignore[method-assign]
    h._rl_predict = lambda X: None  # type: ignore[method-assign]
    assert h.predict_proba(np.zeros((1, 4))) is None


def test_hybrid_xgb_leg_goes_through_the_gated_scorer():
    """The committed artifact is stale and on feature set 1: the leg must refuse."""
    from ml.advanced_predictor import HybridEnsemblePredictor

    h = HybridEnsemblePredictor()
    assert h._xgb_predict(_ohlcv(300)) is None
    assert h._xgb_predict(np.zeros((1, 193))) is None


# ── InferenceEngine: the online learner is blended by skill, not 30% ──────────


def test_inference_engine_does_not_blend_an_unmeasured_online_learner():
    from ml.inference_engine import InferenceEngine

    class _Scorer:
        is_available = True
        version = "v"
        last_scored_features = pd.DataFrame({"f": [1.0]})

        def predict_proba(self, *a, **k):
            return 0.5

    rng = np.random.default_rng(1)
    close = 2000 + np.cumsum(rng.normal(0, 5, 150))
    daily = pd.DataFrame(
        {"open": close, "high": close + 3, "low": close - 3, "close": close, "volume": 1000.0},
        index=pd.bdate_range("2024-01-01", periods=150, tz="UTC"),
    )
    engine = InferenceEngine()
    engine._predictor = _Scorer()
    engine._get_online_learner = lambda: SimpleNamespace(predict_proba=lambda o: 0.99)  # type: ignore[method-assign]
    engine._check_model_staleness = lambda: False  # type: ignore[method-assign]
    engine._build_features = (  # type: ignore[method-assign]
        lambda ohlcv, macro_df, mtf_df, symbol: pd.DataFrame({"f": [1.0]}, index=ohlcv.index[-1:])
    )

    res = engine.predict(daily, symbol="XAU_USD")

    assert res["probability"] == pytest.approx(0.5), res
    assert res["online_active"] is False
    assert res["online_probability"] == pytest.approx(0.99)
    assert res["online_weight"] == 0.0


# ── signal engine: env-weighted blends need measured skill too ────────────────


def test_signal_engine_lstm_blend_needs_measured_skill(monkeypatch):
    import core.signal_engine as se

    layer = SimpleNamespace(
        is_available=lambda: True,
        predict=lambda *a, **k: {"abstain": False, "probability": 0.95},
    )
    monkeypatch.setattr(se, "_get_lstm_signal_layer", lambda: layer)
    monkeypatch.setattr(se, "_LSTM_SIGNAL_WEIGHT", 0.5)

    assert se._apply_lstm_signal_blend(0.5, None, None, "XAUUSD") == pytest.approx(0.5)


def test_signal_engine_does_not_serve_an_unskilled_hybrid(monkeypatch):
    import core.signal_engine as se

    monkeypatch.setattr(se, "_ML_AVAILABLE", True)
    monkeypatch.setattr(se, "_get_hybrid_predictor", lambda: SimpleNamespace(predict_proba=lambda *a, **k: 0.9))
    monkeypatch.setattr(se, "get_advanced_predictor", lambda: SimpleNamespace(is_available=True, version="adv"))
    monkeypatch.setattr(se, "_predict_advanced", lambda *a, **k: (0.5, "adv"))
    data = {"close": 2000.0, "prices": [2000.0] * 120}

    prob, version = se._compute_ml_probability(data, "XAUUSD", 0.61)

    assert (prob, version) == (0.5, "adv")


# ── HopeFXEngine: nuclear signals need measured skill ─────────────────────────


def test_an_unmeasured_nuclear_signal_is_not_executed(monkeypatch):
    import hopefx_engine
    import kill_switch

    monkeypatch.setattr(kill_switch, "kill_switch", SimpleNamespace(is_active=lambda: False))
    engine = hopefx_engine.HopeFXEngine.__new__(hopefx_engine.HopeFXEngine)
    engine.primary_symbol = "XAUUSD"
    calls = []

    class _Exec:
        async def execute(self, req):
            calls.append(req)
            raise AssertionError("an unskilled nuclear signal reached execution")

    engine._execution_engine = _Exec()
    engine._risk_manager = SimpleNamespace(
        size_order=lambda d: SimpleNamespace(quantity=1.0, stop_loss_usd=0.9, take_profit_usd=1.2)
    )
    signal = SimpleNamespace(direction="long", symbol="XAUUSD", confidence=0.9, entry_price=1.0)

    asyncio.run(engine._on_nuclear_signal(signal))

    assert calls == []
