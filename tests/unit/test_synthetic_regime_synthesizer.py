"""Regression tests for explicit fit-state handling in the GAN normalizers."""

import numpy as np
import pytest

from research.pipeline.synthetic import RegimeSynthesizer


def _unfitted_synthesizer() -> RegimeSynthesizer:
    synthesizer = RegimeSynthesizer.__new__(RegimeSynthesizer)
    synthesizer._feature_mean = None
    synthesizer._feature_std = None
    return synthesizer


def test_normalise_refuses_unfitted_state() -> None:
    with pytest.raises(RuntimeError, match="must be fitted"):
        _unfitted_synthesizer()._normalise(np.ones((2, 2)))


def test_denormalise_refuses_unfitted_state() -> None:
    with pytest.raises(RuntimeError, match="must be fitted"):
        _unfitted_synthesizer()._denormalise(np.ones((2, 2)))


def test_normalisers_use_fitted_statistics() -> None:
    synthesizer = _unfitted_synthesizer()
    synthesizer._feature_mean = np.array([2.0, 4.0])
    synthesizer._feature_std = np.array([2.0, 4.0])
    samples = np.array([[2.0, 4.0], [4.0, 8.0]])

    np.testing.assert_allclose(synthesizer._normalise(samples), [[-1.0, -1.0], [1.0, 1.0]])
    np.testing.assert_allclose(synthesizer._denormalise(np.array([[0.0, 0.0]])), [[3.0, 6.0]])
