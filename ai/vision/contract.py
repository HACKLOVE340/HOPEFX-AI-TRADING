# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# ruff: noqa: PLR2004  (image-geometry and threshold constants are named by their parameters/docstrings)
"""Image-analysis contract (domain 21): inputs with provenance, typed results, provider protocol.

Nothing here detects anything. A result type carries a confidence in [0, 1] and the
provider that produced it; a provider that cannot do a task raises
``CapabilityUnavailable`` rather than returning an empty or invented answer.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

import numpy as np


class VisionError(ValueError):
    """A vision contract was violated."""


class CapabilityUnavailable(RuntimeError):
    """The provider cannot perform this task. Carries the reason; never an empty result."""

    def __init__(self, capability: str, reason: str) -> None:
        super().__init__(f"{capability} unavailable: {reason}")
        self.capability = capability
        self.reason = reason


@dataclass(frozen=True, eq=False)
class ImageInput:
    """Pixels plus where they came from. uint8, HxW or HxWxC with C in 1, 3, 4."""

    pixels: np.ndarray
    source: str  # e.g. "chart_screenshot", "camera:front", "upload"
    captured_at: float | None = None  # epoch seconds; None means unknown, not "now"
    origin: str = ""  # free-form provenance: file name, device id, request id
    sha256: str = field(init=False)

    def __post_init__(self) -> None:
        a = self.pixels
        if not isinstance(a, np.ndarray) or a.dtype != np.uint8:
            raise VisionError("pixels must be a uint8 numpy array")
        if a.ndim not in (2, 3) or (a.ndim == 3 and a.shape[2] not in (1, 3, 4)):
            raise VisionError("pixels must be HxW or HxWxC with C in {1, 3, 4}")
        if a.shape[0] < 1 or a.shape[1] < 1:
            raise VisionError("image has no pixels")
        if not self.source.strip():
            raise VisionError("an image needs a source")
        if self.captured_at is not None and not math.isfinite(self.captured_at):
            raise VisionError("captured_at must be finite or None")
        digest = hashlib.sha256(str(a.shape).encode() + np.ascontiguousarray(a).tobytes()).hexdigest()
        object.__setattr__(self, "sha256", digest)

    @property
    def height(self) -> int:
        return int(self.pixels.shape[0])

    @property
    def width(self) -> int:
        return int(self.pixels.shape[1])

    @property
    def channels(self) -> int:
        return 1 if self.pixels.ndim == 2 else int(self.pixels.shape[2])


def _check_confidence(value: float) -> None:
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not (0.0 <= value <= 1.0):
        raise VisionError(f"confidence must be a finite number in [0, 1], got {value!r}")


@dataclass(frozen=True)
class BoundingBox:
    """Pixel box, x0<x1 and y0<y1, origin top-left."""

    x0: float
    y0: float
    x1: float
    y1: float

    def __post_init__(self) -> None:
        if not all(math.isfinite(v) for v in (self.x0, self.y0, self.x1, self.y1)):
            raise VisionError("bounding box coordinates must be finite")
        if self.x1 <= self.x0 or self.y1 <= self.y0:
            raise VisionError("bounding box must have positive width and height")

    @property
    def area(self) -> float:
        return (self.x1 - self.x0) * (self.y1 - self.y0)

    def within(self, width: int, height: int) -> bool:
        return self.x0 >= 0 and self.y0 >= 0 and self.x1 <= width and self.y1 <= height


@dataclass(frozen=True)
class Detection:
    label: str
    box: BoundingBox
    confidence: float
    provider: str
    image_sha256: str

    def __post_init__(self) -> None:
        _check_confidence(self.confidence)
        if not self.label.strip() or not self.provider.strip():
            raise VisionError("a detection needs a label and the provider that made it")


@dataclass(frozen=True)
class Classification:
    label: str
    confidence: float
    provider: str
    image_sha256: str

    def __post_init__(self) -> None:
        _check_confidence(self.confidence)
        if not self.label.strip() or not self.provider.strip():
            raise VisionError("a classification needs a label and the provider that made it")


@dataclass(frozen=True)
class OCRResult:
    text: str
    confidence: float
    box: BoundingBox | None
    provider: str
    image_sha256: str

    def __post_init__(self) -> None:
        _check_confidence(self.confidence)
        if not self.provider.strip():
            raise VisionError("an OCR result needs the provider that made it")


@dataclass(frozen=True)
class ModelDescription:
    """Free text from a model. Labelled as such; it is not a detection and carries no boxes."""

    text: str
    provider: str
    model: str
    image_sha256: str
    model_generated: bool = True


@runtime_checkable
class VisionProvider(Protocol):
    name: str

    def capabilities(self) -> frozenset[str]: ...

    def detect(self, image: ImageInput) -> list[Detection]: ...

    def classify(self, image: ImageInput) -> list[Classification]: ...

    def read_text(self, image: ImageInput) -> list[OCRResult]: ...

    def describe(self, image: ImageInput, prompt: str) -> ModelDescription: ...
