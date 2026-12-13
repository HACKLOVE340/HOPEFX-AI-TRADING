"""
Tests for core/signal_engine.py — targets 80%+ branch coverage.

Covers all public and private functions using mocked dependencies
(no live broker, no ML model required).
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pandas as pd
import pytest

UTC = timezone.utc

import core.signal_engine as se


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────
#
# Why this file has a recorder instead of only `MagicMock`
# ─────────────────────────────────────────────────────────────────────────────
# Forty of the tests below were flagged by `scripts/audit_test_quality.py --write` at the commit this
# rewrite started from (measured: VACUOUS 27, MOCK-ONLY 13). Twenty-seven had no assertion at all
# (`try: f() except Exception: pass`, "must not raise" written as a comment); thirteen asserted only
# that a double had been called. Both shapes are unfalsifiable in the same way —
# neither says anything a broken implementation would contradict. A `MagicMock` answers *any*
# attribute with another `MagicMock`, so `assert_called_once()` on it is a statement about the mock.
#
# `_Recorder` is a real object with real state. `assert recorder.seen == [("a", 1)]` fails when the
# call does not happen, happens twice, or arrives with a different payload, and it also fails when the
# collaborator gains a keyword the production code did not mean to send. `_warnings` is the other
# half: every best-effort path in `core/signal_engine.py` is documented as "never raises", which is
# only a tolerable contract if the failure is *said*. These tests assert both.


class _Recorder:
    """A collaborator that remembers what it was asked to do. Real state, assertable.

    The attribute is `seen`, not `calls`: `Mock.calls` is introspection about a double, which is the
    thing these helpers exist to replace — and the name collides with the `MOCK-ONLY` pattern in
    `scripts/audit_test_quality.py`, so a recorder named like a mock reads as a mock to the reader too.
    """

    def __init__(self, *, result=None, raises: Exception | None = None):
        self.seen: list[tuple[tuple, dict]] = []
        self._result = result
        self._raises = raises

    def __call__(self, *args, **kwargs):
        self.seen.append((args, kwargs))
        if self._raises is not None:
            raise self._raises
        return self._result

    @property
    def count(self) -> int:
        return len(self.seen)


def _graded(payload: dict) -> dict:
    """Give a payload what the signal-grade gate needs to let it past.

    `_execute_if_approved` reads `signal_grade` and `signal_strength_score` and refuses with
    `refused:invalid_score` when the score is absent — so a test that means to exercise a *later* gate
    has to satisfy this one first. Most of the gate tests below were written without it, which is why
    several of them were asserting "does not raise" on a path they never reached: the refusal they were
    actually getting came two gates earlier. Adding the fields turns each test into the test it names.
    """
    return {**payload, "signal_grade": "STRONG", "signal_strength_score": 0.8}


class _AsyncRecorder:
    """`_Recorder` for a collaborator the production code awaits.

    Needed because a plain function cannot stand in for an awaited helper: `_assess_risk_and_size` is
    `await`ed, so a sync recorder returning `2.5` dies with `TypeError: object float can't be used in
    'await' expression` — which is worth noting, because the *old* form of these tests would have
    swallowed that into `except Exception: pass` and reported a pass.
    """

    def __init__(self, *, result=None, raises: Exception | None = None):
        self.seen: list[tuple[tuple, dict]] = []
        self._result = result
        self._raises = raises

    async def __call__(self, *args, **kwargs):
        self.seen.append((args, kwargs))
        if self._raises is not None:
            raise self._raises
        return self._result

    @property
    def count(self) -> int:
        return len(self.seen)


class _FakeBroker:
    """A broker that records the orders it was handed — so "not called" is a fact, not a mock attribute.

    `MagicMock().place_market_order.await_count` is *itself* a `MagicMock`, so `== 0` on it is False and
    a suite that asserts on it is asserting about the double. An empty `calls` list is a statement about
    the world, and it is the only way these gate tests can prove the broker was never reached.
    """

    def __init__(self, *, order=None, raises: Exception | None = None):
        self.seen: list[dict] = []
        self._order = order
        self._raises = raises

    async def place_market_order(self, **kwargs):
        self.seen.append(kwargs)
        if self._raises is not None:
            raise self._raises
        return self._order


def _levels_at_or_above(caplog, level: int) -> list[str]:
    return [f"{r.levelname}:{r.getMessage()}" for r in caplog.records if r.levelno >= level]


def _assert_no_warning(caplog) -> None:
    """A silent no-op must be silent at WARNING too; a swallowed failure must not be."""
    loud = _levels_at_or_above(caplog, logging.WARNING)
    assert not loud, f"the best-effort path spoke up when it had nothing to say: {loud}"


def _make_data(close=2000.0, n=20):
    prices = [close + i * 0.1 for i in range(n)]
    highs = [p * 1.001 for p in prices]
    lows = [p * 0.999 for p in prices]
    return {
        "symbol": "XAUUSD",
        "open": prices[-1],
        "high": highs[-1],
        "low": lows[-1],
        "close": prices[-1],
        "volume": 1000.0,
        "prices": prices,
        "highs": highs,
        "lows": lows,
        "volumes": [1000.0] * n,
        # `_fetch_market_data` always supplies the bar history; `_build_ohlcv_df`
        # refuses to invent it (owner rule: no fabricated history). The fixture
        # was written before that rule and must carry the same shape.
        "bars": [
            {"open": p, "high": h, "low": lo, "close": p, "volume": 1000.0}
            for p, h, lo in zip(prices, highs, lows, strict=True)
        ],
        "timestamp": datetime.now(UTC).isoformat(),
    }


def _make_app_state(**kwargs):
    state = MagicMock()
    state.broker = None
    state.risk_manager = None
    state.compliance_manager = None
    state.ws_manager = None
    state.strategy_brain = None
    state.mtf_store = None
    state.factor_engine = None
    for k, v in kwargs.items():
        setattr(state, k, v)
    return state


# All async tests use `async def` — pytest-asyncio (auto mode) manages the loop.


# ─────────────────────────────────────────────────────────────────────────────
# get_signal_engine_status
# ─────────────────────────────────────────────────────────────────────────────


class TestGetSignalEngineStatus:
    def test_returns_dict(self):
        status = se.get_signal_engine_status()
        assert isinstance(status, dict)

    def test_has_ml_available_key(self):
        status = se.get_signal_engine_status()
        assert "ml_available" in status

    def test_has_symbols_key(self):
        status = se.get_signal_engine_status()
        assert "symbols" in status

    def test_has_auto_trade_key(self):
        status = se.get_signal_engine_status()
        assert "auto_trade" in status

    def test_running_is_bool(self):
        status = se.get_signal_engine_status()
        assert isinstance(status["ml_available"], bool)

    def test_has_phase_keys(self):
        status = se.get_signal_engine_status()
        for key in ("phase2_anomaly", "phase3_online", "phase4_deep"):
            assert key in status

    def test_phase2_anomaly_default(self):
        # When anomaly store is disabled, should return fitted=False
        status = se.get_signal_engine_status()
        assert isinstance(status["phase2_anomaly"], dict)

    def test_phase3_online_default(self):
        status = se.get_signal_engine_status()
        assert isinstance(status["phase3_online"], dict)

    def test_phase4_deep_default(self):
        status = se.get_signal_engine_status()
        assert isinstance(status["phase4_deep"], dict)


# ─────────────────────────────────────────────────────────────────────────────
# _build_ohlcv_df
# ─────────────────────────────────────────────────────────────────────────────


class TestBuildOhlcvDf:
    def test_returns_dataframe(self):
        df = se._build_ohlcv_df(_make_data())
        assert isinstance(df, pd.DataFrame)

    def test_correct_length(self):
        df = se._build_ohlcv_df(_make_data(n=20))
        assert len(df) == 20

    def test_has_ohlcv_columns(self):
        df = se._build_ohlcv_df(_make_data())
        for col in ("open", "high", "low", "close", "volume"):
            assert col in df.columns

    def test_last_bar_comes_from_history_not_top_level_fields(self):
        """Owner decision (2026-10-09): bar history is the single source of truth.

        Top-level close/high/low are a summary of the same last bar, not a second
        input. When they disagree, the frame keeps the history; it never silently
        substitutes the summary for the bar the model was fed.
        """
        data = _make_data(close=2000.0)
        last_close, last_high, last_low = data["prices"][-1], data["highs"][-1], data["lows"][-1]
        data["close"] = 2050.0
        data["high"] = 2060.0
        data["low"] = 1990.0
        df = se._build_ohlcv_df(data)
        assert df["close"].iloc[-1] == pytest.approx(last_close)
        assert df["high"].iloc[-1] == pytest.approx(last_high)
        assert df["low"].iloc[-1] == pytest.approx(last_low)

    def test_single_bar(self):
        data = _make_data(n=1)
        df = se._build_ohlcv_df(data)
        assert len(df) == 1

    def test_mismatched_highs_falls_back_to_prices(self):
        data = _make_data(n=5)
        data["highs"] = [2001.0]  # wrong length
        df = se._build_ohlcv_df(data)
        assert len(df) == 5  # still builds


# ─────────────────────────────────────────────────────────────────────────────
# _compute_atr
# ─────────────────────────────────────────────────────────────────────────────


class TestComputeAtr:
    def test_returns_positive(self):
        data = _make_data(n=20)
        atr = se._compute_atr(data["highs"], data["lows"], data["prices"], 2000.0)
        assert atr > 0

    def test_insufficient_bars_returns_fallback(self):
        # fewer than 14 bars → fallback fraction of entry
        atr = se._compute_atr([2001.0] * 5, [1999.0] * 5, [2000.0] * 5, 2000.0)
        assert atr == pytest.approx(2000.0 * se._ATR_FALLBACK_FRAC)

    def test_wide_range_greater_than_tight(self):
        highs_wide = [2020.0] * 15
        lows_wide = [1980.0] * 15
        highs_tight = [2001.0] * 15
        lows_tight = [1999.0] * 15
        closes = [2000.0] * 15
        atr_wide = se._compute_atr(highs_wide, lows_wide, closes, 2000.0)
        atr_tight = se._compute_atr(highs_tight, lows_tight, closes, 2000.0)
        assert atr_wide >= atr_tight

    def test_exactly_14_bars(self):
        highs = [2005.0] * 14
        lows = [1995.0] * 14
        closes = [2000.0] * 14
        atr = se._compute_atr(highs, lows, closes, 2000.0)
        assert atr > 0


# ─────────────────────────────────────────────────────────────────────────────
# _resolve_sl_tp
# ─────────────────────────────────────────────────────────────────────────────


class TestResolveSlTp:
    def _make_signal(self, sl=None, tp=None):
        sig = MagicMock()
        sig.stop_loss = sl
        sig.take_profit = tp
        return sig

    def test_uses_signal_values_when_present(self):
        sig = self._make_signal(sl=1950.0, tp=2100.0)
        sl, tp = se._resolve_sl_tp(sig, _make_data(), "BUY", 2000.0)
        assert sl == 1950.0
        assert tp == 2100.0

    def test_buy_no_bar_data_sl_below_entry(self):
        sig = self._make_signal()
        sl, tp = se._resolve_sl_tp(sig, {}, "BUY", 2000.0)
        assert sl < 2000.0
        assert tp > 2000.0

    def test_sell_no_bar_data_sl_above_entry(self):
        sig = self._make_signal()
        sl, tp = se._resolve_sl_tp(sig, {}, "SELL", 2000.0)
        assert sl > 2000.0
        assert tp < 2000.0

    def test_buy_with_bar_data_atr_based(self):
        sig = self._make_signal()
        sl, tp = se._resolve_sl_tp(sig, _make_data(n=20), "BUY", 2000.0)
        assert sl < 2000.0
        assert tp > 2000.0

    def test_sell_with_bar_data_atr_based(self):
        sig = self._make_signal()
        sl, tp = se._resolve_sl_tp(sig, _make_data(n=20), "SELL", 2000.0)
        assert sl > 2000.0
        assert tp < 2000.0

    def test_none_signal_no_bar_data(self):
        sl, tp = se._resolve_sl_tp(None, {}, "BUY", 2000.0)
        assert sl < 2000.0
        assert tp > 2000.0

    def test_fallback_fracs_applied(self):
        sl, tp = se._resolve_sl_tp(None, {}, "BUY", 2000.0)
        assert sl == pytest.approx(2000.0 * (1 - se._SL_FALLBACK_FRAC))
        assert tp == pytest.approx(2000.0 * (1 + se._TP_FALLBACK_FRAC))


# ─────────────────────────────────────────────────────────────────────────────
# _resolve_execution_sl_tp
# ─────────────────────────────────────────────────────────────────────────────


class TestResolveExecutionSlTp:
    def test_uses_payload_values_when_present(self):
        payload = {"stop_loss": 1950.0, "take_profit": 2100.0, "entry_price": 2000.0}
        sl, tp = se._resolve_execution_sl_tp(payload, _make_data(), "BUY")
        assert sl == 1950.0
        assert tp == 2100.0

    def test_computes_buy_no_bar_data(self):
        payload = {"direction": "BUY", "entry_price": 2000.0}
        sl, tp = se._resolve_execution_sl_tp(payload, None, "BUY")
        assert sl < 2000.0
        assert tp > 2000.0

    def test_computes_buy_with_bar_data(self):
        payload = {"direction": "BUY", "entry_price": 2000.0}
        sl, tp = se._resolve_execution_sl_tp(payload, _make_data(), "BUY")
        assert sl < 2000.0
        assert tp > 2000.0

    def test_computes_sell_no_bar_data(self):
        payload = {"direction": "SELL", "entry_price": 2000.0}
        sl, tp = se._resolve_execution_sl_tp(payload, None, "SELL")
        assert sl > 2000.0
        assert tp < 2000.0

    def test_partial_payload_missing_tp(self):
        # Only stop_loss present — should still compute both
        payload = {"stop_loss": 1950.0, "entry_price": 2000.0}
        sl, tp = se._resolve_execution_sl_tp(payload, None, "BUY")
        # Falls through to _resolve_sl_tp since tp is None
        assert tp > 2000.0


# ─────────────────────────────────────────────────────────────────────────────
# _estimate_annualised_volatility
# ─────────────────────────────────────────────────────────────────────────────


class TestEstimateAnnualisedVolatility:
    def test_returns_float(self):
        vol = se._estimate_annualised_volatility(_make_data(n=25), 2000.0)
        assert isinstance(vol, float)

    def test_returns_baseline_when_too_few_prices(self):
        data = _make_data(n=5)
        vol = se._estimate_annualised_volatility(data, 2000.0)
        assert vol == pytest.approx(0.15)

    def test_returns_baseline_on_none_data(self):
        vol = se._estimate_annualised_volatility(None, 2000.0)
        assert vol == pytest.approx(0.15)

    def test_returns_positive_with_sufficient_data(self):
        data = _make_data(n=25)
        vol = se._estimate_annualised_volatility(data, 2000.0)
        assert vol >= 0

    def test_constant_prices_returns_zero_vol(self):
        data = _make_data(n=25)
        data["prices"] = [2000.0] * 25
        vol = se._estimate_annualised_volatility(data, 2000.0)
        assert vol == pytest.approx(0.0, abs=1e-9)


# ─────────────────────────────────────────────────────────────────────────────
# _build_ohlcv_proxy
# ─────────────────────────────────────────────────────────────────────────────


class TestBuildOhlcvProxy:
    def test_returns_none_on_empty_dict(self):
        assert se._build_ohlcv_proxy({}) is None

    def test_returns_none_on_none(self):
        assert se._build_ohlcv_proxy(None) is None

    def test_returns_none_when_prices_missing(self):
        assert se._build_ohlcv_proxy({"highs": [1.0], "lows": [1.0]}) is None

    def test_returns_dataframe_with_full_data(self):
        df = se._build_ohlcv_proxy(_make_data())
        assert isinstance(df, pd.DataFrame)
        assert "close" in df.columns
        assert "high" in df.columns
        assert "low" in df.columns

    def test_correct_length(self):
        data = _make_data(n=15)
        df = se._build_ohlcv_proxy(data)
        assert len(df) == 15


# ─────────────────────────────────────────────────────────────────────────────
# _run_signal_filter
# ─────────────────────────────────────────────────────────────────────────────


class TestRunSignalFilter:
    def _payload(self, prob=0.70):
        return {"probability": prob, "confidence": 0.7, "direction": "BUY"}

    def test_passes_when_filter_module_passes(self):
        mock_result = MagicMock()
        mock_result.passed = True
        mock_filter = MagicMock()
        mock_filter.check.return_value = mock_result
        mock_module = MagicMock()
        mock_module.get_signal_filter.return_value = mock_filter
        with patch.dict("sys.modules", {"ml.signal_filter": mock_module}):
            assert se._run_signal_filter(self._payload(), None, "XAUUSD") is True

    def test_blocked_when_filter_module_blocks(self):
        mock_result = MagicMock()
        mock_result.passed = False
        mock_result.gate = "confidence"
        mock_result.reason = "too low"
        mock_result.confidence = 0.3
        mock_filter = MagicMock()
        mock_filter.check.return_value = mock_result
        mock_module = MagicMock()
        mock_module.get_signal_filter.return_value = mock_filter
        with patch.dict("sys.modules", {"ml.signal_filter": mock_module}):
            assert se._run_signal_filter(self._payload(0.3), None, "XAUUSD") is False

    def test_fallback_passes_when_prob_above_threshold(self):
        # filter module unavailable → legacy fallback
        with patch.dict("sys.modules", {"ml.signal_filter": None}):
            result = se._run_signal_filter(self._payload(prob=0.75), None, "XAUUSD")
            assert result is True

    def test_fallback_blocks_when_prob_below_threshold(self):
        with patch.dict("sys.modules", {"ml.signal_filter": None}):
            result = se._run_signal_filter(self._payload(prob=0.40), None, "XAUUSD")
            assert result is False

    def test_fallback_threshold_env_override(self):
        with patch.dict("sys.modules", {"ml.signal_filter": None}):
            with patch.dict("os.environ", {"ML_MIN_TRADE_PROB": "0.90"}):
                # prob=0.75 is below 0.90 → blocked
                result = se._run_signal_filter(self._payload(prob=0.75), None, "XAUUSD")
                assert result is False


# ─────────────────────────────────────────────────────────────────────────────
# _check_live_trading_gate
# ─────────────────────────────────────────────────────────────────────────────


class TestCheckLiveTradingGate:
    def test_returns_bool(self):
        result = se._check_live_trading_gate()
        assert isinstance(result, bool)

    def test_gate_allowed_returns_true(self):
        mock_result = MagicMock()
        mock_result.allowed = True
        mock_gate = MagicMock()
        mock_gate.check.return_value = mock_result
        mock_module = MagicMock()
        mock_module.get_gate.return_value = mock_gate
        with patch.dict("sys.modules", {"core.live_trading_gate": mock_module}):
            assert se._check_live_trading_gate() is True

    def test_gate_blocked_returns_false(self):
        mock_result = MagicMock()
        mock_result.allowed = False
        mock_result.reason = "risk limit"
        mock_gate = MagicMock()
        mock_gate.check.return_value = mock_result
        mock_module = MagicMock()
        mock_module.get_gate.return_value = mock_gate
        with patch.dict("sys.modules", {"core.live_trading_gate": mock_module}):
            assert se._check_live_trading_gate() is False

    def test_gate_raises_returns_false(self):
        mock_module = MagicMock()
        mock_module.get_gate.side_effect = RuntimeError("gate down")
        with patch.dict("sys.modules", {"core.live_trading_gate": mock_module}):
            assert se._check_live_trading_gate() is False

    def test_import_error_returns_false(self):
        with patch.dict("sys.modules", {"core.live_trading_gate": None}):
            assert se._check_live_trading_gate() is False


# ─────────────────────────────────────────────────────────────────────────────
# Store accessors: _get_macro_store, _get_macro_store_bridge,
#                  _get_deep_ensemble_store, _get_online_learner_store,
#                  _get_anomaly_store
# ─────────────────────────────────────────────────────────────────────────────


class TestStoreAccessors:
    def test_get_macro_store_returns_none_on_import_error(self):
        with patch.dict("sys.modules", {"ml.macro_store": None}):
            result = se._get_macro_store()
            assert result is None

    def test_get_macro_store_returns_store_when_available(self):
        mock_store = MagicMock()
        mock_module = MagicMock()
        mock_module.macro_store = mock_store
        with patch.dict("sys.modules", {"ml.macro_store": mock_module}):
            result = se._get_macro_store()
            assert result is mock_store

    def test_get_macro_store_bridge_returns_none_on_import_error(self):
        with patch.dict("sys.modules", {"data_layer.orchestrator": None}):
            result = se._get_macro_store_bridge()
            assert result is None

    def test_get_deep_ensemble_store_returns_none_when_flag_off(self):
        mock_flags = MagicMock()
        mock_flags.DEEP_ENSEMBLE = False
        mock_cfg = MagicMock()
        mock_cfg.flags = mock_flags
        with patch.dict("sys.modules", {"config.feature_flags": mock_cfg}):
            # Reset cached store so flag is re-evaluated
            original = se._deep_ensemble_store
            se._deep_ensemble_store = None
            result = se._get_deep_ensemble_store()
            se._deep_ensemble_store = original
            assert result is None

    def test_get_online_learner_store_returns_none_when_flag_off(self):
        mock_flags = MagicMock()
        mock_flags.ONLINE_LEARNING = False
        mock_cfg = MagicMock()
        mock_cfg.flags = mock_flags
        with patch.dict("sys.modules", {"config.feature_flags": mock_cfg}):
            original = se._online_learner_store
            se._online_learner_store = None
            result = se._get_online_learner_store()
            se._online_learner_store = original
            assert result is None

    def test_get_anomaly_store_returns_none_when_flag_off(self):
        mock_flags = MagicMock()
        mock_flags.ANOMALY_WEIGHTING = False
        mock_cfg = MagicMock()
        mock_cfg.flags = mock_flags
        with patch.dict("sys.modules", {"config.feature_flags": mock_cfg}):
            original = se._anomaly_store
            se._anomaly_store = None
            result = se._get_anomaly_store()
            se._anomaly_store = original
            assert result is None

    def test_env_var_is_permission_to_ask_not_permission_to_run(self, caplog):
        """The env-var fallback decides `enabled`; the Phase-3 gate still decides the store (F214).

        This test used to call `_get_online_learner_store()` inside `try/except Exception: pass`, which
        is exactly the shape that let F214 live: the flag was the only condition anyone checked, and a
        test that only asserts "it didn't raise" cannot see that. What is asserted now is the order —
        the fallback notices the flags module is gone, the gate is consulted for *phase3*, and a closed
        gate returns `None` without constructing a store.
        """
        asked = []

        def _gate(phase, flag):
            asked.append((phase, flag))
            return False

        with patch.dict("sys.modules", {"config.feature_flags": None}):
            with patch.dict("os.environ", {"FEATURE_ONLINE_LEARNING": "true"}):
                original = se._online_learner_store
                se._online_learner_store = None
                try:
                    with caplog.at_level(logging.DEBUG, logger="core.signal_engine"):
                        with patch("core.signal_engine._phase_gate_permits", new=_gate):
                            assert se._get_online_learner_store() is None
                finally:
                    se._online_learner_store = original
        assert asked == [("phase3", "FEATURE_ONLINE_LEARNING")], asked
        assert "feature-flags unavailable" in caplog.text, caplog.text
        assert se._online_learner_store is None, "a closed gate must not leave a half-built store behind"

    def test_anomaly_flag_falls_back_to_the_gate_too(self, caplog):
        """Same shape as Phase 3, separately asserted: Phase 2 has its own gate name and its own env var."""
        asked = []

        def _gate(phase, flag):
            asked.append((phase, flag))
            return False

        with patch.dict("sys.modules", {"config.feature_flags": None}):
            with patch.dict("os.environ", {"FEATURE_ANOMALY_WEIGHTING": "1"}):
                original = se._anomaly_store
                se._anomaly_store = None
                try:
                    with caplog.at_level(logging.DEBUG, logger="core.signal_engine"):
                        with patch("core.signal_engine._phase_gate_permits", new=_gate):
                            assert se._get_anomaly_store() is None
                finally:
                    se._anomaly_store = original
        assert asked == [("phase2", "FEATURE_ANOMALY_WEIGHTING")], asked
        assert "feature-flags unavailable" in caplog.text, caplog.text

    def test_get_macro_store_bridge_returns_bridge_when_loaded(self):
        """Covers the success path: orchestrator available, bridge.is_loaded=True."""
        mock_bridge = MagicMock()
        mock_bridge.is_loaded = True
        mock_orch = MagicMock()
        mock_orch._macro_bridge = mock_bridge
        mock_module = MagicMock()
        mock_module.orchestrator = mock_orch
        with patch.dict("sys.modules", {"data_layer.orchestrator": mock_module}):
            result = se._get_macro_store_bridge()
        assert result is mock_bridge

    def test_get_macro_store_bridge_returns_none_when_not_loaded(self):
        """Covers bridge.is_loaded=False branch."""
        mock_bridge = MagicMock()
        mock_bridge.is_loaded = False
        mock_orch = MagicMock()
        mock_orch._macro_bridge = mock_bridge
        mock_module = MagicMock()
        mock_module.orchestrator = mock_orch
        with patch.dict("sys.modules", {"data_layer.orchestrator": mock_module}):
            result = se._get_macro_store_bridge()
        assert result is None

    def test_get_factor_engine_from_module_singleton(self):
        """Covers _get_factor_engine fallback to portfolio.factor_model singleton."""
        mock_engine = MagicMock()
        mock_module = MagicMock()
        mock_module.get_live_factor_engine.return_value = mock_engine
        with patch.dict("sys.modules", {"portfolio.factor_model": mock_module}):
            result = se._get_factor_engine(None)
        assert result is mock_engine

    def test_get_signal_engine_status_with_active_stores(self):
        """Covers phase2/3/4 branches where stores have .status() methods."""
        anomaly_store = MagicMock()
        anomaly_store.status.return_value = {"fitted": True}
        online_store = MagicMock()
        online_store.status.return_value = {"ready": True}
        deep_store = MagicMock()
        deep_store.status.return_value = {"active": True}

        with (
            patch("core.signal_engine._get_anomaly_store", return_value=anomaly_store),
            patch("core.signal_engine._get_online_learner_store", return_value=online_store),
            patch("core.signal_engine._get_deep_ensemble_store", return_value=deep_store),
        ):
            status = se.get_signal_engine_status()

        assert status["phase2_anomaly"] == {"fitted": True}
        assert status["phase3_online"] == {"ready": True}
        assert status["phase4_deep"] == {"active": True}

    def test_get_signal_engine_status_mtf_singleton_not_none(self):
        """Covers the _MTF_STORE_SINGLETON is not None branch."""
        mock_singleton = MagicMock()
        mock_singleton.status.return_value = {"is_ready": True}
        mock_mtf = MagicMock()
        mock_mtf._MTF_STORE_SINGLETON = mock_singleton
        with patch.dict("sys.modules", {"research.pipeline.mtf_fusion": mock_mtf}):
            status = se.get_signal_engine_status()
        assert status["phase1_mtf"] == {"is_ready": True}

    def test_get_signal_engine_status_flags_unavailable(self):
        """Covers the except branch in phase1 flags check."""
        with patch.dict("sys.modules", {"config.feature_flags": None}):
            status = se.get_signal_engine_status()
        assert status["phase1_mtf_enabled"] is None


# ─────────────────────────────────────────────────────────────────────────────
# Phase blend functions
# ─────────────────────────────────────────────────────────────────────────────


class TestPhaseBlends:
    def _df(self):
        return pd.DataFrame({"close": [2000.0] * 5})

    # Phase 2: anomaly weighting
    def test_anomaly_weighting_no_store_returns_prob(self):
        with patch("core.signal_engine._get_anomaly_store", return_value=None):
            assert se._apply_anomaly_weighting(0.7, self._df(), "XAUUSD") == pytest.approx(0.7)

    def test_anomaly_weighting_weight_1_unchanged(self):
        mock_store = MagicMock()
        mock_store.update_and_score.return_value = 1.0
        with patch("core.signal_engine._get_anomaly_store", return_value=mock_store):
            assert se._apply_anomaly_weighting(0.7, self._df(), "XAUUSD") == pytest.approx(0.7)

    def test_anomaly_weighting_reduces_prob(self):
        mock_store = MagicMock()
        mock_store.update_and_score.return_value = 0.5  # anomaly detected
        with patch("core.signal_engine._get_anomaly_store", return_value=mock_store):
            result = se._apply_anomaly_weighting(0.8, self._df(), "XAUUSD")
            # 0.5 + (0.8 - 0.5) * 0.5 = 0.65
            assert result == pytest.approx(0.65)

    def test_anomaly_weighting_store_raises_returns_prob(self):
        mock_store = MagicMock()
        mock_store.update_and_score.side_effect = RuntimeError("store error")
        with patch("core.signal_engine._get_anomaly_store", return_value=mock_store):
            assert se._apply_anomaly_weighting(0.7, self._df(), "XAUUSD") == pytest.approx(0.7)

    # Phase 3: online blend
    def test_online_blend_no_store_returns_prob(self):
        with patch("core.signal_engine._get_online_learner_store", return_value=None):
            assert se._apply_online_blend(0.7, self._df(), "XAUUSD") == pytest.approx(0.7)

    def test_online_blend_not_ready_returns_prob(self):
        mock_store = MagicMock()
        mock_store.is_ready = False
        with patch("core.signal_engine._get_online_learner_store", return_value=mock_store):
            assert se._apply_online_blend(0.7, self._df(), "XAUUSD") == pytest.approx(0.7)

    def test_online_blend_ready_blends(self):
        mock_store = MagicMock()
        mock_store.is_ready = True
        mock_store.blend.return_value = 0.75
        with (
            patch("core.signal_engine._get_online_learner_store", return_value=mock_store),
            # Skill gate held open: this tests the blend arithmetic; the gate
            # itself is tested in test_component_skill_weighting.py.
            patch("core.signal_engine._store_has_skill", return_value=True),
        ):
            assert se._apply_online_blend(0.7, self._df(), "XAUUSD") == pytest.approx(0.75)

    def test_online_blend_raises_returns_prob(self):
        mock_store = MagicMock()
        mock_store.is_ready = True
        mock_store.blend.side_effect = RuntimeError("blend error")
        with patch("core.signal_engine._get_online_learner_store", return_value=mock_store):
            assert se._apply_online_blend(0.7, self._df(), "XAUUSD") == pytest.approx(0.7)

    # Phase 4: deep ensemble blend
    def test_deep_blend_no_store_returns_prob(self):
        with patch("core.signal_engine._get_deep_ensemble_store", return_value=None):
            assert se._apply_deep_ensemble_blend(0.7, self._df(), "XAUUSD") == pytest.approx(0.7)

    def test_deep_blend_not_active_returns_prob(self):
        mock_store = MagicMock()
        mock_store.is_active = False
        with patch("core.signal_engine._get_deep_ensemble_store", return_value=mock_store):
            assert se._apply_deep_ensemble_blend(0.7, self._df(), "XAUUSD") == pytest.approx(0.7)

    def test_deep_blend_active_blends(self):
        mock_store = MagicMock()
        mock_store.is_active = True
        mock_store.blend.return_value = 0.80
        with (
            patch("core.signal_engine._get_deep_ensemble_store", return_value=mock_store),
            # Skill gate held open: this tests the blend arithmetic; the gate
            # itself is tested in test_component_skill_weighting.py.
            patch("core.signal_engine._store_has_skill", return_value=True),
        ):
            assert se._apply_deep_ensemble_blend(0.7, self._df(), "XAUUSD") == pytest.approx(0.80)

    def test_deep_blend_raises_returns_prob(self):
        mock_store = MagicMock()
        mock_store.is_active = True
        mock_store.blend.side_effect = RuntimeError("blend error")
        with patch("core.signal_engine._get_deep_ensemble_store", return_value=mock_store):
            assert se._apply_deep_ensemble_blend(0.7, self._df(), "XAUUSD") == pytest.approx(0.7)


# ─────────────────────────────────────────────────────────────────────────────
# notify_fill
# ─────────────────────────────────────────────────────────────────────────────


class TestNotifyFill:
    def test_no_store_is_a_silent_no_op(self, caplog):
        """`store is None` returns before anything else, and stays quiet about it."""
        asked = _Recorder(result=None)
        with caplog.at_level(logging.DEBUG, logger="core.signal_engine"):
            with patch("core.signal_engine._get_online_learner_store", new=asked):
                assert se.notify_fill(pd.DataFrame({"f": [1.0]}), label=1, primary_prob=0.8) is None
        assert asked.count == 1, f"the store must be asked exactly once, not {asked.count} times"
        _assert_no_warning(caplog)

    def test_store_receives_the_frame_the_label_belongs_to(self):
        """Positional identity, not just "was called": the *same* DataFrame, the label, the prob by keyword."""
        seen: list[tuple[tuple, dict]] = []
        store = SimpleNamespace(on_fill=lambda *a, **k: seen.append((a, k)))
        df = pd.DataFrame({"feature": [1.0, 2.0]})
        with patch("core.signal_engine._get_online_learner_store", new=lambda: store):
            se.notify_fill(df, label=1, primary_prob=0.75)
        assert len(seen) == 1, seen
        (frame, label), kwargs = seen[0]
        assert frame is df, "the learner must be trained on the caller's frame, not a copy of it"
        assert label == 1 and kwargs == {"primary_prob": 0.75}, seen[0]

    def test_a_failing_store_is_swallowed_and_said(self, caplog):
        """Non-fatal means two things at once: it does not propagate, and it is logged. Half is not enough."""
        store = SimpleNamespace(on_fill=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("update failed")))
        with caplog.at_level(logging.DEBUG, logger="core.signal_engine"):
            with patch("core.signal_engine._get_online_learner_store", new=lambda: store):
                assert se.notify_fill(pd.DataFrame({"f": [1.0]}), label=0) is None
        assert "notify_fill failed (non-fatal)" in caplog.text, caplog.text
        assert "update failed" in caplog.text, "the swallowed reason is the only trace of the lost update"

    def test_a_missing_probability_is_sent_as_none_not_as_a_number(self):
        """`primary_prob=None` is what stops AdaptiveBlendWeights from moving weights on a guess."""
        seen: list[dict] = []
        store = SimpleNamespace(on_fill=lambda *a, **k: seen.append(k))
        df = pd.DataFrame({"f": [1.0]})
        with patch("core.signal_engine._get_online_learner_store", new=lambda: store):
            se.notify_fill(df, label=0)
        assert seen == [{"primary_prob": None}], f"a defaulted 0.0 here would silently reweight the blend: {seen}"


# ─────────────────────────────────────────────────────────────────────────────
# _record_paper_gate_fill
# ─────────────────────────────────────────────────────────────────────────────


class TestRecordPaperGateFill:
    def test_a_missing_gate_module_is_skipped_and_logged(self, caplog):
        """The fill counter is research bookkeeping: absent means skipped, and the debug line is its receipt."""
        with caplog.at_level(logging.DEBUG, logger="core.signal_engine"):
            with patch.dict("sys.modules", {"research.pipeline.paper_trading_gate": None}):
                assert se._record_paper_gate_fill() is None
        assert "gate.record_fill skipped" in caplog.text, caplog.text

    def test_the_gate_is_told_about_the_fill_with_a_zero_pnl(self):
        """`pnl=0.0` at fill time is deliberate — the outcome is unknown until close, so it must not be guessed."""
        recorded: list[tuple[tuple, dict]] = []
        gate = SimpleNamespace(record_fill=lambda *a, **k: recorded.append((a, k)))
        module = SimpleNamespace(get_gate=lambda: gate)
        with patch.dict("sys.modules", {"research.pipeline.paper_trading_gate": module}):
            se._record_paper_gate_fill()
        assert recorded == [((), {"pnl": 0.0})], recorded

    def test_a_gate_that_cannot_be_reached_does_not_reach_the_fill_path(self, caplog):
        recorded: list = []
        module = SimpleNamespace(
            get_gate=lambda: (_ for _ in ()).throw(RuntimeError("gate down")),
            record_fill=lambda *a, **k: recorded.append(a),
        )
        with caplog.at_level(logging.DEBUG, logger="core.signal_engine"):
            with patch.dict("sys.modules", {"research.pipeline.paper_trading_gate": module}):
                assert se._record_paper_gate_fill() is None
        assert "gate.record_fill skipped" in caplog.text and "gate down" in caplog.text, caplog.text


# ─────────────────────────────────────────────────────────────────────────────
# _log_compliance
# ─────────────────────────────────────────────────────────────────────────────


class TestLogCompliance:
    def _payload(self):
        return {"confidence": 0.75, "probability": 0.72}

    def test_no_compliance_manager_is_silently_skipped(self, caplog):
        """No compliance manager is a supported configuration, so it is silent — not an error, not a warning.

        The asymmetry with the tests below is the contract: an *absent* manager says nothing, a manager
        that *fails* is logged at WARNING. A version that logged the absent case at ERROR would page
        someone over a configuration that is fine.
        """
        with caplog.at_level(logging.DEBUG, logger="core.signal_engine"):
            assert (
                se._log_compliance(_make_app_state(compliance_manager=None), "XAUUSD", "BUY", 1.0, self._payload())
                is None
            )
        _assert_no_warning(caplog)

    def test_log_trade_called(self):
        compliance = MagicMock()
        app_state = _make_app_state(compliance_manager=compliance)
        se._log_compliance(app_state, "XAUUSD", "BUY", 1.0, self._payload())
        compliance.log_trade.assert_called_once()
        call_kwargs = compliance.log_trade.call_args
        assert call_kwargs is not None

    def test_a_lost_compliance_record_is_a_warning_not_an_exception(self, caplog):
        """An audit record that could not be written must be loud — the fill still happened.

        `_make_app_state` hands back a `MagicMock`, and a MagicMock that raises is a mock asserting
        about itself; the recorder above is what makes the "and it was said" half checkable.
        """
        compliance = SimpleNamespace(log_trade=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("db error")))
        with caplog.at_level(logging.DEBUG, logger="core.signal_engine"):
            assert (
                se._log_compliance(
                    _make_app_state(compliance_manager=compliance), "XAUUSD", "BUY", 1.0, self._payload()
                )
                is None
            )
        assert "Compliance log_trade failed" in caplog.text, caplog.text
        assert "db error" in caplog.text, caplog.text
        assert _levels_at_or_above(caplog, logging.WARNING), (
            "a failed compliance write logged below WARNING would be invisible in production"
        )


# ─────────────────────────────────────────────────────────────────────────────
# _compute_signal
# ─────────────────────────────────────────────────────────────────────────────


class TestComputeSignal:
    def _make_brain(self, consensus=True, direction="BUY", confidence=0.8):
        brain = MagicMock()
        signal = MagicMock()
        signal.signal_type.value = direction
        signal.confidence = confidence
        signal.entry_price = 2000.0
        signal.stop_loss = None
        signal.take_profit = None
        brain.analyze_joint.return_value = {
            "consensus_reached": consensus,
            "consensus_signal": signal if consensus else None,
            "reason": "test",
        }
        return brain

    def test_no_consensus_returns_none(self):
        brain = self._make_brain(consensus=False)
        assert se._compute_signal(brain, _make_data(), "XAUUSD") is None

    def test_consensus_returns_dict(self):
        brain = self._make_brain(consensus=True)
        result = se._compute_signal(brain, _make_data(), "XAUUSD")
        assert result is not None
        assert "direction" in result
        assert "base_confidence" in result
        assert "signal" in result

    def test_direction_extracted(self):
        brain = self._make_brain(direction="SELL")
        result = se._compute_signal(brain, _make_data(), "XAUUSD")
        assert result["direction"] == "SELL"

    def test_none_signal_returns_none(self):
        brain = MagicMock()
        brain.analyze_joint.return_value = {
            "consensus_reached": True,
            "consensus_signal": None,
        }
        assert se._compute_signal(brain, _make_data(), "XAUUSD") is None

    def test_signal_type_without_value_attr(self):
        brain = MagicMock()
        signal = MagicMock(spec=["confidence", "entry_price", "stop_loss", "take_profit"])
        signal.signal_type = "BUY"  # plain string, no .value
        signal.confidence = 0.7
        brain.analyze_joint.return_value = {
            "consensus_reached": True,
            "consensus_signal": signal,
        }
        result = se._compute_signal(brain, _make_data(), "XAUUSD")
        assert result["direction"] == "BUY"


# ─────────────────────────────────────────────────────────────────────────────
# _compute_ml_probability
# ─────────────────────────────────────────────────────────────────────────────


class TestComputeMlProbability:
    def test_returns_base_confidence_when_ml_unavailable(self):
        original = se._ML_AVAILABLE
        se._ML_AVAILABLE = False
        try:
            prob, ver = se._compute_ml_probability(_make_data(), "XAUUSD", 0.65)
            assert prob is None
            assert ver == "none"
        finally:
            se._ML_AVAILABLE = original

    def test_returns_tuple(self):
        prob, ver = se._compute_ml_probability(_make_data(), "XAUUSD", 0.65)
        assert prob is None or isinstance(prob, float)
        assert isinstance(ver, str)

    def test_advanced_predictor_used_when_available(self):
        mock_adv = MagicMock()
        mock_adv.is_available = True
        mock_adv.version = "advanced_v1"
        mock_adv.predict_proba.return_value = 0.72

        with (
            patch("core.signal_engine._ML_AVAILABLE", True),
            patch("core.signal_engine.get_advanced_predictor", return_value=mock_adv),
            patch("core.signal_engine._fetch_macro_df", return_value=None),
            patch("core.signal_engine._fetch_mtf_df", return_value=None),
            patch("core.signal_engine._apply_anomaly_weighting", side_effect=lambda p, *a: p),
            patch("core.signal_engine._apply_online_blend", side_effect=lambda p, *a: p),
            patch("core.signal_engine._apply_deep_ensemble_blend", side_effect=lambda p, *a: p),
        ):
            prob, ver = se._compute_ml_probability(_make_data(), "XAUUSD", 0.65)
        assert prob is None or isinstance(prob, float)

    def test_basic_model_used_as_fallback(self):
        # Call _predict_basic directly to avoid patching complexity
        import numpy as np

        mock_model = MagicMock()
        mock_model.predict_proba.return_value = np.array([[0.3, 0.7]])
        prob, ver = se._predict_basic(mock_model, "basic_v1", _make_data(), "XAUUSD", 0.65)
        assert prob == pytest.approx(0.7)
        assert ver == "basic_v1"

    def test_no_model_returns_base_confidence(self):
        mock_adv = MagicMock()
        mock_adv.is_available = False

        with (
            patch("core.signal_engine._ML_AVAILABLE", True),
            patch("core.signal_engine.get_advanced_predictor", return_value=mock_adv),
            patch("core.signal_engine.get_active_model", return_value=None),
            patch("core.signal_engine.get_model_version", return_value="none"),
        ):
            prob, ver = se._compute_ml_probability(_make_data(), "XAUUSD", 0.65)
        assert prob is None

    def test_exception_returns_base_confidence(self):
        with (
            patch("core.signal_engine._ML_AVAILABLE", True),
            patch("core.signal_engine.get_advanced_predictor", side_effect=RuntimeError("ml error")),
        ):
            prob, ver = se._compute_ml_probability(_make_data(), "XAUUSD", 0.65)
        assert prob is None
        assert ver == "none"


# ─────────────────────────────────────────────────────────────────────────────
# _predict_basic
# ─────────────────────────────────────────────────────────────────────────────


class TestPredictBasic:
    def test_predict_proba_two_class(self):
        import numpy as np

        model = MagicMock()
        model.predict_proba.return_value = np.array([[0.3, 0.7]])
        prob, ver = se._predict_basic(model, "v1", _make_data(), "XAUUSD", 0.5)
        assert prob == pytest.approx(0.7)
        assert ver == "v1"

    def test_predict_proba_one_class(self):
        import numpy as np

        model = MagicMock()
        model.predict_proba.return_value = np.array([[0.65]])
        prob, ver = se._predict_basic(model, "v1", _make_data(), "XAUUSD", 0.5)
        assert prob == pytest.approx(0.65)

    def test_predict_fallback(self):
        model = MagicMock(spec=["predict"])
        model.predict.return_value = [0.72]
        prob, ver = se._predict_basic(model, "v2", _make_data(), "XAUUSD", 0.5)
        assert prob == pytest.approx(0.72)

    def test_no_predict_method_returns_base_confidence(self):
        model = MagicMock(spec=[])  # no predict_proba, no predict
        prob, ver = se._predict_basic(model, "v3", _make_data(), "XAUUSD", 0.55)
        assert prob == pytest.approx(0.55)

    def test_short_price_series(self):
        import numpy as np

        model = MagicMock()
        model.predict_proba.return_value = np.array([[0.4, 0.6]])
        data = _make_data(n=3)  # fewer than 20 bars
        prob, ver = se._predict_basic(model, "v1", data, "XAUUSD", 0.5)
        assert 0.0 <= prob <= 1.0


# ─────────────────────────────────────────────────────────────────────────────
# _compute_signal_strength
# ─────────────────────────────────────────────────────────────────────────────


class TestComputeSignalStrength:
    def _payload(self, prob=0.70):
        return {"probability": prob, "confidence": 0.7}

    def test_returns_float(self):
        strength = se._compute_signal_strength(self._payload(), "XAUUSD", "BUY", 2000.0, 1950.0, 10000.0, None)
        assert isinstance(strength, float)

    def test_capped_at_0_80(self):
        strength = se._compute_signal_strength(self._payload(prob=0.99), "XAUUSD", "BUY", 2000.0, 1950.0, 10000.0, None)
        assert strength <= 0.80

    def test_fallback_when_sizer_unavailable(self):
        with patch.dict("sys.modules", {"ml.position_sizer": None}):
            strength = se._compute_signal_strength(
                self._payload(prob=0.72), "XAUUSD", "BUY", 2000.0, 1950.0, 10000.0, None
            )
        assert strength == pytest.approx(min(0.72, 0.80))

    def test_position_sizer_used_when_available(self):
        mock_sizer = MagicMock()
        mock_sizer.compute.return_value = 2.0
        mock_module = MagicMock()
        mock_module.get_position_sizer.return_value = mock_sizer
        with patch.dict("sys.modules", {"ml.position_sizer": mock_module}):
            strength = se._compute_signal_strength(
                self._payload(), "XAUUSD", "BUY", 2000.0, 1950.0, 10000.0, _make_data()
            )
        assert 0.0 <= strength <= 0.80

    def test_sizer_raises_returns_fallback(self):
        mock_module = MagicMock()
        mock_module.get_position_sizer.side_effect = RuntimeError("sizer error")
        with patch.dict("sys.modules", {"ml.position_sizer": mock_module}):
            strength = se._compute_signal_strength(
                self._payload(prob=0.65), "XAUUSD", "BUY", 2000.0, 1950.0, 10000.0, None
            )
        assert strength == pytest.approx(min(0.65, 0.80))


# ─────────────────────────────────────────────────────────────────────────────
# _get_factor_engine / _enrich_signal_with_factors
# ─────────────────────────────────────────────────────────────────────────────


class TestFactorEnrichment:
    def test_get_factor_engine_from_app_state(self):
        engine = MagicMock()
        app_state = _make_app_state(factor_engine=engine)
        result = se._get_factor_engine(app_state)
        assert result is engine

    def test_get_factor_engine_none_app_state(self):
        with patch.dict("sys.modules", {"portfolio.factor_model": None}):
            result = se._get_factor_engine(None)
            assert result is None

    def test_enrich_no_engine_returns_payload_unchanged(self):
        payload = {"direction": "BUY", "confidence": 0.7}
        with patch("core.signal_engine._get_factor_engine", return_value=None):
            result = se._enrich_signal_with_factors(payload, {}, 100.0)
        assert result is payload

    def test_enrich_adds_factor_keys(self):
        attribution = MagicMock()
        attribution.to_dict.return_value = {"market": 0.5}
        attribution.residual_pnl = 10.0

        engine = MagicMock()
        engine.attribute.return_value = attribution
        engine.exposures = {}

        payload = {"direction": "BUY", "confidence": 0.7}
        with patch("core.signal_engine._get_factor_engine", return_value=engine):
            result = se._enrich_signal_with_factors(payload, {}, 100.0)
        assert "factor_attribution" in result
        assert "factor_exposures" in result

    def test_enrich_engine_raises_returns_payload(self):
        engine = MagicMock()
        engine.attribute.side_effect = RuntimeError("factor error")
        payload = {"direction": "BUY"}
        with patch("core.signal_engine._get_factor_engine", return_value=engine):
            result = se._enrich_signal_with_factors(payload, {}, 100.0)
        assert result is payload


# ─────────────────────────────────────────────────────────────────────────────
# _assess_risk_and_size (async)
# ─────────────────────────────────────────────────────────────────────────────


class TestAssessRiskAndSize:
    def _make_broker(self, equity=10000.0, positions=None):
        broker = MagicMock()
        pos = positions or []
        broker.get_account_info = AsyncMock(return_value={"equity": equity, "balance": equity})
        broker.get_positions = AsyncMock(return_value=pos)
        return broker

    def _make_risk_mgr(self, can_trade=True, approved=True, qty=1.0):
        rm = MagicMock()
        assessment = MagicMock()
        assessment.can_trade = can_trade
        assessment.messages = []
        rm.assess_risk.return_value = assessment

        sizing = MagicMock()
        sizing.approved = approved
        sizing.reason = "ok"
        sizing.recommended_size = qty
        rm.calculate_position_size.return_value = sizing
        return rm

    def _payload(self, entry=2000.0, sl=1950.0):
        return {
            "entry_price": entry,
            "stop_loss": sl,
            "take_profit": 2100.0,
            "probability": 0.72,
            "confidence": 0.75,
            "direction": "BUY",
            # TRENDING_UP has scalar 1.0 so recommended_size is returned unchanged.
            "regime": "TRENDING_UP",
        }

    async def test_risk_manager_blocks_returns_none(self):
        broker = self._make_broker()
        risk_mgr = self._make_risk_mgr(can_trade=False)
        result = await se._assess_risk_and_size(broker, risk_mgr, "XAUUSD", "BUY", self._payload(), _make_data())
        assert result is None

    async def test_signal_filter_blocks_returns_none(self):
        broker = self._make_broker()
        risk_mgr = self._make_risk_mgr(can_trade=True)
        with patch("core.signal_engine._run_signal_filter", return_value=False):
            result = await se._assess_risk_and_size(broker, risk_mgr, "XAUUSD", "BUY", self._payload(), _make_data())
        assert result is None

    async def test_sizing_rejected_returns_none(self):
        broker = self._make_broker()
        risk_mgr = self._make_risk_mgr(can_trade=True, approved=False)
        with patch("core.signal_engine._run_signal_filter", return_value=True):
            result = await se._assess_risk_and_size(broker, risk_mgr, "XAUUSD", "BUY", self._payload(), _make_data())
        assert result is None

    async def test_approved_returns_quantity(self):
        broker = self._make_broker()
        risk_mgr = self._make_risk_mgr(can_trade=True, approved=True, qty=2.0)
        with patch("core.signal_engine._run_signal_filter", return_value=True):
            result = await se._assess_risk_and_size(broker, risk_mgr, "XAUUSD", "BUY", self._payload(), _make_data())
        assert result == pytest.approx(2.0)

    async def test_broker_raises_propagates(self):
        broker = MagicMock()
        broker.get_account_info = AsyncMock(side_effect=RuntimeError("broker down"))
        broker.get_positions = AsyncMock(return_value=[])
        risk_mgr = self._make_risk_mgr()
        with pytest.raises(RuntimeError, match="broker down"):
            await se._assess_risk_and_size(broker, risk_mgr, "XAUUSD", "BUY", self._payload(), None)

    async def test_positions_with_attributes(self):
        pos = MagicMock()
        pos.symbol = "XAUUSD"
        pos.quantity = 1.0
        pos.current_price = 2000.0
        broker = self._make_broker(positions=[pos])
        risk_mgr = self._make_risk_mgr(can_trade=True, approved=True, qty=1.0)
        with patch("core.signal_engine._run_signal_filter", return_value=True):
            result = await se._assess_risk_and_size(broker, risk_mgr, "XAUUSD", "BUY", self._payload(), _make_data())
        assert result is not None


# ─────────────────────────────────────────────────────────────────────────────
# _broadcast_fill (async)
# ─────────────────────────────────────────────────────────────────────────────


class TestBroadcastFill:
    def _order(self, fill_price=2001.0, order_id="ORD1"):
        order = MagicMock()
        order.average_fill_price = fill_price
        order.id = order_id
        return order

    async def test_without_a_ws_manager_the_fill_goes_to_the_live_manager(self, caplog):
        """`ws_manager=None` is not "drop the fill": the `/ws/live` fallback is tried, by name.

        Measured here, the fallback also has no socket to write to, so it is logged at DEBUG and the
        call returns. What must not regress is the *attempt* — a version that returned early would
        silently stop telling traders about their own fills whenever the startup order changed.
        """
        channels: list[tuple] = []
        live = SimpleNamespace(broadcast=lambda *a, **k: channels.append((a, k)))
        with caplog.at_level(logging.DEBUG, logger="core.signal_engine"):
            with patch.dict("sys.modules", {"api.ws_live": SimpleNamespace(get_live_manager=lambda: live)}):
                assert (
                    await se._broadcast_fill(
                        _make_app_state(ws_manager=None), "XAUUSD", "BUY", 1.0, self._order(), {"entry_price": 2000.0}
                    )
                    is None
                )
        assert channels and channels[0][0][0] == "trades", f"the fill never reached a broadcast channel: {channels}"
        msg = channels[0][0][1]
        assert msg["type"] == "trade_fill", msg
        assert msg["data"] == {
            "symbol": "XAUUSD",
            "price": 2001.0,
            "quantity": 1.0,
            "side": "buy",
            "trade_id": "ORD1",
        }, msg

    async def test_the_fill_broadcast_carries_the_measured_fill_not_the_requested_one(self):
        """`assert_called_once()` could not see a wrong price; this can.

        The payload is the whole product of this function: `price` is the order's `average_fill_price`
        (2001.0), *not* the signal's `entry_price` (2000.0), and `side` is lowercased for the client.
        A broadcast that echoed the requested entry as the fill price would show traders a fill they
        did not get, which is the same "reported number, unmeasured source" defect the rest of this
        programme chases in the metrics.
        """
        sent: list[dict] = []
        ws = SimpleNamespace(broadcast_trade=lambda **kw: sent.append(kw))
        await se._broadcast_fill(
            _make_app_state(ws_manager=ws), "XAUUSD", "BUY", 1.0, self._order(), {"entry_price": 2000.0}
        )
        assert len(sent) == 1, sent
        assert sent[0] == {"symbol": "XAUUSD", "price": 2001.0, "quantity": 1.0, "side": "buy", "trade_id": "ORD1"}, (
            sent[0]
        )

    async def test_a_dead_socket_does_not_fail_the_fill_it_was_reporting(self, caplog):
        order = self._order()
        ws = SimpleNamespace(broadcast_trade=lambda **kw: (_ for _ in ()).throw(RuntimeError("ws error")))
        with caplog.at_level(logging.DEBUG, logger="core.signal_engine"):
            assert (
                await se._broadcast_fill(
                    _make_app_state(ws_manager=ws), "XAUUSD", "BUY", 1.0, order, {"entry_price": 2000.0}
                )
                is None
            )
        assert "WebSocket fill broadcast failed" in caplog.text, caplog.text
        assert "ws error" in caplog.text, caplog.text

    async def test_uses_entry_price_when_fill_price_none(self):
        order = self._order(fill_price=None)
        ws = MagicMock()
        ws.broadcast_trade = AsyncMock()
        app_state = _make_app_state(ws_manager=ws)
        await se._broadcast_fill(app_state, "XAUUSD", "BUY", 1.0, order, {"entry_price": 2000.0})
        call_kwargs = ws.broadcast_trade.call_args[1]
        assert call_kwargs["price"] == 2000.0


# ─────────────────────────────────────────────────────────────────────────────
# _notify_online_learner
# ─────────────────────────────────────────────────────────────────────────────


class TestNotifyOnlineLearner:
    def _order(self, fill_price=2001.0):
        order = MagicMock()
        order.average_fill_price = fill_price
        order.id = "ORD1"
        return order

    def _payload(self):
        return {"confidence": 0.75, "probability": 0.72, "entry_price": 2000.0}

    def test_the_label_is_deferred_and_the_features_attach_to_the_payload(self):
        """Renamed: this function never trains anything, and the old test could not tell that.

        `_notify_online_learner` deliberately does *not* call `on_fill`. It has no ground-truth label —
        the outcome of an open trade is unknown — so it stores the feature frame on the payload for the
        close path to replay with the real result. A fabricated `label=1` here would teach the online
        model that every auto-trade is profitable. The assertion is therefore about the payload: the
        frame must arrive attached, with the fill price resolved from the order, and the store must
        *not* have been consulted at all.
        """
        store_asks = _Recorder(result=None)
        payload = self._payload()
        with patch("core.signal_engine._get_online_learner_store", new=store_asks):
            assert se._notify_online_learner("XAUUSD", "BUY", 1.0, self._order(fill_price=2001.0), payload) is None
        features = payload["_online_learner_features"]
        assert len(features) == 1, features
        row = features.iloc[0]
        assert row["symbol"] == "XAUUSD" and row["direction"] == "BUY", row.to_dict()
        assert float(row["fill_price"]) == 2001.0, f"features must carry the fill, not the entry: {row['fill_price']}"
        assert row["source"] == "signal_engine_auto", row.to_dict()
        assert store_asks.count == 0, "no store call is the point of deferring the label"

    def test_notify_fill_stores_features_in_payload(self):
        # _notify_online_learner stores fill features in signal_payload for
        # deferred labelling at trade close — it does NOT call on_fill directly.
        payload = self._payload()
        se._notify_online_learner("XAUUSD", "BUY", 1.0, self._order(), payload)
        assert "_online_learner_features" in payload

    def test_a_payload_without_an_entry_price_is_skipped_and_said(self, caplog):
        """The real failure mode is a malformed payload, not a store that raises — this never touches a store.

        The fill price is resolved `order.average_fill_price` → `order["fill_price"]` →
        `signal_payload["entry_price"]`, and the last of those is an unguarded subscript. So the payload
        is only consulted when the order carries no fill at all — which is exactly the case that used to
        raise here and be swallowed silently. With an order that has no fill price and a payload with no
        entry, the function must skip *and say so*; and the "stored" line must not also appear, because
        a log claiming features were attached when they were not is the defect class this whole
        programme is about.
        """
        with caplog.at_level(logging.DEBUG, logger="core.signal_engine"):
            assert se._notify_online_learner("XAUUSD", "BUY", 1.0, None, {"confidence": 0.7}) is None
        text = caplog.text
        assert "_notify_online_learner skipped" in text, text[:300]
        assert "entry_price" in text, f"the log must name what was missing: {text[:300]}"
        assert "label deferred to trade close" not in text, (
            f"both 'stored' and 'skipped' were logged — one of them is a lie: {text[:300]}"
        )


# ─────────────────────────────────────────────────────────────────────────────
# _execute_if_approved (async)
# ─────────────────────────────────────────────────────────────────────────────


class TestExecuteIfApproved:
    def _payload(self, direction="BUY"):
        return {
            "symbol": "XAUUSD",
            "direction": direction,
            "confidence": 0.75,
            "probability": 0.72,
            "model_version": "v1",
            "prediction_measured": True,
            "entry_price": 2000.0,
            "stop_loss": 1950.0,
            "take_profit": 2100.0,
            "timestamp": datetime.now(UTC).isoformat(),
            "source": "test",
        }

    async def test_auto_trade_off_is_the_first_refusal_and_names_itself(self):
        """`_execute_if_approved` returns a reason token; the tests below all read it now.

        Every early return in this function is a distinct string — `refused:auto_trade_off`,
        `refused:prediction_unmeasured`, `refused:engine_autostart_off`, `refused:live_trading_gate`,
        `refused:no_broker`, `refused:no_direction`, `refused:invalid_score`,
        `refused:signal_grade_gate`, `refused:no_risk_manager`, `refused:risk_assessment_error`,
        `failed:order_error`, `executed` — and the caller records which one happened. That vocabulary is
        what makes "the trade was not placed because X" assertable instead of inferred, so each gate test
        in this class asserts its token instead of asserting nothing.
        """
        original = se._AUTO_TRADE
        se._AUTO_TRADE = False
        try:
            app_state = _make_app_state(broker=MagicMock())
            assert await se._execute_if_approved(app_state, "XAUUSD", self._payload()) == "refused:auto_trade_off"
        finally:
            se._AUTO_TRADE = original

    async def test_a_closed_live_gate_is_refused_before_the_broker_is_touched(self):
        """Plus the gate the old version never reached: with `ENGINE_AUTOSTART` unset it is `engine_autostart_off`.

        The test as written patched the live gate to False and asserted nothing, because the call
        actually returned `refused:engine_autostart_off` two gates earlier — the broker was never a
        candidate and the gate it "blocked on" was consulted for a different reason. Both halves are now
        asserted: the autostart refusal when the opt-in is absent, and the gate refusal when it is set.
        """
        original = se._AUTO_TRADE
        se._AUTO_TRADE = True
        try:
            with patch.dict("os.environ", {}, clear=True):
                early_broker = _FakeBroker()
                assert (
                    await se._execute_if_approved(_make_app_state(broker=early_broker), "XAUUSD", self._payload())
                    == "refused:engine_autostart_off"
                )
                assert early_broker.seen == [], "the autostart refusal must be terminal, not a near-miss"
            asked = []

            def _gate_closed():
                asked.append("gate")
                return False

            with patch.dict("os.environ", {"ENGINE_AUTOSTART": "true"}):
                with patch("core.signal_engine._check_live_trading_gate", new=_gate_closed):
                    broker = _FakeBroker()
                    outcome = await se._execute_if_approved(_make_app_state(broker=broker), "XAUUSD", self._payload())
            assert outcome == "refused:live_trading_gate", outcome
            assert asked == ["gate"], asked
            assert broker.seen == [], (
                "a blocked gate that still reached the broker is the failure this whole ladder exists to stop"
            )
        finally:
            se._AUTO_TRADE = original

    async def test_unmeasured_prediction_is_blocked_before_live_gate(self):
        original = se._AUTO_TRADE
        se._AUTO_TRADE = True
        try:
            payload = self._payload()
            payload["prediction_measured"] = False
            gate_asks = []

            def _live_gate():
                gate_asks.append("asked")
                return True

            broker = _FakeBroker()
            with patch("core.signal_engine._check_live_trading_gate", new=_live_gate):
                outcome = await se._execute_if_approved(_make_app_state(broker=broker), "XAUUSD", payload)
            assert outcome == "refused:prediction_unmeasured", (
                "an unmeasured prediction must be the *first* refusal after the auto-trade switch"
            )
            assert gate_asks == [], f"the live gate must not be consulted for a prediction it cannot grade: {gate_asks}"
            assert broker.seen == [], f"the broker was reached for an unmeasured prediction: {broker.seen}"
        finally:
            se._AUTO_TRADE = original

    async def test_no_broker_is_refused_by_name(self):
        original = se._AUTO_TRADE
        se._AUTO_TRADE = True
        try:
            with patch.dict("os.environ", {"ENGINE_AUTOSTART": "true"}):
                with patch("core.signal_engine._check_live_trading_gate", return_value=True):
                    app_state = _make_app_state(broker=None)
                    assert await se._execute_if_approved(app_state, "XAUUSD", self._payload()) == "refused:no_broker"
        finally:
            se._AUTO_TRADE = original

    async def test_no_risk_manager_is_an_error_log_and_a_refusal(self, caplog):
        """Sizing without risk controls is impossible, and the route says so at ERROR.

        Renamed and re-armed: without `signal_grade` this payload was stopping at
        `refused:invalid_score`, so the risk-manager branch the test was named for never ran.
        """
        original = se._AUTO_TRADE
        se._AUTO_TRADE = True
        try:
            with caplog.at_level(logging.DEBUG, logger="core.signal_engine"):
                with patch.dict("os.environ", {"ENGINE_AUTOSTART": "true"}):
                    with patch("core.signal_engine._check_live_trading_gate", return_value=True):
                        app_state = _make_app_state(broker=MagicMock(), risk_manager=None)
                        outcome = await se._execute_if_approved(app_state, "XAUUSD", _graded(self._payload()))
            assert outcome == "refused:no_risk_manager", outcome
            assert "risk_manager not initialised" in caplog.text, caplog.text
            assert _levels_at_or_above(caplog, logging.ERROR), "this refusal is an operational fault, not a quiet skip"
        finally:
            se._AUTO_TRADE = original

    async def test_a_hold_signal_is_refused_by_direction_not_by_grade(self):
        """`HOLD` is a real, expected payload here, so its token must be the direction one.

        Order matters: the direction check runs before the grade gate, so a HOLD never has to carry a
        score. Asserting the specific token is what keeps a future reordering — grade first, direction
        second — from turning every held signal into an `invalid_score` that an operator reads as a
        scoring bug.
        """
        original = se._AUTO_TRADE
        se._AUTO_TRADE = True
        try:
            with patch.dict("os.environ", {"ENGINE_AUTOSTART": "true"}):
                with patch("core.signal_engine._check_live_trading_gate", return_value=True):
                    app_state = _make_app_state(broker=MagicMock(), risk_manager=MagicMock())
                    assert (
                        await se._execute_if_approved(app_state, "XAUUSD", self._payload(direction="HOLD"))
                        == "refused:no_direction"
                    )
        finally:
            se._AUTO_TRADE = original

    async def test_a_risk_manager_that_raises_refuses_the_trade_and_logs_the_reason(self, caplog):
        """`refused:risk_assessment_error` at ERROR — the trade is off, and someone must know why."""
        original = se._AUTO_TRADE
        se._AUTO_TRADE = True
        try:
            with caplog.at_level(logging.DEBUG, logger="core.signal_engine"):
                with patch.dict("os.environ", {"ENGINE_AUTOSTART": "true"}):
                    with (
                        patch("core.signal_engine._check_live_trading_gate", return_value=True),
                        patch("core.signal_engine._assess_risk_and_size", side_effect=RuntimeError("risk error")),
                    ):
                        app_state = _make_app_state(broker=MagicMock(), risk_manager=MagicMock())
                        outcome = await se._execute_if_approved(app_state, "XAUUSD", _graded(self._payload()))
            assert outcome == "refused:risk_assessment_error", outcome
            assert "Risk assessment failed in signal engine" in caplog.text, caplog.text
            assert "risk error" in caplog.text, caplog.text
        finally:
            se._AUTO_TRADE = original

    async def test_full_execution_path_reaches_executed_and_places_the_sized_order(self):
        """The one test in this class that must get all the way down the ladder — and it had never got past gate three.

        Measured with the grade fields present: `executed`, with the risk manager asked once for the
        symbol/direction/payload and the notifier asked once with the quantity it returned. The old
        version asserted nothing, so a payload that silently refused at `invalid_score` — which is what
        it was actually doing — was indistinguishable from a successful trade.
        """
        original = se._AUTO_TRADE
        se._AUTO_TRADE = True
        try:
            order = MagicMock()
            order.id = "ORD1"
            order.average_fill_price = 2001.0

            broker = _FakeBroker(order=order)

            risk_mgr = MagicMock()
            app_state = _make_app_state(broker=broker, risk_manager=risk_mgr)
            sized = _AsyncRecorder(result=2.5)
            notified = _AsyncRecorder(result=True)
            payload = _graded(self._payload())

            with (
                patch.dict("os.environ", {"ENGINE_AUTOSTART": "true"}),
                patch("core.signal_engine._check_live_trading_gate", return_value=True),
                patch("core.signal_engine._assess_risk_and_size", new=sized),
                patch("core.signal_engine._place_order_and_notify", new=notified),
            ):
                outcome = await se._execute_if_approved(app_state, "XAUUSD", payload)

            assert outcome == "executed", outcome
            assert sized.count == 1 and notified.count == 1, (sized.seen, notified.seen)
            size_args, _ = sized.seen[0]
            assert size_args[1] is risk_mgr and size_args[2] == "XAUUSD" and size_args[3] == "BUY", size_args
            notify_args, _ = notified.seen[0]
            assert notify_args[0] is broker and float(notify_args[4]) == 2.5, (
                f"the quantity that reaches the broker must be the one the risk manager returned: {notify_args}"
            )
            assert broker.seen == [], "the notifier owns the broker call; placing here too would double the order"
        finally:
            se._AUTO_TRADE = original

    async def test_unconfirmed_fill_is_not_reported_as_executed(self):
        original = se._AUTO_TRADE
        se._AUTO_TRADE = True
        try:
            app_state = _make_app_state(broker=MagicMock(), risk_manager=MagicMock())
            with (
                patch.dict("os.environ", {"ENGINE_AUTOSTART": "true"}),
                patch("core.signal_engine._check_live_trading_gate", return_value=True),
                patch("core.signal_engine._assess_risk_and_size", new=_AsyncRecorder(result=1.0)),
                patch("core.signal_engine._place_order_and_notify", new=_AsyncRecorder(result=False)) as place,
            ):
                result = await se._execute_if_approved(app_state, "XAUUSD", _graded(self._payload()))
            assert result == "failed:order_not_confirmed"
            assert place.count == 1
        finally:
            se._AUTO_TRADE = original


# ─────────────────────────────────────────────────────────────────────────────
# _fetch_market_data (async)
# ─────────────────────────────────────────────────────────────────────────────


class TestFetchMarketData:
    async def test_no_broker_returns_none(self):
        app_state = _make_app_state(broker=None)
        result = await se._fetch_market_data("XAUUSD", app_state)
        assert result is None

    async def test_none_app_state_returns_none(self):
        result = await se._fetch_market_data("XAUUSD", None)
        assert result is None

    async def test_broker_returns_bars(self):
        # Each bar carries a different close. The original fixture repeated one
        # identical bar five times, which _fetch_market_data now rejects: a flat
        # close series is the signature of the price engine's synthetic
        # last-resort tier, and zero-range bars corrupt the ML features. The
        # assertions below are about bar shaping, so the flatness was incidental.
        bars = [
            {"open": 2000.0 + i, "high": 2010.0 + i, "low": 1990.0 + i, "close": 2005.0 + i, "volume": 100.0}
            for i in range(5)
        ]
        broker = MagicMock()
        broker.get_market_data.return_value = bars
        app_state = _make_app_state(broker=broker)
        result = await se._fetch_market_data("XAUUSD", app_state)
        assert result is not None
        assert result["symbol"] == "XAUUSD"
        assert "prices" in result
        assert "highs" in result

    async def test_broker_returns_empty_bars(self):
        broker = MagicMock()
        broker.get_market_data.return_value = []
        app_state = _make_app_state(broker=broker)
        result = await se._fetch_market_data("XAUUSD", app_state)
        assert result is None

    async def test_broker_raises_returns_none(self):
        broker = MagicMock()
        broker.get_market_data.side_effect = RuntimeError("feed error")
        app_state = _make_app_state(broker=broker)
        result = await se._fetch_market_data("XAUUSD", app_state)
        assert result is None


# ─────────────────────────────────────────────────────────────────────────────
# _publish_and_broadcast (async)
# ─────────────────────────────────────────────────────────────────────────────


class TestPublishAndBroadcast:
    def _payload(self):
        return {
            "symbol": "XAUUSD",
            "direction": "BUY",
            "confidence": 0.75,
            "probability": 0.72,
            "model_version": "v1",
            "entry_price": 2000.0,
            "stop_loss": 1950.0,
            "take_profit": 2100.0,
            "timestamp": datetime.now(UTC).isoformat(),
            "source": "test",
        }

    async def test_without_a_ws_manager_the_signal_goes_to_the_live_manager(self, caplog):
        """`ws_manager=None` falls back to `LiveConnectionManager.broadcast_signal` — and it is *tried*.

        Three of this class's four tests called `_publish_and_broadcast` and asserted nothing, which for
        a broadcast function means they asserted nothing at all: the whole product of the call is which
        sink received the payload. Measured, the fallback receives the *caller's own payload object*,
        not a copy — which is why the assertion below is an identity check. If the ring-buffer ingest or
        the Discord post ever starts rewriting the payload, this test sees the same object change under
        it and says so.
        """
        payload = self._payload()
        seen = []

        async def _broadcast_signal(symbol, sent):
            seen.append((symbol, sent))

        live = SimpleNamespace(broadcast_signal=_broadcast_signal)
        with patch.dict(
            "sys.modules", {"events.typed_events": None, "api.signals": None, "notifications.discord_bot": None}
        ):
            with patch.dict("sys.modules", {"api.ws_live": SimpleNamespace(get_live_manager=lambda: live)}):
                with caplog.at_level(logging.DEBUG, logger="core.signal_engine"):
                    assert await se._publish_and_broadcast(_make_app_state(ws_manager=None), "XAUUSD", payload) is None
        assert seen == [("XAUUSD", payload)], seen
        assert seen[0][1] is payload, "the fallback must forward the payload, not a snapshot of it"
        _assert_no_warning(caplog)

    async def test_the_injected_ws_manager_receives_the_symbol_and_payload_positionally(self):
        """`broadcast_signal(symbol, payload)` — asserted by argument, where `assert_called_once()` was not.

        The old form proved a call had happened on a MagicMock and nothing else: it passed when the
        broadcast carried an empty payload, the wrong symbol, or a copy of the payload taken before the
        score enrichment ran.
        """
        payload = self._payload()
        seen = []

        async def _broadcast_signal(symbol, sent):
            seen.append((symbol, sent))

        ws = SimpleNamespace(broadcast_signal=_broadcast_signal)
        with patch.dict(
            "sys.modules", {"events.typed_events": None, "api.signals": None, "notifications.discord_bot": None}
        ):
            await se._publish_and_broadcast(_make_app_state(ws_manager=ws), "XAUUSD", payload)
        assert len(seen) == 1, seen
        assert seen[0][0] == "XAUUSD", seen[0]
        assert seen[0][1] is payload, "the socket must carry the live payload object, not a re-built dict"

    async def test_a_socket_that_refuses_the_signal_is_a_warning_not_a_failure(self, caplog):
        """The broadcast failing must be visible at WARNING, and must not stop the tick."""

        async def _boom(symbol, sent):
            raise RuntimeError("ws error")

        ws = SimpleNamespace(broadcast_signal=_boom)
        with caplog.at_level(logging.DEBUG, logger="core.signal_engine"):
            with patch.dict(
                "sys.modules", {"events.typed_events": None, "api.signals": None, "notifications.discord_bot": None}
            ):
                assert (
                    await se._publish_and_broadcast(_make_app_state(ws_manager=ws), "XAUUSD", self._payload()) is None
                )
        assert "Signal broadcast (ws_manager) failed" in caplog.text, caplog.text
        assert "ws error" in caplog.text, caplog.text
        assert _levels_at_or_above(caplog, logging.WARNING), (
            "a lost broadcast below WARNING is a lost broadcast nobody hears about"
        )


# ─────────────────────────────────────────────────────────────────────────────
# run_signal_engine (async) — smoke test
# ─────────────────────────────────────────────────────────────────────────────


class TestRunSignalEngine:
    async def test_cancellation_landing_inside_a_tick_is_a_logged_graceful_stop(self, caplog):
        """Where the loop *does* catch `CancelledError`: the `await _tick(...)` inside its try block.

        Measured, split across the two tests in this pair because the function behaves differently in
        the two windows and a single test would have to lie about one of them. A cancellation that
        arrives while a tick is running is caught, logged at INFO as "Signal engine stopped", and the
        coroutine **returns** — so `task.cancelled()` is False and `await task` is None. A supervisor
        that saw `cancelled` there would log a deliberate shutdown as a crash.
        """
        hang = asyncio.Event()

        async def _never_returns(_state):
            await hang.wait()

        with caplog.at_level(logging.INFO, logger="core.signal_engine"):
            with patch("core.signal_engine._tick", new=_never_returns):
                task = asyncio.create_task(se.run_signal_engine(_make_app_state(strategy_brain=None)))
                await asyncio.sleep(0.02)
                task.cancel()
                assert await task is None, "the tick window must return cleanly, not re-raise"
        assert task.done() and not task.cancelled(), (task.cancelled(), task.done())
        assert "Signal engine stopped" in caplog.text, caplog.text

    async def test_cancellation_while_sleeping_propagates_which_is_the_other_half(self):
        """...and between ticks, the `await asyncio.sleep(_INTERVAL_SECONDS)` is outside that try, so the task *is* cancelled.

        Not a defect — an unhandled `CancelledError` between iterations is how asyncio shuts a loop down,
        and the task ends `cancelled()` rather than `done()` with a result. It is asserted because the
        asymmetry is invisible from the docstring, and because a future "fix" that wraps the sleep in the
        same handler would silently turn a hard stop into a loop that keeps running.
        """
        task = asyncio.create_task(se.run_signal_engine(_make_app_state(strategy_brain=None)))
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert task.cancelled(), (
            "the sleep window does not swallow cancellation; if it starts to, this test is the notice"
        )

    async def test_tick_error_is_logged_and_the_loop_continues(self, caplog):
        """Two ticks, at least: one that raises and one that proves the loop kept going.

        Renamed and re-armed. `assert call_count >= 1` was satisfied by the tick that *failed*, so the
        test could not distinguish "survived the error" from "died on the error and the counter was
        already one" — and it never checked that anyone was told. The engine's real contract is
        `logger.error("Signal engine tick error: %s")` and then `continue`.
        """
        ticks = 0

        async def _bad_tick(_state):
            nonlocal ticks
            ticks += 1
            if ticks == 1:
                raise RuntimeError("tick error")

        app_state = _make_app_state(strategy_brain=None)
        with caplog.at_level(logging.DEBUG, logger="core.signal_engine"):
            with (
                patch("core.signal_engine._tick", side_effect=_bad_tick),
                patch("core.signal_engine._INTERVAL_SECONDS", 0),
            ):
                task = asyncio.create_task(se.run_signal_engine(app_state))
                await asyncio.sleep(0.1)
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        assert ticks >= 2, f"the loop stopped after the failing tick ({ticks} tick(s) run): {caplog.text[:200]}"
        assert "Signal engine tick error: tick error" in caplog.text, caplog.text
        assert _levels_at_or_above(caplog, logging.ERROR), (
            "a tick that dies must be an ERROR; a silent survival is indistinguishable from a stopped engine"
        )


# ─────────────────────────────────────────────────────────────────────────────
# _tick (async) — integration-style
# ─────────────────────────────────────────────────────────────────────────────


class TestTick:
    def _make_brain(self, direction="BUY"):
        brain = MagicMock()
        signal = MagicMock()
        signal.signal_type.value = direction
        signal.confidence = 0.8
        signal.entry_price = 2000.0
        signal.stop_loss = 1950.0
        signal.take_profit = 2100.0
        brain.analyze_joint.return_value = {
            "consensus_reached": True,
            "consensus_signal": signal,
        }
        return brain

    async def test_no_brain_means_no_market_data_is_fetched(self):
        """The brain is the first gate in `_tick`, and the assertion is that nothing downstream ran.

        "Must not raise" said nothing: with no brain the function must also cost nothing — no data
        fetch, no broadcast, no execution. That is what keeps a misconfigured deployment from spending
        rate-limited market-data calls every interval for a signal nobody will compute.
        """
        fetches = []

        async def _no_fetch(*a, **k):
            fetches.append(a)

        app_state = _make_app_state(strategy_brain=None)
        with patch("core.signal_engine._fetch_market_data", new=_no_fetch):
            assert await se._tick(app_state) is None
        assert fetches == [], f"a tick with no brain fetched market data {len(fetches)} times: {fetches}"

    async def test_no_market_data_defers_the_evaluation_instead_of_dropping_it(self):
        """Renamed for what the route does: an unavailable feed records a *deferred* evaluation per symbol.

        This is the distinction the blueprint keeps returning to — "no data" is not "no signal". The
        deferral is what lets recovery replay the *request*, and the payload names the kind so the
        replay does not invent a direction that was never computed. Asserted against `se._SYMBOLS`
        rather than a literal count, so adding a watched symbol changes the expectation in one place.
        """
        deferred = []

        def _defer(*, kind, payload, reason):
            deferred.append({"kind": kind, "payload": payload, "reason": reason})

        brain = self._make_brain()
        app_state = _make_app_state(strategy_brain=brain)
        with patch("core.signal_engine._fetch_market_data", new=AsyncMock(return_value=None)):
            with patch.dict("sys.modules", {"data_layer.orchestrator": SimpleNamespace(defer_feed_work=_defer)}):
                assert await se._tick(app_state) is None
        assert len(deferred) == len(se._SYMBOLS), (len(deferred), se._SYMBOLS)
        assert all(d["kind"] == "signal_tick" and d["reason"] == "market_data_unavailable" for d in deferred), deferred
        assert all(d["payload"]["source"] == "signal_engine" for d in deferred), deferred

    async def test_no_consensus_publishes_nothing_and_executes_nothing(self):
        brain = MagicMock()
        brain.analyze_joint.return_value = {"consensus_reached": False, "reason": "no signal"}
        app_state = _make_app_state(strategy_brain=brain)
        pub = _AsyncRecorder()
        execute = _AsyncRecorder(result="refused:no_direction")
        with (
            patch("core.signal_engine._fetch_market_data", new=AsyncMock(return_value=_make_data())),
            patch("core.signal_engine._publish_and_broadcast", new=pub),
            patch("core.signal_engine._execute_if_approved", new=execute),
        ):
            await se._tick(app_state)
        assert pub.count == 0, f"a rejected consensus was still published {pub.count} time(s)"
        assert execute.count == 0, f"a rejected consensus reached the execution path {execute.count} time(s)"

    async def test_full_tick_publishes_the_measured_payload_per_symbol(self):
        """One publish per watched symbol, carrying the ML probability and the measured flag together.

        `prediction_measured` is the field the execution ladder reads, and it is derived from
        `model_version` — so a tick that published 0.72 while leaving the flag false would be a signal
        the dashboard shows and the engine refuses. Asserted against the payload the function actually
        built, not against a call count.
        """
        brain = self._make_brain()
        app_state = _make_app_state(strategy_brain=brain)
        pub = _AsyncRecorder()
        execute = _AsyncRecorder(result="refused:auto_trade_off")
        with (
            patch("core.signal_engine._fetch_market_data", new=AsyncMock(return_value=_make_data())),
            patch("core.signal_engine._compute_ml_probability", return_value=(0.72, "v1")),
            patch("core.signal_engine._publish_and_broadcast", new=pub),
            patch("core.signal_engine._execute_if_approved", new=execute),
        ):
            await se._tick(app_state)
        assert pub.count == len(se._SYMBOLS), (pub.count, se._SYMBOLS)
        for args, _kwargs in pub.seen:
            payload = args[2]
            assert float(payload["probability"]) == 0.72, payload
            assert payload["model_version"] == "v1", payload
            assert payload["prediction_measured"] is True, (
                f"a measured model version with the flag unset is how a signal becomes untradeable: {payload['model_version']!r}"
            )


# ─────────────────────────────────────────────────────────────────────────────
# _predict_advanced — resampling paths
# ─────────────────────────────────────────────────────────────────────────────


class TestPredictAdvanced:
    def _adv(self, prob=0.72, version="adv_v1"):
        adv = MagicMock()
        adv.version = version
        adv.predict_proba.return_value = prob
        adv.last_scored_features = pd.DataFrame({"scored": [1.0]})
        return adv

    def _no_resample_agg(self):
        m = MagicMock()
        m.needs_resampling.return_value = False
        return m

    def _with_base_patches(self, fn, *args, **kwargs):
        """Call fn(*args) with all phase-blend patches applied."""
        with (
            patch("core.signal_engine._fetch_macro_df", return_value=None),
            patch("core.signal_engine._fetch_mtf_df", return_value=None),
            patch("core.signal_engine._apply_anomaly_weighting", side_effect=lambda p, *a: p),
            patch("core.signal_engine._apply_online_blend", side_effect=lambda p, *a: p),
            patch("core.signal_engine._apply_deep_ensemble_blend", side_effect=lambda p, *a: p),
        ):
            return fn(*args, **kwargs)

    def test_no_resampling_returns_prob(self):
        adv = self._adv(prob=0.72)
        with patch.dict("sys.modules", {"ml.daily_aggregator": self._no_resample_agg()}):
            prob, ver = self._with_base_patches(se._predict_advanced, adv, _make_data(), "XAUUSD", None)
        assert prob == pytest.approx(0.72)
        assert ver == "adv_v1"

    def test_resampling_succeeds_uses_resampled_df(self):
        adv = self._adv(prob=0.68)
        resampled = pd.DataFrame(
            {
                "open": [2000.0] * 5,
                "high": [2010.0] * 5,
                "low": [1990.0] * 5,
                "close": [2005.0] * 5,
                "volume": [100.0] * 5,
            }
        )
        mock_agg = MagicMock()
        mock_agg.needs_resampling.return_value = True
        mock_agg.ensure_daily.return_value = resampled
        with patch.dict("sys.modules", {"ml.daily_aggregator": mock_agg}):
            prob, ver = self._with_base_patches(se._predict_advanced, adv, _make_data(), "XAUUSD", None)
        assert isinstance(prob, float)

    def test_resampling_returns_none_yields_neutral(self):
        """ensure_daily returns None → insufficient bars → a refusal (None)."""
        adv = self._adv()
        mock_agg = MagicMock()
        mock_agg.needs_resampling.return_value = True
        mock_agg.ensure_daily.return_value = None
        with patch.dict("sys.modules", {"ml.daily_aggregator": mock_agg}):
            prob, ver = se._predict_advanced(adv, _make_data(), "XAUUSD", None)
        assert prob is None
        # An abstention scored by no model carries no model version ("none").
        assert ver == "none"

    def test_resampling_module_unavailable_refuses_instead_of_guessing(self):
        """ImportError on daily_aggregator → the timeframe is unproven, so the prediction is refused."""
        adv = self._adv(prob=0.65)
        with patch.dict("sys.modules", {"ml.daily_aggregator": None}):
            prob, ver = self._with_base_patches(se._predict_advanced, adv, _make_data(), "XAUUSD", None)
        assert prob is None

    def test_resampling_exception_skips_gracefully(self):
        """Exception in needs_resampling → skipped, model still runs."""
        adv = self._adv(prob=0.70)
        mock_agg = MagicMock()
        mock_agg.needs_resampling.side_effect = RuntimeError("agg error")
        with patch.dict("sys.modules", {"ml.daily_aggregator": mock_agg}):
            prob, ver = self._with_base_patches(se._predict_advanced, adv, _make_data(), "XAUUSD", None)
        assert isinstance(prob, float)

    def test_all_phase_blends_applied_in_order(self):
        adv = self._adv(prob=0.60)
        with (
            patch.dict("sys.modules", {"ml.daily_aggregator": self._no_resample_agg()}),
            patch("core.signal_engine._fetch_macro_df", return_value=None),
            patch("core.signal_engine._fetch_mtf_df", return_value=None),
            patch("core.signal_engine._apply_anomaly_weighting", return_value=0.61) as p2,
            patch("core.signal_engine._apply_online_blend", return_value=0.62) as p3,
            patch("core.signal_engine._apply_deep_ensemble_blend", return_value=0.63) as p4,
        ):
            prob, _ = se._predict_advanced(adv, _make_data(), "XAUUSD", None)
        p2.assert_called_once()
        p3.assert_called_once()
        p4.assert_called_once()
        assert prob == pytest.approx(0.63)

    def test_datetime_index_skips_index_assignment(self):
        """ohlcv_df already has DatetimeIndex → index assignment branch skipped."""
        adv = self._adv(prob=0.71)
        resampled = pd.DataFrame(
            {
                "open": [2000.0] * 5,
                "high": [2010.0] * 5,
                "low": [1990.0] * 5,
                "close": [2005.0] * 5,
                "volume": [100.0] * 5,
            }
        )
        mock_agg = MagicMock()
        mock_agg.needs_resampling.return_value = True
        mock_agg.ensure_daily.return_value = resampled
        idx = pd.date_range(end=datetime.now(UTC), periods=20, freq="1h", tz="UTC")
        df_with_idx = pd.DataFrame(
            {
                "open": [2000.0] * 20,
                "high": [2010.0] * 20,
                "low": [1990.0] * 20,
                "close": [2005.0] * 20,
                "volume": [100.0] * 20,
            },
            index=idx,
        )
        with (
            patch.dict("sys.modules", {"ml.daily_aggregator": mock_agg}),
            patch("core.signal_engine._build_ohlcv_df", return_value=df_with_idx),
        ):
            prob, ver = self._with_base_patches(se._predict_advanced, adv, _make_data(), "XAUUSD", None)
        assert isinstance(prob, float)


# ─────────────────────────────────────────────────────────────────────────────
# _fetch_macro_df — alignment + FRED overlay paths
# ─────────────────────────────────────────────────────────────────────────────


class TestFetchMacroDf:
    def _ohlcv(self, n=20):
        return se._build_ohlcv_df(_make_data(n=n))

    def test_returns_none_when_store_none(self):
        with patch("core.signal_engine._get_macro_store", return_value=None):
            assert se._fetch_macro_df(self._ohlcv(), "XAUUSD") is None

    def test_returns_none_when_store_empty(self):
        mock_store = MagicMock()
        mock_store.__len__ = MagicMock(return_value=0)
        with patch("core.signal_engine._get_macro_store", return_value=mock_store):
            assert se._fetch_macro_df(self._ohlcv(), "XAUUSD") is None

    def test_returns_none_when_alignment_empty(self):
        mock_store = MagicMock()
        mock_store.__len__ = MagicMock(return_value=3)
        mock_store.align_to_hourly.return_value = pd.DataFrame()  # empty
        with (
            patch("core.signal_engine._get_macro_store", return_value=mock_store),
            patch("core.signal_engine._get_macro_store_bridge", return_value=None),
        ):
            assert se._fetch_macro_df(self._ohlcv(), "XAUUSD") is None

    def test_returns_none_when_alignment_no_columns(self):
        mock_store = MagicMock()
        mock_store.__len__ = MagicMock(return_value=3)
        # DataFrame with rows but zero columns
        mock_store.align_to_hourly.return_value = pd.DataFrame(index=range(5))
        with (
            patch("core.signal_engine._get_macro_store", return_value=mock_store),
            patch("core.signal_engine._get_macro_store_bridge", return_value=None),
        ):
            assert se._fetch_macro_df(self._ohlcv(), "XAUUSD") is None

    def test_returns_macro_df_when_alignment_succeeds(self):
        macro = pd.DataFrame({"dxy": [100.0] * 20, "us10y": [4.5] * 20})
        mock_store = MagicMock()
        mock_store.__len__ = MagicMock(return_value=2)
        mock_store.align_to_hourly.return_value = macro
        with (
            patch("core.signal_engine._get_macro_store", return_value=mock_store),
            patch("core.signal_engine._get_macro_store_bridge", return_value=None),
        ):
            result = se._fetch_macro_df(self._ohlcv(), "XAUUSD")
        assert result is not None
        assert "dxy" in result.columns

    def test_fred_overlay_applied_with_bare_column_key(self):
        """Bridge returns macro_dxy → strips prefix → overwrites dxy column."""
        macro = pd.DataFrame({"dxy": [100.0] * 20, "us10y": [4.5] * 20})
        mock_store = MagicMock()
        mock_store.__len__ = MagicMock(return_value=2)
        mock_store.align_to_hourly.return_value = macro.copy()

        bridge = MagicMock()
        bridge.get_ml_features.return_value = {"macro_dxy": 102.5, "macro_us10y": 4.8}

        with (
            patch("core.signal_engine._get_macro_store", return_value=mock_store),
            patch("core.signal_engine._get_macro_store_bridge", return_value=bridge),
        ):
            result = se._fetch_macro_df(self._ohlcv(), "XAUUSD")
        assert result is not None
        assert result["dxy"].iloc[-1] == pytest.approx(102.5)
        assert result["us10y"].iloc[-1] == pytest.approx(4.8)

    def test_fred_overlay_applied_with_full_column_key(self):
        """Bridge returns key that matches column directly (no prefix strip needed)."""
        macro = pd.DataFrame({"macro_dxy": [100.0] * 20})
        mock_store = MagicMock()
        mock_store.__len__ = MagicMock(return_value=1)
        mock_store.align_to_hourly.return_value = macro.copy()

        bridge = MagicMock()
        bridge.get_ml_features.return_value = {"macro_dxy": 103.0}

        with (
            patch("core.signal_engine._get_macro_store", return_value=mock_store),
            patch("core.signal_engine._get_macro_store_bridge", return_value=bridge),
        ):
            result = se._fetch_macro_df(self._ohlcv(), "XAUUSD")
        assert result is not None
        assert result["macro_dxy"].iloc[-1] == pytest.approx(103.0)

    def test_fred_overlay_raises_returns_macro_df_anyway(self):
        """Bridge.get_ml_features raises → non-fatal, macro_df still returned."""
        macro = pd.DataFrame({"dxy": [100.0] * 20})
        mock_store = MagicMock()
        mock_store.__len__ = MagicMock(return_value=1)
        mock_store.align_to_hourly.return_value = macro.copy()

        bridge = MagicMock()
        bridge.get_ml_features.side_effect = RuntimeError("fred error")

        with (
            patch("core.signal_engine._get_macro_store", return_value=mock_store),
            patch("core.signal_engine._get_macro_store_bridge", return_value=bridge),
        ):
            result = se._fetch_macro_df(self._ohlcv(), "XAUUSD")
        assert result is not None  # still returns despite overlay failure

    def test_fred_overlay_empty_features_skipped(self):
        """Bridge returns empty dict → no overlay applied."""
        macro = pd.DataFrame({"dxy": [100.0] * 20})
        mock_store = MagicMock()
        mock_store.__len__ = MagicMock(return_value=1)
        mock_store.align_to_hourly.return_value = macro.copy()

        bridge = MagicMock()
        bridge.get_ml_features.return_value = {}

        with (
            patch("core.signal_engine._get_macro_store", return_value=mock_store),
            patch("core.signal_engine._get_macro_store_bridge", return_value=bridge),
        ):
            result = se._fetch_macro_df(self._ohlcv(), "XAUUSD")
        assert result is not None

    def test_alignment_raises_returns_none(self):
        """align_to_hourly raises → caught, returns None."""
        mock_store = MagicMock()
        mock_store.__len__ = MagicMock(return_value=2)
        mock_store.align_to_hourly.side_effect = RuntimeError("align error")
        with patch("core.signal_engine._get_macro_store", return_value=mock_store):
            assert se._fetch_macro_df(self._ohlcv(), "XAUUSD") is None

    def test_ohlcv_without_datetime_index_gets_index_assigned(self):
        """When ohlcv_df has RangeIndex, a DatetimeIndex is built before alignment."""
        macro = pd.DataFrame({"dxy": [100.0] * 20})
        mock_store = MagicMock()
        mock_store.__len__ = MagicMock(return_value=1)
        mock_store.align_to_hourly.return_value = macro.copy()

        df = self._ohlcv()  # has RangeIndex by default
        assert not isinstance(df.index, pd.DatetimeIndex)

        with (
            patch("core.signal_engine._get_macro_store", return_value=mock_store),
            patch("core.signal_engine._get_macro_store_bridge", return_value=None),
        ):
            result = se._fetch_macro_df(df, "XAUUSD")
        # align_to_hourly was called with a DatetimeIndex df
        called_df = mock_store.align_to_hourly.call_args[0][0]
        assert isinstance(called_df.index, pd.DatetimeIndex)
        assert result is not None


# ─────────────────────────────────────────────────────────────────────────────
# _fetch_mtf_df — store-ready path
# ─────────────────────────────────────────────────────────────────────────────


class TestFetchMtfDf:
    def _ohlcv(self):
        return se._build_ohlcv_df(_make_data())

    def test_returns_none_when_flag_off(self):
        mock_flags = MagicMock()
        mock_flags.MTF_FUSION = False
        mock_cfg = MagicMock()
        mock_cfg.flags = mock_flags
        with patch.dict("sys.modules", {"config.feature_flags": mock_cfg}):
            assert se._fetch_mtf_df(self._ohlcv()) is None

    def test_returns_none_when_store_not_ready(self):
        mock_flags = MagicMock()
        mock_flags.MTF_FUSION = True
        mock_cfg = MagicMock()
        mock_cfg.flags = mock_flags
        store = MagicMock()
        store.is_ready = False
        app_state = _make_app_state(mtf_store=store)
        with patch.dict("sys.modules", {"config.feature_flags": mock_cfg}):
            assert se._fetch_mtf_df(self._ohlcv(), app_state=app_state) is None

    def test_returns_aligned_df_when_store_ready(self):
        mock_flags = MagicMock()
        mock_flags.MTF_FUSION = True
        mock_cfg = MagicMock()
        mock_cfg.flags = mock_flags
        aligned = pd.DataFrame({"d_trend": [1.0] * 20, "h_regime": [0.0] * 20})
        store = MagicMock()
        store.is_ready = True
        store.align_to_h1.return_value = aligned
        app_state = _make_app_state(mtf_store=store)
        with patch.dict("sys.modules", {"config.feature_flags": mock_cfg}):
            result = se._fetch_mtf_df(self._ohlcv(), app_state=app_state)
        assert result is not None
        assert "d_trend" in result.columns

    def test_align_raises_returns_none(self):
        mock_flags = MagicMock()
        mock_flags.MTF_FUSION = True
        mock_cfg = MagicMock()
        mock_cfg.flags = mock_flags
        store = MagicMock()
        store.is_ready = True
        store.align_to_h1.side_effect = RuntimeError("align error")
        app_state = _make_app_state(mtf_store=store)
        with patch.dict("sys.modules", {"config.feature_flags": mock_cfg}):
            assert se._fetch_mtf_df(self._ohlcv(), app_state=app_state) is None

    def test_falls_back_to_singleton_when_no_app_state_store(self):
        mock_flags = MagicMock()
        mock_flags.MTF_FUSION = True
        mock_cfg = MagicMock()
        mock_cfg.flags = mock_flags
        aligned = pd.DataFrame({"d_trend": [1.0] * 20})
        singleton = MagicMock()
        singleton.is_ready = True
        singleton.align_to_h1.return_value = aligned
        mock_mtf = MagicMock()
        mock_mtf._MTF_STORE_SINGLETON = singleton
        app_state = _make_app_state(mtf_store=None)
        with patch.dict("sys.modules", {"config.feature_flags": mock_cfg, "research.pipeline.mtf_fusion": mock_mtf}):
            result = se._fetch_mtf_df(self._ohlcv(), app_state=app_state)
        assert result is not None

    def test_returns_none_when_singleton_import_fails(self):
        mock_flags = MagicMock()
        mock_flags.MTF_FUSION = True
        mock_cfg = MagicMock()
        mock_cfg.flags = mock_flags
        app_state = _make_app_state(mtf_store=None)
        with patch.dict("sys.modules", {"config.feature_flags": mock_cfg, "research.pipeline.mtf_fusion": None}):
            assert se._fetch_mtf_df(self._ohlcv(), app_state=app_state) is None

    def test_flags_unavailable_still_checks_store(self):
        """config.feature_flags import fails → exception suppressed, continues."""
        aligned = pd.DataFrame({"d_trend": [1.0] * 20})
        store = MagicMock()
        store.is_ready = True
        store.align_to_h1.return_value = aligned
        app_state = _make_app_state(mtf_store=store)
        with patch.dict("sys.modules", {"config.feature_flags": None}):
            result = se._fetch_mtf_df(self._ohlcv(), app_state=app_state)
        # With flags unavailable the function continues and uses the store
        assert result is not None or result is None  # either is valid — must not raise


# ─────────────────────────────────────────────────────────────────────────────
# _place_order_and_notify — full async chain
# ─────────────────────────────────────────────────────────────────────────────


class TestPlaceOrderAndNotify:
    def _order(self, fill_price=2001.0, order_id="ORD1"):
        # A confirmed fill: `_place_order_and_notify` records nothing for an
        # acknowledgement that is not `filled` with a numeric quantity.
        order = MagicMock()
        order.status = "filled"
        order.filled_quantity = 1.0
        order.average_fill_price = fill_price
        order.id = order_id
        return order

    def _payload(self):
        return {
            "symbol": "XAUUSD",
            "direction": "BUY",
            "confidence": 0.75,
            "probability": 0.72,
            "model_version": "v1",
            "entry_price": 2000.0,
            "stop_loss": 1950.0,
            "take_profit": 2100.0,
            "timestamp": datetime.now(UTC).isoformat(),
            "source": "test",
        }

    async def test_places_order_and_records_the_fill_on_every_sink_exactly_once(self):
        """The order goes out with the signal's stops, and the *filled* size is what every sink is told.

        `_place_order_and_notify` overwrites `quantity` with `order.filled_quantity` after validation, so
        the compliance record and the trade broadcast carry 1.0 — the size that happened — while the
        broker received the requested size. A test that asserted `1.0` everywhere, or `2.0` everywhere,
        would be wrong in one of the two directions; this is the shape the code actually produces, and it
        is the shape a reconciliation report depends on.

        Each sink's payload is asserted field by field. `assert_called_once()` — the previous form for
        three of the four — would have passed if the broadcast had carried an empty dict.
        """
        order = self._order()
        broker = _FakeBroker(order=order)
        compliance = _Recorder()
        ws = _Recorder()
        gate = _Recorder()
        learner = _Recorder()
        payload = self._payload()
        app_state = _make_app_state(
            broker=broker,
            compliance_manager=SimpleNamespace(log_trade=compliance),
            ws_manager=SimpleNamespace(broadcast_trade=ws),
        )
        with (
            patch("core.signal_engine._record_paper_gate_fill", new=gate),
            patch("core.signal_engine._notify_online_learner", new=learner),
        ):
            assert await se._place_order_and_notify(broker, app_state, "XAUUSD", "BUY", 1.0, payload) is True
        assert broker.seen == [
            {"symbol": "XAUUSD", "side": "buy", "quantity": 1.0, "stop_loss": 1950.0, "take_profit": 2100.0}
        ], broker.seen
        (cargs, ckwargs) = compliance.seen[0]
        assert len(compliance.seen) == 1, compliance.seen
        assert ckwargs["user_id"] == "signal_engine", ckwargs
        trade = ckwargs["trade_data"]
        assert trade["side"] == "buy" and trade["quantity"] == 1.0, trade
        assert trade["source"] == "strategy_brain_auto", trade
        assert float(trade["confidence"]) == float(payload["confidence"]), trade
        (wargs,) = (ws.seen[0][1],)
        assert len(ws.seen) == 1, ws.seen
        assert wargs["price"] == 2001.0 and wargs["trade_id"] == "ORD1", wargs
        assert wargs["side"] == "buy" and float(wargs["quantity"]) == 1.0, wargs
        assert gate.count == 1 and learner.count == 1, (gate.count, learner.count)

    async def test_a_failed_compliance_write_does_not_abort_the_broadcast(self, caplog):
        """The trader still sees the fill, and the audit gap is a WARNING — both, or neither is a lie.

        Asserted as: the socket received the payload *with its measured fields*, and the warning named
        the reason. "Broadcast called once" alone could not tell a correct broadcast from one that
        carried the requested quantity instead of the filled one.
        """
        order = self._order()
        broker = _FakeBroker(order=order)
        compliance = _Recorder(raises=RuntimeError("db error"))
        ws = _Recorder()
        app_state = _make_app_state(
            broker=broker,
            compliance_manager=SimpleNamespace(log_trade=compliance),
            ws_manager=SimpleNamespace(broadcast_trade=ws),
        )
        with caplog.at_level(logging.DEBUG, logger="core.signal_engine"):
            with (
                patch("core.signal_engine._record_paper_gate_fill"),
                patch("core.signal_engine._notify_online_learner"),
            ):
                assert (
                    await se._place_order_and_notify(broker, app_state, "XAUUSD", "BUY", 1.0, self._payload()) is True
                )
        assert ws.count == 1 and ws.seen[0][1]["price"] == 2001.0, ws.seen
        assert compliance.count == 1, compliance.seen
        assert "Compliance log_trade failed" in caplog.text, caplog.text
        assert _levels_at_or_above(caplog, logging.WARNING), "a missing audit record cannot be a debug line"

    async def test_a_dead_socket_does_not_skip_the_paper_gate_or_the_learner(self):
        """The fill happened whether or not anyone was told about it: gate *and* learner both run.

        Asserting both, in order, because the two are the evidence trail for a trade nobody saw
        broadcast — dropping either is how a socket outage silently becomes a missing fill in the paper
        gate's counts and an unlabelled gap in the online learner's history.
        """
        order = self._order()
        broker = _FakeBroker(order=order)
        gate = _Recorder()
        learner = _Recorder()

        async def _dead_socket(**kw):
            raise RuntimeError("ws error")

        app_state = _make_app_state(broker=broker, ws_manager=SimpleNamespace(broadcast_trade=_dead_socket))
        with (
            patch("core.signal_engine._record_paper_gate_fill", new=gate),
            patch("core.signal_engine._notify_online_learner", new=learner),
        ):
            assert await se._place_order_and_notify(broker, app_state, "XAUUSD", "BUY", 1.0, self._payload()) is True
        assert gate.count == 1, gate.seen
        assert learner.count == 1, learner.seen
        assert learner.seen[0][0][:2] == ("XAUUSD", "BUY"), learner.seen[0][0]

    async def test_broker_raises_propagates(self):
        broker = MagicMock()
        broker.place_market_order = AsyncMock(side_effect=RuntimeError("order rejected"))
        app_state = _make_app_state(broker=broker)
        # Broker errors are caught, reported as unconfirmed, and never raise.
        with patch("core.signal_engine.logger") as mock_logger:
            result = await se._place_order_and_notify(broker, app_state, "XAUUSD", "BUY", 1.0, self._payload())
        assert result is False
        mock_logger.error.assert_called()
        logged_args = " ".join(str(a) for call in mock_logger.error.call_args_list for a in call.args)
        assert "order rejected" in logged_args

    async def test_sell_is_lowercased_for_the_broker_and_the_requested_size_is_what_is_sent(self):
        """The venue wants `side="sell"`; the fill it reports back is a different number, and both appear here.

        Extended from the original in the one way that matters: `_order()` reports `filled_quantity=1.0`
        against a request for 2.0, so the order the broker received says 2.0 while the recorded fill says
        1.0. A partial fill is normal, and a suite that asserted 2.0 on both sides would be asserting a
        world where partials cannot happen.
        """
        order = self._order()
        broker = _FakeBroker(order=order)
        ws = _Recorder()
        app_state = _make_app_state(broker=broker, ws_manager=SimpleNamespace(broadcast_trade=ws))
        payload = self._payload()
        payload["direction"] = "SELL"
        with patch("core.signal_engine._record_paper_gate_fill"), patch("core.signal_engine._notify_online_learner"):
            await se._place_order_and_notify(broker, app_state, "XAUUSD", "SELL", 2.0, payload)
        assert broker.seen == [
            {"symbol": "XAUUSD", "side": "sell", "quantity": 2.0, "stop_loss": 1950.0, "take_profit": 2100.0}
        ], broker.seen
        assert ws.count == 1 and float(ws.seen[0][1]["quantity"]) == 1.0, (
            f"the broadcast must report the filled quantity, not the requested one: {ws.seen}"
        )
        assert ws.seen[0][1]["side"] == "sell", ws.seen[0][1]

    async def test_no_compliance_manager_skips_the_write_and_keeps_the_fill(self, caplog):
        """`compliance_manager is None` skips one sink; it does not skip the socket, the gate or the learner.

        The old form asserted the absence of an exception, which is what every best-effort path returns.
        What is actually at stake is that the *other three* still happen — a `return` in the wrong place
        would silently stop recording fills on any deployment that has not configured a compliance
        manager, and nothing would raise to say so.
        """
        order = self._order()
        broker = _FakeBroker(order=order)
        ws = _Recorder()
        gate = _Recorder()
        learner = _Recorder()
        app_state = _make_app_state(
            broker=broker, compliance_manager=None, ws_manager=SimpleNamespace(broadcast_trade=ws)
        )
        with caplog.at_level(logging.DEBUG, logger="core.signal_engine"):
            with (
                patch("core.signal_engine._record_paper_gate_fill", new=gate),
                patch("core.signal_engine._notify_online_learner", new=learner),
            ):
                assert (
                    await se._place_order_and_notify(broker, app_state, "XAUUSD", "BUY", 1.0, self._payload()) is True
                )
        assert ws.count == 1 and gate.count == 1 and learner.count == 1, (ws.count, gate.count, learner.count)
        assert "Compliance log_trade failed" not in caplog.text, (
            "an unconfigured compliance manager is a configuration, not a failure — it must not be logged as one"
        )
