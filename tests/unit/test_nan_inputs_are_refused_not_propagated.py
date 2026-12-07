"""NaN reaching a model post-processing step must raise, not flow on as a probability or a share.

A NaN probability compares False against every threshold, so it reads as "not an injection",
"not complete", "no speech". Each case feeds a NaN and expects a ValueError; the paired
finite case pins that valid input is unchanged.
"""

import numpy as np
import pytest

from ai.evals import otospeech_gaps as og
from ai.evals import smart_turn as st
from ai.guardrails import injection_model as im
from ai.nlp import fin_sentiment as fs
from ai.perception import toxic_bert as tb


def test_injection_softmax_refuses_nan():
    with pytest.raises(ValueError):
        im._injection_prob(np.array([[np.nan, 1.0]]), {0: "SAFE", 1: "INJECTION"})


def test_fin_sentiment_softmax_refuses_nan():
    with pytest.raises(ValueError):
        fs._softmax(np.array([[np.nan, 1.0, 0.0]]))


def test_toxic_sigmoid_refuses_nan_but_accepts_infinity():
    with pytest.raises(ValueError):
        tb._sigmoid(np.array([[np.nan, 0.0]]))
    assert np.allclose(tb._sigmoid(np.array([[-np.inf, np.inf]])), [[0.0, 1.0]])


def test_smart_turn_refuses_nan_audio_and_mel_inputs():
    audio = np.zeros(16000, dtype=np.float32)
    audio[10] = np.nan
    with pytest.raises(ValueError):
        st.whisper_log_mel(audio)
    with pytest.raises(ValueError):
        st._hz_to_mel(np.array([np.nan]))
    with pytest.raises(ValueError):
        st._mel_to_hz(np.array([np.nan]))


def test_smart_turn_metrics_unchanged_for_valid_input():
    m = st._metrics([True, False, True, True], [True, False, False, True])
    assert m["accuracy"] == 0.75
    assert m["precision_complete"] == 2 / 3
    assert m["recall_complete"] == 1.0
    assert st._metrics([], [])["accuracy"] is None


def test_otospeech_refuses_nan_audio_and_nan_offsets():
    x = np.zeros(16000)
    x[5] = np.nan
    with pytest.raises(ValueError):
        og.energy_segments(x, 16000)
    with pytest.raises(ValueError):
        og.summarise_offsets([100.0, float("nan")], sessions=1, detector="energy")


def test_otospeech_shares_unchanged_for_valid_input():
    s = og.summarise_offsets([-200.0, 100.0, 300.0, 900.0], sessions=2, detector="energy")
    assert s["overlap_share"] == 0.25
    assert s["share_over_600ms"] == 0.25
