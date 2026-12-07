"""Floor-transfer offsets from two-channel speech, as in Heldner & Edlund 2010.

A transfer is speaker B starting while (or after) A's speech ended, where A
held the floor. Offset = B start - A end (negative: overlap). Speech inside
the other speaker's turn that does not outlast it is not a transfer.
Muted (redacted) ranges are never measured across.
"""

from __future__ import annotations

import numpy as np

from ai.evals import otospeech_gaps as og


def test_a_gap_and_an_overlap_are_both_transfers():
    a = [(0.0, 2.0), (5.0, 7.0)]
    b = [(2.3, 4.8)]
    assert og.floor_transfer_offsets_ms(a, b) == [300.0, 200.0]


def test_overlap_gives_a_negative_offset():
    a = [(0.0, 2.0)]
    b = [(1.8, 3.0)]
    assert og.floor_transfer_offsets_ms(a, b) == [-200.0]


def test_a_backchannel_inside_the_other_turn_is_not_a_transfer():
    a = [(0.0, 5.0)]
    b = [(1.0, 1.4)]
    assert og.floor_transfer_offsets_ms(a, b) == []


def test_offsets_across_a_redacted_range_are_dropped():
    a = [(0.0, 2.0)]
    b = [(2.5, 4.0)]
    assert og.floor_transfer_offsets_ms(a, b, redacted=[(2.1, 2.2)]) == []


def test_long_silences_are_not_transfers():
    assert og.floor_transfer_offsets_ms([(0.0, 1.0)], [(20.0, 21.0)], max_gap_s=10.0) == []


def test_energy_segments_from_frames():
    sr = 16000
    x = np.zeros(sr * 3, dtype=np.float32)
    x[sr : 2 * sr] = 0.3 * np.sin(np.arange(sr) * 0.3)
    segs = og.energy_segments(x, sr)
    assert len(segs) == 1 and abs(segs[0][0] - 1.0) < 0.05 and abs(segs[0][1] - 2.0) < 0.05


def test_the_summary_is_aggregates_only():
    s = og.summarise_offsets([-200.0, 100.0, 300.0, 900.0], sessions=2, detector="energy")
    assert set(s) >= {"n", "quantiles_ms", "overlap_share", "sessions", "detector", "source", "licence"}
    assert "CC BY 4.0" in s["licence"] and "session_ids" not in s and "speakers" not in s


def test_no_transfers_is_unmeasured_not_zero():
    s = og.summarise_offsets([], sessions=0, detector="energy")
    assert s["status"] == "UNMEASURED" and s["n"] == 0


def test_a_synthetic_shard_runs_end_to_end(tmp_path):
    import json
    import shutil
    import subprocess
    import tarfile

    import pytest

    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg absent")
    sr = 16000
    t = np.arange(sr * 4) / sr
    tone = (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    left = np.where((t >= 0.5) & (t < 1.5), tone, 0.0)
    right = np.where((t >= 1.8) & (t < 3.0), tone, 0.0)
    raw = tmp_path / "s.f32"
    np.stack([left, right], axis=1).astype(np.float32).tofile(raw)
    src = tmp_path / "src"
    src.mkdir()
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "f32le", "-ar", str(sr), "-ac", "2", "-i", str(raw), str(src / "k.flac")],
        check=True,
    )
    (src / "k.json").write_text(json.dumps({"redacted_segments": []}))
    tar = tmp_path / "shard.tar"
    with tarfile.open(tar, "w") as tf:
        tf.add(src / "k.flac", arcname="k.flac")
        tf.add(src / "k.json", arcname="k.json")
    off, n = og.offsets_for_tars([tar], og.energy_segments)
    assert n == 1 and len(off) == 1 and abs(off[0] - 300.0) < 40
    assert og.main([str(tar)]) == 0


class _FakeSession:
    """Stands in for onnxruntime: 'speech' when the chunk is loud."""

    def __init__(self):
        self.shapes = []

    def run(self, _out, feeds):
        x = feeds["input"]
        self.shapes.append(x.shape)
        p = 0.9 if float(np.abs(x[0, 64:]).mean()) > 0.05 else 0.1
        return [np.array([[p]], dtype=np.float32), feeds["state"]]


def test_silero_segmenter_feeds_512_samples_plus_64_context_and_finds_speech():
    sr = 16000
    x = np.zeros(sr * 3, dtype=np.float32)
    x[sr : 2 * sr] = 0.3
    sess = _FakeSession()
    segs = og.silero_segmenter(session=sess)(x)
    assert sess.shapes[0] == (1, 576)
    assert len(segs) == 1 and abs(segs[0][0] - 1.0) < 0.07 and abs(segs[0][1] - 2.0) < 0.07


def test_silero_refuses_weights_whose_hash_is_not_pinned(tmp_path):
    import pytest

    bad = tmp_path / "silero_vad.onnx"
    bad.write_bytes(b"not the model")
    with pytest.raises(ValueError, match="sha256"):
        og.silero_segmenter(model_path=bad)


def test_frame_agreement_between_two_segmentations():
    a = [(0.0, 1.0)]
    b = [(0.5, 1.0)]
    assert abs(og.frame_agreement(a, b, duration_s=2.0) - 0.75) < 0.02


def test_silero_is_pinned_where_every_other_model_is():
    from ai.perception import weights

    pin = weights.PINS["silero_vad.onnx"]
    assert pin.sha256 == og.SILERO_SHA256 and "MIT" in pin.licence and "446da2ad" in pin.url
