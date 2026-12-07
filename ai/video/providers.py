# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Video-understanding provider protocol. The model-backed one needs a sighted gateway route or it refuses."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from ai.video.temporal import FrameSequence, Segment, segment_sequence, summarize_segments
from ai.vision.contract import CapabilityUnavailable, ImageInput, ModelDescription
from ai.vision.providers import GatewayVisionProvider


@runtime_checkable
class VideoProvider(Protocol):
    name: str

    def capabilities(self) -> frozenset[str]: ...

    def segment(self, seq: FrameSequence) -> list[Segment]: ...

    def understand(self, seq: FrameSequence, prompt: str) -> list[ModelDescription]: ...


class LocalTemporalProvider:
    """Cuts and motion statistics only. Cannot say what happens in a video."""

    name = "local_temporal"

    def capabilities(self) -> frozenset[str]:
        return frozenset({"segment", "summarize"})

    def segment(self, seq: FrameSequence) -> list[Segment]:
        return segment_sequence(seq)

    def summarize(self, seq: FrameSequence) -> dict[str, object]:
        return summarize_segments(segment_sequence(seq))

    def understand(self, seq: FrameSequence, prompt: str) -> list[ModelDescription]:
        raise CapabilityUnavailable("understand", "video understanding needs a vision model; none is installed")


class ModelBackedVideoProvider:
    """One model description per segment keyframe, through the gateway vision route. Refuses without one."""

    name = "gateway_video"

    def __init__(self, vision: GatewayVisionProvider | None = None) -> None:
        self._vision = vision or GatewayVisionProvider()

    def capabilities(self) -> frozenset[str]:
        return (
            frozenset({"segment", "understand"})
            if self._vision.unavailable_reason() is None
            else frozenset({"segment"})
        )

    def segment(self, seq: FrameSequence) -> list[Segment]:
        return segment_sequence(seq)

    def understand(self, seq: FrameSequence, prompt: str) -> list[ModelDescription]:
        reason = self._vision.unavailable_reason()
        if reason is not None:
            raise CapabilityUnavailable("understand", reason)
        out = []
        for seg in segment_sequence(seq):
            img = ImageInput(
                seq.frames[seg.keyframe_index],
                f"video:{seq.source}",
                captured_at=None,
                origin=f"frame={seg.keyframe_index}",
            )
            out.append(self._vision.describe(img, prompt))
        return out
