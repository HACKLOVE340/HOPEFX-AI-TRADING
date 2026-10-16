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
from unittest.mock import patch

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
        "OnlineLearnerStore",
        "DeepEnsembleStore",
        "DataLayerNudge",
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


def test_a_default_brain_has_no_win_rate_prior_and_no_weight_floor():
    """StrategyBrain() weighted by win rate (starting at 0.5) and floored every
    member at 0.1, so a strategy with no measured skill always voted. The
    default is now the committed skill ledger; an unmeasured strategy has
    weight exactly 0 (docs/audit/2026-09-25-direction-research-2.md agrees)."""
    from strategies.strategy_brain import StrategyBrain

    brain = StrategyBrain()
    brain.register_strategy(_Always("A"))
    brain.register_strategy(_Always("B"))
    brain.update_strategy_performance("A", signal_correct=True, pnl=5000.0)

    assert brain.skill_ledger is not None
    assert brain.strategy_weights == {"A": 0.0, "B": 0.0}
    assert brain.analyze_joint({"close": 2000.0})["consensus_reached"] is False


def test_the_production_brain_is_skill_weighted():
    from core.startup_factories import init_strategy_brain

    brain = asyncio.run(init_strategy_brain(None))
    assert brain.skill_ledger is not None
    # Measured: none of the four production strategies beats the base rate.
    assert set(brain.strategy_weights.values()) == {0.0}, brain.strategy_weights
    reasons = {r["component"]: r["reason"] for r in brain.get_statistics()["skill_weights"]}
    assert set(reasons) == {"MA_Crossover", "RSI", "MACD", "BB"}


def test_decision_engine_status_reports_every_weight_and_why():
    from core.decision.HOPEFXDecisionEngine import HOPEFXDecisionEngine
    from core.startup_factories import init_strategy_brain

    brain = asyncio.run(init_strategy_brain(None))
    engine = HOPEFXDecisionEngine(brain, None, None, None, None, allow_concurrent=True)
    skill = engine.status()["component_skill"]
    assert {r["component"] for r in skill["strategies"]} == {"MA_Crossover", "RSI", "MACD", "BB"}
    assert all(r["weight"] == 0.0 and r["reason"] for r in skill["strategies"])
    assert skill["model"]["weight"] == 0.0 and "oos_auc_ci_low" in skill["model"]["reason"]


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


def test_hopefx_brain_reads_the_real_registry_for_ml_skill():
    """No stub: the registry's active entry records no AUC bound, so weight 0."""
    import brain.hopefx_brain as hb

    b = hb.HOPEFXBrain()
    b.inject(ml_predictor=_LongPredictor())
    d = b.process_bar(_ohlcv(), symbol="XAUUSD")
    assert d.action == "hold" and "ml_no_skill(long)" in d.reason, d.to_dict()


class _Manager:
    """A StrategyManager holding one strategy that always says BUY."""

    def __init__(self, strategy):
        self._s = strategy

    def list_strategies(self):
        return ["mean_reversion", "breakout", "smc_ict", "ema_crossover"]

    def get_strategy(self, name):
        return self._s


class _BuyNow:
    def generate_signal(self, ohlcv):
        return {"type": "BUY", "confidence": 0.95}


def test_hopefx_brain_does_not_trade_an_unskilled_strategy():
    import brain.hopefx_brain as hb

    b = hb.HOPEFXBrain()
    b.inject(strategy_manager=_Manager(_BuyNow()))
    b._get_predictor = lambda: None  # type: ignore[method-assign]
    d = b.process_bar(_ohlcv(), symbol="XAUUSD")
    assert d.action == "hold", d.to_dict()
    assert "strategy_no_skill" in d.reason, d.reason
    assert d.strategy_signal == "neutral"


def test_hopefx_brain_strategy_skill_is_zero_without_a_manager():
    import brain.hopefx_brain as hb

    cw = hb.HOPEFXBrain()._strategy_skill("rsi_strategy")
    assert cw.weight == 0.0 and "unmeasured" in cw.reason


class _NeutralPredictor:
    def predict(self, ohlcv, macro_df=None, symbol="XAUUSD"):
        return {"probability": 0.5, "confidence": 0.0, "abstain": True, "direction": "neutral"}


class _ConfidentLSTM:
    def is_available(self):
        return True

    def predict(self, ohlcv, macro_df=None, symbol="XAUUSD"):
        return {"probability": 0.95, "abstain": False}


def test_hopefx_brain_lstm_blend_needs_measured_skill(monkeypatch):
    """HOPEFXBrain had its OWN LSTM blend at LSTM_SIGNAL_WEIGHT — the signal
    engine's was skill-gated in the first pass, this one was not. With the
    weight at 0.5, an unmeasured LSTM saying 0.95 turned a neutral model
    into a LONG."""
    import brain.hopefx_brain as hb
    import ml.lstm_signal_layer as lsl
    from ml.component_skill import ComponentWeight

    monkeypatch.setattr(lsl, "LSTM_SIGNAL_WEIGHT", 0.5)
    b = hb.HOPEFXBrain()
    b.inject(ml_predictor=_NeutralPredictor(), lstm_layer=_ConfidentLSTM())
    b._ml_skill = lambda: ComponentWeight("model", 0.1, True, "skilled")  # type: ignore[method-assign]
    d = b.process_bar(_ohlcv(), symbol="XAUUSD")
    assert d.action == "hold", d.to_dict()
    assert d.ml_probability == pytest.approx(0.5), d.to_dict()


def test_hopefx_brain_lstm_blend_applies_with_measured_skill(monkeypatch):
    import brain.hopefx_brain as hb
    import ml.lstm_signal_layer as lsl
    from ml.component_skill import ComponentWeight

    monkeypatch.setattr(lsl, "LSTM_SIGNAL_WEIGHT", 0.5)
    b = hb.HOPEFXBrain()
    b.inject(ml_predictor=_NeutralPredictor(), lstm_layer=_ConfidentLSTM())
    b._ml_skill = lambda: ComponentWeight("model", 0.1, True, "skilled")  # type: ignore[method-assign]
    b._component_skill = lambda name: ComponentWeight(name, 0.1, True, "skilled")  # type: ignore[method-assign]
    d = b.process_bar(_ohlcv(), symbol="XAUUSD")
    assert d.ml_probability == pytest.approx(0.725), d.to_dict()


class _SpySelector:
    """Wraps a real AdaptiveEdgeSelector and records every snapshot it is given."""

    def __init__(self):
        from strategies.adaptive_edge_selector import AdaptiveEdgeSelector

        self.inner = AdaptiveEdgeSelector()
        self.snaps: list = []
        self.decisions: list = []

    def select(self, snap):
        self.snaps.append(snap)
        d = self.inner.select(snap)
        self.decisions.append(d)
        return d


def _trend(n=200):
    close = 2000 + np.arange(n) * 3.0 + np.random.default_rng(0).normal(0, 1, n)
    return pd.DataFrame(
        {"open": close - 1, "high": close + 2, "low": close - 2, "close": close, "volume": np.linspace(1e3, 3e3, n)}
    )


def test_edge_selector_is_fed_the_bar_s_indicators_not_placeholders():
    """HOPEFXBrain built the selector's snapshot with adx=0, rsi=50 and
    volume_delta=0 for every bar, so the selector's first gate ("cone low and
    ADX weak") skipped on every call — on a series rising 3/bar for 200 bars
    it reported ``adx_weak=0.0``. A component that cannot see the market
    returns a constant."""
    import brain.hopefx_brain as hb

    spy = _SpySelector()
    b = hb.HOPEFXBrain()
    b.inject(edge_selector=spy)
    b.process_bar(_trend(), symbol="XAUUSD")

    assert spy.snaps, "the edge selector was never consulted"
    snap = spy.snaps[-1]
    assert snap.adx > spy.inner.adx_trend, snap
    assert snap.rsi > 70.0, snap
    assert snap.volume_delta > 0.0, snap


def test_edge_selector_confidence_boost_needs_measured_skill():
    """The selector's confidence above 80 added up to +0.10 to the final
    confidence by constant; it has no out-of-sample record, so weight 0."""
    import brain.hopefx_brain as hb
    from ml.component_skill import ComponentWeight
    from strategies.adaptive_edge_selector import EdgeDecision

    class _Confident:
        def select(self, snap):
            return EdgeDecision(
                regime="trending_up",
                edge="sniper",
                confidence=100,
                reason="test",
                action="buy",
                strategy_name="breakout",
            )

    b = hb.HOPEFXBrain()
    b.inject(ml_predictor=_LongPredictor(), edge_selector=_Confident())
    b._ml_skill = lambda: ComponentWeight("model", 0.1, True, "skilled")  # type: ignore[method-assign]
    d = b.process_bar(_ohlcv(), symbol="XAUUSD")
    assert "edge_boost" not in d.reason, d.reason
    assert "edge_no_skill" in d.reason, d.reason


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
    scorer = _Scorer()
    engine._predictor = scorer
    engine._get_online_learner = lambda: SimpleNamespace(predict_proba=lambda o: 0.99)  # type: ignore[method-assign]
    engine._check_model_staleness = lambda: False  # type: ignore[method-assign]
    engine._build_features = (  # type: ignore[method-assign]
        lambda ohlcv, macro_df, mtf_df, symbol: pd.DataFrame({"f": [1.0]}, index=ohlcv.index[-1:])
    )

    # The committed artifact is LEAKAGE_CONTAMINATED and is correctly refused, which
    # returns before the blend/nudge stage. These tests exercise that stage, so
    # they supply an eligible verdict the same way test_ml_live_inference does.
    from ml.model_eligibility import ModelEligibility

    eligible = ModelEligibility(allowed=True, code="eligible", reason="test fixture", model="v")
    # _get_predictor() swaps in the process-wide predictor unless it is patched,
    # which would silently replace this fake with the committed artifact.
    with (
        patch("ml.live_inference.get_advanced_predictor", return_value=scorer),
        patch("ml.model_eligibility.active_model_eligibility", return_value=eligible),
    ):
        res = engine.predict(daily, symbol="XAU_USD")

    assert res["probability"] == pytest.approx(0.5), res
    assert res["online_active"] is False
    assert res["online_probability"] == pytest.approx(0.99)
    assert res["online_weight"] == 0.0


def test_inference_engine_does_not_apply_an_unmeasured_data_layer_nudge():
    """News sentiment, order-flow imbalance and trade pressure were added to the
    calibrated probability at fixed coefficients (up to ±0.022) — enough to
    move a 0.54 across a 0.55 long threshold — with no out-of-sample record.
    The nudge is still computed and reported; it is applied only by skill."""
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
    scorer = _Scorer()
    engine._predictor = scorer
    engine._get_online_learner = lambda: None  # type: ignore[method-assign]
    engine._check_model_staleness = lambda: False  # type: ignore[method-assign]
    engine._get_data_layer_nudge = lambda: 0.022  # type: ignore[method-assign]
    engine._build_features = (  # type: ignore[method-assign]
        lambda ohlcv, macro_df, mtf_df, symbol: pd.DataFrame({"f": [1.0]}, index=ohlcv.index[-1:])
    )

    # The committed artifact is LEAKAGE_CONTAMINATED and is correctly refused, which
    # returns before the blend/nudge stage. These tests exercise that stage, so
    # they supply an eligible verdict the same way test_ml_live_inference does.
    from ml.model_eligibility import ModelEligibility

    eligible = ModelEligibility(allowed=True, code="eligible", reason="test fixture", model="v")
    # _get_predictor() swaps in the process-wide predictor unless it is patched,
    # which would silently replace this fake with the committed artifact.
    with (
        patch("ml.live_inference.get_advanced_predictor", return_value=scorer),
        patch("ml.model_eligibility.active_model_eligibility", return_value=eligible),
    ):
        res = engine.predict(daily, symbol="XAU_USD")

    assert res["dl_nudge"] == 0.0, res
    assert res["dl_nudge_view"] == pytest.approx(0.022)
    assert "unmeasured" in res["dl_nudge_weight_reason"]
    assert res["direction"] == "neutral" and res["confidence"] == 0.0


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

    # The legacy direct hybrid/advanced routes are not serving paths (see the
    # _compute_ml_probability docstring). Neither the hybrid's 0.9 nor the
    # advanced route's 0.5 may be served as a model opinion; the quality-gated
    # engine refuses and returns neutral with version "none".
    assert (prob, version) == (0.5, "none")


# ── HopeFXEngine: nuclear signals need measured skill ─────────────────────────


def test_an_unmeasured_nuclear_signal_is_not_executed(monkeypatch):
    import hopefx_engine
    import kill_switch

    monkeypatch.setattr(kill_switch, "kill_switch", SimpleNamespace(is_active=lambda: False))
    engine = hopefx_engine.HopeFXEngine.__new__(hopefx_engine.HopeFXEngine)
    engine.primary_symbol = "XAUUSD"
    # __init__ always sets this from TRADING_MODE; __new__ skips it.
    engine.trading_mode = "paper"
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


# ── HOPEFXDecisionEngine Phase 2: the ML view is a vote, not an override ──────


def _phase2_engine(ml_view: dict, ml_weight: float):
    """A decision engine whose Phase 2 sees ``ml_view`` from a model of weight ``ml_weight``."""
    from unittest.mock import MagicMock

    from core.decision.HOPEFXDecisionEngine import HOPEFXDecisionEngine
    from ml.component_skill import ComponentWeight

    ml = MagicMock()
    ml.predict.return_value = ml_view
    eng = HOPEFXDecisionEngine(MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock(), ml_predictor=ml)
    eng._build_ohlcv_df = lambda data: MagicMock()  # type: ignore[method-assign]
    eng._apply_phase_stores = lambda prob, ctx: prob  # type: ignore[method-assign]
    eng._ml_skill = lambda: ComponentWeight(  # type: ignore[method-assign]
        "model", ml_weight, ml_weight > 0, "skilled" if ml_weight > 0 else "no skill"
    )
    return eng


def _phase2(eng, direction: str, base_conf: float):
    import datetime as _dt

    from core.decision.HOPEFXDecisionEngine import DecisionContext, DecisionOutcome, DecisionPhase, DecisionResult

    res = DecisionResult(
        decision_id="t",
        symbol="XAUUSD",
        timestamp=_dt.datetime.now(_dt.timezone.utc),
        phase_reached=list(DecisionPhase)[0],
        outcome=list(DecisionOutcome)[0],
    )
    out = asyncio.run(
        eng._phase2_ml(
            DecisionContext(symbol="XAUUSD", data={}), {"direction": direction, "confidence": base_conf}, res
        )
    )
    return out, res


def test_phase2_an_ml_view_against_the_signal_does_not_approve_it():
    """The model saying SHORT with confidence 0.8 used to set prob = 0.8 and
    approve a BUY: Phase 2 read ``confidence`` and never ``direction``, so the
    stronger the model disagreed, the more certainly the trade went through."""
    eng = _phase2_engine({"direction": "short", "confidence": 0.8, "probability": 0.1, "fallback": False}, 0.1)
    out, res = _phase2(eng, "BUY", 0.7)
    assert out is None, res
    assert "ml_disagrees" in (res.abstention_reason or ""), res.abstention_reason


def test_phase2_an_unskilled_model_cannot_raise_confidence():
    """An unmeasured model replaced the skill-weighted strategy confidence
    with its own — a weight of 1 by fiat. It may still veto (a filter is not
    loosened), but it may not lift a signal above what earned it."""
    eng = _phase2_engine({"direction": "long", "confidence": 0.95, "probability": 0.9, "fallback": False}, 0.0)
    out, res = _phase2(eng, "BUY", 0.6)
    assert out == pytest.approx(0.6), res
    assert res.ml_probability == pytest.approx(0.6)


def test_phase2_an_unskilled_model_can_still_veto():
    eng = _phase2_engine({"direction": "long", "confidence": 0.05, "probability": 0.53, "fallback": False}, 0.0)
    out, _ = _phase2(eng, "BUY", 0.9)
    assert out is None


def test_phase2_a_skilled_agreeing_model_sets_the_probability():
    eng = _phase2_engine({"direction": "long", "confidence": 0.91, "probability": 0.9, "fallback": False}, 0.1)
    out, _ = _phase2(eng, "BUY", 0.6)
    assert out == pytest.approx(0.91)


def test_phase2_reads_the_real_registry_for_ml_skill():
    """No stub: the active registry entry records no AUC bound, so weight 0."""
    from unittest.mock import MagicMock

    from core.decision.HOPEFXDecisionEngine import HOPEFXDecisionEngine

    eng = HOPEFXDecisionEngine(MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock(), ml_predictor=None)
    cw = eng._ml_skill()
    assert cw.weight == 0.0 and cw.reason


# ── signal-engine stores: online and deep-ensemble blends need skill too ──────


@pytest.mark.parametrize(
    ("getter", "fn", "attr"),
    [
        ("_get_online_learner_store", "_apply_online_blend", "is_ready"),
        ("_get_deep_ensemble_store", "_apply_deep_ensemble_blend", "is_active"),
    ],
)
def test_signal_engine_store_blends_need_measured_skill(monkeypatch, getter, fn, attr):
    """With their feature flag on, both stores blended by their own fixed
    internal weight; neither has an out-of-sample record, so weight 0."""
    import core.signal_engine as se

    store = SimpleNamespace(blend=lambda prob, df: 0.95, **{attr: True})
    monkeypatch.setattr(se, getter, lambda: store)

    assert getattr(se, fn)(0.6, None, "XAUUSD") == pytest.approx(0.6)


def test_signal_engine_anomaly_weighting_is_not_skill_gated(monkeypatch):
    """Anomaly weighting only shrinks toward neutral — a dampener, not a
    directional vote — so it keeps working without a skill record."""
    import core.signal_engine as se

    monkeypatch.setattr(se, "_get_anomaly_store", lambda: SimpleNamespace(update_and_score=lambda df: 0.5))
    assert se._apply_anomaly_weighting(0.7, None, "XAUUSD") == pytest.approx(0.6)


def test_a_non_serving_record_is_reported_with_its_state_not_as_absent():
    """A quarantined incumbent is a record, not an absence.

    The report has two different answers — "nothing is registered" and "the
    registered record may not serve" — and a surface that collapses them tells
    an operator to go and find a model when the evidence is already on file.
    This asserts the state travels with the verdict, so the next reader can
    tell which of the two they are looking at.
    """
    from ml.component_skill import active_model_weight
    from ml.model_registry import get_registry

    registry = get_registry()
    declared = registry.declared_identity()
    if declared is None:
        pytest.skip("this tree declares no registry identity")
    if registry.active_version() is not None:
        pytest.skip("this tree has a serving model; the non-serving path is not reached")

    name, _path, entry = declared
    reported = active_model_weight()

    assert reported.weight == 0.0 and reported.passed is False, reported
    assert reported.name == name
    assert f"state={entry.get('state')!r}" in reported.reason, reported.reason
    assert "oos_auc_ci_low" in reported.reason, reported.reason
    assert reported.identity == entry.get("sha256")


# ── the check that makes the ledger's own rule enforceable ───────────────────
#
# The ledger binds each weight to the sha256 of the component's source, so an
# edit to a strategy VOIDS its weight until `scripts/measure_component_skill.py`
# runs again — and nothing was running that check. Measured 2026-10-16 on a
# pristine `d930106` worktree: the committed ledger named
# `strategies/ma_crossover.py` at `d20e310a…` while the file was `4eeed2ec…`,
# because `ee01415` ("MA crossover confidence dead-lock fixed") edited it six
# commits earlier. The drift stayed invisible because no hook, no CI step and no
# workflow names the script; the only thing that noticed was the test above, and
# only when the coverage gate happened to map a module to a test list that
# included this file.
#
# The hook is asserted here as well as wired in `.pre-commit-config.yaml`,
# because a gate that exists only in that file is one rename away from not
# existing at all.


def test_the_ledger_check_is_wired_into_the_commit_path():
    import yaml

    repo = Path(__file__).resolve().parents[2]
    config = yaml.safe_load((repo / ".pre-commit-config.yaml").read_text(encoding="utf-8"))
    hooks = [hook for entry in config["repos"] for hook in entry.get("hooks", [])]
    wired = [hook for hook in hooks if "measure_component_skill.py" in str(hook.get("entry", ""))]

    assert wired, "scripts/measure_component_skill.py is wired into no pre-commit hook"
    hook = wired[0]
    assert "--check" in hook["entry"], hook["entry"]
    assert hook.get("pass_filenames") is False, "the check reads the ledger, not the staged subset"
    assert "pre-commit" in (hook.get("stages") or []), hook.get("stages")
    files = hook.get("files", "")
    # The three triggers that can void a weight: the source of a component, the
    # rule that turns metrics into a weight, and the ledger itself.
    for scope in ("strategies/", "ml/component_skill_ledger", "ml/oos_skill"):
        assert scope in files, f"a change under {scope} must run the check: {files}"


def test_the_check_refuses_a_ledger_whose_source_moved(tmp_path):
    """The refusal itself, driven rather than read: it is what the hook runs."""
    import subprocess
    import sys

    repo = Path(__file__).resolve().parents[2]
    ledger = json.loads((repo / "ml" / "component_skill_ledger.json").read_text(encoding="utf-8"))
    component = ledger["components"]["SMCICTStrategy"]
    component["identity"] = "0" * 64  # the recorded source digest, moved on purpose
    tampered = tmp_path / "component_skill_ledger.json"
    tampered.write_text(json.dumps(ledger, indent=1), encoding="utf-8")

    proc = subprocess.run(
        [sys.executable, str(repo / "scripts" / "measure_component_skill.py"), "--check", "--out", str(tampered)],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )

    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "SMCICTStrategy" in proc.stdout, proc.stdout
    assert "void until re-measured" in proc.stdout, proc.stdout
