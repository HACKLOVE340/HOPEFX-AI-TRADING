# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""`ml/features_extended.py` — the data-layer injection, and what it guarantees.

`add_data_layer_features` was the largest uncovered block in the module (133
lines). It is also the bridge the replay engine names as its causal enforcement
mechanism, so what it actually does is worth stating in tests rather than in
three docstrings that disagree with each other. See MASTER_OUTSTANDING A13.
"""

from __future__ import annotations

import sys
import types

import numpy as np
import pandas as pd
import pytest

from ml.features_extended import add_data_layer_features

pytestmark = pytest.mark.unit


def _ohlcv(n: int = 300, start: str = "2023-01-01") -> pd.DataFrame:
    index = pd.date_range(start, periods=n, freq="1h", tz="UTC")
    rng = np.random.default_rng(7)
    close = 1900 + rng.normal(0, 2, n).cumsum()
    return pd.DataFrame(
        {
            "open": close - 0.2,
            "high": close + 0.6,
            "low": close - 0.6,
            "close": close,
            "volume": 1000 + rng.normal(0, 50, n),
        },
        index=index,
    )


@pytest.fixture
def orchestrator(monkeypatch: pytest.MonkeyPatch):
    """A stand-in `data_layer.orchestrator` whose feature dict the test sets."""
    module = types.ModuleType("data_layer.orchestrator")
    module.calls: list[dict] = []
    module.payload: dict[str, float] = {}

    def _get_ml_features(as_of=None, **kwargs):
        module.calls.append({"as_of": as_of, **kwargs})
        return dict(module.payload)

    module.orchestrator = types.SimpleNamespace(get_ml_features=_get_ml_features)
    monkeypatch.setitem(sys.modules, "data_layer.orchestrator", module)
    return module


def _dl_columns(frame: pd.DataFrame) -> list[str]:
    return [c for c in frame.columns if c.startswith("dl_")]


class TestInjection:
    def test_the_documented_feature_groups_all_arrive(self, orchestrator) -> None:
        out = add_data_layer_features(_ohlcv())
        for name in (
            "dl_spread",
            "dl_ofi",
            "dl_vwap",
            "dl_depth_imbalance",
            "dl_news_sentiment",
            "dl_macro_impact",
            "dl_is_blackout",
            "dl_tick_confidence",
            "dl_macro_vix",
        ):
            assert name in out.columns, f"{name} was not injected"
        assert len(_dl_columns(out)) >= 26, "the docstring promises at least 26"

    def test_the_original_columns_survive(self, orchestrator) -> None:
        source = _ohlcv()
        out = add_data_layer_features(source)
        for column in source.columns:
            assert column in out.columns
            assert out[column].equals(source[column])

    def test_the_input_frame_is_not_mutated(self, orchestrator) -> None:
        """It copies; a feature builder that edits its argument corrupts every
        other branch of a pipeline that shares the frame."""
        source = _ohlcv()
        before = list(source.columns)
        add_data_layer_features(source)
        assert list(source.columns) == before

    def test_the_row_count_is_unchanged(self, orchestrator) -> None:
        source = _ohlcv(250)
        assert len(add_data_layer_features(source)) == 250

    def test_as_of_is_handed_to_the_orchestrator(self, orchestrator) -> None:
        cutoff = pd.Timestamp("2023-01-05", tz="UTC")
        add_data_layer_features(_ohlcv(), as_of=cutoff)
        assert orchestrator.calls[-1]["as_of"] == cutoff

    def test_live_mode_passes_no_cutoff(self, orchestrator) -> None:
        add_data_layer_features(_ohlcv())
        assert orchestrator.calls[-1]["as_of"] is None


class TestOnlyTheNewestRowIsFilled:
    """Rewritten 2026-12-12 (owner: "fix the data leaks"). These tests pinned a
    NaN/inf scrub to 0.0 and neutral values on every row. A non-finite reading
    is now unmeasured (NaN), and only the row the snapshot describes is filled.
    The scorer refuses NaN, so an unmeasured feature is never scored as 0."""

    def test_an_unavailable_orchestrator_leaves_every_row_missing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        broken = types.ModuleType("data_layer.orchestrator")

        class _Down:
            def get_ml_features(self, as_of=None, **kwargs):
                raise RuntimeError("data layer is down")

        broken.orchestrator = _Down()
        monkeypatch.setitem(sys.modules, "data_layer.orchestrator", broken)

        out = add_data_layer_features(_ohlcv())

        dl = _dl_columns(out)
        assert len(dl) >= 26
        # Nothing was measured, so no row is filled. Until 2026-12-13 the newest
        # row took placeholders (spread 0.0, buy pressure 0.5, 48 h to the next
        # event, tick confidence 1.0) that the model read as readings.
        assert out[dl].isna().all().all()

    def test_infinities_from_the_orchestrator_stay_missing(self, orchestrator) -> None:
        orchestrator.payload = {"micro_spread": float("inf"), "micro_spread_pct": float("-inf")}
        out = add_data_layer_features(_ohlcv())
        assert np.isnan(out["dl_spread"].iloc[-1])
        assert np.isnan(out["dl_spread_pct"].iloc[-1])
        assert not np.isinf(out[_dl_columns(out)].to_numpy()).any()

    def test_nan_from_the_orchestrator_stays_missing(self, orchestrator) -> None:
        orchestrator.payload = {"micro_spread": float("nan")}
        out = add_data_layer_features(_ohlcv())
        assert np.isnan(out["dl_spread"].iloc[-1])

    def test_an_empty_frame_does_not_raise(self, orchestrator) -> None:
        empty = _ohlcv(0)
        out = add_data_layer_features(empty)
        assert len(out) == 0
        assert len(_dl_columns(out)) >= 26


class TestTheSnapshotIsNotCopiedOntoPastRows:
    """Rewritten 2026-12-12. `get_ml_features()` returns one moment's reading.
    It used to be broadcast to every row (36 of 36 dl_ columns constant over a
    three-week frame, MASTER_OUTSTANDING A13), so old bars carried today's
    values. Now only the newest row carries it; older rows are NaN."""

    def test_a_three_week_frame_is_filled_only_on_its_newest_row(self, orchestrator) -> None:
        orchestrator.payload = {
            "micro_spread": 0.35,
            "micro_ofi": -0.42,
            "news_sentiment_score": 0.81,
            "macro_vix": 17.9,
        }

        out = add_data_layer_features(_ohlcv(500))

        dl = _dl_columns(out)
        assert out[dl].iloc[:-1].isna().all().all()
        assert out["dl_spread"].iloc[-1] == pytest.approx(0.35)

    def test_the_supplied_value_reaches_only_the_newest_row(self, orchestrator) -> None:
        orchestrator.payload = {"macro_vix": 17.9}
        out = add_data_layer_features(_ohlcv(400))
        assert np.isnan(out["dl_macro_vix"].iloc[0])
        assert out["dl_macro_vix"].iloc[-1] == pytest.approx(17.9)

    def test_two_calls_at_different_moments_give_two_different_constants(self, orchestrator) -> None:
        """This was the leak: concatenating the two frames let `dl_macro_vix`
        tell a model which batch a row came from."""
        frame = _ohlcv(200)

        orchestrator.payload = {"macro_vix": 12.0}
        monday = add_data_layer_features(frame)
        orchestrator.payload = {"macro_vix": 31.0}
        tuesday = add_data_layer_features(frame)

        # The batch proxy is gone from every past row; only the newest bar, the
        # one each snapshot describes, still differs between the two calls.
        assert monday["dl_macro_vix"].iloc[:-1].isna().all()
        assert tuesday["dl_macro_vix"].iloc[:-1].isna().all()
        assert monday["dl_macro_vix"].iloc[-1] != tuesday["dl_macro_vix"].iloc[-1]
