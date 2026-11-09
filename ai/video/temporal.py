# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Frame sampling, scene-change detection and temporal segmentation over numpy frames. No model."""

from __future__ import annotations

import math
from itertools import pairwise
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from ai.vision.stats import to_gray


class VideoError(ValueError):
    """A video contract was violated."""


@dataclass(frozen=True, eq=False)
class FrameSequence:
    """Frames (uint8, equal shape) with strictly increasing timestamps in seconds."""

    frames: tuple[np.ndarray, ...]
    timestamps: tuple[float, ...]
    source: str

    def __post_init__(self) -> None:
        if not self.frames:
            raise VideoError("a sequence needs at least one frame")
        if len(self.frames) != len(self.timestamps):
            raise VideoError("frames and timestamps differ in length")
        if not self.source.strip():
            raise VideoError("a sequence needs a source")
        first = self.frames[0]
        if not isinstance(first, np.ndarray) or first.size == 0:
            raise VideoError("frames must contain pixels")
        for f in self.frames:
            if not isinstance(f, np.ndarray) or f.dtype != np.uint8 or f.ndim not in (2, 3):
                raise VideoError("frames must be uint8 numpy arrays (HxW or HxWxC)")
            if f.shape != first.shape:
                raise VideoError("all frames must share one shape")
        ts = self.timestamps
        if not all(math.isfinite(t) for t in ts) or any(b <= a for a, b in pairwise(ts)):
            raise VideoError("timestamps must be finite and strictly increasing")

    def __len__(self) -> int:
        return len(self.frames)


def make_sequence(frames: Sequence[np.ndarray], fps: float, source: str, start: float = 0.0) -> FrameSequence:
    if not math.isfinite(fps) or fps <= 0:
        raise VideoError("fps must be positive and finite")
    return FrameSequence(tuple(frames), tuple(start + i / fps for i in range(len(frames))), source)


def sample_frames(seq: FrameSequence, *, every_n: int | None = None, max_frames: int | None = None) -> list[int]:
    """Indices to keep. ``every_n`` strides; ``max_frames`` then thins evenly. First and last are kept when thinning."""
    n = len(seq)
    if every_n is not None and every_n < 1:
        raise VideoError("every_n must be >= 1")
    if max_frames is not None and max_frames < 1:
        raise VideoError("max_frames must be >= 1")
    idx = list(range(0, n, every_n or 1))
    if max_frames is not None and len(idx) > max_frames:
        if max_frames == 1:
            return [idx[0]]
        pos = np.linspace(0, len(idx) - 1, max_frames).round().astype(int)
        idx = [idx[p] for p in dict.fromkeys(pos.tolist())]
    return idx


def frame_difference(a: np.ndarray, b: np.ndarray) -> float:
    """Mean absolute luma difference scaled to [0, 1]."""
    if a.shape != b.shape:
        raise VideoError("frames differ in shape")
    if a.size == 0:
        raise VideoError("frames contain no pixels")
    # non-empty checked above
    return float(np.abs(to_gray(a) - to_gray(b)).mean() / 255.0)  # healer: ignore


def difference_series(seq: FrameSequence) -> list[float]:
    """d[i] = difference between frame i and i+1; length len(seq) - 1."""
    return [frame_difference(seq.frames[i], seq.frames[i + 1]) for i in range(len(seq) - 1)]


def detect_scene_changes(
    seq: FrameSequence, *, threshold: float | None = None, k: float = 4.0, min_threshold: float = 0.08
) -> list[int]:
    """Indices i where a cut occurs BETWEEN frame i-1 and i (so a new scene starts at i).

    Fixed ``threshold`` if given; otherwise median + k*MAD of the series, floored at ``min_threshold``
    so a perfectly static clip with sensor noise does not manufacture cuts.
    """
    d = np.array(difference_series(seq))
    if d.size == 0:
        return []
    if threshold is None:
        med = float(np.median(d))
        mad = float(np.median(np.abs(d - med)))
        threshold = max(min_threshold, med + k * 1.4826 * mad)
    elif not math.isfinite(threshold) or threshold <= 0:
        raise VideoError("threshold must be positive and finite")
    return [int(i) + 1 for i in np.flatnonzero(d > threshold)]


@dataclass(frozen=True)
class Segment:
    start_index: int
    end_index: int  # inclusive
    start_time: float
    end_time: float
    mean_brightness: float
    mean_motion: float  # mean within-segment frame difference, 0..1
    keyframe_index: int  # middle frame

    @property
    def frame_count(self) -> int:
        return self.end_index - self.start_index + 1


def segment_sequence(seq: FrameSequence, cuts: Sequence[int] | None = None) -> list[Segment]:
    cuts = sorted(set(detect_scene_changes(seq) if cuts is None else cuts))
    if any(c <= 0 or c >= len(seq) for c in cuts):
        raise VideoError("cut indices must lie within (0, len(sequence))")
    bounds = [0, *cuts, len(seq)]
    d = difference_series(seq)
    out = []
    for s, e in pairwise(bounds):
        last = e - 1
        within = d[s:last]
        out.append(
            Segment(
                s,
                last,
                seq.timestamps[s],
                seq.timestamps[last],
                # e > s (cuts unique, inside (0, n)); frames non-empty
                float(np.mean([to_gray(seq.frames[i]).mean() for i in range(s, e)])),  # healer: ignore
                float(np.mean(within)) if within else 0.0,
                (s + last) // 2,
            )
        )
    return out


def summarize_segments(segments: Sequence[Segment]) -> dict[str, object]:
    """Numbers only. This describes timing, brightness and motion; it says nothing about content."""
    if not segments:
        raise VideoError("no segments to summarise")
    longest = max(segments, key=lambda s: s.end_time - s.start_time)
    busiest = max(segments, key=lambda s: s.mean_motion)
    return {
        "segments": len(segments),
        "cuts": len(segments) - 1,
        "duration_s": segments[-1].end_time - segments[0].start_time,
        "longest_segment": (longest.start_index, longest.end_index),
        "highest_motion_segment": (busiest.start_index, busiest.end_index),
        "content_understood": False,
    }
