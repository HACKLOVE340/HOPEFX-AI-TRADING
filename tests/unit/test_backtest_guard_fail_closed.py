"""A backtest cannot silently run without its negative-shift guard."""

import builtins
from datetime import datetime, timezone
from types import SimpleNamespace

import pandas as pd
import pytest

from backtesting.engine import BacktestEngine, TickData
from risk.lookahead_guard import LookAheadBiasError


NOW = datetime(2024, 1, 1, tzinfo=timezone.utc)


def _engine(strategy):
    engine = BacktestEngine()
    engine.set_strategy(strategy, ["XAUUSD"])

    class Data:
        requested = False

        def get_data(self, start, end, symbols):
            self.requested = True
            return iter([(NOW, "XAUUSD", TickData(NOW, "XAUUSD", 2000, 2001))])

    data = Data()
    engine.set_data_handler(data)
    return engine, data


def test_missing_guard_refuses_before_data_or_state_mutation(monkeypatch):
    calls = []
    engine, data = _engine(lambda **kwargs: calls.append(kwargs) or [])
    engine.capital = 1234
    engine.lookahead_protection = "no_lookahead_context"  # stale previous run
    real_import = builtins.__import__

    def broken_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "risk.lookahead_guard" and "no_lookahead_context" in fromlist:
            raise ImportError("injected missing guard")
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", broken_import)
    with pytest.raises(RuntimeError, match="look-ahead guard unavailable"):
        engine.run(NOW, NOW)
    assert not data.requested
    assert calls == []
    assert engine.capital == 1234
    assert engine.lookahead_protection == "not_run"
    assert engine.feature_guard is None


def test_noncallable_guard_refuses_before_data(monkeypatch):
    import risk.lookahead_guard as guard

    engine, data = _engine(lambda **kwargs: [])
    monkeypatch.setattr(guard, "no_lookahead_context", None)
    with pytest.raises(RuntimeError, match="look-ahead guard unavailable"):
        engine.run(NOW, NOW)
    assert not data.requested
    assert engine.lookahead_protection == "not_run"


def test_real_strategy_negative_shift_is_refused():
    calls = []

    def strategy(**kwargs):
        calls.append(True)
        pd.Series([1, 2]).shift(-1)
        return []

    engine, data = _engine(strategy)
    with pytest.raises(LookAheadBiasError):
        engine.run(NOW, NOW)
    assert data.requested and calls == [True]
    assert engine.lookahead_protection == "no_lookahead_context"
    assert engine.feature_guard is not None  # present, not claimed as consulted


def test_guarded_strategy_can_complete_and_does_not_claim_timestamp_validation():
    calls = []
    engine, data = _engine(lambda **kwargs: calls.append(True) or [])
    # Metrics are outside the guard contract and have optional plotting deps.
    engine._calculate_metrics = lambda *_: SimpleNamespace(total_return=0, max_drawdown=0, sharpe_ratio=0)
    engine.run(NOW, NOW)
    assert data.requested and calls == [True]
    assert engine.lookahead_protection == "no_lookahead_context"
    assert engine.feature_guard is not None


def test_empty_data_does_not_claim_guard_ran():
    engine, _ = _engine(lambda **kwargs: pytest.fail("strategy must not run"))

    class Empty:
        def get_data(self, start, end, symbols):
            return iter(())

    engine.set_data_handler(Empty())
    with pytest.raises(ValueError, match="No equity history"):
        engine.run(NOW, NOW)
    assert engine.lookahead_protection == "not_run"


def test_swallowed_shift_violation_refuses_before_order_or_metrics():
    from backtesting.cli_runner import MLInferenceStrategy

    strategy = MLInferenceStrategy.__new__(MLInferenceStrategy)
    index = pd.date_range(end=NOW, periods=110, freq="D")
    strategy._df = pd.DataFrame({"close": range(110)}, index=index)
    strategy.symbol = "XAUUSD"
    strategy._pred_symbol = "XAU_USD"
    strategy.window = 110

    class Predictor:
        called = False

        def predict(self, window, *, symbol):
            self.called = True
            # MLInferenceStrategy catches this RuntimeError subclass and would
            # previously return [] as if this were a normal abstention.
            window["close"].shift(-1)
            return {"direction": "neutral"}

    predictor = Predictor()
    strategy._engine = predictor
    engine, data = _engine(strategy)
    engine._calculate_metrics = lambda *_: pytest.fail("violation must prevent metrics")
    engine._execute_signal = lambda *_: pytest.fail("violation must prevent execution")
    with pytest.raises(LookAheadBiasError, match="caught guard violation"):
        engine.run(NOW, NOW)
    assert data.requested and predictor.called


def test_observation_tracks_swallowed_violation_in_nested_contexts():
    from risk.lookahead_guard import no_lookahead_context

    with no_lookahead_context("outer") as outer:
        with no_lookahead_context("inner") as inner:
            try:
                pd.Series([1, 2]).shift(-1)
            except LookAheadBiasError:
                pass
        assert "Series.shift(-1)" in inner.violation
    assert "Series.shift(-1)" in outer.violation


def test_guard_without_observation_refuses_before_strategy(monkeypatch):
    from contextlib import nullcontext
    import risk.lookahead_guard as guard

    calls = []
    engine, data = _engine(lambda **kwargs: calls.append(True) or [])
    monkeypatch.setattr(guard, "no_lookahead_context", lambda label: nullcontext())
    with pytest.raises(RuntimeError, match="did not report its status"):
        engine.run(NOW, NOW)
    assert data.requested
    assert calls == []
    assert engine.lookahead_protection == "not_run"


def test_generator_strategy_is_refused_without_starting_or_executing_signals():
    activity = []

    def strategy(**kwargs):
        activity.append("generator started")
        yield {"action": "buy", "quantity": 1}
        pd.Series([1, 2]).shift(-1)

    engine, data = _engine(strategy)
    engine._execute_signal = lambda *_: pytest.fail("no signal should execute")
    engine._calculate_metrics = lambda *_: pytest.fail("no metrics should be produced")
    with pytest.raises(TypeError, match="lazy signals are refused"):
        engine.run(NOW, NOW)
    assert data.requested
    assert activity == []


def test_custom_lazy_iterable_is_refused_without_calling_user_code():
    calls = []

    class LazySignals:
        def __bool__(self):
            calls.append("bool")
            return True

        def __iter__(self):
            calls.append("iter")
            return iter(())

    engine, _ = _engine(lambda **kwargs: LazySignals())
    engine._calculate_metrics = lambda *_: pytest.fail("no metrics should be produced")
    with pytest.raises(TypeError, match="lazy signals are refused"):
        engine.run(NOW, NOW)
    assert calls == []


@pytest.mark.parametrize(
    "signals", [[{"action": "buy", "quantity": 1}], ({"action": "buy", "quantity": 1},), [], (), None]
)
def test_eager_strategy_outputs_still_work(signals):
    engine, _ = _engine(lambda **kwargs: signals)
    executed = []
    engine._execute_signal = lambda signal, tick: executed.append(signal)
    engine._calculate_metrics = lambda *_: SimpleNamespace(total_return=0, max_drawdown=0, sharpe_ratio=0)
    engine.run(NOW, NOW)
    assert executed == list(signals or ())


def test_spawned_thread_cannot_hide_guard_violation():
    import threading

    worker_events = []

    def strategy(**kwargs):
        def worker():
            try:
                pd.Series([1, 2]).shift(-1)
            except LookAheadBiasError:
                worker_events.append("caught")

        thread = threading.Thread(target=worker)
        thread.start()
        thread.join(5)
        assert not thread.is_alive()
        return [{"action": "buy", "quantity": 1}]

    engine, data = _engine(strategy)
    engine._execute_signal = lambda *_: pytest.fail("violation must prevent execution")
    engine._calculate_metrics = lambda *_: pytest.fail("violation must prevent metrics")
    with pytest.raises(LookAheadBiasError, match="caught guard violation"):
        engine.run(NOW, NOW)
    assert data.requested and worker_events == ["caught"]


def test_cross_thread_violation_marks_all_active_guards_but_not_future_ones():
    import threading
    from risk.lookahead_guard import no_lookahead_context

    outcomes = []
    with no_lookahead_context("first") as first, no_lookahead_context("second") as second:

        def worker():
            try:
                pd.DataFrame({"x": [1, 2]}).shift(-1)
            except LookAheadBiasError:
                outcomes.append("caught")

        thread = threading.Thread(target=worker)
        thread.start()
        thread.join(5)
        assert not thread.is_alive()
    assert outcomes == ["caught"]
    assert first.violation and second.violation
    with no_lookahead_context("later") as later:
        assert later.violation is None
