# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Video intelligence (domain 22): sampling, scene changes, segmentation. Content understanding needs a model."""

from ai.video.providers import LocalTemporalProvider, ModelBackedVideoProvider, VideoProvider
from ai.video.temporal import (
    FrameSequence,
    Segment,
    VideoError,
    detect_scene_changes,
    difference_series,
    frame_difference,
    make_sequence,
    sample_frames,
    segment_sequence,
    summarize_segments,
)

__all__ = [
    "FrameSequence",
    "LocalTemporalProvider",
    "ModelBackedVideoProvider",
    "Segment",
    "VideoError",
    "VideoProvider",
    "detect_scene_changes",
    "difference_series",
    "frame_difference",
    "make_sequence",
    "sample_frames",
    "segment_sequence",
    "summarize_segments",
]
