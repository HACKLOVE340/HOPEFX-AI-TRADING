"""Video intelligence (domain 22): synthetic frames; cuts are measured, content is not understood."""

from __future__ import annotations

import numpy as np
import pytest

from ai.video import (
    FrameSequence,
    LocalTemporalProvider,
    ModelBackedVideoProvider,
    VideoError,
    VideoProvider,
    detect_scene_changes,
    frame_difference,
    make_sequence,
    sample_frames,
    segment_sequence,
    summarize_segments,
)
from ai.vision import CapabilityUnavailable

RNG = np.random.default_rng(3)


def scene(level: int, n: int) -> list[np.ndarray]:
    return [
        np.clip(np.full((32, 32), level) + RNG.integers(-2, 3, (32, 32)), 0, 255).astype(np.uint8) for _ in range(n)
    ]


def three_scene_clip() -> FrameSequence:
    return make_sequence(scene(30, 10) + scene(200, 8) + scene(90, 12), fps=10, source="synthetic")


def test_sequence_validation():
    f = np.zeros((4, 4), np.uint8)
    with pytest.raises(VideoError):
        FrameSequence((f, f), (0.0, 0.0), "s")
    with pytest.raises(VideoError):
        FrameSequence((f, np.zeros((5, 4), np.uint8)), (0.0, 1.0), "s")
    with pytest.raises(VideoError):
        FrameSequence((), (), "s")


def test_frame_difference_bounds():
    a, b = np.zeros((8, 8), np.uint8), np.full((8, 8), 255, np.uint8)
    assert frame_difference(a, a) == 0 and frame_difference(a, b) == 1.0


def test_scene_changes_found_at_the_cuts():
    assert detect_scene_changes(three_scene_clip()) == [10, 18]


def test_static_noisy_clip_has_no_cuts():
    assert detect_scene_changes(make_sequence(scene(120, 30), fps=10, source="s")) == []


def test_segments_and_summary():
    seq = three_scene_clip()
    segs = segment_sequence(seq)
    assert [(s.start_index, s.end_index) for s in segs] == [(0, 9), (10, 17), (18, 29)]
    assert segs[1].mean_brightness > segs[0].mean_brightness
    assert segs[0].start_time == 0 and segs[-1].end_time == pytest.approx(2.9)
    summary = summarize_segments(segs)
    assert summary["cuts"] == 2 and summary["content_understood"] is False
    with pytest.raises(VideoError):
        segment_sequence(seq, cuts=[0])


def test_sampling():
    seq = three_scene_clip()
    assert sample_frames(seq, every_n=10) == [0, 10, 20]
    kept = sample_frames(seq, max_frames=5)
    assert len(kept) == 5 and kept[0] == 0 and kept[-1] == len(seq) - 1
    with pytest.raises(VideoError):
        sample_frames(seq, every_n=0)


def test_providers():
    local = LocalTemporalProvider()
    assert isinstance(local, VideoProvider)
    assert len(local.segment(three_scene_clip())) == 3
    with pytest.raises(CapabilityUnavailable):
        local.understand(three_scene_clip(), "what happens")
    model = ModelBackedVideoProvider()
    assert model.capabilities() == {"segment"}
    with pytest.raises(CapabilityUnavailable, match="no gateway client"):
        model.understand(three_scene_clip(), "what happens")


def test_zero_pixel_frames_are_refused_not_averaged_to_nan():
    empty = np.zeros((0, 4), np.uint8)
    with pytest.raises(VideoError):
        FrameSequence((empty,), (0.0,), "t")
    with pytest.raises(VideoError):
        frame_difference(empty, empty)
