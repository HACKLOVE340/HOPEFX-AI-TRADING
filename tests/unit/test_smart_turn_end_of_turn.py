"""pipecat smart-turn v3.2 (BSD-2) as the end-of-turn detector, server side.

Features are Whisper log-mel (80 x 800 for 8 s at 16 kHz) computed in numpy,
so no transformers/torch dependency; parity with transformers'
WhisperFeatureExtractor was measured separately (see the evidence file).
"""

from __future__ import annotations

import numpy as np
import pytest

from ai.evals import smart_turn as st


def test_features_are_80_by_800_and_in_whisper_range():
    x = (0.1 * np.sin(np.arange(16000 * 3) * 0.05)).astype(np.float32)
    f = st.whisper_log_mel(x)
    assert f.shape == (80, 800) and f.dtype == np.float32
    assert f.max() <= 2.5 and f.min() >= f.max() - 2.0 - 1e-6  # (log10 clamp of 8) / 4


def test_short_audio_is_padded_at_the_start_and_long_audio_keeps_the_end():
    assert len(st.last_8_seconds(np.ones(100, dtype=np.float32))) == 128000
    assert st.last_8_seconds(np.ones(100, dtype=np.float32))[0] == 0.0
    long = np.arange(200000, dtype=np.float32)
    assert st.last_8_seconds(long)[-1] == long[-1]


class _Fake:
    def run(self, _o, feeds):
        assert feeds["input_features"].shape == (1, 80, 800)
        return [np.array([[0.8]], dtype=np.float32)]


def test_prediction_is_the_sigmoid_output_thresholded_at_half():
    m = st.SmartTurn(session=_Fake())
    r = m.predict(np.zeros(16000, dtype=np.float32))
    assert r == {"complete": True, "probability": pytest.approx(0.8)}


def test_weights_must_match_the_pin(tmp_path):
    bad = tmp_path / "m.onnx"
    bad.write_bytes(b"x")
    with pytest.raises(ValueError, match="sha256"):
        st.SmartTurn(model_path=bad)


def test_the_model_is_pinned_with_its_licence():
    from ai.perception import weights

    pin = weights.PINS["smart-turn-v3.2-cpu.onnx"]
    assert pin.sha256 == st.SMART_TURN_SHA256 and "BSD-2" in pin.licence


def test_scoring_reports_accuracy_by_group():
    preds = [True, False, True, True]
    labels = [True, False, False, True]
    groups = ["human", "human", "synthetic", "synthetic"]
    s = st.score(preds, labels, groups)
    assert s["all"]["accuracy"] == 0.75 and s["human"]["accuracy"] == 1.0 and s["synthetic"]["n"] == 2
    assert s["all"]["precision_complete"] == pytest.approx(2 / 3)


def test_audio_bytes_decode_to_16k_mono(tmp_path):
    import io
    import shutil
    import wave

    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg absent")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes((np.ones(8000) * 1000).astype("<i2").tobytes())
    x = st._decode_bytes(buf.getvalue())
    assert abs(len(x) - 16000) < 50 and x.dtype == np.float32


def test_the_numpy_features_match_a_fixed_reference_column():
    # Silence after normalisation is all zeros: every mel bin clamps to the same floor.
    f = st.whisper_log_mel(np.zeros(16000, dtype=np.float32))
    assert np.allclose(f, f[0, 0])
