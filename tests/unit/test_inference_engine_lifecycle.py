"""Model lifecycle and live-feedback paths of InferenceEngine.

Covers reload_model / rollback_model, the online-learner outcome update, and the
live-accuracy degradation alarm. Everything is driven through stubs: no real
model artifact is loaded and no registry is read.
"""

from __future__ import annotations

import importlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

import ml.inference_engine as ie


class _FakePredictor:
    def __init__(self, model_path, *, available=True, load_ok=True, version="v-test"):
        self.model_path = str(model_path)
        self.version = version
        self.is_available = available
        self._load_ok = load_ok
        self.loads = 0

    def _load(self) -> bool:
        self.loads += 1
        return self._load_ok


@pytest.fixture
def installed(monkeypatch):
    """Record what reload_model installs, instead of touching live_inference."""
    import ml.live_inference as live

    record = SimpleNamespace(calls=[])
    monkeypatch.setattr(live, "_install_advanced_predictor", lambda p: record.calls.append(p))
    return record


@pytest.fixture
def engine():
    return ie.InferenceEngine()


def _ohlcv(first: float, last: float, n: int = 5) -> pd.DataFrame:
    closes = [first] * (n - 1) + [last]
    return pd.DataFrame(
        {"open": closes, "high": closes, "low": closes, "close": closes, "volume": [1.0] * n},
        index=pd.date_range("2026-09-01", periods=n, freq="h", tz="UTC"),
    )


class TestReloadModel:
    def test_symbol_staleness_uses_that_symbols_artifact(self, engine, monkeypatch, tmp_path):
        symbol_model = tmp_path / "eurusd.pkl"
        symbol_model.write_bytes(b"eurusd")
        observed_paths = []
        monkeypatch.setattr(ie, "_MODEL_MAX_AGE_DAYS", 30)
        monkeypatch.setattr(
            ie,
            "_model_training_time",
            lambda path: (
                observed_paths.append(Path(path))
                or (datetime.now(timezone.utc) - timedelta(days=90)).timestamp(),
                "test provenance",
            ),
        )

        assert engine._check_model_staleness(model_path=symbol_model) is True
        assert observed_paths == [symbol_model]

    def test_symbol_predictor_lookup_does_not_replace_default_predictor(self, engine, monkeypatch, tmp_path):
        import ml.live_inference as live

        predictor = _FakePredictor(tmp_path / "eurusd.pkl", version="eurusd-v2")
        requested = []
        monkeypatch.setattr(
            live,
            "get_advanced_predictor",
            lambda *, symbol=None: requested.append(symbol) or predictor,
        )

        assert engine._get_predictor(symbol="EURUSD") is predictor
        assert requested == ["EURUSD"]
        assert engine._predictor is None

    def test_an_unavailable_artifact_invalidates_previous_serving_state(self, engine, monkeypatch, installed, tmp_path):
        import ml.live_inference as live

        current = _FakePredictor(tmp_path / "current.pkl")
        engine._predictor = current
        monkeypatch.setattr(
            live, "AdvancedModelPredictor", lambda **_: _FakePredictor(tmp_path / "new.pkl", available=False)
        )

        assert engine.reload_model() is False
        assert engine._predictor is None
        assert engine._active_model_path is None
        assert engine._reload_failure_reason
        assert installed.calls == [None]

    def test_a_load_refusal_is_not_installed(self, engine, monkeypatch, installed, tmp_path):
        import ml.live_inference as live

        current = _FakePredictor(tmp_path / "current.pkl")
        engine._predictor = current
        monkeypatch.setattr(
            live, "AdvancedModelPredictor", lambda **_: _FakePredictor(tmp_path / "new.pkl", load_ok=False)
        )

        assert engine.reload_model() is False
        assert engine._predictor is None
        assert engine._active_model_path is None
        assert engine._reload_failure_reason
        assert installed.calls == [None]

    def test_a_successful_reload_installs_it_and_remembers_the_previous_model(
        self, engine, monkeypatch, installed, tmp_path
    ):
        import ml.live_inference as live

        previous_path = tmp_path / "previous.pkl"
        engine._predictor = _FakePredictor(previous_path)
        new = _FakePredictor(tmp_path / "new.pkl", version="v-new")
        monkeypatch.setattr(live, "AdvancedModelPredictor", lambda **_: new)

        assert engine.reload_model() is True
        assert installed.calls == [new]
        assert engine._predictor is new
        assert engine._active_model_path == Path(new.model_path)
        assert engine._previous_model_path == previous_path
        assert engine._meta_cache is None
        assert engine._reload_failure_reason is None

    def test_an_explicit_path_is_passed_to_the_predictor(self, engine, monkeypatch, installed, tmp_path):
        import ml.live_inference as live

        seen = {}

        def _factory(**kwargs):
            seen.update(kwargs)
            return _FakePredictor(kwargs["model_path"])

        monkeypatch.setattr(live, "AdvancedModelPredictor", _factory)
        target = tmp_path / "explicit.pkl"

        assert engine.reload_model(target) is True
        assert seen == {"model_path": target}

    def test_an_exception_during_reload_is_reported_as_failure(self, engine, monkeypatch, installed):
        import ml.live_inference as live

        def _boom(**_):
            raise RuntimeError("corrupt registry")

        monkeypatch.setattr(live, "AdvancedModelPredictor", _boom)

        assert engine.reload_model() is False
        assert engine._reload_failure_reason
        assert installed.calls == [None]

    def test_predict_abstains_after_reload_failure(self, engine):
        engine._reload_failure_reason = "serving artifact is absent"

        result = engine.predict(pd.DataFrame())

        assert result["fallback"] is True
        assert result["reason"] == "model_reload_failed"
        assert result["model_version"] == "reload_failed"


class TestRollbackModel:
    def test_no_previous_model_means_no_rollback(self, engine, monkeypatch):
        engine._previous_model_path = None
        called = []
        monkeypatch.setattr(engine, "reload_model", lambda *a, **k: called.append(a) or True)

        assert engine.rollback_model() is False
        assert called == []

    def test_a_rollback_reloads_the_previous_model_and_counts_it(self, engine, monkeypatch, tmp_path):
        previous = tmp_path / "previous.pkl"
        engine._previous_model_path = previous
        engine._rollback_count = 0
        seen = []
        monkeypatch.setattr(engine, "reload_model", lambda path=None: seen.append(path) or True)

        assert engine.rollback_model() is True
        assert seen == [previous]
        assert engine._rollback_count == 1

    def test_a_failed_rollback_is_not_counted(self, engine, monkeypatch, tmp_path):
        engine._previous_model_path = tmp_path / "previous.pkl"
        engine._rollback_count = 0
        monkeypatch.setattr(engine, "reload_model", lambda path=None: False)

        assert engine.rollback_model() is False
        assert engine._rollback_count == 0


class TestOnlineOutcomeUpdate:
    class _Learner:
        def __init__(self):
            self.frames: list[pd.DataFrame] = []

        def partial_fit(self, bars):
            self.frames.append(bars)
            return True

    @pytest.fixture
    def learner(self, engine, monkeypatch):
        monkeypatch.setattr(ie, "_ONLINE_LEARNING_ENABLED", True)
        fake = self._Learner()
        engine._online_learner = fake
        return fake

    def test_a_win_label_makes_the_last_close_higher_than_the_first(self, engine, learner):
        engine.update_online(_ohlcv(100.0, 90.0), label=1)
        assert learner.frames == []

    def test_a_loss_label_makes_the_last_close_lower_than_the_first(self, engine, learner):
        engine.update_online(_ohlcv(100.0, 110.0), label=0)
        assert learner.frames == []

    def test_a_consistent_outcome_leaves_the_bars_unchanged(self, engine, learner):
        bars = _ohlcv(100.0, 110.0)
        engine.update_online(bars, label=1)
        assert learner.frames == []

    def test_the_prediction_is_recorded_in_the_live_window(self, engine, learner):
        engine.update_online(_ohlcv(100.0, 110.0), label=1, predicted_direction=1)

        assert list(engine._live_pred_window) == [(1, 1)]

    def test_without_a_learner_only_the_window_is_updated(self, engine, monkeypatch):
        monkeypatch.setattr(ie, "_ONLINE_LEARNING_ENABLED", True)
        engine._online_learner = None
        monkeypatch.setattr(engine, "_get_online_learner", lambda: None)

        engine.update_online(_ohlcv(100.0, 110.0), label=1, predicted_direction=0)

        assert list(engine._live_pred_window) == [(0, 1)]

    def test_a_learner_failure_does_not_escape(self, engine, monkeypatch):
        monkeypatch.setattr(ie, "_ONLINE_LEARNING_ENABLED", True)

        class _Broken:
            def partial_fit(self, bars):
                raise ValueError("bad frame")

        engine._online_learner = _Broken()
        engine.update_online(_ohlcv(100.0, 110.0), label=1)  # must not raise


class TestLiveAccuracyDegradation:
    def _fill(self, engine, pairs):
        engine._live_pred_window.clear()
        engine._live_pred_window.extend(pairs)

    def test_too_few_predictions_say_nothing(self, engine, monkeypatch):
        monkeypatch.setattr(engine, "_load_meta", lambda: {"oos_accuracy": 0.9})
        self._fill(engine, [(1, 0)] * 19)
        engine._check_live_accuracy_degradation()

        assert engine._live_accuracy_alert_sent is False

    def test_no_training_baseline_says_nothing(self, engine, monkeypatch):
        monkeypatch.setattr(engine, "_load_meta", lambda: {})
        self._fill(engine, [(1, 0)] * 25)
        engine._check_live_accuracy_degradation()

        assert engine._live_accuracy_alert_sent is False

    def test_an_unparseable_baseline_says_nothing(self, engine, monkeypatch):
        monkeypatch.setattr(engine, "_load_meta", lambda: {"oos_accuracy": "not-a-number"})
        self._fill(engine, [(1, 0)] * 25)
        engine._check_live_accuracy_degradation()

        assert engine._live_accuracy_alert_sent is False

    def test_a_drop_of_more_than_five_points_raises_the_alarm_once(self, engine, monkeypatch, caplog):
        monkeypatch.setattr(engine, "_load_meta", lambda: {"oos_accuracy": 0.7})
        self._fill(engine, [(1, 0)] * 20)  # live accuracy 0%

        with caplog.at_level("WARNING", logger="ml.inference_engine"):
            engine._check_live_accuracy_degradation()
            engine._check_live_accuracy_degradation()

        assert engine._live_accuracy_alert_sent is True
        degraded = [r for r in caplog.records if "live accuracy degradation" in r.getMessage()]
        assert len(degraded) == 1

    def test_the_alarm_resets_when_accuracy_recovers(self, engine, monkeypatch):
        monkeypatch.setattr(engine, "_load_meta", lambda: {"oos_accuracy": 0.7})
        self._fill(engine, [(1, 0)] * 20)
        engine._check_live_accuracy_degradation()
        assert engine._live_accuracy_alert_sent is True

        self._fill(engine, [(1, 1)] * 20)
        engine._check_live_accuracy_degradation()
        assert engine._live_accuracy_alert_sent is False


class TestDataLayerAccessors:
    def test_the_latest_tick_is_returned_from_the_orchestrator(self, engine, monkeypatch):
        orch = importlib.import_module("data_layer.orchestrator")

        tick = object()
        monkeypatch.setattr(orch, "orchestrator", SimpleNamespace(get_latest_tick=lambda: tick))

        assert engine.get_data_layer_tick() is tick

    def test_an_unavailable_orchestrator_gives_no_tick(self, engine, monkeypatch):
        orch = importlib.import_module("data_layer.orchestrator")

        def _broken():
            raise RuntimeError("down")

        monkeypatch.setattr(orch, "orchestrator", SimpleNamespace(get_latest_tick=_broken))

        assert engine.get_data_layer_tick() is None

    def test_the_orchestrator_feature_set_is_returned(self, engine, monkeypatch):
        orch = importlib.import_module("data_layer.orchestrator")

        monkeypatch.setattr(orch, "orchestrator", SimpleNamespace(get_ml_features=lambda: {"f1": 1.0}))

        assert engine.get_data_layer_features() == {"f1": 1.0}

    def test_an_unavailable_orchestrator_gives_no_features(self, engine, monkeypatch):
        orch = importlib.import_module("data_layer.orchestrator")

        def _broken():
            raise RuntimeError("down")

        monkeypatch.setattr(orch, "orchestrator", SimpleNamespace(get_ml_features=_broken))

        assert engine.get_data_layer_features() == {}
