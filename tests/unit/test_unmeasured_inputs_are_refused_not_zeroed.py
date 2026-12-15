"""An input nobody measured is refused or left missing, never turned into a number.

Three defects fixed 2026-12-13 (owner asked "fix those three"):

1. ``ml/advanced_predictor.py`` filled the scored row, the variance window,
   the MTF columns and a feature the model knows no mean for with 0.0, then
   scored it. The online adapter and the hybrid ensemble's XGB leg did the
   same. ``ml/inference_engine.py`` zero-filled its MTF columns before its own
   NaN gate could see them.
2. ``ml/features_extended.py::add_data_layer_features`` gave every key the data
   layer did not return a placeholder (spread 0.0, buy pressure 0.5, hours to
   the next event 48.0, tick confidence 1.0, VIX 0.0 ...), and the data layer
   itself reported a missing tick as spread 0.0 and confidence 0.0, and fewer
   than ten ticks as a full set of neutral microstructure readings.
3. ``data_layer/feeds/macro/cftc_cot.py`` injected five years of zero COT
   positioning into the macro store when CFTC and the local cache were both
   unavailable, and turned missing report fields into zeros.
"""

from __future__ import annotations

import asyncio
import importlib
import sys
import types
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

pytestmark = pytest.mark.unit


# ── helpers ──────────────────────────────────────────────────────────────────


def _ohlcv(n: int = 60) -> pd.DataFrame:
    idx = pd.date_range("2024-01-01", periods=n, freq="1h", tz="UTC")
    c = 2000.0 + np.linspace(0.0, 5.0, n)
    return pd.DataFrame({"open": c, "high": c + 1, "low": c - 1, "close": c, "volume": np.ones(n)}, index=idx)


class _RecordingModel:
    classes_ = [0, 1]

    def __init__(self) -> None:
        self.seen: list[pd.DataFrame] = []

    def predict_proba(self, X):
        self.seen.append(pd.DataFrame(X).copy())
        return np.array([[0.2, 0.8]] * len(X))


def _eligible():
    return SimpleNamespace(allowed=True, code="ELIGIBLE", reason="fixture", model="v1")


def _predictor(feature_names, means=None):
    from ml.advanced_predictor import AdvancedPredictor

    p = AdvancedPredictor(min_bars=10)
    p._model = _RecordingModel()
    p._feature_names = list(feature_names)
    p._feature_means = dict(means or {})
    p._load = lambda: True  # type: ignore[method-assign]
    p._is_stale = lambda: False  # type: ignore[method-assign]
    return p


def _window(cols: dict[str, np.ndarray], n: int = 30) -> pd.DataFrame:
    idx = _ohlcv(60).index[-n:]
    return pd.DataFrame(cols, index=idx)


def _predict(p, window: pd.DataFrame, **kwargs):
    def _build(*_a, **_k):
        p._last_feature_window = window
        return window.iloc[[-1]].copy()

    with (
        patch("ml.model_eligibility.active_model_eligibility", return_value=_eligible()),
        patch("ml.feature_set.assert_feature_set_compatible", return_value=None),
        patch.object(p, "_build_features", side_effect=_build),
    ):
        return p.predict(_ohlcv(), symbol="XAUUSD", **kwargs)


# ── 1. the predictor refuses instead of scoring zeros ───────────────────────


def test_a_missing_reading_on_the_scored_row_is_refused_not_scored_as_zero():
    rng = np.random.default_rng(1)
    b = rng.normal(size=30)
    b[-1] = np.nan
    p = _predictor(["a", "b"])
    out = _predict(p, _window({"a": rng.normal(size=30), "b": b}))
    assert out["abstain"] is True
    assert out["abstain_reason"].startswith("unmeasured_features")
    assert p._model.seen == [], "the model scored a row with an unmeasured feature"


def test_a_feature_with_no_column_and_no_training_mean_is_refused():
    rng = np.random.default_rng(2)
    p = _predictor(["a", "c"])  # no mean known for "c"
    out = _predict(p, _window({"a": rng.normal(size=30)}))
    assert out["abstain"] is True
    assert out["abstain_reason"].startswith("unmeasured_features")
    assert p._model.seen == []


def test_an_mtf_column_with_no_reading_yet_is_refused_not_scored_as_zero():
    rng = np.random.default_rng(3)
    window = _window({"a": rng.normal(size=30)})
    # Regime data that only starts after the newest bar: nothing describes it.
    mtf = pd.DataFrame({"mtf_trend": [1.0, 1.0]}, index=window.index[-1] + pd.to_timedelta([1, 2], unit="h"))
    p = _predictor(["a", "mtf_trend"])
    out = _predict(p, window, mtf_df=mtf)
    assert out["abstain"] is True
    assert out["abstain_reason"].startswith("unmeasured_features")
    assert p._model.seen == []


def test_missing_readings_on_older_rows_do_not_stop_a_fully_measured_row():
    rng = np.random.default_rng(4)
    a = rng.normal(size=30)
    b = rng.normal(size=30)
    b[:5] = np.nan
    p = _predictor(["a", "b"])
    out = _predict(p, _window({"a": a, "b": b}))
    assert len(p._model.seen) == 1
    assert not str(out.get("abstain_reason") or "").startswith("unmeasured_features")
    assert p._model.seen[0].iloc[0].tolist() == pytest.approx([a[-1], b[-1]])


def test_the_online_adapter_is_not_trained_on_an_unmeasured_row():
    import ml.advanced_predictor as ap

    p = _predictor(["a", "b"])

    class _Adapter:
        def __init__(self):
            self.rows = []

        def update(self, row, label):
            self.rows.append(np.asarray(row, dtype=float))

    p._adapter = _Adapter()
    row = pd.DataFrame({"a": [1.0], "b": [np.nan]})
    with (
        patch.object(ap, "ONLINE_LEARNING_ENABLED", True),
        patch.object(p, "_build_features", return_value=row),
    ):
        assert p.update(_ohlcv(), label=1) is False
    assert p._adapter.rows == [], "the adapter learned from a zero that was never measured"


def test_the_hybrid_xgb_leg_refuses_a_non_finite_feature_row():
    import ml.advanced_predictor as ap

    p = _predictor(["a", "b", "c"])
    with (
        patch.object(ap, "get_predictor", lambda symbol=None: p),
        patch("ml.feature_set.assert_feature_set_compatible", return_value=None),
    ):
        leg = ap.HybridEnsemblePredictor.__new__(ap.HybridEnsemblePredictor)
        assert leg._xgb_predict([np.inf, np.nan, 1.0]) is None
    assert p._model.seen == []


def test_the_inference_engine_does_not_zero_fill_mtf_columns():
    from ml.inference_engine import InferenceEngine

    engine = InferenceEngine.__new__(InferenceEngine)
    frame = _ohlcv(60)
    feats = pd.DataFrame({"f1": np.linspace(0.1, 1.0, 60)}, index=frame.index)
    mtf = pd.DataFrame({"mtf_trend": [1.0]}, index=[frame.index[-1] + pd.Timedelta(hours=5)])
    seen: dict = {}

    def _gate(self, X, symbol="?"):
        seen["X"] = X.copy()
        return True

    with (
        patch("ml.features_extended.build_extended_features", return_value=(feats, None)),
        patch("ml.features_extended.build_extended_features_with_data_layer", return_value=(feats, None)),
        patch.object(InferenceEngine, "_features_are_unusable", _gate),
    ):
        engine._build_features(frame, None, mtf, "XAUUSD")
    assert "X" in seen, "the feature gate was never reached"
    # Unmeasured: left out of the validation frame, never presented as 0.0.
    assert "mtf_trend" not in seen["X"].columns, "an unmeasured regime column reached the gate as a reading"
    assert seen["X"]["f1"].iloc[-1] == pytest.approx(1.0)


def test_the_inference_engine_still_refuses_a_nan_built_from_the_bars():
    from ml.inference_engine import InferenceEngine

    engine = InferenceEngine.__new__(InferenceEngine)
    frame = _ohlcv(60)
    f1 = np.linspace(0.1, 1.0, 60)
    f1[-1] = np.nan
    feats = pd.DataFrame({"f1": f1, "dl_spread": np.nan}, index=frame.index)
    with (
        patch("ml.features_extended.build_extended_features", return_value=(feats, None)),
        patch("ml.features_extended.build_extended_features_with_data_layer", return_value=(feats, None)),
    ):
        assert engine._build_features(frame, None, None, "XAUUSD") is None


# ── 2. placeholders for keys the data layer did not return ──────────────────


@pytest.fixture
def orchestrator(monkeypatch: pytest.MonkeyPatch):
    module = types.ModuleType("data_layer.orchestrator")
    module.payload = {}
    module.orchestrator = types.SimpleNamespace(get_ml_features=lambda as_of=None, **kw: dict(module.payload))
    monkeypatch.setitem(sys.modules, "data_layer.orchestrator", module)
    return module


PLACEHOLDER_COLUMNS = (
    "dl_spread",
    "dl_buy_pressure",
    "dl_sell_pressure",
    "dl_pressure_divergence",
    "dl_bid_depth",
    "dl_tick_count",
    "dl_news_bullish_ratio",
    "dl_hours_to_next_high",
    "dl_hours_since_last_high",
    "dl_tick_confidence",
    "dl_tick_source_count",
    "dl_macro_vix",
    "dl_macro_dxy",
    "dl_macro_yield_curve",
)


def test_a_key_the_data_layer_did_not_return_stays_missing(orchestrator, monkeypatch):
    from ml.features_extended import add_data_layer_features

    # Keep the L2 supplement out of it: no order-book feed either.
    monkeypatch.setitem(sys.modules, "market_data.order_book", types.ModuleType("market_data.order_book"))
    out = add_data_layer_features(_ohlcv(48))
    last = out.iloc[-1]
    filled = [c for c in PLACEHOLDER_COLUMNS if not np.isnan(last[c])]
    assert filled == [], f"placeholder values reached the newest row: {filled}"


def test_an_order_book_with_no_snapshot_gives_no_depth(orchestrator, monkeypatch):
    from ml.features_extended import add_data_layer_features

    book = types.ModuleType("market_data.order_book")

    class _Feed:
        def get_snapshot(self, symbol):
            return None

        def get_ml_features(self, symbol):  # what OrderBookFeed returns with no snapshot
            return {"micro_obi": 0.0, "micro_bid_depth": 0.0, "micro_ask_depth": 0.0, "micro_depth_imbalance": 0.0}

    book.get_order_book_feed = _Feed
    monkeypatch.setitem(sys.modules, "market_data.order_book", book)
    last = add_data_layer_features(_ohlcv(48)).iloc[-1]
    for col in ("dl_bid_depth", "dl_ask_depth", "dl_depth_imbalance"):
        assert np.isnan(last[col]), f"{col} took the order book's no-snapshot placeholder"


def test_a_derived_feature_needs_both_of_its_inputs(orchestrator, monkeypatch):
    from ml.features_extended import add_data_layer_features

    monkeypatch.setitem(sys.modules, "market_data.order_book", types.ModuleType("market_data.order_book"))
    orchestrator.payload = {"macro_us10y": 4.2, "micro_buy_pressure": 0.7}
    last = add_data_layer_features(_ohlcv(48)).iloc[-1]
    assert last["dl_macro_us10y"] == pytest.approx(4.2)
    assert np.isnan(last["dl_macro_yield_curve"]), "10y minus an unmeasured 2y became 10y minus 0"
    assert last["dl_buy_pressure"] == pytest.approx(0.7)
    assert np.isnan(last["dl_pressure_divergence"])


def test_unmeasured_microstructure_does_not_reach_the_row_but_measured_news_does(orchestrator, monkeypatch):
    from ml.features_extended import add_data_layer_features

    monkeypatch.setitem(sys.modules, "market_data.order_book", types.ModuleType("market_data.order_book"))
    orchestrator.payload = {
        "micro_measured": 0.0,
        "micro_spread": 0.0,
        "micro_buy_pressure": 0.5,
        "micro_sell_pressure": 0.5,
        "micro_tick_count": 3.0,
        "news_sentiment_score": 0.4,
        "news_article_count_1h": 0.0,
        "news_bullish_ratio": 0.5,
    }
    last = add_data_layer_features(_ohlcv(48)).iloc[-1]
    for col in ("dl_spread", "dl_buy_pressure", "dl_sell_pressure", "dl_tick_count", "dl_ofi"):
        assert np.isnan(last[col]), f"{col} came from the engine's placeholder state"
    assert last["dl_news_sentiment"] == pytest.approx(0.4)
    assert last["dl_news_count_1h"] == pytest.approx(0.0)
    assert np.isnan(last["dl_news_bullish_ratio"]), "a bullish share of zero articles is not 0.5"


# ── data layer: report "unmeasured" instead of a neutral-looking reading ─────


@pytest.fixture
def data_layer_modules(monkeypatch: pytest.MonkeyPatch):
    """Import the real data-layer modules; stub aiohttp only if it is not installed."""
    before = set(sys.modules)
    stubbed = False
    try:
        importlib.import_module("aiohttp")
    except ModuleNotFoundError:
        stubbed = True
        stub = types.ModuleType("aiohttp")

        def _any(name):
            if name.startswith("__"):
                raise AttributeError(name)
            return type(name, (Exception,), {"__init__": lambda self, *a, **k: None})

        stub.__getattr__ = _any  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, "aiohttp", stub)
    importlib.import_module("data_layer.orchestrator")
    mods = SimpleNamespace(
        orchestrator=sys.modules["data_layer.orchestrator"],
        micro=importlib.import_module("data_layer.microstructure.engine"),
        cot=importlib.import_module("data_layer.feeds.macro.cftc_cot"),
    )
    yield mods
    if stubbed:
        # Modules imported against the stub must not outlive this test.
        for name in set(sys.modules) - before:
            if name != "aiohttp":
                sys.modules.pop(name, None)


def _empty_engine(features=None):
    return SimpleNamespace(get_ml_features=lambda *a, **k: dict(features or {}))


def test_no_tick_means_no_tick_quality_readings(data_layer_modules):
    cls = data_layer_modules.orchestrator.MarketDataOrchestrator
    fake = SimpleNamespace(
        _micro=_empty_engine(),
        _sentiment=_empty_engine(),
        _calendar=_empty_engine(),
        _macro_bridge=_empty_engine(),
        _gold_feed=None,
        get_latest_tick=lambda *a, **k: None,
    )
    features = cls.get_ml_features(fake)
    for key in ("tick_confidence", "tick_spread_pct", "bid_ask_spread"):
        assert key not in features, f"{key} was reported for a tick that does not exist"


def test_too_few_ticks_is_reported_as_unmeasured_microstructure(data_layer_modules):
    engine = data_layer_modules.micro.MicrostructureEngine()
    features = engine.get_ml_features()
    assert features.get("micro_measured") == 0.0


# ── 3. COT: an outage injects nothing ───────────────────────────────────────


def test_a_cftc_and_cache_outage_injects_no_positioning(data_layer_modules, monkeypatch, tmp_path):
    cot = data_layer_modules.cot
    import ml.macro_store as ms

    monkeypatch.setattr(cot, "_CACHE_DIR", tmp_path)  # empty: no cached CSVs
    monkeypatch.setattr(ms.macro_store, "_series", {}, raising=False)
    feed = cot.CFTCCOTFeed()

    async def _unreachable(year, retries=2):
        return pd.DataFrame()

    monkeypatch.setattr(feed, "_download_year", _unreachable)
    loaded = asyncio.run(feed.fetch_and_inject(years=2))
    assert loaded == {}
    injected = [k for k in ms.macro_store._series if k.startswith("cot_")]
    assert injected == [], f"an outage put fabricated positioning in the macro store: {injected}"


def test_a_missing_report_field_is_not_a_zero_position(data_layer_modules):
    cot = data_layer_modules.cot
    dates = pd.to_datetime(["2024-01-02", "2024-01-09", "2024-01-16"], utc=True)
    raw = pd.DataFrame(
        {
            "date": dates,
            "large_spec_long": [100.0, np.nan, 120.0],
            "large_spec_short": [40.0, 50.0, 60.0],
            "open_interest": [1000.0, 0.0, 1100.0],
            # comm_long / comm_short not in this report at all
        }
    )
    series = cot.CFTCCOTFeed()._compute_series(raw)
    assert "cot_comm_net" not in series, "a field missing from the report became a zero series"
    net = series["cot_net_spec"]
    assert list(net.index) == [dates[0], dates[2]], "a week with a missing long count became a position"
    assert net.tolist() == pytest.approx([60.0, 60.0])
    pct = series["cot_net_spec_pct"]
    assert dates[1] not in pct.index, "zero open interest gave a 0% net position"
