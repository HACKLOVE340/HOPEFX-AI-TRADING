"""Close-only gold series: the LBMA fix path through training.

An official daily fix (the LBMA PM fix is the motivating case) publishes one
price per day and no intrabar range. Loading it into an OHLCV trainer looks
like a column-shape problem and is actually a *label* problem: with
``open == close`` on every row, the direction target

    (close[t+h] - open[t+h]) / open[t+h]

is identically zero. Every bar then falls in class 0, the model scores 100%
accuracy against a single class, and its F1 of 0.0 is the only clue that it
learned nothing. These tests pin the fix so that failure cannot return
silently as a headline number.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from ml.training import FeatureEngineer

FEATURE_KW = {"include_macro": False, "include_regime": False}


def _close_only_frame(n: int = 400, seed: int = 11) -> pd.DataFrame:
    """A plausible single-fix-per-day series: drifting price, flat bars."""
    rng = np.random.default_rng(seed)
    steps = rng.normal(0.0004, 0.009, n)
    close = 1800.0 * np.exp(np.cumsum(steps))
    idx = pd.bdate_range("2015-01-01", periods=n)
    return pd.DataFrame(
        {
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": 0.0,
        },
        index=idx,
    )


def _ohlc_frame(n: int = 400, seed: int = 11) -> pd.DataFrame:
    """Real bars: open is the prior close, and high/low straddle the body."""
    rng = np.random.default_rng(seed)
    close = 1800.0 * np.exp(np.cumsum(rng.normal(0.0004, 0.009, n)))
    open_ = np.concatenate(([close[0]], close[:-1]))
    high = np.maximum(open_, close) * 1.002
    low = np.minimum(open_, close) * 0.998
    idx = pd.bdate_range("2015-01-01", periods=n)
    return pd.DataFrame(
        {"open": open_, "high": high, "low": low, "close": close, "volume": 1.0},
        index=idx,
    )


@pytest.mark.parametrize("seed", [11, 12, 13])
def test_close_only_target_is_not_a_single_class(seed: int) -> None:
    """The regression that mattered: a flat open made every label zero."""
    fe = FeatureEngineer(**FEATURE_KW)
    _, y_class, _, _ = fe.create_features(_close_only_frame(seed=seed))

    counts = y_class.value_counts().to_dict()
    assert len(counts) == 2, (
        "close-only series produced a single-class target "
        f"({counts}); the direction label collapsed and any accuracy "
        "reported on it is meaningless"
    )
    # A drifted random walk should land near balanced, not 99/1.
    minority = min(counts.values()) / sum(counts.values())
    assert minority > 0.25, f"target is lopsided: {counts}"


def test_close_only_labels_are_not_identically_zero() -> None:
    fe = FeatureEngineer(**FEATURE_KW)
    _, _, y_reg, _ = fe.create_features(_close_only_frame())

    nonzero = int((y_reg != 0).sum())
    assert nonzero == len(y_reg), (
        f"{len(y_reg) - nonzero} of {len(y_reg)} close-only returns are exactly "
        "zero; the entry price is still being taken from a derived open"
    )
    assert y_reg.std() > 0


def test_real_ohlc_labels_are_unchanged() -> None:
    """The close-only branch must not fire on a series with a real open.

    This is the guard that keeps the fix from rewriting labels for ordinary
    intraday or exchange data, where entry at the next bar's open is correct.
    """
    fe = FeatureEngineer(**FEATURE_KW)
    frame = _ohlc_frame()
    _, y_class, _, _ = fe.create_features(frame)

    assert y_class.nunique() == 2

    # Recompute the original expectation by hand: entry = open[t+1],
    # exit = close[t+1], so the sign of (close[t+1]-open[t+1]).
    expected = ((frame["close"].shift(-1) - frame["open"].shift(-1)) > 0).astype(int)
    expected = expected.dropna()
    common = y_class.index.intersection(expected.index)
    assert len(common) > 100
    agreement = float((y_class.loc[common] == expected.loc[common]).mean())
    assert agreement > 0.99, (
        f"labels for a real-OHLC series no longer match entry-at-next-open (agreement {agreement:.3f})"
    )


def test_close_only_entry_straddles_the_bar() -> None:
    """Entry must be the mid between the two fixes, not one of them."""
    fe = FeatureEngineer(**FEATURE_KW)
    frame = _close_only_frame()
    _, _, y_reg, _ = fe.create_features(frame)

    c = frame["close"]
    expected = (c.shift(-1) - (c + c.shift(-1)) / 2.0) / ((c + c.shift(-1)) / 2.0)
    expected = expected.dropna()
    common = y_reg.index.intersection(expected.index)
    assert len(common) > 100
    np.testing.assert_allclose(y_reg.loc[common].to_numpy(), expected.loc[common].to_numpy(), rtol=1e-9)


#: Bars for the LSTM width tests. The serving layer needs ``LSTM_MIN_BARS``
#: (120) bars and at least ``seq_len`` (60 by default) feature rows after the
#: builder's warm-up, and 250 bars leave 182. The feature WIDTH, which is all
#: these tests measure, does not depend on the length: the same 100 columns, in
#: the same order, at 250 bars as at the 400 used before. Every build runs a per-bar
#: rolling Hurst loop, so the length was most of the run time.
_LSTM_FRAME_BARS = 250


class TestLstmFeatureWidthMatchesServing:
    """The LSTM must be trained on the feature matrix it will be scored on.

    ``ml/lstm_signal_layer._build_sequence`` calls
    ``build_advanced_features`` and feeds the result straight into the network,
    which fixes its input width. Training on a different builder produced a
    103-wide model that the layer asked to score a 100-wide matrix: ``predict``
    raised, the layer caught it, and every prediction returned
    ``reason='inference_failed'``. ``is_available()`` was True throughout, so
    nothing anywhere reported a problem — the model simply never produced a
    signal.
    """

    def test_serving_layer_width_equals_advanced_builder_width(self) -> None:
        from ml.advanced_features import build_advanced_features
        from ml.lstm_signal_layer import LSTMSignalLayer

        frame = _ohlc_frame(n=_LSTM_FRAME_BARS)
        X, _ = build_advanced_features(
            frame,
            macro_df=None,
            horizon=1,
            use_filtered_target=False,
            drop_unlabelled=False,
            min_move_atr=0.0,
        )
        # Since cfc235bdc the serving path applies the checkpoint's own scaler
        # (`DeepPredictor.transform`) and abstains without one, so the probe needs
        # a predictor carrying a scaler fitted on the training matrix -- the same
        # thing `train_lstm_signal.py` persists. Width is what is measured here.
        from types import SimpleNamespace

        from sklearn.preprocessing import StandardScaler

        probe = LSTMSignalLayer()
        probe._predictor = SimpleNamespace(
            transform=StandardScaler().fit(np.where(np.isfinite(X.values), X.values, 0.0)).transform
        )
        seq = probe._build_sequence(frame)

        assert seq is not None, "serving layer could not build a sequence"
        assert seq.shape[2] == X.shape[1], (
            f"serving layer builds {seq.shape[2]}-wide sequences but the "
            f"training matrix has {X.shape[1]} columns; a model trained on one "
            "cannot be scored by the other"
        )

    def test_a_saved_model_can_actually_score_a_serving_sequence(self, tmp_path) -> None:
        """The end-to-end check the old code was missing.

        A model that loads and then fails every prediction is indistinguishable
        from no model at all, except that `is_available()` claims otherwise.
        """
        pytest.importorskip("torch")
        from ml.advanced_features import build_advanced_features
        from ml.lstm_signal_layer import LSTMSignalLayer
        from research.pipeline.models_deep import DeepPredictor

        frame = _ohlc_frame(n=_LSTM_FRAME_BARS, seed=21)
        X, _ = build_advanced_features(
            frame,
            macro_df=None,
            horizon=1,
            use_filtered_target=False,
            drop_unlabelled=False,
            min_move_atr=0.0,
        )

        seq_len = 20
        predictor = DeepPredictor(
            architecture="lstm",
            n_features=X.shape[1],
            seq_len=seq_len,
            task="binary",
            device="cpu",
            max_epochs=1,
            batch_size=32,
        )
        # A format-2 checkpoint carries the scaler it was trained under
        # (cfc235bdc); without one the layer correctly refuses to load it. Fit it
        # on the training matrix exactly as `train_lstm_signal.py` does.
        from sklearn.preprocessing import StandardScaler

        predictor.scaler = StandardScaler().fit(np.where(np.isfinite(X.values), X.values, 0.0))
        model_path = tmp_path / "probe.pt"
        predictor.save(model_path)

        layer = LSTMSignalLayer(model_path=model_path, seq_len=seq_len)
        assert layer.is_available() or layer._load()
        result = layer.predict(frame, symbol="XAUUSD")

        # The whole point: a real probability, not an abstention dressed up as one.
        # A successful prediction carries no `reason` key at all, so the failure
        # mode is `result.get("reason") == "inference_failed"` sitting beside a
        # None probability — check both, not just the key's existence.
        assert result.get("reason") != "inference_failed", result
        assert result["probability"] is not None
        assert 0.0 <= float(result["probability"]) <= 1.0
        assert result["feature_count"] == X.shape[1]
